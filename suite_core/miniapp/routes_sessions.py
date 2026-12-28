"""Rotas por sessão da Mini App (Rodada 10): autônomo/piso, live, play, nova sessão e link.

Todas validam o `session_id` contra o registro de sessões vivas antes de montar qualquer
caminho, porque `_SUFFIX_RE` do servidor aceita `.` e `..`. Sessão fechada devolve 404 em vez de
gravar estado de alguém que não existe mais.
"""
from __future__ import annotations

import threading
import time
from typing import Optional, Tuple

from .api_server import ROUTE_PREFIX

ROUTE_SESSIONS_AUTO_PREFIX = ROUTE_PREFIX + "sessions-auto/"


def _viva(session_id: str):
    from .. import session_registry
    return session_registry.find(session_id)


def auto_state(session_id: str, cwd: str) -> dict:
    """Modo em vigor na sessão, no formato das telas. A API não tem o cwd do hook: usa o do registro."""
    from .. import policy_consent, session_auto, session_mode
    modo = session_mode.resolve(session_id, cwd)
    try:
        politica = policy_consent.target(session_id, cwd)
        # O resumo volta no POST: o aval vale para o conteúdo que a tela mostrou.
        aval = {"state": policy_consent.state(politica, session_id), "digest": politica.digest,
                "asks": policy_consent.asks(politica)} if politica else None
    except OSError:
        aval = None
    return {
        "policy": aval,
        "enabled": modo.enabled,
        "enabledPinned": modo.enabled_pinned,
        "floor": modo.floor,
        "floorPinned": modo.floor_pinned,
        "legacy": session_auto.is_enabled(session_id) is None,
    }


