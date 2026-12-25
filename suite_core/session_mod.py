"""Instala e remove o mod `gatekeeper-session` (Rodada 10, Fases 6 e 8).

O mod é um plugin do Claude Code. Ele é instalado da mesma forma nos dois modos de segurança:
1. o código é copiado para `<config>/gatekeeper-suite/mods/`, caminho coberto pelo `guard_state`,
   então o agente não reescreve o que roda dentro do processo;
2. essa pasta vira o marketplace local `gatekeeper-suite-mods`;
3. o plugin é instalado no escopo de usuário pela CLI oficial (`claude plugin`).

O `prependPlugins` do managed não é usado. Ele só ordena mods que decidem permissões, e este mod
não decide nenhuma. Além disso, o managed exige que o plugin "conte como da organização"
(doc de settings, `prependPlugins`).

Falhar aqui não desfaz a instalação da suíte. Sem o mod, o play e o link ficam indisponíveis e
o resto continua funcionando.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .paths import suite_dir

MARKETPLACE = "gatekeeper-suite-mods"
PLUGIN = "gatekeeper-session"
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
_TIMEOUT_S = 120


def source_dir(repo_root: Path) -> Path:
    return repo_root / "mods"


def installed_dir() -> Path:
    return suite_dir() / "mods"


def _claude() -> Optional[str]:
    return shutil.which("claude")


def _run(args: List[str], run: Callable = subprocess.run) -> Tuple[bool, str]:
    try:
        saida = run(args, capture_output=True, text=True, timeout=_TIMEOUT_S,
                    encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as erro:
        return False, f"{type(erro).__name__}: {erro}"
    texto = (saida.stdout or "") + (saida.stderr or "")
    return saida.returncode == 0, texto.strip()[-400:]


def copy_mod(repo_root: Path) -> Path:
    origem = source_dir(repo_root)
    destino = installed_dir()
    if not origem.is_dir():
        raise FileNotFoundError(f"mod source not found: {origem}")
    # `repair` roda a partir da copia instalada: apagar o destino apagaria a origem.
    if origem.resolve() == destino.resolve():
        return destino
    if destino.exists():
        shutil.rmtree(destino)
    shutil.copytree(origem, destino, ignore=shutil.ignore_patterns("*.test.*", "__pycache__"))
    return destino


def install(repo_root: Path, *, run: Callable = subprocess.run) -> Tuple[bool, str]:
    binario = _claude()
    if not binario:
        return False, "claude CLI not found on PATH"
    destino = copy_mod(repo_root)
    # Pasta onde o mod grava o uso da conta para o governor (`$.fs.write` nao cria diretorio).
    (suite_dir() / "usage").mkdir(parents=True, exist_ok=True)
    # `marketplace add` de um caminho já registrado devolve erro; tratar como sucesso.
    ok, texto = _run([binario, "plugin", "marketplace", "add", str(destino)], run)
    if not ok and "already" not in texto.lower():
        return False, f"marketplace add failed: {texto}"
    _run([binario, "plugin", "marketplace", "update", MARKETPLACE], run)
    ok, texto = _run([binario, "plugin", "install", PLUGIN_ID, "--scope", "user"], run)
    if not ok and "already" not in texto.lower():
        return False, f"plugin install failed: {texto}"
    _run([binario, "plugin", "update", PLUGIN_ID, "--scope", "user"], run)
    return True, "installed"


def uninstall(*, run: Callable = subprocess.run) -> Tuple[bool, str]:
    destino = installed_dir()
    if not destino.exists():
        return True, "not installed"
    binario = _claude()
    mensagens = []
    if binario:
        for args in ([binario, "plugin", "uninstall", PLUGIN_ID, "--scope", "user"],
                     [binario, "plugin", "marketplace", "remove", MARKETPLACE]):
            ok, texto = _run(args, run)
            if not ok:
                mensagens.append(texto)
    shutil.rmtree(destino, ignore_errors=True)
    return not mensagens, "; ".join(mensagens) or "removed"
