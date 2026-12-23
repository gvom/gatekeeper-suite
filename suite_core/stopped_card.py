"""Card de sessao parada: a sessao terminou o turno precisando do dono (GATE-20261223-08).

O Stop publica e termina, porque nao pode esperar a resposta. Quem responde (botao do chat ou Mini App)
resolve o card uma vez, e a resposta chega a sessao pelo inbox assinado, como um pedido do dono.
"""
from __future__ import annotations

import json
import os
import re
from typing import Callable, Optional, Tuple

from .i18n import tr
from .miniapp import decision_inbox

KIND = "session_stopped"
OPTIONS = ("continue", "stop")
TTL_S = 24 * 3600.0
MAX_TEXT = 4000
TAIL_BYTES = 262144
CALLBACK = re.compile(r"z:([cs]):([A-Za-z0-9_-]{16,40})")
# Encerramento de cortesia: nao segura trabalho nenhum.
_CORTESIA = re.compile(r"pr[oó]xim[oa]s? passos?|posso considerar|algo mais|mais alguma coisa|anything else|"
                       r"next steps?", re.IGNORECASE)


def final_question(text: object) -> str:
    """A pergunta que encerra a mensagem do agente, ou vazio."""
    linhas = [l.strip(" *_`>#\t") for l in str(text or "").strip().splitlines() if l.strip()]
    ultima = linhas[-1] if linhas else ""
    if not ultima.endswith("?") or _CORTESIA.search(ultima):
        return ""
    return ultima[-600:]


def last_message(payload: dict) -> str:
    """Ultima fala do agente: vem no payload do Stop; versoes antigas so a deixam no transcript."""
    direto = payload.get("last_assistant_message")
    if isinstance(direto, str) and direto.strip():
        return direto
    try:
        with open(str(payload.get("transcript_path") or ""), "rb") as leitor:
            leitor.seek(0, os.SEEK_END)
            leitor.seek(max(0, leitor.tell() - TAIL_BYTES))
            linhas = leitor.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for linha in reversed(linhas):
        try:
            dados = json.loads(linha)
        except ValueError:
            continue  # primeira linha cortada pelo recuo
        if not isinstance(dados, dict) or dados.get("type") != "assistant":
            continue
        blocos = (dados.get("message") or {}).get("content")
        texto = "\n".join(str(b.get("text") or "") for b in blocos or [] if isinstance(b, dict)
                          and b.get("type") == "text")
        if texto.strip():
            return texto
    return ""


def _keyboard(card_id: str) -> dict:
    linhas = [[{"text": tr("▶ Continuar", "▶ Continue"), "callback_data": f"z:c:{card_id}"},
               {"text": tr("⏹ Parar", "⏹ Stop"), "callback_data": f"z:s:{card_id}"}]]
    try:
        from .miniapp.deeplink import web_app_row
        linha = web_app_row(KIND, flow="notify", card_id=card_id)
        if linha:
            linhas.append(linha)
    except Exception:
        pass
    return {"inline_keyboard": linhas}


def open_card(session_id: str) -> str:
    """Card de sessao parada ainda aberto desta sessao, ou vazio."""
    return next((c["id"] for c in decision_inbox.list_open()
                 if c.get("kind") == KIND and c.get("sessionId") == session_id), "")


def close_for(session_id: str) -> None:
    """O dono respondeu no terminal: o card nao espera mais nada."""
    aberto = open_card(session_id)
    if aberto:
        decision_inbox.close(aberto)


