"""Duas sessoes abertas editando o mesmo arquivo (GATE-20261223-17).

Roda depois da edicao, no gancho que ja corre em segundo plano: so avisa, nunca bloqueia. Cada worktree
tem o proprio caminho e por isso nao colide. Um aviso por arquivo e par de sessoes.

O Telegram recebe o aviso daqui. O terminal o mostra pela faixa do mod, que le `recent()`: a saida de um
gancho assincrono vai para o modelo, nao para o dono.
"""
from __future__ import annotations

import os
import re
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .i18n import tr
from .locks import FileLease
from .paths import atomic_write_json, load_json, suite_dir

STATE_FILE = "file-collisions.json"
WINDOW_S = 1800.0        # edicao mais velha que isto nao e trabalho simultaneo
WARNED_KEEP_S = 86400.0
MAX_FILES = 2000
_HIDDEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]+")
_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


def plain(texto: object, limite: int = 60) -> str:
    """Nome de arquivo ou de sessao em uma linha, sem controle nem inversao de texto."""
    limpo = " ".join(_HIDDEN.sub(" ", str(texto or "")).split())
    return limpo if len(limpo) <= limite else limpo[:limite - 1] + "…"


def recent(now: Optional[float] = None) -> List[Tuple[str, str, str]]:
    """Colisoes dentro da janela: `(sessao, sessao, nome do arquivo)`."""
    agora = time.time() if now is None else now
    achadas = []
    for chave, quando in _load(agora)["warned"].items():
        partes = chave.split("|", 2)
        if len(partes) == 3 and agora - quando <= WINDOW_S:
            achadas.append((partes[0], partes[1], plain(re.split(r"[\\/]", partes[2])[-1])))
    return achadas


def _file(payload: dict) -> str:
    campo = _TOOLS.get(str(payload.get("tool_name") or ""))
    bruto = str((payload.get("tool_input") or {}).get(campo) or "") if campo else ""
    if not bruto:
        return ""
    return os.path.normcase(os.path.realpath(os.path.join(str(payload.get("cwd") or ""), bruto)))


def _numbers(dados: object) -> Dict[str, float]:
    return {str(k): float(v) for k, v in dados.items() if isinstance(v, (int, float))} \
        if isinstance(dados, dict) else {}


def _load(agora: float) -> dict:
    dados = load_json(suite_dir() / STATE_FILE, {})
    dados = dados if isinstance(dados, dict) else {}
    brutos = dados.get("files") if isinstance(dados.get("files"), dict) else {}
    arquivos = {}
    for caminho, sessoes in brutos.items():
        recentes = {s: t for s, t in _numbers(sessoes).items() if 0 <= agora - t <= WINDOW_S}
        if recentes:
            arquivos[caminho] = recentes
    mais_novos = sorted(arquivos, key=lambda c: max(arquivos[c].values()), reverse=True)[:MAX_FILES]
    avisados = {k: t for k, t in _numbers(dados.get("warned")).items() if 0 <= agora - t <= WARNED_KEEP_S}
    return {"files": {c: arquivos[c] for c in mais_novos}, "warned": avisados}


def _others(sessoes: Iterable[str], live: Callable[[], list]) -> Dict[str, str]:
    """Das outras sessoes que editaram, as que seguem abertas: `{id: nome}`."""
    pedidas = set(sessoes)
    if not pedidas:
        return {}
    return {v.session_id: plain(v.name or v.session_id[:8]) for v in live() if v.session_id in pedidas}


def _default_live() -> list:
    from .session_registry import live_sessions
    return live_sessions()


def _default_notifier(texto: str) -> bool:
    from governor.remote import RemoteInteractionBridge
    return RemoteInteractionBridge().notify(texto, event="collision")


def note(payload: dict, *, now: Optional[float] = None, live: Callable[[], list] = _default_live,
         notifier: Callable[[str], object] = _default_notifier) -> str:
    """Registra a edicao e avisa no Telegram. Devolve o aviso enviado, ou vazio."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PostToolUse":
        return ""
    sessao, arquivo = str(payload.get("session_id") or ""), _file(payload)
    if not sessao or not arquivo:
        return ""
    agora = time.time() if now is None else now
    trava = FileLease("file-collisions", stale_after=10.0, poll_interval=0.02)
    if not trava.acquire(timeout=2.0):
        return ""  # a proxima edicao registra
    try:
        estado = _load(agora)
        sessoes = estado["files"].get(arquivo, {})
        novas: List[str] = []
        for outra, nome in _others((s for s in sessoes if s != sessao), live).items():
            par = "|".join([*sorted((sessao, outra)), arquivo])
            if par not in estado["warned"]:
                estado["warned"][par] = agora
                novas.append(nome)
        estado["files"][arquivo] = {**sessoes, sessao: agora}
        atomic_write_json(suite_dir() / STATE_FILE, estado)
    finally:
        trava.release()
    if not novas:
        return ""
    aviso = tr("⚠️ Duas sessões editando \"{arquivo}\"\n\nEsta sessão acabou de alterar um arquivo que {outras} "
               "também alterou há pouco. Confira antes que uma apague o trabalho da outra.",
               "⚠️ Two sessions editing \"{arquivo}\"\n\nThis session has just changed a file that {outras} "
               "also changed recently. Check it before one overwrites the other's work.",
               arquivo=plain(os.path.basename(arquivo)),
               outras=", ".join(f'"{n}"' for n in novas))
    notifier(aviso)
    return aviso
