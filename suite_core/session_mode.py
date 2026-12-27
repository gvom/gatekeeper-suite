"""Modo da sessão: Manual, Autônomo ou Autônomo total, e quem o definiu.

Guarda, hook de parada, Mini App e revisão de plano perguntam aqui. Precedência: política do
projeto (o que afrouxa, só com o aval do dono), estado da sessão, formato antigo e, só para o piso, o padrão em vigor.

`resolve` nunca levanta. Leitura que falha responde Manual: errar para o outro lado deixaria a
sessão decidir sem o dono.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List, Optional

from . import policy_consent, session_auto
from .project_policy import ProjectPolicy, combine, load_project_policies

MANUAL, AUTONOMOUS, TOTAL = "manual", "autonomous", "total"
_ORDER = (MANUAL, AUTONOMOUS, TOTAL)
DEFAULT_FLOOR = "balanced"
FLOOR_KEY = "GATEKEEPER_AUTO_FLOOR"
_FLOOR_ALIASES = {
    "strict": "balanced", "1": "balanced", "2": "balanced", "3": "open",
    "safe": "balanced", "rigido": "balanced", "rígido": "balanced",
    "auto": "balanced", "autonomo": "balanced", "autônomo": "balanced",
    "total": "open", "yolo": "open", "unsafe": "open", "full": "open",
}


@dataclass(frozen=True)
class SessionMode:
    enabled: bool = False
    floor: str = DEFAULT_FLOOR
    enabled_pinned: bool = False
    floor_pinned: bool = False
    # Arquivo de política que existe e não pôde ser lido; vazio quando está tudo certo.
    unreadable_policy: str = ""

    @property
    def mode(self) -> str:
        if not self.enabled:
            return MANUAL
        return TOTAL if self.floor == "open" else AUTONOMOUS


def _floor(value: object) -> str:
    texto = str(value or "").strip().lower()
    texto = _FLOOR_ALIASES.get(texto, texto)
    return texto if texto in session_auto.FLOORS else DEFAULT_FLOOR


def _default_floor() -> str:
    """O piso padrão de agora: `/config` pode tê-lo mudado depois que este processo começou."""
    from .config_registry import _settings_env
    from .env_snapshot import reconcile
    ambiente = {k: v for k, v in os.environ.items() if k == FLOOR_KEY}
    reconcile(ambiente)
    return ambiente.get(FLOOR_KEY) or _settings_env().get(FLOOR_KEY) or ""


def resolve(session_id: str, cwd: Optional[str] = None, *, legacy: Optional[dict] = None) -> SessionMode:
    """Modo em vigor na sessão aberta em `cwd`.

    `legacy` é o registro do formato antigo já lido por quem chama; sem ele, é lido aqui.
    """
    try:
        return _resolve(session_id, combine([policy_consent.in_force(p, session_id)
                                             for p in load_project_policies(cwd)]), legacy)
    except Exception:
        return SessionMode()


def loosened(session_id: str, cwd: Optional[str] = None) -> List[ProjectPolicy]:
    """Políticas que, cada uma com o aval do dono, deixariam esta sessão mais solta do que está."""
    try:
        todas = load_project_policies(cwd)
        valem = [policy_consent.in_force(p, session_id) for p in todas]
        atual = _ORDER.index(_resolve(session_id, combine(valem), None).mode)
        return [p for i, p in enumerate(todas) if p != valem[i] and _ORDER.index(
            _resolve(session_id, combine([*valem[:i], p, *valem[i + 1:]]), None).mode) > atual]
    except Exception:
        return []


def _resolve(session_id: str, politica: Optional[ProjectPolicy], legacy: Optional[dict]) -> SessionMode:
    ligado = fixado = politica.autonomous if politica else None
    piso = piso_fixado = politica.floor if politica else None
    if ligado is None or not piso:
        registro = session_auto.read_state(session_id)
        ligado = session_auto.enabled_in(registro, session_id) if ligado is None else ligado
        piso = piso or (registro or {}).get("floor")
    if ligado is None or not piso:
        antigo = session_auto.legacy_record(session_id) if legacy is None else legacy
        ligado = session_auto.legacy_valid(session_id, antigo) if ligado is None else ligado
        piso = piso or antigo.get("auto_floor") or _default_floor()
    return SessionMode(enabled=bool(ligado), floor=_floor(piso), enabled_pinned=fixado is not None,
                       floor_pinned=bool(piso_fixado),
                       unreadable_policy=str(politica.path) if politica and politica.unreadable else "")
