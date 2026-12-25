"""Papéis das sessões vinculadas (GATE-20261223-24).

Só o dono define. A sessão propõe, nunca `production`. O papel não dá permissão nenhuma: serve de
contexto, e `production` só torna o vínculo mais restrito.
"""
from __future__ import annotations

import time
from typing import Dict, Optional

from . import link_state
from .i18n import tr
from .link_protocol import link_or_error
from .session_links import LinkError, all_links, post_protocol, sessions_of

FREE, PRODUCTION = "free", "production"
PAIRS = (("planner", "executor"), ("frontend", "backend"), ("project", "gatekeeper"), ("local", PRODUCTION))
MAX_GOAL = 300


def label(role: str) -> str:
    return {"free": tr("livre", "free"), "planner": tr("planejador", "planner"),
            "executor": tr("executor", "executor"), "frontend": "frontend", "backend": "backend",
            "project": tr("projeto", "project"), "gatekeeper": "gatekeeper", "local": "local",
            "production": tr("produção", "production")}.get(role, tr("livre", "free"))


def members(link: dict) -> tuple:
    if link.get("kind") == "local":
        return str(link.get("a")), str(link.get("b"))
    return str(link.get("local_sid")), str(link.get("peer_sid"))


def _valid(link: dict, roles: object) -> bool:
    if not isinstance(roles, dict) or set(roles) != set(members(link)):
        return False
    usados = sorted(str(r) for r in roles.values())
    return usados == [FREE, FREE] or any(usados == sorted(p) for p in PAIRS)


def roles_of(link: dict) -> dict:
    dados = link_state.read_doc("role", link["id"])
    if dados and _valid(link, dados.get("roles")):
        return {"roles": dict(dados["roles"]), "goal": str(dados.get("goal") or ""),
                **({"goalFromPeer": True} if dados.get("goalFromPeer") else {})}
    return {"roles": {sid: FREE for sid in members(link)}, "goal": ""}


def is_production_link(link: dict) -> bool:
    """Papel que existe e não confere conta como produção: adulterar não afrouxa."""
    try:
        dados = link_state.read_doc("role", link["id"], strict=True)
    except link_state.BadDoc:
        return True
    return bool(dados) and PRODUCTION in (dados.get("roles") or {}).values()


def is_production_session(session_id: str) -> bool:
    # Vínculo fechado também conta: a marca que ele deixou continua valendo.
    return any(session_id in sessions_of(l) and is_production_link(l) for l in all_links())


def owner_goal(link: dict) -> str:
    """O objetivo definido neste computador; o que chegou do outro não passa a ser do dono sozinho."""
    atual = roles_of(link)
    return "" if atual.get("goalFromPeer") else atual["goal"]


def _save(link: dict, roles: Dict[str, str], goal: str, *, from_peer: bool = False) -> None:
    link_state.write_doc("role", link["id"], {"roles": dict(roles), "goal": str(goal)[:MAX_GOAL],
                                              "goalFromPeer": from_peer, "at": int(time.time() * 1000)})
    link_state.drop_doc("proposal", link["id"])


def define(link_id: str, roles: Dict[str, str], *, goal: str = "", post=None) -> dict:
    """Definição do dono (Mini App ou terminal). Em vínculo remoto, avisa o outro computador;
    `peerMissed` no retorno diz que ele não confirmou e o papel vale só aqui."""
    link = link_or_error(link_id)
    if not _valid(link, roles):
        raise LinkError("bad_roles")
    _save(link, roles, goal)
    if link.get("kind") == "remote" and link.get("active"):
        resposta = post_protocol(link, "role", {"roles": dict(roles), "goal": str(goal)[:MAX_GOAL]}, post=post)
        if not (resposta or {}).get("ok"):
            return {**roles_of(link), "peerMissed": True}
    return roles_of(link)


def propose(link_id: str, session_id: str, roles: Dict[str, str]) -> dict:
    link = link_or_error(link_id)
    if session_id not in sessions_of(link) or not _valid(link, roles) or PRODUCTION in roles.values():
        raise LinkError("bad_roles")
    dados = {"sid": session_id, "roles": dict(roles), "at": int(time.time() * 1000)}
    link_state.write_doc("proposal", link["id"], dados)
    return dados


def proposal(link_id: str) -> Optional[dict]:
    """Proposta à espera do dono. A que pede produção, ou que a tiraria do vínculo, é ignorada."""
    link, dados = link_or_error(link_id), link_state.read_doc("proposal", link_id)
    if not dados or not _valid(link, dados.get("roles")) or PRODUCTION in dados["roles"].values() \
            or is_production_link(link):
        return None
    return dados


def accept_proposal(link_id: str, seen_at: object, *, post=None) -> dict:
    """Só vale para a proposta que o dono viu (`seen_at`): trocada no meio do caminho, é recusada."""
    dados = proposal(link_id)
    if dados is None:
        raise LinkError("no_proposal", 404)
    if dados.get("at") != seen_at:
        raise LinkError("proposal_changed", 409)
    return define(link_id, dados["roles"], goal=owner_goal(link_or_error(link_id)), post=post)


def receive(link: dict, dados: dict) -> dict:
    """Definição feita pelo dono no outro computador. Ela pode ligar produção, nunca desligar."""
    if not _valid(link, dados.get("roles")) or not isinstance(dados.get("goal", ""), str):
        return {"ok": False, "code": "bad_request"}
    if is_production_link(link) and dados["roles"] != roles_of(link)["roles"]:
        return {"ok": False, "code": "production_kept"}
    _save(link, dados["roles"], dados.get("goal", ""), from_peer=True)
    return {"ok": True}
