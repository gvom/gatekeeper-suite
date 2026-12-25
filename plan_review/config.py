"""Configuração da revisão de planos.

A regra que separa "não instalado" de "quebrado" decide se o gate é inerte ou bloqueia:

  * **arquivo ausente** → a funcionalidade não foi instalada. O gate não faz nada, e não pode
    fazer nada: bloquear plano por causa de um recurso que ninguém ligou seria dano;
  * **arquivo presente e ilegível ou sem `enabled`** → a funcionalidade foi instalada e eu não
    sei em que estado. Aí vale §2.3, e o gate bloqueia.

`enabled: false` é gravado explicitamente quando você desliga, em vez de a chave ser removida
(§18): "desligado" e "nunca instalado" são estados diferentes e produzem comportamentos
diferentes, então precisam de representações diferentes.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

CONFIG_NAME = "plan_review.json"
_MODEL = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,99})?")

# O que fazer quando ninguém decidiu ainda. `defer` devolve o caso ao prompt nativo — abstenção,
# medida no laço de hooks. `deny` mantém o plano preso até existir decisão registrada.
ON_UNDECIDED = ("defer", "deny")


class ConfigError(RuntimeError):
    """Configuração presente mas inutilizável. Com a funcionalidade instalada, isso bloqueia."""


# O hook tem 420s de teto no `settings.json`. O prazo da decisão fica abaixo disso com folga:
# estourar o teto do hook faria o Claude Code matar o processo, e um gate morto **libera**.
MAX_DECISION_TIMEOUT_S = 330.0
# Botões, texto da mudança e painel somados: tudo o que o gancho pode esperar.
GATE_BUDGET_S = 390.0
DEFAULT_DECISION_TIMEOUT_S = 300.0
# Medido numa chamada headless real: ~US$ 0,42, dominados por ~43k tokens de criação de cache — o
# subprocesso carrega o ambiente inteiro. Um painel completo (4 lentes + árbitro + validador) custa
# ~US$ 2,50, então um teto de US$ 1 faria o painel bloquear por orçamento sempre. Teto decorativo é
# pior que teto nenhum, porque parece proteção.
DEFAULT_MAX_COST_USD = 4.0


@dataclass(frozen=True)
class PlanReviewConfig:
    present: bool = False
    enabled: bool = False
    on_undecided: str = "defer"
    decision_timeout_s: float = DEFAULT_DECISION_TIMEOUT_S
    panel_enabled: bool = False
    max_cost_usd: float = DEFAULT_MAX_COST_USD
    mutable_mcp_tools: Tuple[str, ...] = ()
    # `None` e `()` sao coisas DIFERENTES e essa distincao evita a regressao obvia: chave ausente
    # significa "nunca escolhi", e continua usando toda a cadeia saudavel como sempre fez; lista
    # vazia significa "escolhi nenhum", e a revisao passa a usar so o headless. Colapsar os dois em
    # `()` faria toda instalacao existente perder os backends no primeiro upgrade.
    backends: Optional[Tuple[str, ...]] = None
    # Rodada 11: com a revisao desligada, o plano pronto ainda vai ao Telegram com botoes
    # (Executar / Pedir mudancas). Sem resposta, o terminal decide; nunca bloqueia.
    remote_buttons: bool = True
    model: str = ""  # vazio: o modelo padrao do Claude Code

    def is_active(self) -> bool:
        return self.present and self.enabled

    def buttons_only(self) -> bool:
        """Revisao desligada, mas o plano ainda pergunta pelo Telegram."""
        return not self.is_active() and self.remote_buttons


def config_path() -> Path:
    from suite_core.paths import suite_dir
    return suite_dir() / CONFIG_NAME


def load_config(path: Optional[Path] = None) -> PlanReviewConfig:
    alvo = Path(path) if path else config_path()
    if not alvo.exists():
        return PlanReviewConfig(present=False, enabled=False)
    try:
        dados = json.loads(alvo.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise ConfigError(f"configuracao ilegivel: {type(erro).__name__}") from erro
    if not isinstance(dados, dict):
        raise ConfigError("configuracao nao e um objeto")
    bloco = dados.get("planReview")
    if not isinstance(bloco, dict):
        raise ConfigError("chave planReview ausente ou invalida")
    habilitado = bloco.get("enabled")
    if not isinstance(habilitado, bool):
        # Arquivo existe, então a funcionalidade foi instalada; sem `enabled` explícito eu não sei
        # o que você quis, e adivinhar para o lado permissivo é o erro que §2.3 proíbe.
        raise ConfigError("planReview.enabled ausente ou nao booleano")
    indeciso = bloco.get("onUndecided", "defer")
    if indeciso not in ON_UNDECIDED:
        raise ConfigError(f"onUndecided invalido: {indeciso!r}")
    prazo = bloco.get("decisionTimeoutSeconds", DEFAULT_DECISION_TIMEOUT_S)
    if isinstance(prazo, bool) or not isinstance(prazo, (int, float)):
        raise ConfigError("decisionTimeoutSeconds deve ser numero")
    if prazo <= 0:
        raise ConfigError("decisionTimeoutSeconds deve ser positivo")
    # Cortado, não recusado: um prazo maior que o teto do hook faria o Claude Code matar o
    # processo, e processo morto libera a ferramenta. Melhor perguntar por menos tempo do que
    # perder o bloqueio.
    prazo = min(float(prazo), MAX_DECISION_TIMEOUT_S)
    painel = bloco.get("panelEnabled", False)
    if not isinstance(painel, bool):
        raise ConfigError("panelEnabled deve ser booleano")
    custo = bloco.get("maxCostUsd", DEFAULT_MAX_COST_USD)
    if isinstance(custo, bool) or not isinstance(custo, (int, float)) or custo <= 0:
        raise ConfigError("maxCostUsd deve ser numero positivo")
    ferramentas = bloco.get("mutableMcpTools") or []
    if not isinstance(ferramentas, list) or any(not isinstance(x, str) for x in ferramentas):
        raise ConfigError("mutableMcpTools deve ser lista de texto")
    escolhidos = bloco.get("backends", None)
    if escolhidos is not None:
        if not isinstance(escolhidos, list) or any(not isinstance(x, str) for x in escolhidos):
            raise ConfigError("backends deve ser lista de texto ou ausente")
        escolhidos = tuple(x.strip().lower() for x in escolhidos if x.strip())
    botoes = bloco.get("remoteButtons", True)
    if not isinstance(botoes, bool):
        raise ConfigError("remoteButtons deve ser booleano")
    modelo = bloco.get("model", "")
    if not isinstance(modelo, str) or not _MODEL.fullmatch(modelo):
        raise ConfigError("model deve ser um nome de modelo ou vazio")
    return PlanReviewConfig(present=True, enabled=habilitado, on_undecided=str(indeciso),
                            decision_timeout_s=prazo, panel_enabled=painel,
                            max_cost_usd=float(custo),
                            mutable_mcp_tools=tuple(ferramentas),
                            backends=escolhidos, remote_buttons=botoes, model=modelo)


def write_config(config: PlanReviewConfig, path: Optional[Path] = None) -> Path:
    """Grava a configuração com `enabled` sempre explícito."""
    from suite_core.paths import atomic_write_json
    alvo = Path(path) if path else config_path()
    alvo.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(alvo, {"planReview": {
        "enabled": bool(config.enabled),
        "onUndecided": config.on_undecided,
        "decisionTimeoutSeconds": config.decision_timeout_s,
        "panelEnabled": bool(config.panel_enabled),
        "maxCostUsd": config.max_cost_usd,
        "mutableMcpTools": list(config.mutable_mcp_tools),
        "remoteButtons": bool(config.remote_buttons),
        "model": config.model,
        # Omitida quando `None`: gravar `[]` para quem nunca escolheu transformaria "nao configurei"
        # em "nao quero nenhum", e a revisao perderia os backends sem ninguem ter pedido.
        **({} if config.backends is None else {"backends": list(config.backends)}),
    }}, mode=0o600)
    return alvo
