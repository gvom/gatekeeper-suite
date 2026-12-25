"""Credenciais do Claude Code: o arquivo `.credentials.json` ou, no macOS, o Keychain."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from .paths import config_base_dir

KEYCHAIN_SERVICE = "Claude Code-credentials"
# O Keychain pode abrir uma janela pedindo permissão. Depois de uma recusa, o monitor (que lê a cada
# 30 s) não pergunta de novo antes disto.
RETRY_S = 3600.0
_recusado_em = float("-inf")


def credentials_path() -> str:
    return os.path.join(config_base_dir(), ".credentials.json")


def _from_keychain() -> dict:
    global _recusado_em
    if time.monotonic() - _recusado_em < RETRY_S:
        return {}
    try:
        saida = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                               capture_output=True, text=True, timeout=30)
        dados = json.loads(saida.stdout) if saida.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        dados = None
    if isinstance(dados, dict):
        return dados
    _recusado_em = time.monotonic()
    return {}


def read_credentials() -> dict:
    """O conteúdo das credenciais. Levanta `OSError`/`ValueError` quando não há de onde ler."""
    try:
        with open(credentials_path(), encoding="utf-8") as entrada:
            dados = json.load(entrada)
    except FileNotFoundError:
        dados = _from_keychain() if sys.platform == "darwin" else {}
        if not dados:
            raise
    return dados if isinstance(dados, dict) else {}