def sessions_auto_get(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    return 200, {"ok": True, "auto": auto_state(session_id, viva.cwd)}


def sessions_auto_set(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """`{enabled?: bool, floor?: balanced|open}` (`strict` legado vale balanced). Piso ou
    autônomo fixado pelo projeto não mudam por aqui, como no botão do chat."""
    from .. import session_auto
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    if not isinstance(body, dict):
        return 400, {"ok": False, "code": "bad_body"}
    enabled = body.get("enabled")
    floor = body.get("floor")
    if enabled is not None and not isinstance(enabled, bool):
        return 400, {"ok": False, "code": "bad_enabled"}
    if floor is not None:
        if not isinstance(floor, str) or not session_auto.normalize_floor(floor):
            return 400, {"ok": False, "code": "bad_floor"}
        floor = session_auto.normalize_floor(floor)
    if enabled is None and floor is None:
        return 400, {"ok": False, "code": "nothing_to_change"}
    atual = auto_state(session_id, viva.cwd)
    if floor is not None and atual["floorPinned"] and floor != atual["floor"]:
        return 409, {"ok": False, "code": "floor_pinned", "auto": atual}
    if enabled is not None and atual["enabledPinned"] and enabled != atual["enabled"]:
        return 409, {"ok": False, "code": "auto_pinned", "auto": atual}
    try:
        if enabled is not None:
            session_auto.set_enabled(session_id, enabled, floor=floor)
        else:
            session_auto.set_floor(session_id, floor)
    except (OSError, TimeoutError, ValueError):
        return 503, {"ok": False, "code": "write_failed"}
    _auditar(session_id, enabled, floor)
    return 200, {"ok": True, "auto": auto_state(session_id, viva.cwd)}


ROUTE_SESSIONS_POLICY_PREFIX = ROUTE_PREFIX + "sessions-policy/"


def sessions_policy_set(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """`{value: allow|deny, digest}`: dá ou retira o aval da política do projeto desta sessão."""
    from .. import link_state, policy_consent
    from ..project_policy import load_project_policies
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    if not isinstance(body, dict) or body.get("value") not in policy_consent.OPTIONS:
        return 400, {"ok": False, "code": "bad_answer"}
    politica = next((p for p in load_project_policies(viva.cwd)
                     if policy_consent.loosens(p) and p.digest == body.get("digest")), None)
    if politica is None:
        return 409, {"ok": False, "code": "changed", "auto": auto_state(session_id, viva.cwd)}
    try:
        policy_consent.decide(politica, body["value"])
    except (OSError, link_state.BadDoc):
        return 503, {"ok": False, "code": "write_failed"}
    return 200, {"ok": True, "auto": auto_state(session_id, viva.cwd)}


def _auditar(session_id: str, enabled, floor) -> None:
    try:
        from ..telemetry import record_event
        record_event("miniapp_session_auto", {
            "session": session_id[:8], "enabled": enabled, "floor": floor, "at": time.time()})
    except Exception:
        pass


ROUTE_LIVE_PREFIX = ROUTE_PREFIX + "live/"
ROUTE_LIVE_TOGGLE_PREFIX = ROUTE_PREFIX + "live-toggle/"


def live_get(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """Espelho do terminal de UMA sessao (Rodada 10, Fase 5): o mesmo texto que o chat recebe,
    redigido pelo mesmo redator. Sessao com live desligado devolve 409, sem texto."""
    from .. import live_mirror
    from ..session_status import transcript_for_session
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    if not live_mirror.session_enabled(session_id):
        return 409, {"ok": False, "code": "live_off"}
    try:
        from ..secret_patterns import redact_text
    except Exception:
        # Sem redator, o transcript nao sai da maquina (mesma regra do Stop hook).
        return 503, {"ok": False, "code": "no_redactor"}
    caminho = transcript_for_session(session_id)
    texto = (live_mirror.render(str(caminho or ""), redact=redact_text, budget=12000, activity=True)
             if caminho else "")
    return 200, {"ok": True, "sessionId": session_id, "name": viva.name, "cwd": viva.cwd,
                 "status": viva.status, "text": texto, "ts": time.time()}


def live_toggle(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    from .. import live_mirror
    if _viva(session_id) is None:
        return 404, {"ok": False, "code": "no_session"}
    enabled = body.get("enabled") if isinstance(body, dict) else None
    if not isinstance(enabled, bool):
        return 400, {"ok": False, "code": "bad_enabled"}
    try:
        live_mirror.set_session(session_id, enabled)
    except (OSError, ValueError):
        return 503, {"ok": False, "code": "write_failed"}
    return 200, {"ok": True, "live": live_mirror.session_enabled(session_id)}


ROUTE_SESSIONS_PROMPT_PREFIX = ROUTE_PREFIX + "sessions-prompt/"


def sessions_prompt(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """Play (Rodada 10, Fase 6): manda o texto do dono como proximo prompt da sessao.

    Numa sessao trabalhando o texto entra no turno em andamento; parada, abre um turno. A entrega
    e do mod `gatekeeper-session` dentro do Claude Code; a API so grava a entrada assinada."""
    from .. import session_inbox
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    texto = body.get("text") if isinstance(body, dict) else None
    if isinstance(texto, str) and len(texto) > 4096:
        return 400, {"ok": False, "code": "text_too_long"}
    try:
        registro = session_inbox.post(session_id, "play", texto)
    except session_inbox.InboxError as erro:
        return (503 if erro.code == "no_key" else 400), {"ok": False, "code": erro.code}
    except OSError:
        return 503, {"ok": False, "code": "write_failed"}
    try:
        from ..telemetry import record_event
        # Auditoria sem o texto: hash e tamanho bastam para conferir o que foi enviado.
        record_event("miniapp_session_prompt", {"session": session_id[:8], "origin": "miniapp-dono",
                                                "length": registro["length"],
                                                "sha256": registro["sha256"]})
    except Exception:
        pass
    return 200, {"ok": True, "queued": True, "receipt": {"nonce": registro["nonce"], "ts": registro["ts"]}}


def sessions_prompt_state(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    """Recibo do que foi mandado à sessão: `queued`, `delivered` ou `unconfirmed`."""
    from .. import session_inbox
    try:
        estado = session_inbox.delivery(session_id, body.get("nonce"), float(body.get("ts")))
    except (session_inbox.InboxError, TypeError, ValueError):
        return 400, {"ok": False, "code": "bad_receipt"}
    return 200, {"ok": True, "state": estado}


ROUTE_SESSIONS_CLOSE_PREFIX = ROUTE_PREFIX + "sessions-close/"


def sessions_close(verified, body: dict, session_id: str) -> Tuple[int, dict]:
    from .. import session_close
    viva = _viva(session_id)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    aberta = viva
    try:
        for _ in range(3):  # a mesma conversa pode estar aberta em mais de um terminal
            session_close.close(aberta)
            aberta = _viva(session_id)
            if aberta is None:
                break
    except session_close.CloseError:
        pass
    resposta = (200, {"ok": True}) if aberta is None else (503, {"ok": False, "code": "close_failed"})
    try:
        from ..telemetry import record_event
        record_event("miniapp_session_close", {"session": session_id[:8], "origin": "miniapp-dono",
                                               "background": bool(viva.job_id), "ok": resposta[0] == 200})
    except Exception:
        pass
    return resposta


ROUTE_SESSIONS_NEW = ROUTE_PREFIX + "sessions-new"
ROUTE_SESSIONS_NEW_DIRS = ROUTE_PREFIX + "sessions-new-dirs"
_SPAWN_LIMITE = 3
_SPAWN_JANELA_S = 60.0
_spawn_recentes: list = []


def _cwds_vivos() -> list:
    from .. import session_registry
    return [v.cwd for v in session_registry.live_sessions() if v.cwd]


def sessions_new_dirs(verified, body: dict) -> Tuple[int, dict]:
    from .. import session_spawn
    vivos = _cwds_vivos()
    try:
        session_spawn.remember_dirs(vivos)
    except OSError:
        pass
    return 200, {"ok": True, "enabled": session_spawn.enabled(),
                 "dirs": session_spawn.allowed_dirs(vivos)}


def sessions_new(verified, body: dict, *, clock=time.monotonic) -> Tuple[int, dict]:
    """Botao + (Rodada 10, Fase 7): abre o Claude Code num Windows Terminal novo, na pasta
    escolhida, com o pedido do dono. Bucket proprio de 3 por minuto, alem do limite de escrita
    geral do servidor."""
    if not isinstance(body, dict):
        return 400, {"ok": False, "code": "bad_body"}
    with _reabrir_lock:  # dois toques juntos passariam do limite
        return _open_new(body, clock)


def _open_new(body: dict, clock) -> Tuple[int, dict]:
    from .. import session_spawn
    agora = clock()
    _spawn_recentes[:] = [t for t in _spawn_recentes if agora - t < _SPAWN_JANELA_S]
    if len(_spawn_recentes) >= _SPAWN_LIMITE:
        return 429, {"ok": False, "code": "rate_limited"}
    try:
        aberto = session_spawn.spawn(body.get("cwd"), body.get("prompt"), live_cwds=_cwds_vivos())
    except session_spawn.SpawnError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    _spawn_recentes.append(agora)
    try:
        import hashlib
        from ..telemetry import record_event
        texto = str(body.get("prompt") or "")
        record_event("miniapp_session_new", {
            "cwd": aberto["cwd"], "length": len(texto),
            "sha256": hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]})
    except Exception:
        pass
    return 200, {"ok": True, "cwd": aberto["cwd"]}


ROUTE_SESSIONS_HISTORY_PREFIX = ROUTE_PREFIX + "sessions-history/"
ROUTE_SESSIONS_REOPEN_PREFIX = ROUTE_PREFIX + "sessions-reopen/"
_reabertas: dict = {}
_reabrir_lock = threading.Lock()  # dois toques juntos abririam duas janelas na mesma sessao


def sessions_history(verified, body: dict, suffix: str = "") -> Tuple[int, dict]:
    """`sessions-history/<filtro>-<inicio>`: uma pagina do historico."""
    from .. import session_history, session_spawn
    filtro, _, inicio = suffix.partition("-")
    if filtro not in session_history.FILTERS or not (inicio or "0").isdecimal() or len(inicio) > 6:
        return 400, {"ok": False, "code": "bad_filter"}
    return 200, {"ok": True, "enabled": session_spawn.enabled(),
                 **session_history.page(filtro, int(inicio or 0))}


def sessions_reopen(verified, body: dict, session_id: str, *, clock=time.monotonic) -> Tuple[int, dict]:
    with _reabrir_lock:
        return _reopen(body, session_id, clock)


def _reopen(body: dict, session_id: str, clock) -> Tuple[int, dict]:
    """Retoma uma sessao fechada que nao terminou. Divide com a sessao nova o limite por minuto; o
    segundo toque na mesma sessao e recusado enquanto a janela dela ainda nao apareceu."""
    from .. import session_spawn
    from ..i18n import tr
    agora = clock()
    _spawn_recentes[:] = [t for t in _spawn_recentes if agora - t < _SPAWN_JANELA_S]
    if len(_spawn_recentes) >= _SPAWN_LIMITE:
        return 429, {"ok": False, "code": "rate_limited"}
    if agora - _reabertas.get(session_id, -_SPAWN_JANELA_S) < _SPAWN_JANELA_S:
        return 409, {"ok": False, "code": "session_open"}
    texto = body.get("prompt") if isinstance(body, dict) else None
    try:
        aberto = session_spawn.reopen(
            session_id, texto or tr("Continue de onde parou.", "Continue where you left off."))
    except session_spawn.SpawnError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    _spawn_recentes.append(agora)
    _reabertas[session_id] = agora
    try:
        from ..telemetry import record_event
        record_event("miniapp_session_reopen", {"cwd": aberto["cwd"], "sessionId": session_id})
    except Exception:
        pass
    return 200, {"ok": True, "cwd": aberto["cwd"]}


ROUTE_LINKS = ROUTE_PREFIX + "links"
ROUTE_LINKS_INVITE = ROUTE_PREFIX + "links-invite"
ROUTE_LINKS_ACCEPT = ROUTE_PREFIX + "links-accept"
ROUTE_LINKS_CLOSE_PREFIX = ROUTE_PREFIX + "links-close/"
ROUTE_LINKS_ROLES_PREFIX = ROUTE_PREFIX + "links-roles/"


def _public_api_url() -> str:
    try:
        from .tunnel import public_url
        return str(public_url() or "")
    except Exception:
        return ""


def links_list(verified, body: dict) -> Tuple[int, dict]:
    from .. import link_context, session_links
    return 200, {"ok": True, "links": [link_context.view(l)
                                       for l in session_links.all_links() if l.get("active")]}


def links_create(verified, body: dict) -> Tuple[int, dict]:
    """Link na mesma maquina entre duas sessoes abertas (`{a, b}`)."""
    from .. import session_links
    a = body.get("a") if isinstance(body, dict) else None
    b = body.get("b") if isinstance(body, dict) else None
    if _viva(str(a or "")) is None or _viva(str(b or "")) is None:
        return 404, {"ok": False, "code": "no_session"}
    try:
        link = session_links.create_local(a, b)
    except session_links.LinkError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "link": session_links.public_view(link)}


def links_invite(verified, body: dict) -> Tuple[int, dict]:
    from .. import session_links
    sid = str((body or {}).get("sid") or "")
    if _viva(sid) is None:
        return 404, {"ok": False, "code": "no_session"}
    try:
        codigo = session_links.create_invite(sid, _public_api_url())
    except session_links.LinkError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "code": codigo, "ttlS": int(session_links.INVITE_TTL_S)}


def links_accept(verified, body: dict) -> Tuple[int, dict]:
    from .. import session_links
    sid = str((body or {}).get("sid") or "")
    viva = _viva(sid)
    if viva is None:
        return 404, {"ok": False, "code": "no_session"}
    try:
        link = session_links.accept_invite(str((body or {}).get("code") or ""), sid,
                                           _public_api_url(), local_name=viva.name)
    except session_links.LinkError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "link": session_links.public_view(link)}


def links_roles(verified, body: dict, link_id: str) -> Tuple[int, dict]:
    """O dono define os papeis (`{roles, goal}`) ou aceita a proposta de uma das sessoes (`{accept: at}`, com
    o `at` da proposta que ele viu)."""
    from .. import link_context, link_roles, session_links
    corpo = body if isinstance(body, dict) else {}
    objetivo = corpo.get("goal") or ""
    if not isinstance(objetivo, str) or len(objetivo) > link_roles.MAX_GOAL:
        return 400, {"ok": False, "code": "bad_goal"}
    try:
        if corpo.get("accept") is not None:
            papeis = link_roles.accept_proposal(link_id, corpo["accept"])
        else:
            papeis = link_roles.define(link_id, corpo.get("roles"), goal=objetivo)
        return 200, {"ok": True, "peerNotified": not papeis.get("peerMissed"), "link": link_context.view(session_links.load(link_id))}
    except session_links.LinkError as erro:
        return erro.status, {"ok": False, "code": erro.code}


def links_close(verified, body: dict, link_id: str) -> Tuple[int, dict]:
    from .. import session_links
    try:
        link = session_links.close_remote(link_id)
    except session_links.LinkError as erro:
        return erro.status, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "link": session_links.public_view(link)}


def register_all(server) -> None:
    server.add_prefix_route("POST", ROUTE_LINKS_ROLES_PREFIX, links_roles)
    server.add_route("GET", ROUTE_LINKS, links_list)
    server.add_route("POST", ROUTE_LINKS, links_create)
    server.add_route("POST", ROUTE_LINKS_INVITE, links_invite)
    server.add_route("POST", ROUTE_LINKS_ACCEPT, links_accept)
    server.add_prefix_route("POST", ROUTE_LINKS_CLOSE_PREFIX, links_close)
    server.add_route("GET", ROUTE_SESSIONS_NEW_DIRS, sessions_new_dirs)
    server.add_route("POST", ROUTE_SESSIONS_NEW, sessions_new)
    server.add_prefix_route("GET", ROUTE_SESSIONS_HISTORY_PREFIX, sessions_history)
    server.add_prefix_route("POST", ROUTE_SESSIONS_REOPEN_PREFIX, sessions_reopen)
    server.add_prefix_route("POST", ROUTE_SESSIONS_PROMPT_PREFIX, sessions_prompt)
    server.add_prefix_route("GET", ROUTE_SESSIONS_PROMPT_PREFIX, sessions_prompt_state)
    server.add_prefix_route("POST", ROUTE_SESSIONS_CLOSE_PREFIX, sessions_close)
    server.add_prefix_route("GET", ROUTE_SESSIONS_AUTO_PREFIX, sessions_auto_get)
    server.add_prefix_route("POST", ROUTE_SESSIONS_AUTO_PREFIX, sessions_auto_set)
    server.add_prefix_route("POST", ROUTE_SESSIONS_POLICY_PREFIX, sessions_policy_set)
    server.add_prefix_route("GET", ROUTE_LIVE_PREFIX, live_get)
    server.add_prefix_route("POST", ROUTE_LIVE_TOGGLE_PREFIX, live_toggle)
