"""Protocolo entre o hook e quem decide — hoje o store local, no Degrau B um serviço.

Existe agora, antes de haver serviço, porque é a costura: o gate é escrito contra um `Decision`
desde o início, então trocar o resolvedor local pelo socket não reescreve o gate.

Duas regras de validação carregam a segurança:

  * **a resposta é validada campo por campo.** §5 é explícita: "não confiar em campos livres
    enviados pelo serviço sem validação de schema". Um `decision` desconhecido não é tratado como
    permissivo — vira erro, e erro vira bloqueio;
  * **`plan` vazio é diferente de `plan` ausente.** O Claude Code tem um ramo de plano vazio (o
    binário fala em `empty-plan`), então string vazia é entrada legítima; chave faltando é
    payload malformado.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

PROTOCOL_VERSION = 1

ALLOW = "allow"
DENY = "deny"
ASK = "ask"
# `defer` é abstenção: medido no laço de hooks do Claude Code como `continue`, ou seja, devolve o
# caso ao próximo decisor e, se ninguém decidir, ao prompt nativo. É o fallback de §9.4 — melhor
# que `ask`, que é uma decisão do hook de perguntar.
DEFER = "defer"
PENDING = "pending"
SERVICE_ERROR = "service_error"

DECISIONS = (ALLOW, DENY, ASK, DEFER, PENDING, SERVICE_ERROR)
# O que o Claude Code aceita em `permissionDecision`, medido no binário 2.1.220.
HOOK_DECISIONS = (ALLOW, DENY, ASK, DEFER)

OPERATION_EVALUATE = "evaluate_exit_plan"
PLAN_TOOL = "ExitPlanMode"


class RequestError(ValueError):
    """Payload do hook malformado. Nunca é tratado como ausência de plano."""


class ResponseError(ValueError):
    """Resposta do decisor fora do schema. Vira bloqueio, não liberação."""


@dataclass(frozen=True)
class Decision:
    kind: str
    reason: str = ""
    additional_context: str = ""
    plan: str = ""
    plan_file_path: str = ""
    cycle_id: str = ""
    revision_id: str = ""
    system_message: str = ""

    def blocks(self) -> bool:
        return self.kind != ALLOW


@dataclass(frozen=True)
class Request:
    session_id: str
    prompt_id: str
    tool_use_id: str
    cwd: str
    permission_mode: str
    plan: str
    plan_file_path: str
    transcript_path: str
    hook_event_name: str
    operation: str = OPERATION_EVALUATE
    protocol_version: int = PROTOCOL_VERSION
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "protocolVersion": self.protocol_version,
            "operation": self.operation,
            "sessionId": self.session_id,
            "promptId": self.prompt_id,
            "toolUseId": self.tool_use_id,
            "cwd": self.cwd,
            "permissionMode": self.permission_mode,
            "plan": self.plan,
            "planFilePath": self.plan_file_path,
            "transcriptPath": self.transcript_path,
            "hookEventName": self.hook_event_name,
        }


def build_request(payload: Any) -> Request:
    """Valida o payload do hook e devolve o pedido.

    `agentId` e `agentType` do protocolo original não existem: medido no payload real, os campos
    são `cwd, effort, hook_event_name, permission_mode, prompt_id, session_id, tool_input,
    tool_name, tool_use_id, transcript_path`. Pedir o que não chega seria recusar todo plano.
    """
    if not isinstance(payload, dict):
        raise RequestError("payload nao e um objeto")
    ferramenta = payload.get("tool_name")
    if ferramenta != PLAN_TOOL:
        raise RequestError(f"ferramenta inesperada: {ferramenta!r}")
    entrada = payload.get("tool_input")
    if not isinstance(entrada, dict):
        raise RequestError("tool_input ausente ou invalido")
    if "plan" not in entrada:
        # Plano vazio é legítimo; chave faltando é payload malformado. A diferença importa porque
        # um malformado tratado como vazio criaria ciclo para um plano que não existe.
        raise RequestError("tool_input.plan ausente")
    sessao = str(payload.get("session_id") or "")
    prompt = str(payload.get("prompt_id") or "")
    if not sessao or not prompt:
        raise RequestError("session_id e prompt_id sao obrigatorios")
    return Request(
        session_id=sessao, prompt_id=prompt,
        tool_use_id=str(payload.get("tool_use_id") or ""),
        cwd=str(payload.get("cwd") or ""),
        permission_mode=str(payload.get("permission_mode") or ""),
        plan="" if entrada.get("plan") is None else str(entrada.get("plan")),
        plan_file_path=str(entrada.get("planFilePath") or ""),
        transcript_path=str(payload.get("transcript_path") or ""),
        hook_event_name=str(payload.get("hook_event_name") or ""))


def parse_response(bruto: Any) -> Decision:
    """Valida a resposta do decisor. Qualquer desvio é `ResponseError`, e o gate bloqueia."""
    if not isinstance(bruto, dict):
        raise ResponseError("resposta nao e um objeto")
    versao = bruto.get("protocolVersion")
    if versao != PROTOCOL_VERSION:
        raise ResponseError(f"protocolo {versao!r}, esperado {PROTOCOL_VERSION}")
    tipo = bruto.get("decision")
    if tipo not in DECISIONS:
        raise ResponseError(f"decisao desconhecida: {tipo!r}")
    for campo in ("reason", "additionalContext", "plan", "planFilePath", "cycleId",
                  "revisionId", "systemMessage"):
        valor = bruto.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise ResponseError(f"{campo} deve ser texto")
    return Decision(
        kind=str(tipo), reason=str(bruto.get("reason") or ""),
        additional_context=str(bruto.get("additionalContext") or ""),
        plan=str(bruto.get("plan") or ""),
        plan_file_path=str(bruto.get("planFilePath") or ""),
        cycle_id=str(bruto.get("cycleId") or ""),
        revision_id=str(bruto.get("revisionId") or ""),
        system_message=str(bruto.get("systemMessage") or ""))


def to_permission_output(decision: Decision, tool_input: Any) -> dict:
    """A mesma decisão no formato do `PermissionRequest`; `{}` quando o diálogo do terminal decide.

    As permissões que o plano pede junto (`allowedPrompts`) ficam de fora: você aprovou o texto.
    """
    if decision.kind == DEFER:
        return {}
    if decision.kind == ALLOW:
        entrada = {k: v for k, v in dict(tool_input or {}).items() if k != "allowedPrompts"}
        entrada["plan"] = decision.plan
        escolha: Dict[str, Any] = {"behavior": "allow", "updatedInput": entrada}
    else:
        texto = "\n\n".join(t for t in (decision.reason, decision.additional_context) if t)
        escolha = {"behavior": "deny", "message": texto}
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": escolha}}


def to_hook_output(decision: Decision, *, hook_event_name: str = "PreToolUse") -> dict:
    """Converte a decisão no JSON que o Claude Code entende.

    `allow` **sempre** leva `updatedInput` com o plano validado: §6.1 exige, e a medição mostrou
    que a aprovação programática funciona por esse caminho. `pending` e `service_error` não são
    decisões do Claude Code — viram `deny`, porque é o único jeito de "ainda não sei" não liberar.
    """
    tipo = decision.kind
    if tipo in (PENDING, SERVICE_ERROR) or tipo not in HOOK_DECISIONS:
        tipo = DENY
    saida: Dict[str, Any] = {
        "hookEventName": hook_event_name,
        "permissionDecision": tipo,
        "permissionDecisionReason": decision.reason or "",
    }
    if tipo == ALLOW:
        saida["updatedInput"] = {"plan": decision.plan,
                                 "planFilePath": decision.plan_file_path}
    if decision.additional_context:
        saida["additionalContext"] = decision.additional_context
    envelope: Dict[str, Any] = {"hookSpecificOutput": saida}
    if decision.system_message:
        envelope["systemMessage"] = decision.system_message
    return envelope
