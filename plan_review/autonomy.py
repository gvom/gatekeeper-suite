"""Quanta autonomia o painel tem — governada pelo piso que você já configurou.

**O defeito que este módulo conserta.** O painel automático podia aprovar plano sozinho sem
consultar nada: alguém no piso `strict`, com `gk auto` desligado, veria a revisão de plano decidindo
por conta própria enquanto o guardião parava em qualquer coisa sensível. Mesmo usuário, duas
respostas opostas para a mesma pergunta — "o que pode ser decidido sem mim?".

A causa foi minha leitura larga de §2.4: ela proíbe reusar `_autonomous_resolve` e o cache de
decisões, e eu generalizei em "mantenha a política da revisão separada". Não é a mesma coisa. Ler o
piso é ler **política**; reusar o resolvedor é reusar **motor**.

O encaixe não é perfeito, e vale dizer: o piso foi desenhado para categorias de risco de
*ferramenta* — exfiltração, segredo, sudo, destruição fora do projeto — e um plano não é chamada de
ferramenta. O que justifica usá-lo é ser onde você declara **apetite por decisão sem você**; o
próprio `gk status` o apresenta assim. Um segundo interruptor desconectado seria pior.

Toda leitura que falha cai para o lado restritivo: painel consultivo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from suite_core.i18n import tr
from suite_core.session_mode import resolve

# Pisos que permitem o painel aprovar sozinho: os dois que existem desde 2026-11-04
# (GATE-20261104-03). O antigo `strict` vale como `balanced`; a chave que desliga a aprovação
# automática é o próprio modo autônomo (Manual).
FLOORS_ALLOWING_APPROVAL = frozenset({"balanced", "open"})
# Piso que não se conseguiu ler. Não aprova plano e, no impasse, pergunta.
UNKNOWN_FLOOR = "desconhecido"
_ALIASES = {
    "strict": "balanced", "1": "balanced", "2": "balanced", "3": "open",
    "safe": "balanced", "rigido": "balanced", "rígido": "balanced",
    "auto": "balanced", "autonomo": "balanced", "autônomo": "balanced", "total": "open",
    "yolo": "open", "unsafe": "open", "full": "open",
}


@dataclass(frozen=True)
class Authority:
    may_auto_approve: bool
    floor: str = UNKNOWN_FLOOR
    autonomous: bool = False
    reason: str = ""


def normalize_floor(valor) -> str:
    """`balanced`/`open` (com aliases e o `strict` legado), ou `UNKNOWN_FLOOR` se ilegível.

    Ilegível NÃO vira um piso real: com o `strict` fora, o piso mais baixo que sobrou já aprova
    plano, e uma leitura que falha não pode conceder isso. `UNKNOWN_FLOOR` fica fora de
    `FLOORS_ALLOWING_APPROVAL`, então o painel segue consultivo.
    """
    bruto = str(valor or "").strip().lower()
    bruto = _ALIASES.get(bruto, bruto)
    return bruto if bruto in ("balanced", "open") else UNKNOWN_FLOOR


def read_floor(*, cwd: str = "") -> Tuple[str, str]:
    """Piso global em vigor e a origem dele. Ilegível vira `UNKNOWN_FLOOR` (painel consultivo)."""
    try:
        from suite_core.config_registry import effective
        valor, origem = effective("GATEKEEPER_AUTO_FLOOR", cwd=cwd)
        return normalize_floor(valor), origem
    except Exception as erro:
        return UNKNOWN_FLOOR, tr("indisponível ({tipo})", "unavailable ({tipo})",
                                 tipo=type(erro).__name__)


def _origin(pinned: bool) -> str:
    return ".gatekeeper-suite.json" if pinned else tr("modo da sessão", "session mode")


def session_floor(session_id: str, *, cwd: str = "") -> Tuple[str, str]:
    """Piso desta sessão, o mesmo que o guardião usa. Sem sessão, vale o piso global."""
    if not session_id:
        return read_floor(cwd=cwd)
    modo = resolve(session_id, cwd or None)
    return modo.floor, _origin(modo.floor_pinned)


def autonomous_active(session_id: str, *, cwd: str = "") -> Tuple[bool, str]:
    """A sessão está em Autônomo ou Autônomo total? Leitura que falha devolve desligado."""
    if not session_id:
        return False, tr("sem session_id", "no session_id")
    modo = resolve(session_id, cwd or None)
    return modo.enabled, _origin(modo.enabled_pinned)


def panel_authority(session_id: str, *, cwd: str = "",
                    floor: Optional[str] = None,
                    autonomous: Optional[bool] = None) -> Authority:
    """O painel pode aprovar sozinho?

    `floor` e `autonomous` são injetáveis para teste; em produção vêm das leituras acima.
    """
    if floor is None:
        piso, origem_piso = session_floor(session_id, cwd=cwd)
    else:
        piso, origem_piso = normalize_floor(floor), tr("injetado", "injected")
    if autonomous is None:
        ligado, origem_auto = autonomous_active(session_id, cwd=cwd)
    else:
        ligado, origem_auto = bool(autonomous), tr("injetado", "injected")

    if not ligado:
        # `gk auto` é o interruptor mestre de "pode decidir sem mim". Sem ele, o painel revisa e
        # relata; quem aprova é você.
        return Authority(may_auto_approve=False, floor=piso, autonomous=False,
                         reason=tr("modo autônomo desligado ({origem}): painel consultivo",
                                   "autonomous mode off ({origem}): advisory panel",
                                   origem=origem_auto))
    if piso not in FLOORS_ALLOWING_APPROVAL:
        return Authority(may_auto_approve=False, floor=piso, autonomous=True,
                         reason=tr("piso '{piso}' ({origem}) não permite aprovação automática "
                                   "de plano: painel consultivo",
                                   "floor '{piso}' ({origem}) does not allow automatic plan "
                                   "approval: advisory panel", piso=piso, origem=origem_piso))
    return Authority(may_auto_approve=True, floor=piso, autonomous=True,
                     reason=tr("piso '{piso}' com modo autônomo ativo",
                               "floor '{piso}' with autonomous mode on", piso=piso))


# ── política de impasse ──────────────────────────────────────────────────────
# O que fazer quando o painel NÃO é unânime. A matriz por modo:
#   Manual                     → ASK (a decisão é sua no Telegram, sempre);
#   Autônomo (balanced)        → FIX_THEN_ASK (corrige e re-valida sozinho; pergunta só ao esgotar);
#   Autônomo total (open)      → FIX_THEN_DECIDE (mesmo laço; esgotou, decide sozinho).
ASK = "ask"
FIX_THEN_ASK = "fix_then_ask"
FIX_THEN_DECIDE = "fix_then_decide"


def stalemate_policy(authority: Authority) -> str:
    """Política de impasse derivada do mesmo `Authority` que governa a aprovação.

    Função pura: toda a leitura falível (piso, `gk auto`) já aconteceu em `panel_authority`,
    e falha de `gk auto` lá cai em desligado — que aqui vira `ASK`, o lado restritivo.
    """
    if not authority.autonomous:
        return ASK
    if authority.floor == "open":
        return FIX_THEN_DECIDE
    if authority.floor == "balanced":
        return FIX_THEN_ASK
    return ASK
