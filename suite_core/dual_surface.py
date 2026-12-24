"""Pergunta aberta no terminal e no Gatekeeper ao mesmo tempo (GATE-20261223-23).

O `PreToolUse` nao espera: devolve a pergunta ao terminal. O `PermissionRequest`, que roda com o
dialogo ja aberto, espera a resposta remota; a decisao dele fecha o dialogo. Se o dono responde no
terminal antes, o Claude Code mata este hook sem aviso: por isso cada espera fica registrada, e
`reap()` encerra card e botoes de quem morreu.

So no modo hibrido: no legado, uma espera longa seguraria a leitura do Telegram e travaria as demais.
Fim do prazo nunca libera nada; a pergunta continua no terminal.
"""
from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from typing import Callable, Iterator, Mapping, Optional

from .locks import pid_alive, pid_reused
from .paths import atomic_write_json, load_json, settings_path, suite_dir

FLAG = "GATEKEEPER_DUAL_SURFACE"
WAIT_S = 96 * 3600
# O hook precisa terminar sozinho antes do limite do Claude Code.
HOOK_TIMEOUT_S = WAIT_S + 600
# Folga para o hook sair sozinho, com o dialogo ainda aberto, antes de ser morto.
_EXIT_MARGIN_S = 60
_TAIL_BYTES = 512 * 1024
_CHECK_EVERY_S = 3.0
_SESSION_EVERY_S = 30.0


