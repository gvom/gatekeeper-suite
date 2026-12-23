"""Orcamento dinamico do hook gatekeeper.

O timeout externo do hook (settings.json) e o orcamento interno do processo
(GATEKEEPER_HOOK_BUDGET) derivam da configuracao REAL em vez de um 420 fixo:

    orcamento = overhead + soma(teto por backend da cadeia)
              + headless (se habilitado) + remoto (se habilitado)
    timeout   = orcamento + margem de seguranca

Cadastrar backends aumenta o teto; remover/desativar diminui. A margem existe
para absorver imprevistos (startup do Python, I/O de disco, retry de rede) e
nunca e menor que MIN_MARGIN_S.

A cadeia aqui e derivada so do ENV, sem checar credenciais como o gatekeeper
faz em runtime: superestimar o timeout externo e seguro (folga), subestimar
descarta a decisao inteira do guardiao.
"""
from __future__ import annotations

import math
import os
from typing import Dict, Mapping, Optional

from .paths import load_json, settings_path

# Espelham os defaults do gatekeeper.py — mudou la, mude aqui.
KNOWN_BACKENDS = ("ollama", "claude", "openai", "openrouter", "huggingface",
                  "custom", "cerebras", "gemini", "omniroute")
DEFAULT_BACKEND = "ollama"
DEFAULT_PER_BACKEND_TIMEOUT = 20
DEFAULT_HEADLESS_TIMEOUT = 60
DEFAULT_REMOTE_TIMEOUT = 200

# Custo fixo de uma invocacao fora das chamadas LLM: subir o Python, ler stdin,
# resolver settings, gravar journal.
PROCESS_OVERHEAD_S = 10
# Margem de seguranca do timeout externo sobre o orcamento interno. O par
# historico era 420/380 (margem 40); mantemos 40 como piso e 15% como razao
# para cadeias longas.
MIN_MARGIN_S = 40
MARGIN_RATIO = 0.15
MIN_BUDGET_S = 30
MIN_TIMEOUT_S = 60
MAX_TIMEOUT_S = 3600

# Entradas gatekeeper.py em settings.json com timeout >= este piso sao as
# gerenciadas pelo orcamento dinamico. As baratas (UserPromptSubmit=10,
# CloseOnLocal=30) ficam intactas — nao chamam LLM.
DYNAMIC_FLOOR_S = 60

# Chaves cuja alteracao muda o orcamento e exige ressincronizar o timeout
# externo. Prefixo GATEKEEPER_PER_BACKEND_TIMEOUT_<BACKEND> coberto em
# affects_hook_budget().
BUDGET_KEYS = frozenset({
    "GATEKEEPER_BACKEND",
    "GATEKEEPER_BACKEND_CHAIN",
    "GATEKEEPER_FALLBACK_ENABLED",
    "GATEKEEPER_FALLBACK_BACKEND",
    "GATEKEEPER_PER_BACKEND_TIMEOUT",
    "GATEKEEPER_CLAUDE_HEADLESS",
    "GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT",
    "GATEKEEPER_REMOTE",
    "GATEKEEPER_REMOTE_TIMEOUT",
    "GATEKEEPER_HOOK_BUDGET",
    "GATEKEEPER_DUAL_SURFACE",
    "GATEKEEPER_REMOTE_MODE",
})


