#!/usr/bin/env python3
"""Hook `Stop`: confere o encerramento e notifica uma vez.

O `Stop` dispara a cada fim de turno — 58 vezes na sessão em que a sonda foi medida. Isso define
o desenho todo:

  * **sem manifesto, o hook não faz nada.** Só uma leitura de arquivo ausente e volta. Notificar
    por evidência pura em todo turno seria spam, e pior: apresentaria "nada pendente no disco"
    como se fosse verificação do plano;
  * a notificação é reivindicada **antes** do envio e liberada se o envio falhar. Reinício entre
    reivindicar e enviar reenvia uma vez; reinício depois não reenvia. Perder a mensagem é pior
    que duplicá-la.

`PENDING_WORK` reabre a execução com `decision: block` — a sonda da Fase 1 confirmou que o `Stop`
consegue impedir o encerramento. O `reason` nomeia só as fases abertas e os testes não executados,
porque listar o que já está pronto convidaria a refazer trabalho. Três coisas protegem contra o
laço `execução → verificação → retomada → mesma falha`, e todas são persistidas antes do bloqueio:
a assinatura do erro por fase (falha idêntica duas vezes vira `BLOCKED` na hora, sem esperar
teto), o teto de tentativas por fase e o teto de ciclos por execução. Se a gravação não confirma,
o bloqueio **não** acontece: um teto que não persiste não é teto.

Nada é retomado por cima de pausa do governor, permissão pendente, subagente vivo ou escopo
alterado por fora do store.

`stop_hook_active` foi medido em execução real: o `Stop` que segue um bloqueio chega com o sinal
já verdadeiro. Ele não impede bloquear de novo: a sessão volta enquanto houver progresso (fase
registrada, edição, commit, verificação). Sem progresso, são `MAX_STALLED` devoluções; depois a
pendência é encaminhada ao dono uma vez por execução, em vez de a sessão terminar em silêncio.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass
from typing import Callable, Optional

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)

# O `reason` que reabre a execução é texto acentuado, e o Claude Code consome este stdout como
# JSON UTF-8. No Windows o console padrão é cp1252: sem isto o `print` morre com
# UnicodeEncodeError e a retomada desaparece justamente quando havia algo a retomar. Mesma
# armadilha já documentada no guardião.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Limite do `sendMessage` do Telegram. Uma mensagem acima disto não é entregue truncada — ela é
# recusada, e a notificação de conclusão desapareceria justamente na execução mais barulhenta.
TELEGRAM_LIMIT = 4096

# Estados que valem uma mensagem. `PENDING_WORK`, `WAITING_*` e `CANCELLED` ficam fora: são o
# curso normal de um turno terminando, e avisar sobre eles a cada `Stop` seria ruído.
NOTIFIABLE = ("COMPLETED", "COMPLETED_WITH_WARNINGS", "COMPLETED_PENDING_SUGGESTIONS",
              "BLOCKED", "FAILED", "PAUSED_BY_GOVERNOR")
# Precisam de intervenção, então atravessam o horário silencioso.
CRITICAL = ("BLOCKED", "FAILED")
# Estado sintético: a retomada foi tentada, o trabalho continua pendente e este encadeamento não
# pode bloquear de novo. Não é veredito de `verify()` — é o encaminhamento para o dono.
# Veredito terminal -> ciclo de vida do arquivo. `COMPLETED_PENDING_SUGGESTIONS` fecha também: o
# trabalho autorizado acabou, e a sugestão pendente continua protegendo o arquivo contra remoção por
# um caminho próprio (`protected()`), sem precisar manter a execução aberta para isso.
CLOSING = {
    "COMPLETED": "COMPLETED",
    "COMPLETED_WITH_WARNINGS": "COMPLETED",
    "COMPLETED_PENDING_SUGGESTIONS": "COMPLETED",
    "CANCELLED": "CANCELLED",
}

PENDING_AFTER_RESUME = "PENDING_AFTER_RESUME"
# Devolucoes seguidas sem nada mudar antes de a sessao parar como incompleta (decisao do dono).
MAX_STALLED = 2

_LABELS = {
    "pt": {
        "COMPLETED": "✅ Concluído com sucesso",
        "COMPLETED_WITH_WARNINGS": "⚠️ Concluído com ressalvas",
        "COMPLETED_PENDING_SUGGESTIONS": "💡 Concluído — sugestões aguardando decisão",
        "BLOCKED": "⛔ Bloqueado — intervenção necessária",
        "FAILED": "❌ Falhou",
        "PAUSED_BY_GOVERNOR": "⏸ Pausado pelo governor",
        "task": "Tarefa", "plan": "Plano", "changes": "Alterações", "tests": "Testes",
        "session": "Sessão", "phases_done": "Fases concluídas",
        "warnings": "Ressalvas", "suggestions": "Sugestões fora do escopo aguardando decisão",
        "reason": "Motivo", "pending": "Pendente", "evidence_only": "sem manifesto: veredito por evidência apenas",
        "not_the_end": "Esta pausa não representa conclusão da tarefa.",
        "reset": "Reset previsto", "none": "nenhuma", "truncated": "… (lista truncada)",
        "PENDING_AFTER_RESUME": "⚠️ Retomada tentada — trabalho ainda pendente",
        "resume_head": "A execução não terminou. Falta trabalho dentro do escopo já autorizado:",
        "resume_phases": "Fases pendentes",
        "resume_tests": "Testes por fazer",
        "passed": "passou", "failed": "falhou",
        "resume_error": "última falha",
        "resume_rules": (
            "Continue exatamente daqui: não refaça fase já concluída, não desfaça alteração "
            "válida, não amplie o escopo com fase nova, e não execute sugestão fora do escopo "
            "sem autorização. Se o que falta exigir permissão nova, peça pelo fluxo normal. "
            "Registre cada fase concluída com: python {cli} manifest phase <id-da-fase> "
            "done --session {session} --evidence <arquivo-alterado, commit ou comando que prova>, num comando só para isso. "
            "Depois da última edição de código, rode a verificação do projeto."),
    },
    "en": {
        "COMPLETED": "✅ Completed successfully",
        "COMPLETED_WITH_WARNINGS": "⚠️ Completed with caveats",
        "COMPLETED_PENDING_SUGGESTIONS": "💡 Completed — suggestions awaiting your decision",
        "BLOCKED": "⛔ Blocked — intervention required",
        "FAILED": "❌ Failed",
        "PAUSED_BY_GOVERNOR": "⏸ Paused by the governor",
        "task": "Task", "plan": "Plan", "changes": "Changes", "tests": "Tests",
        "session": "Session", "phases_done": "Phases done",
        "warnings": "Caveats", "suggestions": "Out-of-scope suggestions awaiting your decision",
        "reason": "Reason", "pending": "Pending", "evidence_only": "no manifest: verdict from evidence only",
        "not_the_end": "This pause does not mean the task is finished.",
        "reset": "Expected reset", "none": "none", "truncated": "… (list truncated)",
        "PENDING_AFTER_RESUME": "⚠️ Resumption attempted — work still pending",
        "resume_head": "The execution is not finished. Work remains inside the authorised scope:",
        "resume_phases": "Pending phases",
        "resume_tests": "Tests still to do",
        "passed": "passed", "failed": "failed",
        "resume_error": "last failure",
        "resume_rules": (
            "Continue exactly from here: do not redo a completed phase, do not undo valid "
            "changes, do not widen the scope with a new phase, and do not run an out-of-scope "
            "suggestion without authorisation. If what remains needs a new permission, request "
            "it through the normal flow. Record each finished phase with: python {cli} "
            "manifest phase <phase-id> done --session {session} --evidence <changed-file, commit or command that proves it>, "
            "as a command of its own. After the last code edit, run the project's checks."),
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
        return valor if valor in ("pt", "en") else "en"
    except Exception:
        return "en"


def _t(chave: str, lang: str) -> str:
    return _LABELS.get(lang, _LABELS["pt"]).get(chave, _LABELS["pt"].get(chave, chave))


def _default_notifier(text: str, *, event: str, critical: bool, reply_markup=None) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(text, event=event, critical=critical, reply_markup=reply_markup)


def _default_publisher(manifest) -> bool:
    """Publica a tela de sugestões pelo mesmo canal da notificação."""
    from governor.remote import RemoteInteractionBridge
    from governor.suggestion_ui import SuggestionSession
    bridge = RemoteInteractionBridge()
    if not bridge.enabled:
        return False
    transporte = bridge._get_transport()
    if transporte is None:
        return False
    return SuggestionSession(chat_id=bridge._chat_id, transport=transporte).publish(manifest)


def _lista(itens, limite: int, lang: str) -> str:
    itens = list(itens)
    if not itens:
        return _t("none", lang)
    corte = itens[:limite]
    texto = ", ".join(corte)
    return texto + ("" if len(itens) == len(corte) else " " + _t("truncated", lang))


_COMPLETION_LABEL_ONLY = ("COMPLETED", "COMPLETED_WITH_WARNINGS",
                          "COMPLETED_PENDING_SUGGESTIONS")


def build_message(manifest, verdict, *, lang: str = "", state: str = "") -> str:
    """Mensagem da notificação. Nunca anuncia sucesso quando o veredito não é de sucesso.

    ETAPA-B Fase 6: a notificação de CONCLUSÃO é rótulo, não conteúdo — id curto da sessão,
    estado e contagem de fases. Sem objetivo, sem corpo de tarefa, sem trecho de manifesto: o
    chat tem superfície de acesso maior que o terminal, e o nome de um cliente ou um caminho de
    arquivo dentro do objetivo não tem por que viajar até lá. Os estados que pedem intervenção
    (bloqueado/falhou/pendente) continuam carregando o que a intervenção precisa.
    """
    lang = lang or _language()
    estado = state or verdict.state
    linhas = [_t(estado, lang), ""]

    if estado in _COMPLETION_LABEL_ONLY:
        sessao = str(getattr(manifest, "session_id", "") or "")[:12] or "?"
        fases = list(getattr(manifest, "phases", ()) or ())
        feitas = sum(1 for f in fases if getattr(f, "status", "") == "done")
        linhas.append(f"{_t('session', lang)}: {sessao}")
        linhas.append(f"{_t('phases_done', lang)}: {feitas}/{len(fases)}")
        # So o nome do programa: o comando pode ter caminho ou nome de cliente.
        testes = [f"{t.runner} {_t(t.status, lang)}" for t in getattr(manifest, "tests", ()) or () if t.runner]
        if testes:
            linhas.append(f"{_t('tests', lang)}: {_lista(testes, 6, lang)}")
        if verdict.warnings:
            linhas.append(f"{_t('warnings', lang)}: {len(verdict.warnings)}")
        if verdict.pending_suggestions:
            # `int(...)` de proposito: se um dia este campo virar tupla de TEXTOS de sugestao,
            # a interpolacao despejaria o conteudo no chat — falhar alto aqui e o contrato.
            linhas.append(f"{_t('suggestions', lang)}: {int(verdict.pending_suggestions)}")
        # SEM early-return: cai na mesma cauda do clamp — o invariante "nada sai daqui acima de
        # 4096" vale para os dois caminhos, nao so para o de conteudo.
    else:
        if manifest is not None:
            if manifest.goal:
                linhas.append(f"{_t('task', lang)}: {manifest.goal}")
            if manifest.plan_path:
                linhas.append(f"{_t('plan', lang)}: {os.path.basename(manifest.plan_path)}")
            feitas = [f.title or f.id for f in manifest.phases if f.status == "done"]
            linhas.append(f"{_t('changes', lang)}: {_lista(feitas, 8, lang)}")
            resultados = [f"{t.runner or t.command} — {_t(t.status, lang)}"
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


def _installed_cli() -> str:
    """Caminho da CLI instalada: a sessao roda em outro projeto, onde `suite_cli.py` nao existe."""
    from suite_core.paths import suite_dir
    return f'"{(suite_dir() / "suite_cli.py").as_posix()}"'


def build_resume_reason(verdict, *, lang: str = "", session_id: str = "") -> str:
    """Texto que reabre a execução. Nomeia só o que falta — nada além do manifesto.

    Listar fase concluída convidaria a refazer trabalho, e é o oposto de "não repita operações
    concluídas". Por isso a lista sai de `verdict.pending_phases`, que o veredito montou a partir
    das fases abertas do manifesto, e não do manifesto inteiro.
    """
    lang = lang or _language()
    linhas = [_t("resume_head", lang), ""]
    if verdict.pending_phases:
        linhas.append(_t("resume_phases", lang) + ":")
        for fase in verdict.pending_phases:
            detalhe = f"  - {fase.id}" + (f" ({fase.title})" if fase.title != fase.id else "")
            detalhe += f" [{fase.status}]"
            if fase.last_error:
                detalhe += f" — {_t('resume_error', lang)}: {fase.last_error[:200]}"
            linhas.append(detalhe)
    if verdict.pending_tests:
        linhas.append(_t("resume_tests", lang) + ":")
        linhas.extend(f"  - {comando}" for comando in verdict.pending_tests)
    regras = _t("resume_rules", lang).replace("{cli}", _installed_cli())
    linhas.extend(["", regras.replace("{session}", session_id or "<session-id>")])
    return "\n".join(linhas)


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


def _audit(verdict, *, session_id: str, notified: bool, reason: str,
           cycles: int = 0, reentrant: bool = False) -> None:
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
            "verifyCycles": cycles,
            "reentrant": reentrant,
        })
    except Exception:
        pass


def _record_state(store, session_id: str, manifest, verdict) -> None:
    """Grava o estado do ciclo de vida correspondente ao veredito.

    A verificação passa por `VERIFYING_COMPLETION` antes do estado final: pular esse degrau
    exigiria uma aresta direta de `RUNNING` para `COMPLETED` na tabela, e é justamente ela que
    não deve existir — concluir sem verificar é o defeito de origem.

    Transição recusada não derruba o turno. Ela fica na telemetria como
    `run_state_invalid_transition`, e o veredito continua valendo: o estado gravado é
    conveniência de leitura, não a fonte da decisão.
    """
    from suite_core import run_state

    destino = run_state.from_verdict(verdict.state)
    etapas = run_state.path_to(manifest.state, run_state.VERIFYING_COMPLETION)
    etapas += run_state.path_to(etapas[-1] if etapas else manifest.state, destino)
    for etapa in etapas:
        try:
            store.set_state(session_id, etapa)
        except Exception:
            return


def _close_card(session_id: str) -> None:
    """A sessao seguiu sem a resposta do dono: o card antigo ja nao pergunta nada."""
    try:
        from suite_core import stopped_card
        stopped_card.close_for(session_id)
    except Exception:
        pass


def _record_outcome(session_id: str, outcome: str, *, reason: str = "", pending=()) -> None:
    try:
        from suite_core import session_outcome
        if outcome in ("completed", "unverified", "working"):
            _close_card(session_id)
        session_outcome.record(session_id, outcome, reason=reason, pending=pending)
    except Exception:
        pass  # so a tela inicial le isto; o encerramento nao depende dele


def _with_card(send, session_id: str, cwd: str, verdict):
    """O aviso de sessao que parou precisando do dono leva os botoes de continuar e parar."""
    def enviar(texto: str, *, event: str, critical: bool) -> bool:
        from suite_core import stopped_card
        saida = []

        def entrega(corpo: str, **opcoes) -> bool:
            saida.append(bool(send(corpo, **{**opcoes, "event": event, "critical": critical})))
            return saida[-1]
        falta = [f.title or f.id for f in verdict.pending_phases] + list(verdict.pending_tests)
        stopped_card.publish(session_id, verdict.reasons[0] if verdict.reasons else "", cwd=cwd, text=texto,
                             pending=falta, notifier=entrega)
        return bool(saida and saida[0])
    return enviar


def _set_aside(manifest, session_id: str) -> bool:
    """Lista ja entregue ao dono como incompleta e pedido novo sobre outra coisa: nao cobra de novo."""
    if manifest.source != "request" or PENDING_AFTER_RESUME not in manifest.notified:
        return False
    try:
        from suite_core import session_outcome
        from suite_core.run_evidence import _instante
        atual = session_outcome.load(session_id)
        if atual.get("outcome") == session_outcome.INCOMPLETE:
            return False  # nenhum pedido novo desde a entrega
        # Item registrado depois do pedido novo: o dono voltou a lista.
        pedido = int(float(atual.get("promptAt") or 0.0))
        return all(_instante(f.updated_at) < pedido for f in manifest.phases)
    except Exception:
        return False


def _record_tests(store, session_id: str, manifest, evidence):
    """Leva ao manifesto o ultimo resultado de cada verificacao que rodou nesta execucao."""
    from datetime import datetime, timezone
    from suite_core.redaction import redact_text
    try:
        for programa, comando, passou, quando in getattr(evidence, "tests", ()):
            manifest = store.record_test(
                session_id, redact_text(" ".join(comando.split()))[:200], exit_code=0 if passou else 1,
                runner=programa, at=datetime.fromtimestamp(quando, timezone.utc).isoformat())
    except Exception:
        pass  # sem o registro, vale o que o manifesto ja dizia
    return manifest


def _offer_suggestions(store, payload: dict, session_id: str, publisher: Optional[Callable]) -> None:
    """Sugestoes ainda sem decisao vao ao chat. No Autonomo total nada pede resposta: ficam na aba Acoes."""
    try:
        manifesto = store.load(session_id)
        if manifesto is not None and manifesto.pending_suggestions() and not _total(payload, session_id):
            (publisher or _default_publisher)(manifesto)
    except Exception:
        pass


def _untracked(payload: dict, session_id: str, notifier) -> HookResult:
    """Pedido sem lista nem plano: so a pergunta no fim diz que a sessao espera o dono."""
    from suite_core import stopped_card
    pergunta = stopped_card.final_question(stopped_card.last_message(payload))
    if not pergunta:
        _record_outcome(session_id, "unverified")
        return HookResult()
    return _ask_owner(payload, session_id, pergunta, notifier)


def _mode(payload: dict, session_id: str):
    from suite_core import session_mode
    return session_mode.resolve(session_id, str(payload.get("cwd") or "") or None)


def _owner_choice(payload: dict, session_id: str) -> str:
    """A pergunta que precisa mesmo do dono, ou vazio. No autonomo quem decide e o agente."""
    from suite_core import stopped_card
    pergunta = stopped_card.final_question(stopped_card.last_message(payload))
    if not pergunta or stopped_card.asks_to_go_on(pergunta):
        return ""
    return "" if _mode(payload, session_id).enabled else pergunta


def _total(payload: dict, session_id: str) -> bool:
    """Autonomo total: o dono recebe aviso, nunca botoes. Modo ilegivel conta como nao."""
    from suite_core import session_mode
    return _mode(payload, session_id).mode == session_mode.TOTAL


def _ask_owner(payload: dict, session_id: str, motivo: str, notifier, verdict=None) -> HookResult:
    """Leva a pergunta ao dono; no autonomo, manda decidir e seguir, uma vez por encadeamento."""
    from suite_core import stopped_card
    from suite_core.i18n import tr
    if _mode(payload, session_id).enabled and not payload.get("stop_hook_active"):
        return HookResult(verdict=verdict, response={"decision": "block", "reason": tr(
            "Modo autônomo: o dono não está acompanhando. Escolha você a opção mais segura e reversível, registre "
            "o motivo e siga. O que não puder ser desfeito fica de fora: deixe pronto e relate no final.",
            "Autonomous mode: the owner is not watching. Pick the safest reversible option yourself, write down "
            "why, and go on. Leave out anything that cannot be undone: get it ready and report it at the end.")})
    if _total(payload, session_id):
        _record_outcome(session_id, "incomplete", reason=motivo)
        _close_card(session_id)
        stopped_card.tell(motivo, cwd=str(payload.get("cwd") or ""), notifier=notifier)
        return HookResult(verdict=verdict)
    _record_outcome(session_id, "needs_user", reason=motivo)
    try:
        stopped_card.publish(session_id, motivo, cwd=str(payload.get("cwd") or ""), notifier=notifier)
    except Exception:
        pass
    return HookResult(verdict=verdict)


def _closed_before_prompt(manifest, session_id: str) -> bool:
    """A execucao ja tinha fechado quando o pedido atual chegou: a conclusao dela nao vale para ele."""
    if not manifest.closed_at:
        return False
    try:
        from suite_core import session_outcome
        from suite_core.run_evidence import _instante
        return _instante(manifest.closed_at) < float(session_outcome.load(session_id).get("promptAt") or 0.0)
    except Exception:
        return False


def _progress_mark(manifest, evidence) -> str:
    """Muda quando uma fase muda de estado ou quando algo e editado, publicado ou verificado."""
    fases = "|".join(f"{f.id}:{f.status}" for f in manifest.phases)
    return hashlib.sha256(f"{fases}#{getattr(evidence, 'actions', 0)}".encode("utf-8")).hexdigest()[:16]


def _record_verdict_outcome(session_id: str, manifest, verdict) -> None:
    from suite_core.i18n import tr
    motivo = verdict.reasons[0] if verdict.reasons else ""
    if verdict.is_success():
        dispensadas = [f.title or f.id for f in manifest.phases if f.status == "skipped"]
        if dispensadas and manifest.source == "plan":
            # Fase de plano dispensada nao foi feita: o plano nao esta completo.
            _record_outcome(session_id, "incomplete", pending=dispensadas,
                            reason=tr("fases dispensadas", "phases skipped"))
            return
        if dispensadas:
            motivos = "; ".join(f"{f.title or f.id} ({f.note})" for f in manifest.phases if f.status == "skipped")
            feita = any(f.status == "done" for f in manifest.phases)
            _record_outcome(session_id, "completed" if feita else "unverified",
                            reason=tr("itens dispensados: ", "items skipped: ") + motivos)
            return
        _record_outcome(session_id, "completed", reason=verdict.warnings[0] if verdict.warnings else "")
    elif verdict.state in ("BLOCKED", "FAILED", "WAITING_USER"):
        _record_outcome(session_id, "needs_user", reason=motivo)
    elif verdict.state in ("PENDING_WORK", "PAUSED_BY_GOVERNOR", "CANCELLED"):
        falta = [f.title or f.id for f in verdict.pending_phases] + list(verdict.pending_tests)
        _record_outcome(session_id, "incomplete", pending=falta, reason="" if falta else motivo)
    else:
        _record_outcome(session_id, "working")


def run(payload: dict, *, collector: Optional[Callable] = None,
        notifier: Optional[Callable] = None,
        publisher: Optional[Callable] = None) -> HookResult:
    """Verifica o encerramento deste turno. Nunca levanta, nunca bloqueia nesta fase."""
    from suite_core import completion_check as cc
    from suite_core.i18n import tr
    from suite_core.run_manifest import ManifestStore

    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return HookResult()

    store = ManifestStore()
    manifesto = store.load(session_id)
    if manifesto is None or manifesto.source == "suggestions" or _closed_before_prompt(manifesto, session_id) \
            or _set_aside(manifesto, session_id):
        # Nada rastreado neste pedido: nada a avisar, e a home diz que nao foi verificado.
        solto = _untracked(payload, session_id, notifier)
        if not solto.response:
            _offer_suggestions(store, payload, session_id, publisher)
        return solto

    # Só para a auditoria: quem garante que a sessão termina é o limite de devoluções sem progresso.
    reentrante = bool(payload.get("stop_hook_active"))

    coletar = collector or cc.collect
    try:
        evidencia = coletar(payload=payload, manifest=manifesto)
    except Exception as erro:
        # Coleta que falhou não pode virar conclusão.
        evidencia = cc.Evidence(complete=False,
                                failures=(tr("coleta falhou: {tipo}: {erro}",
                                             "collection failed: {tipo}: {erro}",
                                             tipo=type(erro).__name__, erro=erro),))

    manifesto = _record_tests(store, session_id, manifesto, evidencia)
    marca = _progress_mark(manifesto, evidencia)
    parado = manifesto.progress == marca
    veredito = cc.verify(manifesto, evidencia,
                         previous_signatures=manifesto.signature_map() if parado else {})
    _record_state(store, session_id, manifesto, veredito)

    _record_verdict_outcome(session_id, manifesto, veredito)

    # Enquanto o trabalho anda, a sessao volta quantas vezes precisar; sem andar, MAX_STALLED vezes.
    devolver = veredito.resumable and veredito.state == cc.PENDING_WORK
    if devolver:
        try:
            devolver = store.note_progress(session_id, marca) < MAX_STALLED
        except Exception:
            devolver = False
    # Escolha que so o dono faz, no meio do trabalho: devolver faria o agente decidir por ele.
    pergunta = _owner_choice(payload, session_id) if devolver else ""
    if pergunta:
        _audit(veredito, session_id=session_id, notified=False, reason=pergunta,
               cycles=manifesto.verify_cycles, reentrant=reentrante)
        return _ask_owner(payload, session_id, pergunta, notifier, veredito)
    if devolver:
        # Gravar ANTES de bloquear, e só bloquear se a gravação confirmou. Um teto que não
        # persiste não é teto: a execução voltaria para o mesmo ponto para sempre.
        atuais = {f.id: f.error_signature for f in veredito.pending_phases if f.error_signature}
        try:
            store.record_signatures(session_id, atuais)
            store.bump_verify_cycle(session_id)
            if PENDING_AFTER_RESUME in manifesto.notified:
                store.release_notification(session_id, PENDING_AFTER_RESUME)  # voltou a andar
        except Exception:
            _audit(veredito, session_id=session_id, notified=False,
                   reason="retomada abortada: o manifesto nao persistiu",
                   cycles=manifesto.verify_cycles)
            return HookResult(verdict=veredito)
        _audit(veredito, session_id=session_id, notified=False,
               reason=veredito.reasons[0] if veredito.reasons else "",
               cycles=manifesto.verify_cycles + 1, reentrant=reentrante)
        _close_card(session_id)
        return HookResult(verdict=veredito,
                          response={"decision": "block",
                                    "reason": build_resume_reason(veredito, session_id=session_id)})

    if veredito.state == cc.WAITING_USER and not manifesto.open_interactions() \
            and not evidencia.pending_permission:
        # Fase marcada como esperando o dono: nenhum outro card a representa.
        from suite_core import stopped_card
        pergunta = stopped_card.final_question(stopped_card.last_message(payload))
        _audit(veredito, session_id=session_id, notified=False, reason=veredito.reasons[0],
               cycles=manifesto.verify_cycles, reentrant=reentrante)
        return _ask_owner(payload, session_id, pergunta or veredito.reasons[0], notifier, veredito)

    notificado = False
    # Devoluções esgotadas sem progresso: a pendência vai para você em vez de a sessão terminar
    # em silêncio. Uma vez por execução, não por ciclo.
    pos_retomada = veredito.state == cc.PENDING_WORK
    if pos_retomada or veredito.state in NOTIFIABLE:
        chave = PENDING_AFTER_RESUME if pos_retomada else _notification_key(veredito, evidencia)
        if store.claim_notification(session_id, chave):
            enviar = notifier or _default_notifier
            if (pos_retomada or veredito.state in CRITICAL) and not _total(payload, session_id):
                enviar = _with_card(enviar, session_id, str(payload.get("cwd") or ""), veredito)
            try:
                notificado = bool(enviar(
                    build_message(manifesto, veredito,
                                  state=PENDING_AFTER_RESUME if pos_retomada else ""),
                    # `completion` é preferência própria, não carona no `recovery`: desligar
                    # "sessão pode ser retomada" não deveria calar a conclusão do trabalho.
                    event="pause" if veredito.state == "PAUSED_BY_GOVERNOR" else "completion",
                    critical=veredito.state in CRITICAL))
            except Exception:
                notificado = False
            if not notificado:
                # Liberar devolve o direito de tentar no próximo `Stop`. Sem isto, uma queda do
                # Telegram apagaria a notificação para sempre. E o release que FALHA precisa de
                # traço (SUB-09): a chave presa cala os vereditos seguintes desta família —
                # medido: 9 `BLOCKED` mudos numa sessão, invisíveis até a investigação.
                solto = store.release_notification(session_id, chave)
                try:
                    from suite_core.telemetry import record_event
                    record_event("completion_notify_failed", {
                        "state": veredito.state, "key": str(chave)[:40],
                        "key_stuck": not solto})
                except Exception:
                    pass

    # A tela de sugestões vem DEPOIS da conclusão: primeiro você fica sabendo que o trabalho
    # autorizado acabou, depois decide sobre o que está fora dele. A ordem inversa faria a
    # pergunta chegar antes da resposta que a motiva.
    if veredito.is_success():
        _offer_suggestions(store, payload, session_id, publisher)

    # Fechamento LÓGICO da execução. Sem isto nada nunca fecha: todo manifesto ficaria `ACTIVE`
    # para sempre, `prune` recusaria removê-lo — corretamente — e os arquivos só acumulariam.
    # Fechar não apaga: o manifesto continua legível, e é `closed_at` que autoriza a remoção depois
    # da retenção. Uma execução que FALHOU não fecha aqui: falha tem trabalho, e marcá-la como
    # terminada esconderia isso.
    if veredito.state in CLOSING:
        try:
            store.close_run(session_id, CLOSING[veredito.state])
        except Exception:
            pass

    _audit(veredito, session_id=session_id, notified=notificado,
           reason=veredito.reasons[0] if veredito.reasons else "",
           cycles=manifesto.verify_cycles, reentrant=reentrante)
    return HookResult(verdict=veredito, notified=notificado)


def _live_push_final(payload: dict) -> None:
    """Espelho live no Stop (P11): render + push com throttle ZERO.

    Throttle zero de propósito: o Stop costuma chegar segundos após o último
    PostToolUse, e a janela de 3s engoliria exatamente o texto FINAL do turno — o
    hash continua impedindo edit sem mudança. Transporte: `direct_telegram_api`
    (sendMessage/edit direto não disputa o lock do getUpdates — o 409 que o broker
    serializa é só do polling); token vem do cofre via `load_secrets_into_environ`.
    """
    import os

    from suite_core import live_mirror
    # Rodada 10: mesma regra do PostToolUse — escolha da sessao, depois env, depois default.
    if not live_mirror.session_enabled(str(payload.get("session_id") or "")):
        return
    from suite_core.secrets import load_secrets_into_environ
    load_secrets_into_environ()
    if str(os.environ.get("GATEKEEPER_REMOTE") or "").lower() != "telegram":
        return
    token = str(os.environ.get("GATEKEEPER_REMOTE_TOKEN") or "")
    chat = str(os.environ.get("GATEKEEPER_REMOTE_CHAT_ID") or "")
    if not (token and chat):
        return
    try:
        # Espelho dos padroes do guardiao (painel P11, ressalva 1): `redact_value` era
        # para valores de config e deixava passar o que o PostToolUse redigia.
        from suite_core.secret_patterns import redact_text as _redigir
    except Exception:
        # FAIL-CLOSED (ressalva 2): sem redator, transcript NAO sai da maquina.
        return
    sid = str(payload.get("session_id") or "")
    texto = live_mirror.render(str(payload.get("transcript_path") or ""),
                               redact=_redigir)
    if not texto:
        return
    from suite_core.remote.telegram_direct import direct_telegram_api

    def _api(metodo: str, params: dict, timeout: int) -> dict:
        # `wall_clock` (ressalva 4): timeout de socket nao cobre getaddrinfo — o repo
        # ja mediu 59s com timeout=2. Teto de parede real de 2s; duplicata rara de
        # sendMessage numa mensagem live editavel custa quase nada.
        return direct_telegram_api(metodo, params, timeout, token=token,
                                   wall_clock=2.0)

    cab = live_mirror.prefix(sid, str(payload.get("cwd") or ""))
    live_mirror.push(sid, cab, texto, _api, chat, throttle_s=0.0, timeout_s=2)


def main(stdin_text: Optional[str] = None) -> int:
    # P07: interruptor mestre — dono desligou a suite; nada de segurar o Stop.
    try:
        from suite_core.kill_switch import suite_disabled
        if suite_disabled():
            return 0
    except Exception:
        pass
    try:
        from suite_core.hook_input import read_stdin, unattended
        if unattended():
            return 0
        bruto = read_stdin() if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    # P11: push FINAL do espelho live — o texto de conclusão do turno só existe no
    # Stop (o PostToolUse para na última ferramenta). Best-effort, nunca segura o Stop.
    try:
        _live_push_final(payload)
    except Exception:
        pass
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
