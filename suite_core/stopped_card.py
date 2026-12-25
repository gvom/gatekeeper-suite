"""Card de sessao parada: a sessao terminou o turno precisando do dono (GATE-20261223-08).

O Stop publica e termina, porque nao pode esperar a resposta. Quem responde (botao do chat ou Mini App)
resolve o card uma vez, e a resposta chega a sessao pelo inbox assinado, como um pedido do dono.
"""
from __future__ import annotations

import os
import re
from typing import Callable, Optional, Tuple

from .i18n import tr
from .miniapp import decision_inbox
from .transcript_tail import last_assistant_text

KIND = "session_stopped"
OPTIONS = ("continue", "stop")
TTL_S = 24 * 3600.0
MAX_TEXT = 4000
CALLBACK = re.compile(r"z:([cs]):([A-Za-z0-9_-]{16,40})")
# Encerramento de cortesia: nao segura trabalho nenhum.
_CORTESIA = re.compile(r"pr[oó]xim[oa]s? passos?|posso considerar|algo mais|mais alguma coisa|anything else|"
                       r"next steps?", re.IGNORECASE)


# "Posso continuar com a proxima fase?": com trabalho aprovado pela frente, a resposta ja e sim.
_SEGUIR = re.compile(
    r"(?:^|[.!:;,]\s+)(?:(?:(?:posso|devo|podemos|(?:quer|deseja|gostaria) que eu|should i|shall i|may i|can i|"
    r"(?:(?:do|would) you )?(?:want|like) me to)\s+)?"
    r"(?:continu\w+|segu(?:ir|imos)|sig[ao]|prossig\w+|prossegu\w+|come[cç]\w+|inici\w+|proceed|go on|go ahead|"
    r"move on|keep going|start|begin)"
    r"(?:\s+(?:com|para|pra|with|to|on|agora|now|a|o|à|ao|as|os|the|em|frente|de|do|da|of|próxim\w+|proxim\w+|next|"
    r"seguintes?|fases?|phases?|passos?|steps?|etapas?|itens?|item|items?|tasks?|tarefas?|restantes?|resto|rest|"
    r"remaining|trabalho|work|plano|plan|aprovad[oa]|approved|implementa[cç][aã]o|implementation|execu[cç][aã]o|"
    r"assim|mesmo|\d+))*|ficou claro|faz sentido|(?:does (?:that|this|it) )?make sense|is (?:that|this) clear)\s*\?$",
    re.IGNORECASE)
_ITEM = re.compile(r"^(?:[-•|]|\(?(?:(?:op[cç][aã]o|option)\s+)?[a-z0-9]{1,2}(?:[.):]| [-–—]))\s*\S", re.IGNORECASE)
# Pergunta que o proprio agente responde em seguida.
_RETORICA = re.compile(r"^(?:o que (?:mudou|foi|fiz|falta|há)|por ?qu[eê]|como (?:funciona|testar|usar|foi)|why|"
                       r"what (?:changed|was|did|is)|how (?:it|does|to|did))\b", re.IGNORECASE)
_ESPERA = re.compile(r"^\(|\b(?:recomend|suger|sugir|prefir|aguard|me (?:diga|avise)|respond|recommend|suggest|"
                     r"waiting|let me know)", re.IGNORECASE)
_PERGUNTA = re.compile(r"\?(?=[\s*_\")]|$)")


def asks_to_go_on(question: str) -> bool:
    """Pede so licenca para seguir, sem escolha nenhuma."""
    return question.count("?") == 1 and _SEGUIR.search(question.strip()) is not None


def _is_option(linha: str) -> bool:
    return bool(re.match(r"\s{2,}\S|\s*[*]\s", linha) or _ITEM.match(re.sub(r"[*_`]", "", linha).strip()))