def affects_hook_budget(key: str) -> bool:
    return key in BUDGET_KEYS or key.startswith("GATEKEEPER_PER_BACKEND_TIMEOUT_")


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = str(env.get(key, "") or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _chain(env: Mapping[str, str]) -> list:
    """Cadeia declarada no ENV: mesma regra do gatekeeper, sem checar credencial."""
    raw_chain = str(env.get("GATEKEEPER_BACKEND_CHAIN", "") or "").strip()
    if raw_chain:
        raw = [b.strip().lower() for b in raw_chain.split(",") if b.strip()]
    else:
        raw = [str(env.get("GATEKEEPER_BACKEND", "") or DEFAULT_BACKEND).strip().lower()
               or DEFAULT_BACKEND]
        fallback_on = str(env.get("GATEKEEPER_FALLBACK_ENABLED", "false")).strip().lower() == "true"
        fallback = str(env.get("GATEKEEPER_FALLBACK_BACKEND", "") or "").strip().lower()
        if fallback_on and fallback:
            raw.append(fallback)
    chain = []
    for b in raw:
        if b and b in KNOWN_BACKENDS and b not in chain:
            chain.append(b)
    return chain


def _backend_timeout(env: Mapping[str, str], backend: str) -> int:
    per_global = _int(env, "GATEKEEPER_PER_BACKEND_TIMEOUT", DEFAULT_PER_BACKEND_TIMEOUT)
    return _int(env, f"GATEKEEPER_PER_BACKEND_TIMEOUT_{backend.upper()}", per_global)


def compute_hook_budget(env: Optional[Mapping[str, str]] = None) -> int:
    """Orcamento interno (segundos) derivado da configuracao efetiva."""
    e = os.environ if env is None else env
    total = PROCESS_OVERHEAD_S
    for backend in _chain(e):
        total += _backend_timeout(e, backend)
    if str(e.get("GATEKEEPER_CLAUDE_HEADLESS", "true")).strip().lower() == "true":
        total += _int(e, "GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT", DEFAULT_HEADLESS_TIMEOUT)
    if str(e.get("GATEKEEPER_REMOTE", "") or "").strip().lower() == "telegram":
        total += _int(e, "GATEKEEPER_REMOTE_TIMEOUT", DEFAULT_REMOTE_TIMEOUT)
    return max(MIN_BUDGET_S, total)


def compute_hook_timeout(env: Optional[Mapping[str, str]] = None) -> int:
    """Timeout externo do hook: orcamento + margem, com piso e teto.

    GATEKEEPER_HOOK_BUDGET explicito continua mandando no orcamento; o timeout
    externo apenas embrulha o valor manual com a mesma margem.
    """
    e = os.environ if env is None else env
    budget = _int(e, "GATEKEEPER_HOOK_BUDGET", 0)
    if budget <= 0:
        budget = compute_hook_budget(e)
    margin = max(MIN_MARGIN_S, math.ceil(budget * MARGIN_RATIO))
    return max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, budget + margin))


def permission_timeout(env: Mapping[str, str], default: int) -> int:
    """Limite do `PermissionRequest`: longo so quando ele espera o dono com o dialogo aberto."""
    from .dual_surface import HOOK_TIMEOUT_S, enabled
    return HOOK_TIMEOUT_S if enabled(env) else default


def settings_env() -> Dict[str, str]:
    """Bloco `env` do settings.json (fonte deterministica; {} na ausencia)."""
    dados = load_json(settings_path(), {})
    bloco = dados.get("env") if isinstance(dados, dict) else None
    if not isinstance(bloco, dict):
        return {}
    return {str(k): str(v) for k, v in bloco.items()}


def sync_hook_timeouts(dados: dict, timeout: int, permission: Optional[int] = None) -> bool:
    """Aplica `timeout` as entradas gatekeeper.py gerenciadas em `dados`.

    Muta `dados` in-place (o chamador ja detem o lease e faz a escrita atomica).
    Devolve True se algo mudou. So toca entradas cujo timeout atual esta no
    regime dinamico (>= DYNAMIC_FLOOR_S); os hooks baratos e os de outros
    scripts ficam intactos.
    """
    changed = False
    hooks = dados.get("hooks")
    if not isinstance(hooks, dict):
        return False
    for evento, blocks in hooks.items():
        alvo = permission if evento == "PermissionRequest" and permission else timeout
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            for hook in block.get("hooks", []) if isinstance(block.get("hooks"), list) else []:
                if not isinstance(hook, dict):
                    continue
                if "gatekeeper.py" not in str(hook.get("command", "")):
                    continue
                atual = hook.get("timeout")
                if isinstance(atual, int) and atual >= DYNAMIC_FLOOR_S and atual != alvo:
                    hook["timeout"] = alvo
                    changed = True
    return changed