def publish(session_id: str, reason: str, *, cwd: str = "", text: str = "", pending=(),
            notifier: Optional[Callable] = None) -> str:
    """Abre o card e avisa. Devolve o id; com o mesmo pedido ja aberto, vazio."""
    from .redaction import redact_value
    motivo = redact_value(str(reason))[:600]
    aberto = open_card(session_id)
    if aberto:
        if ((decision_inbox.read(aberto) or {}).get("payload") or {}).get("reason") == motivo:
            return ""
        decision_inbox.close(aberto)  # parou por outro motivo: vale o novo
    projeto = os.path.basename(str(cwd).rstrip("/\\"))
    card = decision_inbox.post_card(KIND, {"reason": motivo, "project": projeto,
                                           "pending": [redact_value(str(p))[:200] for p in list(pending)[:10]]},
                                    list(OPTIONS), TTL_S, session_id=session_id)
    aviso = text or tr("⏸ Sessão parada esperando você{projeto}\n\n{motivo}",
                       "⏸ Session stopped, waiting for you{projeto}\n\n{motivo}",
                       projeto=f" · {projeto}" if projeto else "", motivo=motivo)
    enviar = notifier or _default_notifier
    # Falha de envio nao desfaz o card: a Mini App ainda o mostra.
    enviar(aviso, event="completion", critical=True, reply_markup=_keyboard(card.id))
    return card.id


def _default_notifier(text: str, **opcoes) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(text, **opcoes)


def resolve(card_id: str, value: str, *, text: str = "", actor: str = "") -> Tuple[bool, str]:
    """Resposta do dono. `(True, "continued"|"stopped")` ou `(False, motivo)`; vale uma vez so."""
    from . import session_inbox, session_registry
    dados = decision_inbox.read(card_id)
    if dados is None or dados.get("kind") != KIND:
        return False, "no_card"
    if dados.get("state") != decision_inbox.OPEN:
        return False, "not_open"
    if value not in OPTIONS or not isinstance(text, str) or len(text) > MAX_TEXT:
        return False, "bad_answer"
    sessao = str(dados.get("session_id") or "")
    if value == "continue":
        viva = session_registry.find(sessao)
        if viva is None:
            return False, "no_session"
        if viva.status == "busy":
            decision_inbox.close(card_id)
            return False, "not_open"
    if not decision_inbox.answer(card_id, {"value": value, "text": text}, actor):
        return False, "not_open"
    decision_inbox.take(card_id)
    if value == "stop":
        return True, "stopped"
    try:
        from .manifest_bootstrap import resume
        resume(sessao)
    except Exception:
        pass  # sem isto a sessao segue igual; so deixa de ser cobrada pela lista
    try:
        session_inbox.post(sessao, "play", text.strip() or "continue")
    except (session_inbox.InboxError, OSError) as erro:
        # Nada foi entregue: reabre o pedido, para o dono poder tentar de novo.
        decision_inbox.post_card(KIND, dados.get("payload") or {}, list(OPTIONS), TTL_S, session_id=sessao)
        return False, getattr(erro, "code", "write_failed")
    return True, "continued"


def answer_callback(query: dict, chat_id: str, transport: Callable) -> bool:
    """Clique no chat. True quando o botao era deste card."""
    achado = CALLBACK.fullmatch(str(query.get("data") or ""))
    remetente = query.get("from") if isinstance(query.get("from"), dict) else {}
    if not achado or str(remetente.get("id") or "") != str(chat_id):
        return False
    ok, codigo = resolve(achado.group(2), "continue" if achado.group(1) == "c" else "stop", actor=str(chat_id))
    frases = {
        "continued": tr("▶ Enviado. A sessão continua em instantes.", "▶ Sent. The session continues in a moment."),
        "stopped": tr("⏹ Certo, a sessão fica parada.", "⏹ Done, the session stays stopped."),
        "no_session": tr("Essa sessão já foi fechada no computador.", "That session was closed on the computer."),
        "no_card": tr("Este pedido já venceu.", "This request has expired."),
        "not_open": tr("Este pedido já foi resolvido.", "This request was already resolved."),
    }
    texto = frases.get(codigo) or tr("Não consegui entregar a resposta à sessão ({c}).",
                                     "Could not deliver the answer to the session ({c}).", c=codigo)
    transport("answerCallbackQuery", {"callback_query_id": query.get("id"), "text": texto,
                                      "show_alert": not ok}, 10)
    mensagem = query.get("message") if isinstance(query.get("message"), dict) else {}
    if mensagem.get("message_id"):
        transport("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": mensagem["message_id"],
                                             "reply_markup": {"inline_keyboard": []}}, 10)
    return True
