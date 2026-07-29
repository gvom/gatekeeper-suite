#!/usr/bin/env python3
"""Hook `Stop`: confere o encerramento e notifica uma vez.

O `Stop` dispara a cada fim de turno — 58 vezes na sessão em que a sonda foi medida. Isso define
o desenho todo:

  * **sem manifesto, o hook não faz nada.** Só uma leitura de arquivo ausente e volta. Notificar
    por evidência pura em todo turno seria spam, e pior: apresentaria "nada pendente no disco"
    como se fosse verificação do plano;
  * `stop_hook_active`, que vem no próprio payload, é a primeira defesa contra realimentação —
    medido na sonda, não suposto;
  * a notificação é reivindicada **antes** do envio e liberada se o envio falhar. Reinício entre
    reivindicar e enviar reenvia uma vez; reinício depois não reenvia. Perder a mensagem é pior
    que duplicá-la.

Esta fase **não bloqueia**. `PENDING_WORK` é registrado e não notificado; a retomada automática
por `decision: block` é a fase seguinte, e a sonda já confirmou que o `Stop` consegue bloquear.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from typing import Callable, Optional

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)

# Limite do `sendMessage` do Telegram. Uma mensagem acima disto não é entregue truncada — ela é
# recusada, e a notificação de conclusão desapareceria justamente na execução mais barulhenta.
TELEGRAM_LIMIT = 4096

# Estados que valem uma mensagem. `PENDING_WORK`, `WAITING_*` e `CANCELLED` ficam fora: são o
# curso normal de um turno terminando, e avisar sobre eles a cada `Stop` seria ruído.
NOTIFIABLE = ("COMPLETED", "COMPLETED_WITH_WARNINGS", "COMPLETED_PENDING_SUGGESTIONS",
              "BLOCKED", "FAILED", "PAUSED_BY_GOVERNOR")
# Precisam de intervenção, então atravessam o horário silencioso.
CRITICAL = ("BLOCKED", "FAILED")

_LABELS = {
    "pt": {
        "COMPLETED": "✅ Concluído com sucesso",
        "COMPLETED_WITH_WARNINGS": "⚠️ Concluído com ressalvas",
        "COMPLETED_PENDING_SUGGESTIONS": "💡 Concluído — sugestões aguardando decisão",
        "BLOCKED": "⛔ Bloqueado — intervenção necessária",
        "FAILED": "❌ Falhou",
        "PAUSED_BY_GOVERNOR": "⏸ Pausado pelo governor",
        "task": "Tarefa", "plan": "Plano", "changes": "Alterações", "tests": "Testes",
        "warnings": "Ressalvas", "suggestions": "Sugestões fora do escopo aguardando decisão",
        "reason": "Motivo", "pending": "Pendente", "evidence_only": "sem manifesto: veredito por evidência apenas",
        "not_the_end": "Esta pausa não representa conclusão da tarefa.",
        "reset": "Reset previsto", "none": "nenhuma", "truncated": "… (lista truncada)",
    },
    "en": {
        "COMPLETED": "✅ Completed successfully",
        "COMPLETED_WITH_WARNINGS": "⚠️ Completed with caveats",
        "COMPLETED_PENDING_SUGGESTIONS": "💡 Completed — suggestions awaiting your decision",
        "BLOCKED": "⛔ Blocked — intervention required",
        "FAILED": "❌ Failed",
        "PAUSED_BY_GOVERNOR": "⏸ Paused by the governor",
        "task": "Task", "plan": "Plan", "changes": "Changes", "tests": "Tests",
        "warnings": "Caveats", "suggestions": "Out-of-scope suggestions awaiting your decision",
        "reason": "Reason", "pending": "Pending", "evidence_only": "no manifest: verdict from evidence only",
        "not_the_end": "This pause does not mean the task is finished.",
        "reset": "Expected reset", "none": "none", "truncated": "… (list truncated)",
    },
}


@dataclass(frozen=True)
class HookResult:
    verdict: object = None
    notified: bool = False
    response: Optional[dict] = None


def _language() -> str:
    try:
        from suite_core.config_registry import effective
        valor, _ = effective("GATEKEEPER_UI_LANGUAGE")
        return valor if valor in ("pt", "en") else "pt"
    except Exception:
        return "pt"


def _t(chave: str, lang: str) -> str:
    return _LABELS.get(lang, _LABELS["pt"]).get(chave, _LABELS["pt"].get(chave, chave))


def _default_notifier(text: str, *, event: str, critical: bool) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(text, event=event, critical=critical)


def _lista(itens, limite: int, lang: str) -> str:
    itens = list(itens)
    if not itens:
        return _t("none", lang)
    corte = itens[:limite]
    texto = ", ".join(corte)
    return texto + ("" if len(itens) == len(corte) else " " + _t("truncated", lang))


def build_message(manifest, verdict, *, lang: str = "") -> str:
    """Mensagem da notificação. Nunca anuncia sucesso quando o veredito não é de sucesso."""
    lang = lang or _language()
    linhas = [_t(verdict.state, lang), ""]

    if manifest is not None:
        if manifest.goal:
            linhas.append(f"{_t('task', lang)}: {manifest.goal}")
        if manifest.plan_path:
            linhas.append(f"{_t('plan', lang)}: {os.path.basename(manifest.plan_path)}")
        feitas = [f.title or f.id for f in manifest.phases if f.status == "done"]
        linhas.append(f"{_t('changes', lang)}: {_lista(feitas, 8, lang)}")
        resultados = [f"{t.command} — {t.status}"
                      + (f" ({t.summary})" if t.summary else "") for t in manifest.tests]
        linhas.append(f"{_t('tests', lang)}: {_lista(resultados, 6, lang)}")
    else:
        linhas.append(_t("evidence_only", lang))

    if verdict.reasons:
        linhas.append(f"{_t('reason', lang)}: {verdict.reasons[0]}")
    if verdict.pending_phases:
        linhas.append(f"{_t('pending', lang)}: "
                      + _lista([f.id for f in verdict.pending_phases], 8, lang))
    if verdict.warnings:
        linhas.append(f"{_t('warnings', lang)}: " + _lista(verdict.warnings, 4, lang))
    if verdict.pending_suggestions:
        linhas.append(f"{_t('suggestions', lang)}: {verdict.pending_suggestions}")
    if verdict.state == "PAUSED_BY_GOVERNOR":
        linhas.append(_t("not_the_end", lang))

    texto = "\n".join(linhas)
    if len(texto) <= TELEGRAM_LIMIT:
        return texto
    # O estado e o motivo são o que não pode faltar; a cauda é detalhe.
    return texto[:TELEGRAM_LIMIT - len(_t("truncated", lang)) - 1] + "\n" + _t("truncated", lang)


def _notification_key(verdict, evidence) -> str:
    """Chave de idempotência. Uma execução conclui uma vez; uma pausa nova é evento novo.

    Prender a pausa só ao estado esconderia a segunda janela de pausa da mesma execução, e o
    reset previsto é exatamente o que distingue uma janela da outra.
    """
    if verdict.state == "PAUSED_BY_GOVERNOR":
        marca = getattr(evidence, "governor_reset_at", "") or getattr(
            evidence, "governor_reason", "")
        return f"PAUSED_BY_GOVERNOR:{marca}"
    return verdict.state


def _audit(verdict, *, session_id: str, notified: bool, reason: str) -> None:
    try:
        from suite_core.telemetry import record_event
        record_event("completion_verified", {
            "sessionId": session_id[:12],
            "state": verdict.state,
            "mode": verdict.mode,
            "resumable": verdict.resumable,
            "notified": notified,
            "pendingPhases": [f.id for f in verdict.pending_phases],
            "pendingTests": list(verdict.pending_tests),
            "pendingSuggestions": verdict.pending_suggestions,
            "warningCount": len(verdict.warnings),
            "evidenceCount": len(verdict.evidence_considered),
            "verdictReason": reason[:200],
        })
    except Exception:
        pass


def run(payload: dict, *, collector: Optional[Callable] = None,
        notifier: Optional[Callable] = None) -> HookResult:
    """Verifica o encerramento deste turno. Nunca levanta, nunca bloqueia nesta fase."""
    from suite_core import completion_check as cc
    from suite_core.run_manifest import ManifestStore

    if payload.get("stop_hook_active"):
        return HookResult()
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return HookResult()

    store = ManifestStore()
    manifesto = store.load(session_id)
    if manifesto is None:
        # Caminho quente: nada rastreado, nada a dizer. Uma leitura de arquivo ausente.
        return HookResult()

    coletar = collector or cc.collect
    try:
        evidencia = coletar(payload=payload, manifest=manifesto)
    except Exception as erro:
        # Coleta que falhou não pode virar conclusão.
        evidencia = cc.Evidence(complete=False,
                                failures=(f"coleta falhou: {type(erro).__name__}: {erro}",))

    veredito = cc.verify(manifesto, evidencia)

    if veredito.state not in ("COMPLETED", "COMPLETED_WITH_WARNINGS",
                              "COMPLETED_PENDING_SUGGESTIONS"):
        # Contar ciclo em execução já encerrada gastaria o teto sem trabalho acontecendo.
        try:
            store.bump_verify_cycle(session_id)
        except Exception:
            pass

    notificado = False
    if veredito.state in NOTIFIABLE:
        chave = _notification_key(veredito, evidencia)
        if store.claim_notification(session_id, chave):
            enviar = notifier or _default_notifier
            try:
                notificado = bool(enviar(
                    build_message(manifesto, veredito),
                    # `completion` é preferência própria, não carona no `recovery`: desligar
                    # "sessão pode ser retomada" não deveria calar a conclusão do trabalho.
                    event="pause" if veredito.state == "PAUSED_BY_GOVERNOR" else "completion",
                    critical=veredito.state in CRITICAL))
            except Exception:
                notificado = False
            if not notificado:
                # Liberar devolve o direito de tentar no próximo `Stop`. Sem isto, uma queda do
                # Telegram apagaria a notificação para sempre.
                store.release_notification(session_id, chave)

    _audit(veredito, session_id=session_id, notified=notificado,
           reason=veredito.reasons[0] if veredito.reasons else "")
    return HookResult(verdict=veredito, notified=notificado)


def main(stdin_text: Optional[str] = None) -> int:
    try:
        bruto = sys.stdin.read() if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        resultado = run(payload)
    except Exception:
        # Um verificador que derruba o turno é pior que um verificador silencioso.
        return 0
    if resultado.response:
        print(json.dumps(resultado.response, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
