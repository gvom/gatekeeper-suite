"""Abre uma sessão nova do Claude Code num terminal visível (Rodada 10, Fase 7).

É execução de comando a partir do celular. Por isso:
* a função vem desligada no produto (`GATEKEEPER_MINIAPP_SPAWN`, só pela CLI);
* a pasta só pode ser uma das já vistas pelo registro de sessões ou uma das fixadas em
  `GATEKEEPER_MINIAPP_SPAWN_DIRS`. O caminho é resolvido e precisa existir;
* o comando é uma lista de argumentos, sem shell. O pedido vem depois de `--`, então um texto
  que comece com `-` continua sendo texto e não vira flag do `claude`;
* o ambiente do filho é uma allowlist: variáveis internas da suíte e tokens não passam;
* a sessão nasce em modo manual, e nada de autônomo é herdado.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .paths import suite_dir

MAX_PROMPT = 4096
_CONTROLES = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ENV_PERMITIDO = (
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "TEMP", "TMP", "USERPROFILE", "HOME",
    "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "USERNAME", "USERDOMAIN",
    "COMPUTERNAME", "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL",
    "TERM", "CLAUDE_CONFIG_DIR", "SHELL", "LOGNAME", "USER", "XDG_RUNTIME_DIR",
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_TYPE",
    "XDG_CURRENT_DESKTOP",
)


class SpawnError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def enabled() -> bool:
    try:
        from .config_registry import effective
        valor = str(effective("GATEKEEPER_MINIAPP_SPAWN")[0]).strip().lower()
    except Exception:
        return False
    return valor in ("1", "true", "yes", "on")


def _norm(caminho: str) -> Optional[str]:
    try:
        real = Path(caminho).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return str(real) if real.is_dir() else None


def _seen_path() -> Path:
    return suite_dir() / "spawn_seen_dirs.json"


def _load_seen() -> List[str]:
    try:
        dados = json.loads(_seen_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(d) for d in dados] if isinstance(dados, list) else []


def remember_dirs(dirs: List[str]) -> None:
    """Guarda as pastas das sessões vistas, para a allowlist sobreviver ao fechamento delas."""
    atual = set(_load_seen())
    novas = {n for n in (_norm(d) for d in dirs if d) if n}
    if novas <= atual:
        return
    from .paths import atomic_write_json
    atomic_write_json(_seen_path(), sorted(atual | novas)[-100:], mode=0o600)


def _pinned() -> List[str]:
    try:
        from .config_registry import effective
        bruto = str(effective("GATEKEEPER_MINIAPP_SPAWN_DIRS")[0] or "")
    except Exception:
        bruto = ""
    return [p.strip() for p in bruto.split(";") if p.strip()]


def allowed_dirs(live_cwds: Optional[List[str]] = None) -> List[str]:
    """Pastas aceitas, sem duplicatas, nesta ordem: abertas agora, vistas, fixadas."""
    candidatas = list(live_cwds or []) + _load_seen() + _pinned()
    vistas, saida = set(), []
    for bruto in candidatas:
        real = _norm(bruto)
        if real and real.lower() not in vistas:
            vistas.add(real.lower())
            saida.append(real)
    return saida


def clean_prompt(texto: object) -> str:
    if not isinstance(texto, str):
        raise SpawnError("bad_prompt")
    limpo = _CONTROLES.sub("", texto).strip()
    if not limpo:
        raise SpawnError("empty_prompt")
    if len(limpo) > MAX_PROMPT:
        raise SpawnError("prompt_too_long")
    return limpo


def child_env(source: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    origem = os.environ if source is None else source
    permitido = {k.upper() for k in _ENV_PERMITIDO}
    return {k: v for k, v in origem.items() if k.upper() in permitido}


def _launcher(claude: str, which) -> List[str]:
    """Programa real por trás do `claude`. O `.cmd` do npm passaria o pedido pelo cmd.exe, que
    executa o que vier depois de `&`; por isso o alvo sai do `package.json`, e sem ele não abre."""
    if Path(claude).suffix.lower() not in (".cmd", ".bat"):
        return [claude]
    pacote = Path(claude).parent / "node_modules" / "@anthropic-ai" / "claude-code"
    try:
        binario = json.loads((pacote / "package.json").read_text(encoding="utf-8"))["bin"]
        alvo = (pacote / (binario["claude"] if isinstance(binario, dict) else binario)).resolve()
        alvo.relative_to(pacote.resolve())
    except (OSError, ValueError, KeyError, TypeError):
        raise SpawnError("no_claude", 503)
    if alvo.is_file() and alvo.suffix.lower() == ".exe":
        return [str(alvo)]
    node = which("node")
    if alvo.is_file() and alvo.suffix.lower() in (".js", ".mjs", ".cjs") and node \
            and Path(node).suffix.lower() not in (".cmd", ".bat"):
        return [node, str(alvo)]
    raise SpawnError("no_claude", 503)


# Terminais do Linux que recebem o programa como lista de argumentos, sem shell no meio.
_LINUX_TERMINALS = (("gnome-terminal", "--"), ("konsole", "-e"), ("xfce4-terminal", "-x"),
                    ("alacritty", "-e"), ("kitty", ""), ("xterm", "-e"))


def _macos_argv(cwd: str, comando: List[str]) -> List[str]:
    """O Terminal só aceita uma linha de shell: cada parte vai citada por `shlex.quote`, e a linha
    chega ao AppleScript como argumento, nunca dentro do texto do script."""
    import shlex
    linha = f"cd {shlex.quote(cwd)} && exec {' '.join(shlex.quote(p) for p in comando)}"
    return ["/usr/bin/osascript", "-e", "on run argv", "-e", 'tell application "Terminal"',
            "-e", "activate", "-e", "do script (item 1 of argv)", "-e", "end tell", "-e", "end run", linha]


def terminal_argv(cwd: str, prompt: str, *, which, claude: List[str], resume: str = "",
                  platform: Optional[str] = None) -> List[str]:
    """Linha de comando que abre um terminal visível neste sistema, ou `no_terminal`."""
    sistema = platform or sys.platform
    if sistema == "win32":
        return build_argv(cwd, prompt, wt=which("wt"), claude=claude, resume=resume)
    comando = [*claude, *(["--resume", resume] if resume else []), "--", prompt]
    if sistema == "darwin":
        return _macos_argv(cwd, comando)
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        for nome, opcao in _LINUX_TERMINALS:
            programa = which(nome)
            if programa:
                return [programa, *([opcao] if opcao else []), *comando]
    raise SpawnError("no_terminal", 503)


def build_argv(cwd: str, prompt: str, *, wt: Optional[str], claude: List[str],
               resume: str = "") -> List[str]:
    """Windows Terminal com argv em lista. Sem wt a função fica indisponível: abrir console pelo
    `start` do cmd exigiria passar o pedido por um shell."""
    if not wt:
        raise SpawnError("no_terminal", 503)
    # O wt separa subcomandos por `;` mesmo depois de `--` (`x; new-tab cmd /c ...` abriria outra
    # aba executando outra coisa). `\;` e o escape documentado: chega ao claude como `;` literal.
    # Pasta com `;` nao tem escape no `-d`: recusada.
    if ";" in cwd:
        raise SpawnError("dir_not_allowed")
    return [wt, "-w", "new", "new-tab", "-d", cwd, "--title", "Claude (Mini App)",
            *claude, *(["--resume", resume] if resume else []), "--", prompt.replace(";", "\\;")]


def validate(cwd: object, prompt: object, live_cwds: Optional[List[str]] = None) -> tuple:
    """(pasta resolvida, pedido limpo) ou SpawnError. Não executa nada."""
    if not enabled():
        raise SpawnError("spawn_disabled", 403)
    texto = clean_prompt(prompt)
    real = _norm(cwd) if isinstance(cwd, str) else None
    permitidas = {d.lower() for d in allowed_dirs(live_cwds)}
    if real is None or real.lower() not in permitidas:
        raise SpawnError("dir_not_allowed")
    return real, texto


def spawn(cwd: object, prompt: object, *, live_cwds: Optional[List[str]] = None,
          popen=None, which=None) -> dict:
    """Valida e abre a janela. `popen`/`which` injetáveis para teste."""
    import shutil
    import subprocess
    real, texto = validate(cwd, prompt, live_cwds)
    which = which or shutil.which
    claude = which("claude")
    if not claude:
        raise SpawnError("no_claude", 503)
    argv = terminal_argv(real, texto, which=which, claude=_launcher(claude, which))
    _abrir(popen or subprocess.Popen, argv, real)
    return {"cwd": real}


def reopen(session_id: str, prompt: object, *, popen=None, which=None) -> dict:
    """Retoma num terminal novo uma sessão fechada que não terminou. A pasta vem do histórico, nunca
    de quem pediu."""
    import shutil
    import subprocess
    from . import session_history
    if not enabled():
        raise SpawnError("spawn_disabled", 403)
    texto = clean_prompt(prompt)
    motivo = session_history.refusal(session_id)
    if motivo:
        raise SpawnError(motivo, 404 if motivo == "unknown_session" else 409)
    which = which or shutil.which
    claude = which("claude")
    if not claude:
        raise SpawnError("no_claude", 503)
    pasta = _norm(session_history.folder_of(session_id))
    if pasta is None:
        raise SpawnError("no_folder", 409)
    _abrir(popen or subprocess.Popen,
           terminal_argv(pasta, texto, which=which, claude=_launcher(claude, which),
                         resume=session_id), pasta)
    return {"cwd": pasta}


def _abrir(popen, argv: List[str], cwd: str) -> None:
    """Processo destacado, sem shell, com o ambiente filtrado."""
    import subprocess
    flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
             | getattr(subprocess, "DETACHED_PROCESS", 0))
    try:
        popen(argv, cwd=cwd, env=child_env(), stdin=subprocess.DEVNULL,
              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
              creationflags=flags, start_new_session=os.name != "nt")
    except OSError as erro:
        raise SpawnError(f"spawn_failed_{type(erro).__name__}", 503)
