"""`/sessions` e `/mode` no chat do bot: ver as sessões abertas, pausar, retomar e trocar o modo.

Existe para quando a Mini App não abre (túnel fora): sem isto, uma sessão pausada só voltava pelo
computador. Cada botão leva a sessão e a ação; o clique só vale se vier do dono.
"""
from __future__ import annotations

from typing import Callable, List, Tuple

from suite_core import session_commands as sc
from suite_core.i18n import tr

PREFIX = "g:"
_MAX = 10


def _button(texto: str, dado: str) -> dict:
    return {"text": texto, "callback_data": PREFIX + dado}


def _view() -> Tuple[str, List[list]]:
    abertas = sc.sessions()
    if not abertas:
        return tr("Nenhuma sessão aberta agora.", "No session is open right now."), []
    linhas, botoes = [tr("Sessões abertas:", "Open sessions:")], []
    for n, s in enumerate(abertas[:_MAX], 1):
        estado = " · " + tr("pausada", "paused") if s["paused"] else ""
        linhas.append(f"{n}. {s['project']} · {s['id'][:8]} · {sc.mode_label(s['mode'])}{estado}")
        botoes.append([
            _button(f"{n}. " + (tr("Retomar", "Resume") if s["paused"] else tr("Pausar", "Pause")),
                    ("r:" if s["paused"] else "p:") + s["id"]),
            _button(f"{n}. " + tr("Trocar modo", "Change mode"), "m:" + s["id"])])
    if len(abertas) > _MAX:
        linhas.append(tr("e mais {n}; veja todas na Mini App.", "and {n} more; see them all in the Mini App.",
                         n=len(abertas) - _MAX))
    return "\n".join(linhas), botoes


def _modes(session_id: str) -> Tuple[str, List[list]]:
    atual = next((s for s in sc.sessions() if s["id"] == session_id), None)
    if atual is None:
        raise sc.CommandError(sc.refusal("no_session"))
    botoes = [[_button(("✓ " if m == atual["mode"] else "") + sc.mode_label(m), f"s:{session_id}:{m}")] for m in sc.MODES]
    texto = tr("Modo de {p} · {id}. No Autônomo total, só o que é inegociável fica bloqueado.",
               "Mode of {p} · {id}. In Full autonomous, only the non-negotiable stays blocked.",
               p=atual["project"], id=session_id[:8])
    return texto, botoes + [[_button(tr("Voltar", "Back"), "l:")]]


def send(chat_id: str, transport: Callable) -> None:
    texto, botoes = _view()
    transport("sendMessage", {"chat_id": chat_id, "text": texto, "reply_markup": {"inline_keyboard": botoes}}, 20)


def _apply(dado: str) -> Tuple[str, Tuple[str, List[list]]]:
    acao, _, resto = dado.partition(":")
    sid, _, modo = resto.partition(":")
    if acao == "m":
        return "", _modes(sid)
    aviso = ""
    if acao == "p":
        sc.pause(sid)
        aviso = tr("Sessão pausada.", "Session paused.")
    elif acao == "r":
        aviso = tr("Sessão retomada e continuando.", "Session resumed and going on.") if sc.resume(sid) \
            else tr("Sessão retomada.", "Session resumed.")
    elif acao == "s":
        sc.set_mode(sid, modo)
        aviso = tr("Modo: {m}.", "Mode: {m}.", m=sc.mode_label(modo))
    return aviso, _view()


def answer_callback(consulta: dict, autorizado: str, transport: Callable) -> bool:
    remetente = consulta.get("from") if isinstance(consulta.get("from"), dict) else {}
    if not autorizado or str(remetente.get("id") or "") != autorizado:
        return False
    try:
        aviso, (texto, botoes) = _apply(str(consulta.get("data") or "")[len(PREFIX):])
    except sc.CommandError as erro:
        aviso, (texto, botoes) = str(erro), _view()
    transport("answerCallbackQuery", {"callback_query_id": consulta.get("id"), "text": aviso[:200]}, 10)
    mensagem = consulta.get("message") if isinstance(consulta.get("message"), dict) else {}
    if mensagem.get("message_id"):
        transport("editMessageText", {"chat_id": autorizado, "message_id": mensagem["message_id"], "text": texto,
                                      "reply_markup": {"inline_keyboard": botoes}}, 10)
    return True
