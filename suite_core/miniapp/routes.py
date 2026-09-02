"""Handlers da API da Mini App — funcoes puras `(verified, body) -> (status, corpo)`.

Separados do servidor para serem testados sem socket. Cada handler ja recebe o `initData`
verificado e o dono conferido; o que ele valida e a FORMA do pedido e o ESTADO do recurso.
Nenhum handler decide permissao, aprova plano ou responde pergunta: eles gravam no Decision
Inbox (a partir da Task 7) e o laco do hook e quem consome.
"""
from __future__ import annotations

from typing import Tuple

from .api_server import ROUTE_PREFIX

ROUTE_PLAN_CURRENT = ROUTE_PREFIX + "plan/current"


def plan_current(verified, body: dict) -> Tuple[int, dict]:
    from .plan_reader import PlanUnavailable, current_plan
    try:
        atual = current_plan()
    except PlanUnavailable as erro:
        return 404, {"ok": False, "code": erro.code}
    return 200, {"ok": True, "hash": atual.revision_hash, "round": atual.round,
                 "plan": atual.plan, "state": atual.state, "plan_file_path": atual.plan_file_path}


ROUTE_CONFIG_PREFIX = ROUTE_PREFIX + "config/"
ROUTE_CONFIG_UNDO = ROUTE_PREFIX + "config/undo"
ROUTE_DAEMON_RESTART = ROUTE_PREFIX + "daemon/restart"


def _write_result_payload(resultado) -> dict:
    return {"ok": bool(resultado.ok), "key": resultado.key, "detail": str(resultado.detail)[:300],
            "needs_restart": bool(getattr(resultado, "needs_restart", False)),
            "shadowed": bool(getattr(resultado, "shadowed", False))}


def make_config_set(authorized_chat_id: str):
    """POST config/<KEY> {value, confirm?}. Mesma disciplina da tela de chat: `set_key` com
    `require_editable=True` e o dono como `chat_id`/`authorized_chat_id`; chave critica exige
    `confirm: true` (equivalente ao 'yes' do /config)."""
    def handler(verified, body: dict, key: str):
        from .. import config_registry as reg
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        setting = reg.SETTINGS.get(key)
        if setting is None:
            return 404, {"ok": False, "code": "unknown_key"}
        if not setting.remote_editable:
            return 403, {"ok": False, "code": "not_editable"}
        valor = str(body.get("value", "")).strip()
        if setting.sensitivity == "critical" and body.get("confirm") is not True:
            atual, _origem = reg.effective(key)
            return 409, {"ok": False, "code": "confirm_required", "current": reg.mask(key, atual)}
        resultado = writer.set_key(key, valor, chat_id=str(verified.user_id),
                                   authorized_chat_id=str(authorized_chat_id), require_editable=True)
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def make_config_undo(authorized_chat_id: str):
    """POST config/undo {index} — `index` na lista de `settings_writer.recent()`."""
    def handler(verified, body: dict):
        from .. import settings_writer as writer
        if str(verified.user_id) != str(authorized_chat_id):
            return 403, {"ok": False, "code": "unauthorized"}
        try:
            indice = int(body.get("index", 0))
        except (TypeError, ValueError):
            return 400, {"ok": False, "code": "bad_index"}
        recentes = writer.recent(limit=20)
        if not 0 <= indice < len(recentes):
            return 404, {"ok": False, "code": "no_entry"}
        resultado = writer.undo(recentes[indice], chat_id=str(verified.user_id),
                                authorized_chat_id=str(authorized_chat_id))
        return (200 if resultado.ok else 400), _write_result_payload(resultado)
    return handler


def daemon_restart(verified, body: dict):
    from governor.monitor import restart_daemon
    return 200, {"ok": True, "detail": restart_daemon()}


def register_all(server, *, authorized_chat_id: str) -> None:
    """Registra todas as rotas deste pacote no servidor. Cresce por fase; a ordem nao importa."""
    server.add_route("GET", ROUTE_PLAN_CURRENT, plan_current)
    server.add_route("POST", ROUTE_CONFIG_UNDO, make_config_undo(authorized_chat_id))
    server.add_prefix_route("POST", ROUTE_CONFIG_PREFIX, make_config_set(authorized_chat_id))
    server.add_route("POST", ROUTE_DAEMON_RESTART, daemon_restart)
