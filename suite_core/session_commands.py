"""Comandos de sessão e de vínculo fora da Mini App (GATE-20261223-03).

O terminal e o bot usam os mesmos handlers da Mini App: regra, recusa e auditoria são uma só. Aqui
fica apenas achar a sessão pelo começo do id e traduzir a recusa.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from .i18n import tr

MODES = ("manual", "auto", "total")


class CommandError(Exception):
    pass


def mode_label(mode: str) -> str:
    return {"manual": tr("Manual", "Manual"), "auto": tr("Autônomo", "Autonomous"),
            "total": tr("Autônomo total", "Full autonomous")}[mode]


def refusal(code: str) -> str:
    return {
        "no_session": tr("sessão não encontrada ou já fechada", "session not found or already closed"),
        "floor_pinned": tr("o projeto fixou o modo desta sessão", "the project pins this session's mode"),
        "auto_pinned": tr("o projeto fixou o modo desta sessão", "the project pins this session's mode"),
        "write_failed": tr("não foi possível gravar; tente de novo", "could not write; try again"),
        "bad_roles": tr("papéis inválidos para este vínculo", "invalid roles for this link"),
        "proposal_changed": tr("a sugestão mudou; veja de novo", "the suggestion changed; look again"),
        "no_link": tr("vínculo não encontrado", "link not found"),
        "bad_code": tr("código de convite inválido ou vencido", "invalid or expired invite code"),
        "no_public_url": tr("a Mini App não tem endereço público agora", "the Mini App has no public address now"),
        "no_proposal": tr("não há sugestão de papéis", "there is no role suggestion"),
    }.get(code, code)


def _checked(answer: tuple) -> dict:
    status, corpo = answer
    if status != 200:
        raise CommandError(refusal(str(corpo.get("code") or status)))
    return corpo


def sessions() -> List[dict]:
    from . import live_mirror, session_registry
    from .miniapp import session_pause
    from .miniapp.routes_sessions import auto_state
    saida = []
    for viva in session_registry.live_sessions():
        auto = auto_state(viva.session_id, viva.cwd)
        modo = "manual" if not auto["enabled"] else "total" if auto["floor"] == "open" else "auto"
        saida.append({"id": viva.session_id, "cwd": viva.cwd, "project": Path(viva.cwd).name or viva.cwd,
                      "mode": modo, "paused": session_pause.is_paused(viva.session_id),
                      "live": live_mirror.session_enabled(viva.session_id)})
    return saida


def resolve(prefix: str) -> str:
    """Id completo a partir do começo dele. Vazio serve quando há uma sessão só."""
    ids = [s["id"] for s in sessions()]
    achados = [i for i in ids if i.startswith(str(prefix or "").strip().lower())]
    if len(achados) == 1:
        return achados[0]
    if not achados:
        raise CommandError(refusal("no_session"))
    raise CommandError(tr("mais de uma sessão serve; use mais caracteres do id: {ids}",
                          "more than one session matches; type more of the id: {ids}",
                          ids=", ".join(i[:8] for i in achados)))


def pause(session_id: str, *, reason: str = "") -> None:
    from .miniapp.routes import sessions_pause
    _checked(sessions_pause(None, {"reason": reason or tr("pausada pelo dono", "paused by the owner")}, session_id))


def resume(session_id: str) -> bool:
    """True quando o turno tinha sido encerrado e a sessão recebeu um "continue"."""
    from .miniapp.routes import sessions_resume
    return bool(_checked(sessions_resume(None, {}, session_id)).get("continued"))


def set_mode(session_id: str, mode: str) -> None:
    from .miniapp.routes_sessions import sessions_auto_set
    if mode not in MODES:
        raise CommandError(tr("modo desconhecido: {m}", "unknown mode: {m}", m=mode))
    corpo = {"enabled": mode != "manual"}
    if mode != "manual":
        corpo["floor"] = "open" if mode == "total" else "balanced"
    _checked(sessions_auto_set(None, corpo, session_id))


def set_live(session_id: str, enabled: bool) -> None:
    from .miniapp.routes_sessions import live_toggle
    _checked(live_toggle(None, {"enabled": enabled}, session_id))


# ── vínculos ────────────────────────────────────────────────────────────────────────────────────
def links() -> List[dict]:
    from .miniapp.routes_sessions import links_list
    return _checked(links_list(None, {}))["links"]


def _link_id(prefix: str) -> str:
    achados = [l["id"] for l in links() if l["id"].startswith(str(prefix))]
    if len(achados) != 1:
        raise CommandError(refusal("no_link"))
    return achados[0]


def link(a: str, b: str) -> dict:
    from .miniapp.routes_sessions import links_create
    return _checked(links_create(None, {"a": resolve(a), "b": resolve(b)}))["link"]


def unlink(link_id: str) -> None:
    from .miniapp.routes_sessions import links_close
    _checked(links_close(None, {}, _link_id(link_id)))


def invite(session: str) -> str:
    from .miniapp.routes_sessions import links_invite
    return _checked(links_invite(None, {"sid": resolve(session)}))["code"]


def accept(code: str, session: str) -> dict:
    from .miniapp.routes_sessions import links_accept
    return _checked(links_accept(None, {"code": code, "sid": resolve(session)}))["link"]


def set_roles(link_id: str, first: str, second: str, *, goal: Optional[str] = None) -> dict:
    """`first` é o papel da primeira sessão mostrada em `link list`; `second`, o da outra."""
    from . import link_roles
    from .miniapp.routes_sessions import links_roles
    alvo = next(l for l in links() if l["id"] == _link_id(link_id))
    membros = link_roles.members(alvo)
    return _checked(links_roles(None, {"roles": dict(zip(membros, (first, second))),
                                       "goal": link_roles.owner_goal(alvo) if goal is None else goal}, alvo["id"]))["link"]
