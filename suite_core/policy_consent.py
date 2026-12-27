"""Aval do dono para a política do projeto (GATE-20261227-02, ADR-0001).

A política viaja com o repositório, então quem a escreveu pode não ser o dono do computador. Ela
restringe sempre; só afrouxa com o aval dele, que vale para aquele arquivo e aquele conteúdo.

Telegram e Mini App conferem a conta do dono, e o aval dado neles fica até o arquivo mudar. O dado no
chat vale só naquela sessão: agente e dono usam a mesma conta do computador, então um comando digitado
pode ser forjado, e assim ele não dá nada além do que `gk auto on` já dá.

A resposta fica num documento assinado (`link_state`), dentro da pasta que a trava já protege. Nenhum
comando da CLI o grava.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, Optional, Tuple

from . import link_state
from .i18n import tr

KIND = "policy"
ASKED, ALLOW, DENY, SESSION = "asked", "allow", "deny", "session"
OPTIONS = (ALLOW, DENY)
TTL_S = 7 * 24 * 3600.0
NOTIFY_WAIT_S = 4.0
CALLBACK = re.compile(r"y:([ad]):([A-Za-z0-9_-]{16,40})|y:r:([0-9a-f]{32})")


def _name(path) -> str:
    # Sem seguir link: um repositório que aponta para um arquivo já avalizado não herda o aval.
    return hashlib.sha256(os.path.normcase(os.path.abspath(str(path))).encode("utf-8", "replace")).hexdigest()[:32]


def _session_name(path, session_id: str) -> str:
    return _name(path) + "/" + hashlib.sha256(session_id.encode("utf-8", "replace")).hexdigest()[:32]


def loosens(policy) -> bool:
    return policy is not None and (policy.autonomous is True or policy.floor == "open")


def state(policy, session_id: str = "") -> str:
    """Resposta para o conteúdo de agora: `asked`, `allow`, `session` (só nesta), `deny` ou vazio."""
    if not policy.digest:
        return ""

    def answer(name: str) -> str:
        doc = link_state.read_doc(KIND, name) or {}
        vencido = doc.get("answer") == ASKED and time.time() - float(doc.get("ts") or 0) > TTL_S
        return "" if vencido or doc.get("digest") != policy.digest else str(doc.get("answer") or "")
    geral = answer(_name(policy.path))
    if geral != ALLOW and session_id and answer(_session_name(policy.path, session_id)) == ALLOW:
        return SESSION
    return geral


def asks(policy) -> str:
    """O que o arquivo pede, sem depender da sessão: `total`, `auto`, `auto_any` (piso livre) ou `floor`."""
    if policy.autonomous is not True:
        return "floor"
    return "total" if policy.floor == "open" else "auto" if policy.floor else "auto_any"


def in_force(policy, session_id: str = ""):
    """A política como ela vale nesta sessão: sem o aval, sai só o que afrouxa."""
    if not loosens(policy) or state(policy, session_id) in (ALLOW, SESSION):
        return policy
    return replace(policy, autonomous=None if policy.autonomous else policy.autonomous,
                   floor=None if policy.floor == "open" else policy.floor)


def _record(policy, answer: str, session_id: str = "") -> None:
    from .session_auto import sign
    sign("", create=True)  # instalação nova: a chave pode ainda não existir
    link_state.write_doc(KIND, _session_name(policy.path, session_id) if session_id else _name(policy.path), {
        "path": str(policy.path), "digest": policy.digest, "answer": answer, "ts": time.time()})


def _end_sessions(name: str) -> None:
    """Recusar ou retirar vale também para as sessões com aval dado no chat."""
    for sessao in link_state.doc_names(KIND, name):
        link_state.drop_doc(KIND, sessao)


def _close_cards(path) -> None:
    """A resposta veio por um lugar: o pedido some dos outros."""
    from .miniapp import decision_inbox
    for card in decision_inbox.list_open():
        if card.get("kind") == KIND:
            dados = decision_inbox.read(card["id"]) or {}
            if (dados.get("payload") or {}).get("path") == str(path):
                decision_inbox.close(card["id"])


def _wants(policy) -> str:
    return {
        "total": tr("ligar o Autônomo total nas sessões abertas nele",
                    "turn on Full autonomous in sessions opened in it"),
        "auto": tr("ligar o Autônomo nas sessões abertas nele", "turn on Autonomous in sessions opened in it"),
        "auto_any": tr("ligar o Autônomo nas sessões abertas nele, ou o Autônomo total onde esse for o piso",
                       "turn on Autonomous in sessions opened in it, or Full autonomous where that is the floor"),
        "floor": tr("passar as sessões em Autônomo para o Autônomo total",
                    "move sessions in Autonomous to Full autonomous"),
    }[asks(policy)]


def _keyboard(card_id: str) -> dict:
    linhas = [[{"text": tr("Permitir", "Allow"), "callback_data": f"y:a:{card_id}"},
               {"text": tr("Recusar", "Refuse"), "callback_data": f"y:d:{card_id}"}]]
    from .miniapp.deeplink import web_app_row
    linha = web_app_row(KIND, flow="notify", card_id=card_id)
    return {"inline_keyboard": linhas + ([linha] if linha else [])}


def _default_notifier(text: str, **opcoes) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(text, **opcoes)


def to_ask(session_id: str, cwd: str):
    """A política à espera de um pedido de aval, ou None quando não há o que pedir."""
    from . import session_mode
    return next((p for p in session_mode.loosened(session_id, cwd) if not state(p, session_id)), None)


def target(session_id: str, cwd: str, answer: str = ""):
    """A política de que se fala nesta sessão, entre as que afrouxam: para `allow`, a que ainda não tem
    aval; para `deny`, a que tem; sem uma assim, a mais próxima. None quando nenhuma afrouxa."""
    from .project_policy import load_project_policies
    soltas = [p for p in load_project_policies(cwd) if loosens(p)]
    if answer:
        dado = [state(p, session_id) in (ALLOW, SESSION) for p in soltas]
        return next((p for p, d in zip(soltas, dado) if d == (answer == DENY)), soltas[0] if soltas else None)
    return soltas[0] if soltas else None


def ask(session_id: str, cwd: str, *, notifier: Optional[Callable] = None) -> str:
    """Pede o aval uma vez por conteúdo e devolve o aviso para o terminal; vazio sem nada a pedir.

    Não espera resposta. Só pede quando a política deixaria esta sessão mais solta do que ela está.
    """
    from .miniapp import decision_inbox
    politica = to_ask(session_id, cwd)
    if politica is None:
        return ""
    _close_cards(politica.path)  # pedido do conteúdo anterior
    projeto = politica.path.parent.name
    card = decision_inbox.post_card(KIND, {
        "path": str(politica.path), "digest": politica.digest, "project": projeto, "asks": asks(politica),
    }, list(OPTIONS), TTL_S, session_id=session_id)
    _record(politica, ASKED)  # só depois do cartão: se ele falhar, pede de novo na próxima mensagem
    pedido = tr("O projeto {p} pede para {m}. Sem o seu aval, vale o modo de cada sessão.\n{a}",
                "The project {p} asks to {m}. Without your consent, each session keeps its own mode.\n{a}",
                p=projeto, m=_wants(politica), a=politica.path)

    def enviar() -> None:
        try:
            (notifier or _default_notifier)("🔐 " + pedido, event="completion", critical=True,
                                            reply_markup=_keyboard(card.id))
        except Exception:
            pass  # sem o aviso, o pedido segue no terminal e na Mini App
    # O gancho do prompt tem prazo curto: rede lenta não pode segurar a sessão.
    envio = threading.Thread(target=enviar, daemon=True)
    envio.start()
    envio.join(NOTIFY_WAIT_S)
    return "Gatekeeper: " + pedido + "\n" + tr(
        "Só nesta sessão, digite: gk policy allow. Para valer sempre, responda no Telegram ou na Mini App. "
        "Para recusar: gk policy deny",
        "For this session only, type: gk policy allow. To keep it, answer on Telegram or in the Mini App. "
        "To refuse: gk policy deny")


def decide(policy, answer: str) -> None:
    """Grava a resposta que vale até o arquivo mudar e encerra o pedido aberto."""
    if answer not in OPTIONS:
        raise ValueError("bad_answer")
    _record(policy, answer)
    if answer == DENY:
        _end_sessions(_name(policy.path))
    _close_cards(policy.path)


def resolve_card(card_id: str, value: str) -> Tuple[bool, str]:
    """Resposta pelo cartão. `(True, "allowed"|"denied")` ou `(False, motivo)`; vale uma vez."""
    from .miniapp import decision_inbox
    from .project_policy import read_policy
    dados = decision_inbox.read(card_id)
    if dados is None or dados.get("kind") != KIND:
        return False, "no_card"
    if value not in OPTIONS:
        return False, "bad_answer"
    if dados.get("state") != decision_inbox.OPEN:
        return False, "not_open"
    pedido = dados.get("payload") or {}
    politica = read_policy(Path(str(pedido.get("path") or "")))
    if politica.digest != pedido.get("digest"):
        decision_inbox.close(card_id)
        return False, "changed"  # o aval valeria para um texto que o dono não viu
    if decision_inbox.expired(dados):
        return False, "no_card"
    try:
        decide(politica, value)  # fecha o cartão só depois de gravar
    except (OSError, link_state.BadDoc):
        return False, "write_failed"
    return True, "allowed" if value == ALLOW else "denied"


def revoke(name: str) -> bool:
    """Retira o aval pelo nome do documento. Conta como recusa: não pergunta até o arquivo mudar."""
    doc = link_state.read_doc(KIND, name)
    if not doc or doc.get("answer") != ALLOW:
        return False  # botão antigo: o pedido de agora é outro
    link_state.write_doc(KIND, name, {**doc, "answer": DENY, "ts": time.time()})
    _end_sessions(name)
    return True


def chat(session_id: str, cwd: str, sub: str) -> str:
    """`gk policy [allow|deny]` digitado pelo dono."""
    sub = {"permitir": ALLOW, "recusar": DENY, "retirar": DENY, "off": DENY}.get(sub.lower(), sub.lower())
    politica = target(session_id, cwd, sub if sub in OPTIONS else "")
    if politica is None:
        return tr("[POLÍTICA] Nada para dar aval: a política deste projeto não afrouxa o modo da sessão.",
                  "[POLICY] Nothing to consent to: this project's policy does not loosen the session mode.")
    atual = state(politica, session_id)
    if sub == DENY:
        decide(politica, DENY)
        return tr("[POLÍTICA] Sem aval. Vale o modo de cada sessão, e só pergunto de novo se o arquivo mudar.",
                  "[POLICY] No consent. Each session keeps its own mode, and I only ask again if the file changes.")
    pede = _wants(politica)
    if sub == ALLOW:
        if atual:
            if atual != ALLOW:
                _record(politica, ALLOW, session_id)
            return tr("[POLÍTICA] Aval dado só nesta sessão, até o arquivo mudar. Para valer sempre, responda no "
                      "Telegram ou na Mini App. Para retirar: gk policy deny",
                      "[POLICY] Consent given for this session only, until the file changes. To keep it, answer on "
                      "Telegram or in the Mini App. To withdraw: gk policy deny") if atual != ALLOW else tr(
                      "[POLÍTICA] O aval permanente já foi dado. Para retirar: gk policy deny",
                      "[POLICY] Lasting consent was already given. To withdraw: gk policy deny")
        _record(politica, ASKED)  # primeiro o dono vê o que o arquivo pede
        return tr("[POLÍTICA] {a} pede: {m}. Se concorda, repita: gk policy allow",
                  "[POLICY] {a} asks for: {m}. If you agree, repeat: gk policy allow", a=politica.path, m=pede)
    situacao = {ALLOW: tr("com o seu aval", "with your consent"),
                SESSION: tr("com o seu aval só nesta sessão", "with your consent in this session only"), DENY: tr("sem aval", "without consent"),
                }.get(atual, tr("esperando o seu aval", "waiting for your consent"))
    return tr("[POLÍTICA] {a} pede: {m} ({s}). Use: gk policy allow | gk policy deny",
              "[POLICY] {a} asks for: {m} ({s}). Use: gk policy allow | gk policy deny",
              a=politica.path, m=pede, s=situacao)


def answer_callback(query: dict, chat_id: str, transport: Callable) -> bool:
    """Clique no chat. True quando o botão era deste pedido."""
    achado = CALLBACK.fullmatch(str(query.get("data") or ""))
    remetente = query.get("from") if isinstance(query.get("from"), dict) else {}
    if not achado or str(remetente.get("id") or "") != str(chat_id):
        return False
    letra, card_id, nome = achado.groups()
    teclado: list = []
    if nome:
        ok = revoke(nome)
        codigo = "denied" if ok else "no_card"
    else:
        from .miniapp import decision_inbox
        pedido = (decision_inbox.read(card_id) or {}).get("payload") or {}
        ok, codigo = resolve_card(card_id, ALLOW if letra == "a" else DENY)
        if codigo == "allowed":
            teclado = [[{"text": tr("Retirar aval", "Withdraw consent"),
                         "callback_data": f"y:r:{_name(pedido.get('path'))}"}]]
    frases = {
        "allowed": tr("Aval dado, até o arquivo mudar.", "Consent given, until the file changes."),
        "denied": tr("Sem aval. Vale o modo de cada sessão.", "No consent. Each session keeps its own mode."),
        "changed": tr("O arquivo mudou depois deste pedido. Peço de novo na próxima mensagem da sessão.",
                      "The file changed after this request. I will ask again on the session's next message."),
        "no_card": tr("Este pedido já venceu.", "This request has expired."),
        "not_open": tr("Este pedido já foi resolvido.", "This request was already resolved."),
    }
    transport("answerCallbackQuery", {
        "callback_query_id": query.get("id"), "show_alert": not ok,
        "text": frases.get(codigo) or tr("Não consegui gravar a resposta. Tente de novo pela Mini App.",
                                         "Could not save the answer. Try again in the Mini App.")}, 10)
    mensagem = query.get("message") if isinstance(query.get("message"), dict) else {}
    if mensagem.get("message_id"):
        transport("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": mensagem["message_id"],
                                             "reply_markup": {"inline_keyboard": teclado}}, 10)
    return True
