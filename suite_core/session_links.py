"""Links entre sessões (Rodada 10, Fase 8).

Um link liga duas sessões nos dois sentidos. A sessão envia pela ferramenta `link_send` do mod
`gatekeeper-session`, e a outra recebe como mensagem com envelope ("não é pedido do dono").

* Mesma máquina (`kind: local`): o mod entrega pela mensageria nativa (`$.session.send`).
* Máquinas diferentes (`kind: remote`): o mod faz POST no relay da API do outro host, pelo túnel,
  assinado com o segredo do link; o host de destino grava no inbox assinado da sessão (Fase 6).
  O pareamento usa um convite de uso único com validade de 10 min.

Os arquivos ficam em `<config>/gatekeeper-suite/links/` (guard_state). O formato do MAC do relay é
compartilhado com `mods/gatekeeper-session/hooks/register.mjs`:
    HMAC-SHA256(secret, "relay-v1|<id>|<ts>|<nonce>|<from_sid>|<text>")
Pedidos (`/v1/relay/protocol`) e anexos (`/v1/relay/file`) assinam também o tipo:
    HMAC-SHA256(secret, "relay-v2|<kind>|<id>|<ts>|<nonce>|<from_sid>|<payload>")
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path
from typing import List, Optional

from .paths import atomic_write_json, suite_dir

INVITE_TTL_S = 600.0
MAX_TEXT = 8192
MAX_PROTOCOL_TEXT = 4096
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")


class LinkError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def links_dir() -> Path:
    return suite_dir() / "links"


def _valid_id(valor: object) -> bool:
    return isinstance(valor, str) and valor not in (".", "..") and bool(_ID_RE.match(valor))


def _path(link_id: str) -> Path:
    if not _valid_id(link_id):
        raise LinkError("bad_link")
    return links_dir() / f"{link_id}.json"


def load(link_id: str) -> Optional[dict]:
    try:
        dados = json.loads(_path(link_id).read_text(encoding="utf-8"))
    except (OSError, ValueError, LinkError):
        return None
    return dados if isinstance(dados, dict) else None


def save(link: dict) -> None:
    links_dir().mkdir(parents=True, exist_ok=True)
    atomic_write_json(_path(link["id"]), link, mode=0o600)


def all_links() -> List[dict]:
    pasta = links_dir()
    if not pasta.is_dir():
        return []
    saida = []
    for arquivo in sorted(pasta.glob("*.json")):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(dados, dict) and dados.get("id"):
            saida.append(dados)
    return saida


def sessions_of(link: dict) -> List[str]:
    if link.get("kind") == "local":
        return [str(link.get("a") or ""), str(link.get("b") or "")]
    return [str(link.get("local_sid") or "")]


def public_view(link: dict) -> dict:
    """O que a Mini App pode ver: nunca o segredo."""
    return {k: v for k, v in link.items() if k != "secret"}


def create_local(sid_a: str, sid_b: str, *, clock=time.time) -> dict:
    if not (_valid_id(sid_a) and _valid_id(sid_b)) or sid_a == sid_b:
        raise LinkError("bad_sessions")
    for link in all_links():
        if link.get("active") and link.get("kind") == "local" \
                and {link.get("a"), link.get("b")} == {sid_a, sid_b}:
            return link
    link = {"id": "l" + secrets.token_hex(6), "kind": "local", "a": sid_a, "b": sid_b,
            "active": True, "created": clock()}
    save(link)
    return link


def close(link_id: str, *, clock=time.time) -> dict:
    link = load(link_id)
    if link is None:
        raise LinkError("no_link", 404)
    link["active"] = False
    link["closed"] = clock()
    save(link)
    return link


def relay_mac(secret: str, link_id: str, ts: int, nonce: str, from_sid: str, text: str) -> str:
    mensagem = "|".join(["relay-v1", link_id, str(ts), nonce, from_sid, text])
    return hmac.new(secret.encode("utf-8"), mensagem.encode("utf-8"), hashlib.sha256).hexdigest()


def protocol_mac(secret: str, kind: str, link_id: str, ts: int, nonce: str, from_sid: str,
                 payload: str) -> str:
    mensagem = "|".join(["relay-v2", kind, link_id, str(ts), nonce, from_sid, payload])
    return hmac.new(secret.encode("utf-8"), mensagem.encode("utf-8"), hashlib.sha256).hexdigest()


def close_mac(secret: str, link_id: str, ts: int, nonce: str) -> str:
    mensagem = "|".join(["relay-v1-close", link_id, str(ts), nonce])
    return hmac.new(secret.encode("utf-8"), mensagem.encode("utf-8"), hashlib.sha256).hexdigest()


# ─── convites (pareamento entre máquinas) ───────────────────────────────────────

def _invites_path() -> Path:
    return links_dir() / "invites.json"


def _load_invites(agora: float) -> dict:
    try:
        dados = json.loads(_invites_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dados = {}
    if not isinstance(dados, dict):
        return {}
    return {k: v for k, v in dados.items()
            if isinstance(v, dict) and float(v.get("exp") or 0) > agora}


def create_invite(sid: str, public_url: str, *, clock=time.time) -> str:
    """Código para colar na Mini App do outro host. Guarda só o hash do token."""
    if not _valid_id(sid):
        raise LinkError("bad_session")
    if not str(public_url or "").startswith("https://"):
        raise LinkError("no_public_url", 503)
    agora = clock()
    token = secrets.token_urlsafe(24)
    # Mesma trava do consumo: sem ela, este salvamento devolveria um convite já usado.
    lease = _invite_lease()
    if not lease.acquire(timeout=5.0):
        raise LinkError("busy", 503)
    try:
        convites = _load_invites(agora)
        convites[hashlib.sha256(token.encode()).hexdigest()] = {"sid": sid, "exp": agora + INVITE_TTL_S}
        atomic_write_json(_invites_path(), convites, mode=0o600)
    finally:
        lease.release()
    bruto = json.dumps({"u": public_url.rstrip("/"), "t": token}, separators=(",", ":"))
    return base64.urlsafe_b64encode(bruto.encode()).decode().rstrip("=")


def _invite_lease():
    from .locks import FileLease
    links_dir().mkdir(parents=True, exist_ok=True)
    return FileLease("link-invites", directory=links_dir(), stale_after=10.0)


def consume_invite(token: str, *, clock=time.time) -> Optional[str]:
    """sid de quem convidou, ou None. Uso único sob lease: dois accepts simultâneos com o mesmo
    token não criam dois links."""
    if not isinstance(token, str) or not token or len(token) > 128:
        return None
    lease = _invite_lease()
    if not lease.acquire(timeout=5.0):
        return None
    try:
        return _consume_invite_locked(token, clock)
    finally:
        lease.release()


def _consume_invite_locked(token: str, clock) -> Optional[str]:
    agora = clock()
    convites = _load_invites(agora)
    alvo = hashlib.sha256(token.encode()).hexdigest()
    achado = None
    for chave in list(convites):
        if hmac.compare_digest(chave, alvo):
            achado = convites.pop(chave)
    if achado is None:
        return None
    atomic_write_json(_invites_path(), convites, mode=0o600)
    return str(achado.get("sid") or "") or None


def decode_invite(code: str) -> dict:
    try:
        bruto = base64.urlsafe_b64decode(str(code).strip() + "=" * (-len(str(code).strip()) % 4))
        dados = json.loads(bruto.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LinkError("bad_invite")
    url, token = dados.get("u"), dados.get("t")
    if not (isinstance(url, str) and url.startswith("https://") and isinstance(token, str)):
        raise LinkError("bad_invite")
    return {"url": url.rstrip("/"), "token": token}


# ─── relay (entrada pelo túnel, fora do pipeline do dono) ───────────────────────

RELAY_WINDOW_S = 60.0
RELAY_PER_LINK_PER_MIN = 10
_NONCES_MAX = 2000
_nonces: dict = {}
_por_link: dict = {}


def _fresh_nonce(nonce: object, agora: float) -> bool:
    if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{16,64}", nonce):
        return False
    for chave in [k for k, t in _nonces.items() if agora - t > 2 * RELAY_WINDOW_S]:
        _nonces.pop(chave, None)
    if nonce in _nonces or len(_nonces) >= _NONCES_MAX:
        return False
    _nonces[nonce] = agora
    return True


def _within_window(ts: object, agora: float) -> bool:
    return isinstance(ts, int) and abs(agora - ts / 1000.0) <= RELAY_WINDOW_S


def _link_bucket(link_id: str, agora: float) -> bool:
    marcas = [t for t in _por_link.get(link_id, []) if agora - t < 60.0]
    if len(marcas) >= RELAY_PER_LINK_PER_MIN:
        _por_link[link_id] = marcas
        return False
    _por_link[link_id] = marcas + [agora]
    return True


def refusal(session_id: str) -> str:
    """Por que a sessão local não vai receber: `no_session`, `turn_limit`, ou '' se vai."""
    from . import link_state
    from .session_registry import find
    if find(session_id) is None:
        return "no_session"
    return "" if link_state.turns_left(session_id) else "turn_limit"


def relay_message(body: dict, *, clock=time.time, deliver=None) -> bool:
    """Mensagem de um host pareado. True só quando tudo confere e a entrega foi gravada.

    Autêntica, mas sem ninguém para receber: levanta `LinkError` com o motivo. Quem não assina
    continua sem saber se a sessão está aberta.
    """
    agora = clock()
    link = load(body.get("id")) if _valid_id(body.get("id")) else None
    if not link or link.get("kind") != "remote" or not link.get("active"):
        return False
    texto, origem = body.get("text"), body.get("from_sid")
    if not (isinstance(texto, str) and 0 < len(texto) <= MAX_TEXT and origem == link.get("peer_sid")):
        return False
    if not _within_window(body.get("ts"), agora):
        return False
    esperado = relay_mac(link["secret"], link["id"], body["ts"], str(body.get("nonce")), origem, texto)
    if not hmac.compare_digest(str(body.get("mac") or ""), esperado):
        return False
    if not _fresh_nonce(body.get("nonce"), agora) or not _link_bucket(link["id"], agora):
        return False
    if deliver is None:
        recusa = refusal(link["local_sid"])
        if recusa:
            raise LinkError(recusa, 200)
        from .link_state import add_turn
        from .session_inbox import post as deliver
        add_turn(link["local_sid"])
    deliver(link["local_sid"], "link", texto,
            extra={"from": str(link.get("peer_name") or "outra máquina")[:80], "link": link["id"]})
    return True


def relay_body_limit(path: str) -> int:
    """Maior corpo aceito na rota. Só o anexo passa do limite geral: 256 KB em base64."""
    return 360 * 1024 if path == "/v1/relay/file" else 16 * 1024


def relay_protocol(body: dict, *, files: bool = False, clock=time.time) -> Optional[dict]:
    """Pedido, resposta, estado, papel ou anexo de um host pareado. None se não for autêntico."""
    agora = clock()
    link = load(body.get("id")) if _valid_id(body.get("id")) else None
    if not link or link.get("kind") != "remote" or not link.get("active"):
        return None
    kind, payload = body.get("kind"), body.get("payload")
    if not (isinstance(kind, str) and isinstance(payload, str) and (kind == "file") == files
            and body.get("from_sid") == link.get("peer_sid") and _within_window(body.get("ts"), agora)):
        return None
    esperado = protocol_mac(link["secret"], kind, link["id"], body["ts"], str(body.get("nonce")),
                            link["peer_sid"], payload)
    if not hmac.compare_digest(str(body.get("mac") or ""), esperado):
        return None
    if not _fresh_nonce(body.get("nonce"), agora) or not _link_bucket(link["id"], agora):
        return None
    dados = json.loads(payload)
    from .link_protocol import receive
    return receive(link, kind, dados) if isinstance(dados, dict) else None


def relay_close(body: dict, *, clock=time.time) -> bool:
    agora = clock()
    link = load(body.get("id")) if _valid_id(body.get("id")) else None
    if not link or link.get("kind") != "remote" or not _within_window(body.get("ts"), agora):
        return False
    esperado = close_mac(link["secret"], link["id"], body["ts"], str(body.get("nonce")))
    if not hmac.compare_digest(str(body.get("mac") or ""), esperado):
        return False
    if not _fresh_nonce(body.get("nonce"), agora):
        return False
    close(link["id"], clock=clock)
    return True


def relay_accept(body: dict, *, clock=time.time) -> Optional[dict]:
    """O outro host aceitou um convite daqui. Devolve o que ele precisa guardar, ou None."""
    sid = consume_invite(body.get("t"), clock=clock)
    peer_sid, peer_url = body.get("sid"), body.get("url")
    if not sid or not _valid_id(peer_sid) or not (isinstance(peer_url, str)
                                                   and peer_url.startswith("https://")):
        return None
    link = {"id": "r" + secrets.token_hex(6), "kind": "remote", "local_sid": sid,
            "peer_sid": peer_sid, "peer_url": peer_url.rstrip("/"),
            "peer_name": str(body.get("name") or "")[:80], "secret": secrets.token_hex(32),
            "active": True, "created": clock()}
    save(link)
    try:
        from .session_registry import find
        viva = find(sid)
        nome = viva.name if viva else ""
    except Exception:
        nome = ""
    return {"id": link["id"], "secret": link["secret"], "sid": sid, "name": nome[:80]}


def _post_json(url: str, body: dict, timeout: float = 15.0) -> Optional[dict]:
    import urllib.request
    pedido = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            dados = json.loads(resposta.read(65536).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def post_protocol(link: dict, kind: str, payload: dict, *, post=None, clock=time.time) -> Optional[dict]:
    """Manda uma mensagem do protocolo ao host pareado, assinada com o segredo do vínculo."""
    ts, nonce, texto = int(clock() * 1000), secrets.token_hex(16), json.dumps(payload, ensure_ascii=False)
    return (post or _post_json)(link["peer_url"] + "/v1/relay/protocol", {
        "id": link["id"], "ts": ts, "nonce": nonce, "from_sid": link["local_sid"], "kind": kind,
        "payload": texto, "mac": protocol_mac(link["secret"], kind, link["id"], ts, nonce,
                                              link["local_sid"], texto)})


def accept_invite(code: str, local_sid: str, local_url: str, *, local_name: str = "",
                  post=_post_json, clock=time.time) -> dict:
    """Este host aceita o convite de outro: pede o link ao relay de lá e guarda o lado daqui."""
    convite = decode_invite(code)
    if not _valid_id(local_sid):
        raise LinkError("bad_session")
    if not str(local_url or "").startswith("https://"):
        raise LinkError("no_public_url", 503)
    resposta = post(convite["url"] + "/v1/relay/accept", {
        "t": convite["token"], "sid": local_sid, "url": local_url.rstrip("/"), "name": local_name})
    if not resposta or not resposta.get("ok") or not _valid_id(resposta.get("id")) \
            or not _valid_id(resposta.get("sid")) or not isinstance(resposta.get("secret"), str):
        raise LinkError("invite_refused", 409)
    link = {"id": resposta["id"], "kind": "remote", "local_sid": local_sid,
            "peer_sid": resposta["sid"], "peer_url": convite["url"],
            "peer_name": str(resposta.get("name") or "")[:80], "secret": resposta["secret"],
            "active": True, "created": clock()}
    save(link)
    return link


def close_remote(link_id: str, *, post=_post_json, clock=time.time) -> dict:
    """Fecha aqui e avisa o outro lado. O fechamento local vale mesmo se o aviso falhar."""
    link = close(link_id, clock=clock)
    if link.get("kind") == "remote":
        ts, nonce = int(clock() * 1000), secrets.token_hex(16)
        post(link["peer_url"] + "/v1/relay/close", {
            "id": link["id"], "ts": ts, "nonce": nonce,
            "mac": close_mac(link["secret"], link["id"], ts, nonce)})
    return link


def relay_dispatch(path: str, body: dict) -> tuple:
    """Entrada única do api_server. 404 uniforme para o que não é autêntico (não diz o que falhou);
    ao par autenticado, `{"ok": false, "code": ...}` diz por que ninguém recebeu."""
    try:
        if path.endswith("/accept"):
            resultado = relay_accept(body)
            return (200, {"ok": True, **resultado}) if resultado else (404, {})
        if path.endswith("/message"):
            return (200, {"ok": True}) if relay_message(body) else (404, {})
        if path.endswith("/close"):
            return (200, {"ok": True}) if relay_close(body) else (404, {})
        if path.endswith(("/protocol", "/file")):
            resultado = relay_protocol(body, files=path.endswith("/file"))
            return (200, resultado) if resultado else (404, {})
    except LinkError as erro:
        return (200, {"ok": False, "code": erro.code}) if erro.status == 200 else (404, {})
    except Exception:
        return 404, {}
    return 404, {}
