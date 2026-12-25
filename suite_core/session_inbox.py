"""Inbox assinado por sessão, lido pelo mod da suíte (Rodada 10, Fases 6 e 8).

A API da Mini App grava aqui um prompt do dono (`play`) ou uma mensagem de outra sessão
(`link`). O mod `gatekeeper-session`, que roda dentro do Claude Code, verifica e entrega. O
contrato com `mods/gatekeeper-session/hooks/register.mjs` é este:

* arquivo `<config>/gatekeeper-suite/inbox/<sid>/<nonce>.json`;
* `mac = HMAC-SHA256(chave, "inbox-v1|sid|ts|nonce|kind|text")`, onde a chave é o texto de
  `gatekeeper_secret.key`. A separação de domínio (`inbox-v1`) impede que uma assinatura de
  estado autônomo, que é `HMAC(chave, sid)`, valha como entrada de inbox;
* `ts` em milissegundos. Entradas com mais de 120s são ignoradas pelo mod e apagadas aqui.

Sem chave, nada é gravado: o mod também rejeitaria, e o fallback fixo do guardião nunca entra.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from pathlib import Path
from typing import Optional

from .paths import atomic_write_json, config_base_dir, suite_dir

VERSION = "inbox-v1"
KINDS = ("play", "link")
MAX_TEXT = 8192
MAX_AGE_S = 120.0
_CONTROLES = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class InboxError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def inbox_dir(session_id: str) -> Path:
    return suite_dir() / "inbox" / session_id


def _key_text() -> Optional[str]:
    try:
        texto = (config_base_dir() / "gatekeeper_secret.key").read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return texto if len(texto) >= 32 else None


def mac_message(entry: dict) -> str:
    return "|".join([VERSION, entry["sid"], str(entry["ts"]), entry["nonce"], entry["kind"],
                     entry["text"]])


def sign(key_text: str, entry: dict) -> str:
    return hmac.new(key_text.encode("utf-8"), mac_message(entry).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def clean_text(text: object) -> str:
    """Texto aceito: string, sem caracteres de controle (quebra de linha e tab ficam), não vazio."""
    if not isinstance(text, str):
        raise InboxError("bad_text")
    limpo = _CONTROLES.sub("", text).strip()
    if not limpo:
        raise InboxError("empty_text")
    # Mesmo critério do mod (`text.length` em JS = unidades UTF-16): um emoji conta 2. Contar
    # code points aqui deixava passar texto que o mod descartava em silêncio.
    if len(limpo.encode("utf-16-le")) // 2 > MAX_TEXT:
        raise InboxError("text_too_long")
    return limpo


def _gc(pasta: Path, agora: float) -> None:
    try:
        for arquivo in pasta.glob("*.json"):
            try:
                if agora - arquivo.stat().st_mtime > MAX_AGE_S:
                    arquivo.unlink()
            except OSError:
                continue
    except OSError:
        pass


def post(session_id: str, kind: str, text: str, *, extra: Optional[dict] = None,
         clock=time.time) -> dict:
    """Grava uma entrada assinada. Devolve a entrada (sem o texto) para auditoria."""
    if kind not in KINDS:
        raise InboxError("bad_kind")
    if not session_id or session_id in (".", "..") or not re.fullmatch(r"[A-Za-z0-9_\-]{1,128}", session_id):
        raise InboxError("bad_session")
    chave = _key_text()
    if chave is None:
        raise InboxError("no_key")
    agora = float(clock())
    entrada = {"v": 1, "sid": session_id, "ts": int(agora * 1000), "nonce": secrets.token_hex(16),
               "kind": kind, "text": clean_text(text)}
    for campo, valor in (extra or {}).items():
        if campo not in entrada:
            entrada[campo] = valor
    entrada["mac"] = sign(chave, entrada)
    if kind == "link":
        # Antes de gravar a entrada: nenhuma mensagem de par chega sem a marca (GATE-20261223-24).
        from .link_state import touch_mark
        touch_mark(session_id, now=agora)
    pasta = inbox_dir(session_id)
    pasta.mkdir(parents=True, exist_ok=True)
    _gc(pasta, agora)
    atomic_write_json(pasta / f"{entrada['nonce']}.json", entrada, mode=0o600)
    return {"nonce": entrada["nonce"], "ts": entrada["ts"], "kind": kind, "length": len(entrada["text"]),
            "sha256": hashlib.sha256(entrada["text"].encode("utf-8")).hexdigest()[:16]}


def delivery(session_id: str, nonce: object, ts_ms: float, *, clock=time.time) -> str:
    """`queued`, `delivered` ou `unconfirmed`. O mod apaga a entrada só depois de entregar; passado o
    prazo, sumir também pode ser limpeza, então nada mais prova a entrega."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,128}", session_id or "") or \
            not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{32}", nonce):
        raise InboxError("bad_receipt")
    if float(clock()) - ts_ms / 1000 > MAX_AGE_S:
        return "unconfirmed"
    return "queued" if (inbox_dir(session_id) / f"{nonce}.json").exists() else "delivered"
