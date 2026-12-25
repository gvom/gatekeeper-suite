"""Rotas das decisões recentes: ver, dizer que errou e lembrar uma permissão neste projeto."""
from __future__ import annotations

from typing import Tuple

from .. import decision_log, project_rules
from .api_server import ROUTE_PREFIX

ROUTE_DECISIONS = ROUTE_PREFIX + "decisions"
ROUTE_MARK_PREFIX = ROUTE_PREFIX + "decisions-mark/"
ROUTE_ALLOW_PREFIX = ROUTE_PREFIX + "decisions-allow/"
ROUTE_REVOKE_PREFIX = ROUTE_PREFIX + "rules-revoke/"
_CAMPOS = ("id", "ts", "tool", "decision", "source", "project", "session")


def _rule(regra: dict) -> dict:
    return {c: regra.get(c) for c in ("id", "project", "command", "expires")}


def decisions(verified, corpo: dict) -> Tuple[int, dict]:
    marcados = decision_log.marked_ids()
    regras = project_rules.active()
    lembrados = {r["exact"] for r in regras}
    itens = [{**{c: i[c] for c in _CAMPOS}, "command": i["command"][:300], "reason": i["reason"][:300],
              "marked": i["id"] in marcados,
              "canRemember": bool(i["exact"]) and i["exact"] not in lembrados}
             for i in decision_log.recent(blocked_only=str(corpo.get("all") or "") != "1")]
    return 200, {"ok": True, "items": itens, "rules": [_rule(r) for r in regras],
                 "days": project_rules.DEFAULT_DAYS}


def mark(verified, corpo: dict, item_id: str) -> Tuple[int, dict]:
    if not decision_log.mark_wrong(item_id, wrong=corpo.get("wrong") is not False):
        return 404, {"ok": False, "code": "no_decision"}
    return 200, {"ok": True}


def allow(verified, corpo: dict, item_id: str) -> Tuple[int, dict]:
    item = decision_log.find(item_id)
    if item is None:
        return 404, {"ok": False, "code": "no_decision"}
    regra = project_rules.allow(item)
    if regra is None:
        return 409, {"ok": False, "code": "not_rememberable"}
    return 200, {"ok": True, "rule": _rule(regra)}


def revoke(verified, corpo: dict, rule_id: str) -> Tuple[int, dict]:
    if not project_rules.revoke(rule_id):
        return 404, {"ok": False, "code": "no_rule"}
    return 200, {"ok": True}


def register(server) -> None:
    server.add_route("GET", ROUTE_DECISIONS, decisions)
    server.add_prefix_route("POST", ROUTE_MARK_PREFIX, mark)
    server.add_prefix_route("POST", ROUTE_ALLOW_PREFIX, allow)
    server.add_prefix_route("POST", ROUTE_REVOKE_PREFIX, revoke)