def _headless() -> bool:
    """`claude -p` nao tem dialogo: devolver a pergunta ali seria negar."""
    return os.getenv("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    e = os.environ if env is None else env
    if str(e.get(FLAG, "")).strip().lower() not in ("1", "true", "yes", "on"):
        return False
    return (str(e.get("GATEKEEPER_REMOTE", "")).strip().lower() == "telegram"
            and str(e.get("GATEKEEPER_REMOTE_MODE", "")).strip().lower() == "hybrid")


def waits_here(event: dict) -> bool:
    """E neste evento que a resposta remota e esperada?"""
    return enabled() and event.get("hook_event_name") == "PermissionRequest" and not _headless()


def hands_over(event: dict) -> bool:
    """`PreToolUse` que deve deixar a pergunta para o dialogo, sem esperar."""
    return enabled() and event.get("hook_event_name") == "PreToolUse" and not _headless()


def plan_hook_installed() -> bool:
    """O hook que espera ao lado do dialogo do plano esta registrado? Uma instalacao anterior a ele
    com a chave ligada deixaria o plano sem ninguem para levar ao celular."""
    dados = load_json(settings_path(), {})
    blocos = ((dados.get("hooks") if isinstance(dados, dict) else None) or {}).get("PermissionRequest") or []
    return any("plan_gate.py" in str(h.get("command"))
               for b in blocos if isinstance(b, dict) for h in b.get("hooks") or () if isinstance(h, dict))


def _policy_file() -> Path:
    from .managed_settings import fragment_path
    return fragment_path()


def installed_limit() -> Optional[int]:
    """Menor limite registrado para este hook. Ligar a chave so atualiza o `settings.json`; a
    politica gerenciada fica com o limite da ultima instalacao."""
    limites = []
    for arquivo in (_policy_file(), settings_path()):
        dados = load_json(arquivo, {})
        blocos = ((dados.get("hooks") if isinstance(dados, dict) else None) or {}).get("PermissionRequest") or []
        limites += [h["timeout"] for b in blocos if isinstance(b, dict) for h in b.get("hooks") or ()
                    if isinstance(h, dict) and "gatekeeper.py" in str(h.get("command"))
                    and isinstance(h.get("timeout"), int)]
    return min(limites, default=None)


def wait_s() -> int:
    """Quanto esperar o dono sem passar do limite instalado: hook morto por prazo bloqueia a ferramenta."""
    limite = installed_limit()
    return WAIT_S if limite is None else max(0, min(WAIT_S, limite - _EXIT_MARGIN_S))


def needs_reinstall(env: Optional[Mapping[str, str]] = None) -> bool:
    """A chave esta ligada, mas o limite instalado encurta a espera?"""
    limite = installed_limit() if enabled(env) else None
    return limite is not None and limite < HOOK_TIMEOUT_S


# ─── resposta dada no terminal ───────────────────────────────────────────────
def _transcript_of(event: dict) -> Optional[Path]:
    bruto = str(event.get("transcript_path") or "")
    if not bruto:
        return None
    caminho = Path(bruto)
    agente = str(event.get("agent_id") or "")
    if agente:
        filho = caminho.with_suffix("") / "subagents" / f"agent-{agente}.jsonl"
        return filho if filho.is_file() else None
    return caminho


class LocalAnswer:
    """Diz quando a chamada deste evento ja tem resultado no transcript, ou a sessao fechou.

    Rede para o caso de o Claude Code nao matar o hook. O `PermissionRequest` nao traz
    `tool_use_id`, entao a chamada e achada por ferramenta e entrada, entre as que ainda nao tem
    resultado; uma chamada igual e antiga nunca conta.
    """

    def __init__(self, event: dict, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._path = _transcript_of(event)
        self._tool = str(event.get("tool_name") or "")
        self._input = event.get("tool_input")
        self._session = str(event.get("session_id") or "")
        fixo = str(event.get("tool_use_id") or "")
        self._open = {fixo} if fixo else set()
        self._done = False
        self._offset = 0
        self._next = self._next_session = 0.0
        self._was_live = self._live(False)
        self._read(first=True)
        self._done = False  # um par completo ate aqui e de chamada anterior

    def given(self) -> bool:
        agora = self._clock()
        if agora < self._next:
            return False
        self._next = agora + _CHECK_EVERY_S
        self._read()
        if self._done and not self._open:
            return True
        if self._was_live and agora >= self._next_session:
            self._next_session = agora + _SESSION_EVERY_S
            return not self._live(True)
        return False

    def _live(self, unknown: bool) -> bool:
        try:
            from . import session_registry as registro
            sessoes = registro._from_registry_dir(registro.sessions_dir())
        except Exception:
            return unknown
        if sessoes is None:
            return unknown
        return any(s.session_id == self._session for s in sessoes)

    def _read(self, first: bool = False) -> None:
        if self._path is None:
            return
        try:
            tamanho = self._path.stat().st_size
            if first:
                self._offset = max(0, tamanho - _TAIL_BYTES)
            if tamanho <= self._offset:
                return
            with open(self._path, "rb") as f:
                f.seek(self._offset)
                bloco = f.read()
        except OSError:
            return
        completo = bloco.rfind(b"\n") + 1
        self._offset += completo
        for linha in bloco[:completo].splitlines():
            self._line(linha)

    def _line(self, linha: bytes) -> None:
        if b"tool_" not in linha:
            return
        try:
            conteudo = (json.loads(linha.decode("utf-8", "replace")).get("message") or {}).get("content")
        except (ValueError, AttributeError):
            return
        for bloco in conteudo if isinstance(conteudo, list) else ():
            if not isinstance(bloco, dict):
                continue
            if (bloco.get("type") == "tool_use" and bloco.get("name") == self._tool
                    and bloco.get("input") == self._input):
                self._open.add(str(bloco.get("id")))
            elif bloco.get("type") == "tool_result" and str(bloco.get("tool_use_id")) in self._open:
                self._open.discard(str(bloco.get("tool_use_id")))
                self._done = True


# ─── esperas registradas ─────────────────────────────────────────────────────
class Wait:
    def __init__(self, path: Path, data: dict) -> None:
        self._path, self._data = path, data

    def note(self, **campos: object) -> None:
        self._data.update({k: v for k, v in campos.items() if v})
        try:
            atomic_write_json(self._path, self._data, mode=0o600)
        except OSError:
            pass


def _folder() -> Path:
    return suite_dir() / "dual-waits"


@contextlib.contextmanager
def waiting(session_id: str, interaction_id: str = "") -> Iterator[Wait]:
    caminho = _folder() / f"{os.getpid()}-{time.time_ns()}.json"
    espera = Wait(caminho, {"session": str(session_id), "interaction": interaction_id, "ts": time.time()})
    espera.note(pid=os.getpid())
    try:
        yield espera
    finally:
        with contextlib.suppress(OSError):
            caminho.unlink()


def reap() -> int:
    """Encerra card, botoes e interacao das esperas cujo hook morreu. Devolve quantas."""
    pasta = _folder()
    feitos = 0
    for arquivo in pasta.glob("*-*.json") if pasta.is_dir() else ():
        try:
            pid = int(arquivo.name.split("-", 1)[0])
        except ValueError:
            continue
        if pid_alive(pid) and not pid_reused(pid, arquivo):
            continue
        dados = load_json(arquivo, {})
        try:
            arquivo.unlink()
        except OSError:
            continue  # outro processo ja cuidou desta
        _finish(dados if isinstance(dados, dict) else {})
        feitos += 1
    return feitos


def _finish(dados: dict) -> None:
    from . import stale_buttons
    if dados.get("message_id"):
        stale_buttons.later(dados["message_id"])
    with contextlib.suppress(Exception):
        if dados.get("card"):
            from .miniapp import decision_inbox
            decision_inbox.close(str(dados["card"]))
    with contextlib.suppress(Exception):
        if dados.get("interaction"):
            from .run_manifest import ManifestStore
            ManifestStore().resolve_interaction(str(dados.get("session") or ""), str(dados["interaction"]),
                                                status="DELEGATED_TERMINAL", resolution="terminal")