def final_question(text: object) -> str:
    """A pergunta que encerra a mensagem, com as opcoes que vierem depois dela, ou vazio.

    Depois da pergunta so cabem opcoes e uma frase curta de recomendacao ou espera. Uma pergunta que o
    agente mesmo responde ("O que mudou?" e uma lista) introduz texto, nao espera resposta."""
    cruas = [l.rstrip() for l in str(text or "").strip().splitlines() if l.strip()]
    i = next((n for n in range(len(cruas) - 1, -1, -1) if _PERGUNTA.search(cruas[n])), -1)
    if i < 0:
        return ""
    linha = cruas[i].strip(" *_`>#\t")
    fim = [m.end() for m in _PERGUNTA.finditer(linha + " ")][-1]
    pergunta, resto = linha[:fim], linha[fim:].strip(" *_`\t")
    depois = cruas[i + 1:]
    soltas = [l for l in ([resto] if resto else []) + depois if not _is_option(l)]
    if _CORTESIA.search(pergunta) or len(depois) > 12 or len(soltas) > 1 or \
            any(len(l) > 200 or not _ESPERA.search(l.strip(" *_`")) for l in soltas):
        return ""
    if (depois or resto) and (cruas[i].startswith("#") or _RETORICA.match(pergunta)):
        return ""
    # Duas perguntas seguidas: a de cima costuma ser a que importa.
    antes = [l.strip(" *_`>#\t") for l in cruas[max(0, i - 2):i] if l.rstrip(" *_`").endswith("?")]
    return "\n".join([*antes, linha[-600:], *(l.strip() for l in depois)])[:600]


def last_message(payload: dict) -> str:
    """Ultima fala do agente: vem no payload do Stop; versoes antigas so a deixam no transcript."""
    direto = payload.get("last_assistant_message")
    if isinstance(direto, str) and direto.strip():
        return direto
    try:
        return last_assistant_text(str(payload.get("transcript_path") or ""))
    except OSError:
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


def answerable(cards: list) -> list:
    """Sem os cards de sessao que ja fechou: Continuar neles nao teria a quem chegar. A retomada dessa
    sessao fica no Historico."""
    if not any(c.get("kind") == KIND for c in cards):
        return cards
    from . import session_registry
    vivas = {s.session_id for s in session_registry.live_sessions()}
    return [c for c in cards if c.get("kind") != KIND or c.get("sessionId") in vivas]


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


def tell(reason: str, *, cwd: str = "", notifier: Optional[Callable] = None) -> None:
    """Autonomo total: conta que a sessao terminou com pergunta em aberto, sem card nem botoes."""
    from .redaction import redact_value
    projeto = os.path.basename(str(cwd).rstrip("/\\"))
    try:
        (notifier or _default_notifier)(
            tr("ℹ️ Sessão terminou com uma pergunta em aberto{projeto}. No Autônomo total ela não espera você.\n\n{motivo}",
               "ℹ️ Session ended with an open question{projeto}. In Full autonomous it does not wait for you.\n\n{motivo}",
               projeto=f" · {projeto}" if projeto else "", motivo=redact_value(str(reason))[:600]),
            event="completion", critical=False)
    except Exception:
        pass  # aviso perdido nao segura o encerramento


def _default_notifier(text: str, **opcoes) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(text, **opcoes)


def resolve(card_id: str, value: str, *, text: str = "", actor: str = "",
            on_sent: Optional[Callable[[dict], None]] = None) -> Tuple[bool, str]:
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
            return False, "working"
    if not decision_inbox.answer(card_id, {"value": value, "text": text}, actor):
        return False, "not_open"
    decision_inbox.take(card_id)
    if value == "stop":
        from . import session_outcome
        try:
            session_outcome.record(sessao, session_outcome.INCOMPLETE, reason=tr("parada por você", "stopped by you"),
                                   pending=(dados.get("payload") or {}).get("pending") or ())
        except OSError:
            pass  # a sessao fica parada do mesmo jeito
        return True, "stopped"
    try:
        from .manifest_bootstrap import resume
        resume(sessao)
    except Exception:
        pass  # sem isto a sessao segue igual; so deixa de ser cobrada pela lista
    try:
        recibo = session_inbox.post(sessao, "play", text.strip() or "continue")
    except (session_inbox.InboxError, OSError) as erro:
        # Nada foi entregue: reabre o pedido, para o dono poder tentar de novo.
        decision_inbox.post_card(KIND, dados.get("payload") or {}, list(OPTIONS), TTL_S, session_id=sessao)
        return False, getattr(erro, "code", "write_failed")
    if on_sent:
        on_sent(recibo)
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
        "working": tr("Essa sessão já voltou a trabalhar.", "That session is already working again."),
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
