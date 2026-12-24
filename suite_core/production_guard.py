"""Ação em produção num turno influenciado por par é sempre do dono (GATE-20261223-24).

Só vale em vínculo que o dono marcou como de produção; nos outros, o fluxo normal decide. Nele, vale
em qualquer modo, inclusive no autônomo total: roda antes do pré-filtro, do cache e do resolvedor.
Mensagem de par marca a sessão; a marca só termina com pedido novo digitado pelo dono e sem pedido do
par aberto. Sem resposta do dono, a ação é negada.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from . import link_protocol, link_roles, link_state, session_links
from .i18n import tr
from .production_detect import production_bash, production_mcp, production_powershell, writes_bash, writes_powershell

ASK, GO = "ask", "go"
_EDITS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
# Abrem trabalho em outro computador, sem o vínculo e sem esta trava.
_REMOTE_WORK = frozenset({"RemoteTrigger", "Agent", "Task"})
# Pedido que volta mais tarde: poderia chegar como se fosse do dono e apagar a marca.
_LATER = frozenset({"CronCreate", "ScheduleWakeup"})


def only_this_rule(tool: str) -> bool:
    """No PreToolUse destas ferramentas só a produção é conferida; o resto segue no PermissionRequest."""
    return tool == "PowerShell" or tool in _REMOTE_WORK | _LATER or tool.startswith("mcp__")


@dataclass(frozen=True)
class Verdict:
    """`ask`: só segue com o sim do dono. `go`: esta regra não se aplica; vale o fluxo normal."""
    action: str
    reason: str = ""
    what: str = ""


def is_influenced(session_id: str, transcript_path: str, *, now: Optional[float] = None) -> bool:
    """O turno atual foi influenciado por um par?"""
    segura = max(float(link_state.mark_at(session_id)), link_protocol.incoming_hold_until(session_id, now=now))
    if segura == float("inf"):
        return True
    dono, par = link_state.owner_and_peer_at(transcript_path)
    segura = max(segura, float(par))
    return segura > 0 and dono <= segura


def _has_peers(session_id: str) -> bool:
    return bool(link_state.mark_at(session_id)) or bool(link_state.doc_names("request", session_id)) or any(
        session_id in session_links.sessions_of(l) for l in session_links.all_links())


def _what(tool: str, entrada: dict, cwd: str) -> str:
    """O que na chamada conta como produção; '' se nada conta. No vínculo de produção, toda escrita conta."""
    comando = str(entrada.get("command") or "")
    if tool == "Bash":
        return production_bash(comando, cwd) or writes_bash(comando)
    if tool == "PowerShell":
        return production_powershell(comando, cwd) or writes_powershell(comando)
    if tool.startswith("mcp__"):
        return production_mcp(tool)
    if tool in _LATER:
        return "" if entrada.get("stop") is True else tool
    if tool == "RemoteTrigger":
        return "" if str(entrada.get("action") or "") in ("list", "get") else tool
    if tool in _REMOTE_WORK:
        return tool if entrada.get("isolation") == "remote" else ""
    if tool in _EDITS:
        return str(entrada.get("file_path") or entrada.get("notebook_path") or "") or tool
    return ""


def decide(event: dict, *, now: Optional[float] = None) -> Verdict:
    """Decisão para um PreToolUse. Falha interna numa sessão com par vira pergunta."""
    contexto = event.get("decision_context") if isinstance(event.get("decision_context"), dict) else {}
    tool, sid = str(event.get("tool_name") or contexto.get("tool_name") or ""), str(event.get("session_id") or "")
    entrada = event.get("tool_input") or contexto.get("tool_input") or contexto
    entrada = entrada if isinstance(entrada, dict) else {}
    if tool == "Monitor" and "command" in entrada:
        tool = "Bash"  # o gancho de Bash roda também nos comandos do Monitor
    if not sid or not (tool in _EDITS or tool == "Bash" or only_this_rule(tool)):
        return Verdict(GO)
    try:
        if not session_links._valid_id(sid) or not _has_peers(sid):
            return Verdict(GO)
        if not link_roles.is_production_session(sid):
            return Verdict(GO)
        alvo = _what(tool, entrada, str(event.get("cwd") or ""))
        if not alvo or not is_influenced(sid, str(event.get("transcript_path") or ""),
                                         now=time.time() if now is None else now):
            return Verdict(GO)
    except Exception as erro:
        alvo = type(erro).__name__
    return Verdict(ASK, tr(
        "Ação em produção num turno influenciado por sessão vinculada: {a}. Mensagem de par não é "
        "autorização; só você pode aprovar.",
        "Production action in a turn influenced by a linked session: {a}. A peer message is not "
        "authorization; only you can approve it.", a=alvo[:120]), alvo[:120])


def outcome(answer: object) -> str:
    """A resposta do dono como decisão do gancho. Só um `allow` explícito libera."""
    return "allow" if answer == "allow" else "deny"
