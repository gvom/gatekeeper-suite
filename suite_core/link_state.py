"""Estado assinado dos vínculos e a marca de turno influenciado por par (GATE-20261223-24).

Cada documento fica em `<config>/gatekeeper-suite/link-state/<tipo>/<nome>.json`, no formato
compartilhado com `mods/gatekeeper-session/hooks/links.mjs`:
    {"v": 1, "body": "<json>", "mac": HMAC-SHA256(chave, "link-doc-v1|<tipo>|<nome>|<body>")}
O nome entra na assinatura: um documento copiado para outro lugar não vale.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from .paths import atomic_write_json, load_json, suite_dir
from .session_inbox import _key_text
from .task_intent import human_request

DOMAIN = "link-doc-v1"
MAX_TURNS = 10
_NAME = re.compile(r"[A-Za-z0-9_\-]{1,128}(?:/[A-Za-z0-9_\-]{1,128})?")
_PEER_KINDS = ("peer", "peer-send-message")
_TRANSCRIPT_TAIL = 16 * 1024 * 1024


class BadDoc(Exception):
    """O documento existe, mas não confere."""


def _root() -> Path:
    return suite_dir() / "link-state"


def doc_path(kind: str, name: str) -> Path:
    if not _NAME.fullmatch(str(name)):
        raise ValueError("bad_name")
    return _root() / kind / f"{name}.json"


def _mac(key: str, kind: str, name: str, body: str) -> str:
    return hmac.new(key.encode("utf-8"), "|".join([DOMAIN, kind, name, body]).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def write_doc(kind: str, name: str, body: dict) -> None:
    destino, chave = doc_path(kind, name), _key_text()
    if chave is None:
        raise BadDoc("no_key")
    texto = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    atomic_write_json(destino, {"v": 1, "body": texto, "mac": _mac(chave, kind, name, texto)})


def read_doc(kind: str, name: str, *, strict: bool = False) -> Optional[dict]:
    """Conteúdo do documento; None quando não existe. Inválido: None, ou BadDoc com `strict`."""
    arquivo = doc_path(kind, name)
    if not arquivo.exists():
        return None
    dados, chave = load_json(arquivo), _key_text()
    try:
        texto = dados["body"]
        if chave and hmac.compare_digest(str(dados["mac"]), _mac(chave, kind, name, texto)):
            corpo = json.loads(texto)
            if isinstance(corpo, dict):
                return corpo
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    if strict:
        raise BadDoc(f"{kind}/{name}")
    return None


def drop_doc(kind: str, name: str) -> None:
    doc_path(kind, name).unlink(missing_ok=True)


def doc_names(kind: str, group: str) -> List[str]:
    pasta = doc_path(kind, group).with_suffix("")
    return [f"{group}/{p.stem}" for p in sorted(pasta.glob("*.json"))] if pasta.is_dir() else []


# ─── marca e turnos ─────────────────────────────────────────────────────────────

def touch_mark(session_id: str, *, now: Optional[float] = None) -> None:
    """Uma mensagem de par chegou a esta sessão. Só um pedido novo do dono desfaz (`owner_and_peer_at`)."""
    agora = int((time.time() if now is None else now) * 1000)
    atomic_write_json(doc_path("mark", session_id), {"at": max(agora, mark_at(session_id))})


def mark_at(session_id: str) -> int:
    """Instante (ms) da última mensagem de par; 0 sem marca. Marca ilegível vale pela data do arquivo."""
    arquivo = doc_path("mark", session_id)
    try:
        do_arquivo = int(arquivo.stat().st_mtime * 1000)
    except OSError:
        return 0
    try:
        return int(load_json(arquivo)["at"])
    except (KeyError, TypeError, ValueError):
        return do_arquivo


def turns_left(session_id: str) -> bool:
    """Ainda cabe turno aberto por par sem o dono? Contador ilegível conta como esgotado."""
    try:
        return int((read_doc("turns", session_id, strict=True) or {}).get("turns", 0)) < MAX_TURNS
    except (BadDoc, TypeError, ValueError):
        return False


def add_turn(session_id: str) -> None:
    atual = int((read_doc("turns", session_id) or {}).get("turns", 0))
    write_doc("turns", session_id, {"turns": atual + 1})


def _entry_ms(entrada: dict) -> int:
    try:
        return int(datetime.fromisoformat(str(entrada["timestamp"]).replace("Z", "+00:00")).timestamp() * 1000)
    except (KeyError, ValueError, OverflowError):
        return 0


def _own_subagent(origem: dict) -> bool:
    """Relatório final de subagente desta sessão: o Claude Code usa `peer` nele também."""
    tarefa = origem.get("senderTaskId")
    return (origem.get("kind") == "peer" and origem.get("handback") is True and bool(tarefa)
            and origem.get("from") == tarefa and bool(origem.get("handbackToolUseId")))


def _from_peer(origem: object) -> bool:
    """Mensagem de par: a nativa, ou a que o mod da suíte entregou sem ser em nome do dono."""
    if not isinstance(origem, dict) or _own_subagent(origem):
        return False
    return origem.get("kind") in _PEER_KINDS or (
        origem.get("kind") == "plugin" and origem.get("name") == "gatekeeper-session" and not origem.get("asUser"))


def owner_and_peer_at(transcript_path: str) -> Tuple[int, int]:
    """(último pedido digitado pelo dono, última mensagem de par depois dele), em ms, pelo transcript.

    `continue`, play, clique e mensagem automática não contam como pedido (`human_request`).
    """
    par = 0
    try:
        with open(transcript_path, "rb") as f:
            f.seek(max(0, f.seek(0, 2) - _TRANSCRIPT_TAIL))
            linhas = f.read().split(b"\n")
    except (OSError, TypeError, ValueError):
        return 0, 0
    for linha in reversed(linhas):
        if b'"user"' not in linha:
            continue
        try:
            entrada = json.loads(linha.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(entrada, dict):
            continue
        if _from_peer(entrada.get("origin")):
            par = max(par, _entry_ms(entrada))
        elif human_request(entrada):
            return _entry_ms(entrada), par
    return 0, par
