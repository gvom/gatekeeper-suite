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


def register_all(server, *, authorized_chat_id: str) -> None:
    """Registra todas as rotas deste pacote no servidor. Cresce por fase; a ordem nao importa."""
    server.add_route("GET", ROUTE_PLAN_CURRENT, plan_current)
