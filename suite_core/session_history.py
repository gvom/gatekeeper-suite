"""Histórico das sessões abertas pelo dono nos últimos 30 dias (GATE-20261223-21).

Alimentado a cada pedido do dono (`UserPromptSubmit`). Guarda pasta, datas e um título curto com
segredos mascarados; o pedido em si não é guardado. Como terminou vem de `session_outcome`, e se
está aberta vem do registro de sessões: assim uma queda de energia, que não avisa ninguém, também
aparece como sessão interrompida.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import List, Optional

from . import session_outcome, session_registry
from .paths import atomic_write_json, load_json, suite_dir
from .secret_patterns import redact_text

KEEP_S = 30 * 24 * 3600.0
PAGE = 20
TITLE_MAX = 80
OPEN, INTERRUPTED = "open", "interrupted"
FILTERS = ("all", "unfinished", "completed")
_SID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def _root() -> Path:
    return suite_dir() / "session-history"


def _path(session_id: str) -> Path:
    return _root() / f"{hashlib.sha256(session_id.encode('utf-8')).hexdigest()[:24]}.json"


def _title(pedido: str) -> str:
    linha = next((l.strip() for l in redact_text(pedido).splitlines() if l.strip()), "")
    return linha if len(linha) <= TITLE_MAX else linha[:TITLE_MAX - 1].rstrip() + "…"


def _project_folder(cwd: str) -> str:
    """Nome da pasta de transcripts que o Claude Code usa para `cwd`."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _born_in(cwd: str, transcript: str) -> bool:
    """`claude --resume` só acha a sessão na pasta em que ela nasceu. Nome longo é encurtado pelo Claude Code."""
    nome, pasta = Path(transcript).parent.name, _project_folder(cwd)
    return nome == pasta or (len(pasta) > 200 and nome.startswith(pasta[:200]))


def _birth_folder(transcript: str, cwd: str) -> str:
    """Pasta em que a sessão nasceu, lida do começo do transcript; `cwd` quando não dá para saber."""
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for _, linha in zip(range(50), f):
                achado = re.search(r'"cwd"\s*:\s*("(?:[^"\\]|\\.)*")', linha)
                if achado and _born_in(json.loads(achado.group(1)), transcript):
                    return json.loads(achado.group(1))
    except (OSError, ValueError):
        pass
    return cwd


def note(payload: dict, *, now: Optional[float] = None) -> bool:
    """Registra o pedido novo da sessão. Sessão de SDK e pasta oculta ficam de fora."""
    sid, cwd = str(payload.get("session_id") or ""), str(payload.get("cwd") or "")
    if (not _SID.fullmatch(sid) or not cwd or session_registry._hidden(cwd)
            or str(os.environ.get("CLAUDE_CODE_ENTRYPOINT") or "").startswith("sdk")):
        return False
    agora = time.time() if now is None else now
    atual = load_json(_path(sid), None)
    if not isinstance(atual, dict):
        prune(now=agora)
        atual = {"sessionId": sid, "cwd": cwd, "title": _title(str(payload.get("prompt") or "")), "startedAt": agora}
    transcript = str(payload.get("transcript_path") or atual.get("transcript") or "")
    # A pasta atual muda com `cd`; a que vale é a do nascimento.
    if not _born_in(str(atual["cwd"]), transcript):
        atual = {**atual, "cwd": _birth_folder(transcript, cwd)}
    atomic_write_json(_path(sid), {**atual, "transcript": transcript, "lastAt": agora}, mode=0o600)
    return True


def prune(*, now: Optional[float] = None) -> int:
    limite = (time.time() if now is None else now) - KEEP_S
    apagados = 0
    for arquivo in _root().glob("*.json"):
        dados = load_json(arquivo, None)
        try:
            ultimo = float(dados["lastAt"]) if isinstance(dados, dict) else arquivo.stat().st_mtime
            if ultimo < limite:
                arquivo.unlink()
                apagados += 1
        except (OSError, KeyError, TypeError, ValueError):
            continue
    return apagados


def _view(dados: dict, vivas: set) -> dict:
    """O que a tela mostra. O caminho do transcript não sai daqui."""
    sid = str(dados["sessionId"])
    desfecho = session_outcome.load(sid)
    if sid in vivas:
        estado = OPEN
    elif desfecho.get("outcome") == session_outcome.WORKING:
        estado = INTERRUPTED
    else:
        estado = desfecho.get("outcome") or session_outcome.UNVERIFIED
    cwd = str(dados.get("cwd") or "")
    parou = estado != OPEN and estado != session_outcome.COMPLETED
    return {"sessionId": sid, "title": str(dados.get("title") or ""), "cwd": cwd,
            "project": Path(cwd).name, "startedAt": float(dados.get("startedAt") or 0),
            "lastAt": max(float(dados.get("lastAt") or 0), float(desfecho.get("at") or 0)),
            "state": estado, "pending": [_title(str(p)) for p in desfecho.get("pending") or []] if parou else [],
            "canReopen": parou and not _blocked(dados)}


def _blocked(dados: dict) -> str:
    """O que falta no disco para retomar, ou vazio."""
    cwd, transcript = str(dados.get("cwd") or ""), str(dados.get("transcript") or "")
    if not os.path.isfile(transcript):
        return "no_transcript"
    return "" if os.path.isdir(cwd) and _born_in(cwd, transcript) else "no_folder"


def _live_ids() -> set:
    return {v.session_id for v in session_registry.live_sessions()}


def page(kind: str = "all", offset: int = 0) -> dict:
    """Uma página, da atividade mais recente para a mais antiga."""
    limite, vivas, itens = time.time() - KEEP_S, _live_ids(), []  # type: float, set, List[dict]
    for arquivo in _root().glob("*.json"):
        dados = load_json(arquivo, None)
        if isinstance(dados, dict) and dados.get("sessionId"):
            itens.append(_view(dados, vivas))
    itens = [i for i in itens if i["lastAt"] >= limite and (
        kind == "all" or (i["state"] == session_outcome.COMPLETED) == (kind == "completed")
        and i["state"] != OPEN)]
    itens.sort(key=lambda i: i["lastAt"], reverse=True)
    fim = offset + PAGE
    return {"items": itens[offset:fim], "total": len(itens), "next": fim if fim < len(itens) else None}


def refusal(session_id: str) -> str:
    """Por que esta sessão não pode ser retomada, ou vazio quando pode."""
    dados = load_json(_path(session_id), None) if _SID.fullmatch(session_id) else None
    if not isinstance(dados, dict) or dados.get("sessionId") != session_id:
        return "unknown_session"
    item = _view(dados, _live_ids())
    if item["state"] == OPEN:
        return "session_open"
    if item["state"] == session_outcome.COMPLETED:
        return "already_completed"
    return _blocked(dados)


def folder_of(session_id: str) -> str:
    dados = load_json(_path(session_id), None)
    return str(dados.get("cwd") or "") if isinstance(dados, dict) else ""
