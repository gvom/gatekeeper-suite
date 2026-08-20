"""Interruptor mestre da suite (P07): `GATEKEEPER_SUITE_DISABLED`.

Todos os hooks checam isto no PRIMEIRÍSSIMO passo e, com true, devolvem passthrough
imediato. A leitura é dupla de propósito:

  * `os.environ` primeiro — variável exportada no shell vence, que é a precedência
    documentada de toda a suíte;
  * `settings.json` direto em seguida — o Claude Code exporta o bloco `env` só no
    início da sessão, e um `suite_cli disable` no meio dela seria inerte se o hook
    lesse apenas a foto do ambiente. Ler o arquivo torna o desligamento imediato.

Best-effort: QUALQUER erro de leitura conta como "ligada" — o interruptor desliga a
proteção, então a falha dele nunca pode desligá-la por acidente.

`gatekeeper.py` não importa este módulo (a cópia instalada em hooks/ roda sem
`suite_core` no path) e carrega uma cópia inline da mesma regra — o teste de
paridade compara os dois comportamentos.
"""
from __future__ import annotations

import json
import os

_LIGADOS = ("1", "true", "yes", "on")


def suite_disabled(env: dict | None = None) -> bool:
    ambiente = os.environ if env is None else env
    valor = str(ambiente.get("GATEKEEPER_SUITE_DISABLED") or "")
    if valor.strip().lower() in _LIGADOS:
        return True
    try:
        # expanduser TAMBÉM no override (painel P07, ressalva 3b): sem ele,
        # `CLAUDE_CONFIG_DIR=~/x` abria caminho literal e divergia do espelho
        # inline do gatekeeper — mesma resolução de `_gatekeeper_config_dir`.
        override = ambiente.get("CLAUDE_CONFIG_DIR")
        base = os.path.expanduser(override) if override else os.path.expanduser("~/.claude")
        with open(os.path.join(base, "settings.json"), encoding="utf-8") as f:
            dados = json.load(f)
        bloco = dados.get("env") if isinstance(dados, dict) else {}
        texto = str((bloco or {}).get("GATEKEEPER_SUITE_DISABLED") or "")
        return texto.strip().lower() in _LIGADOS
    except (OSError, ValueError):
        return False
