"""Pedidos entre sessões vinculadas: estado, prazo, resposta (GATE-20261223-24).

Cada lado guarda a sua cópia do pedido, assinada, em `request/<sid>/<id>`: `dir: out` em quem pediu,
`dir: in` em quem recebeu. Estados: open, answered, expired, failed. O mod escreve quando a sessão
usa as ferramentas; este módulo trata o que chega de outro computador e o que os ganchos leem.
"""
from __future__ import annotations

import re
import time
from typing import List, Optional

from . import link_state, session_inbox
from .i18n import tr
from .session_links import MAX_PROTOCOL_TEXT, all_links, load

MAX_HOPS = 6
MAX_TTL_S = 24 * 3600
MAX_OPEN = 10
_ID = re.compile(r"q[0-9a-f]{16}")


def _ms(now: Optional[float]) -> int:
    return int((time.time() if now is None else now) * 1000)


def fence(text: str) -> str:
    """Texto do par como dado: sem `<`, ele não consegue fechar a delimitação."""
    return "<peer_data>\n" + str(text).replace("<", "&lt;") + "\n</peer_data>"


def _current(name: str, agora: int) -> Optional[dict]:
    pedido = link_state.read_doc("request", name)
    if pedido and pedido.get("state") == "open" and int(pedido.get("deadline") or 0) <= agora:
        pedido = {**pedido, "state": "expired", "updated": int(pedido.get("deadline") or 0)}
        link_state.write_doc("request", name, pedido)
    return pedido


def _open(session_id: str, direcao: str, now: Optional[float]) -> List[dict]:
    agora = _ms(now)
    pedidos = [_current(n, agora) for n in link_state.doc_names("request", session_id)]
    return [p for p in pedidos if p and p.get("dir") == direcao and p.get("state") == "open"]


def open_incoming(session_id: str, *, now: Optional[float] = None) -> List[dict]:
    return _open(session_id, "in", now)


def waiting_on_peer(session_id: str, *, now: Optional[float] = None) -> List[dict]:
    """Pedidos desta sessão que um par ainda pode responder: a sessão não terminou, está à espera."""
    ativos = {l["id"] for l in all_links() if l.get("active")}
    return [p for p in _open(session_id, "out", now) if p.get("link") in ativos]


def incoming_hold_until(session_id: str, *, now: Optional[float] = None) -> float:
    """Até quando os pedidos recebidos seguram a marca, em ms: infinito com algum aberto ou ilegível.

    Fechado ou vencido segura até o instante em que fechou: o fim do pedido não apaga a marca.
    """
    agora, limite = _ms(now), 0.0
    for nome in link_state.doc_names("request", session_id):
        pedido = _current(nome, agora)
        if pedido is None or (pedido.get("dir") == "in" and pedido.get("state") == "open"):
            return float("inf")
        if pedido.get("dir") == "in":
            limite = max(limite, float(pedido.get("updated") or 0))
    return limite


# ─── o que chega de outro computador (já autenticado por `session_links`) ───────

def _bad(code: str = "bad_request") -> dict:
    return {"ok": False, "code": code}


def _is_int(valor: object, minimo: int, maximo: int) -> bool:
    return type(valor) is int and minimo <= valor <= maximo


def _is_text(valor: object) -> bool:
    return isinstance(valor, str) and bool(valor.strip()) and len(valor) <= MAX_PROTOCOL_TEXT


def deliver(link: dict, text: str) -> dict:
    """Entrega à sessão local e devolve a resposta para o par."""
    try:
        session_inbox.post(link["local_sid"], "link", text,
                           extra={"from": str(link.get("peer_name") or "")[:80], "link": link["id"]})
    except session_inbox.InboxError as erro:
        return _bad("too_large" if erro.code == "text_too_long" else erro.code)
    link_state.add_turn(link["local_sid"])
    return {"ok": True}


def _receive_request(link: dict, dados: dict) -> dict:
    if not (_ID.fullmatch(str(dados.get("id"))) and _is_text(dados.get("text"))
            and _is_int(dados.get("ttl"), 1, MAX_TTL_S) and _is_int(dados.get("hops"), 1, 10 ** 6)):
        return _bad()
    if dados["hops"] > MAX_HOPS:
        return _bad("hops")
    sid, agora = link["local_sid"], _ms(None)
    nome = f"{sid}/{dados['id']}"
    if link_state.doc_path("request", nome).exists():
        return _bad("duplicate")
    if len(open_incoming(sid)) >= MAX_OPEN:
        return _bad("too_many")
    link_state.write_doc("request", nome, {
        "id": dados["id"], "link": link["id"], "dir": "in", "sid": sid, "peer": link["peer_sid"],
        "text": dados["text"], "created": agora, "deadline": agora + dados["ttl"] * 1000,
        "hops": dados["hops"], "state": "open", "updated": agora})
    entrega = deliver(link, tr("Pedido {id}, prazo de {min} min. Responda com link_reply e request={id}.",
                               "Request {id}, due in {min} min. Answer with link_reply and request={id}.",
                               id=dados["id"], min=max(1, dados["ttl"] // 60)) + "\n" + fence(dados["text"]))
    if not entrega["ok"]:
        link_state.drop_doc("request", nome)
    return entrega


def _receive_reply(link: dict, dados: dict) -> dict:
    if not (_ID.fullmatch(str(dados.get("id"))) and _is_text(dados.get("text"))):
        return _bad()
    nome = f"{link['local_sid']}/{dados['id']}"
    pedido = _current(nome, _ms(None))
    if not pedido or (pedido.get("dir"), pedido.get("state"), pedido.get("link")) != ("out", "open", link["id"]):
        return _bad("not_open")
    link_state.write_doc("request", nome, {**pedido, "state": "answered", "updated": _ms(None)})
    entrega = deliver(link, tr("Resposta ao pedido {id}.", "Answer to request {id}.", id=dados["id"])
                      + "\n" + fence(dados["text"]))
    if not entrega["ok"]:
        link_state.write_doc("request", nome, pedido)
    return entrega


def _receive_status(link: dict, dados: dict) -> dict:
    if not _is_text(dados.get("text")):
        return _bad()
    link_state.write_doc("status", f"{link['id']}/{link['peer_sid']}", {"text": dados["text"], "at": _ms(None)})
    return {"ok": True}


def receive(link: dict, kind: str, dados: dict) -> Optional[dict]:
    """Trata uma mensagem do protocolo. None quando o tipo não existe."""
    if kind == "role":
        from . import link_roles
        return link_roles.receive(link, dados)
    if kind == "status":
        return _receive_status(link, dados)
    if kind not in ("request", "reply", "file"):
        return None
    from .session_links import refusal
    recusa = refusal(link["local_sid"])
    if recusa:
        return _bad(recusa)
    if kind == "file":
        from . import link_files
        return link_files.receive(link, dados)
    return (_receive_request if kind == "request" else _receive_reply)(link, dados)


def link_or_error(link_id: str) -> dict:
    from .session_links import LinkError
    link = load(link_id)
    if link is None:
        raise LinkError("no_link", 404)
    return link
