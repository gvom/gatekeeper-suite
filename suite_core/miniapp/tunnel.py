"""Tunel da API da Mini App: de onde vem a URL publica e quem sobe o cliente.

Duas fontes, nesta ordem: `GATEKEEPER_MINIAPP_API_URL` (hostname estavel — named tunnel, o
recomendado) e, na falta, a URL que o cliente de tunel anunciou no stdout (quick tunnel, muda a
cada subida). `cloudflared` e o unico cliente gerido pelo daemon nesta versao; `none` significa
"o dono gerencia o tunel por fora" — ngrok/tailscale entram aqui quando houver pedido.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Callable, Optional, Tuple

from ..locks import pid_alive
from ..paths import atomic_write_json, load_json, suite_dir

TUNNEL_FILE = "miniapp-tunnel.json"
QUICK_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def _effective(key: str, *, cwd: str = "") -> Tuple[str, str]:
    from ..config_registry import effective
    return effective(key, cwd=cwd)


def _https(url: str) -> str:
    url = str(url or "").strip().rstrip("/")
    return url if url.lower().startswith("https://") else ""


def _ler(base) -> dict:
    dados = load_json(base / TUNNEL_FILE, None)
    return dados if isinstance(dados, dict) else {}


def record_public_url(url: str, base_dir=None) -> None:
    base = base_dir or suite_dir()
    atual = _ler(base)
    atual["url"] = _https(url)
    atual["ts"] = time.time()
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)


def public_url(base_dir=None) -> str:
    try:
        fixa = _https(_effective("GATEKEEPER_MINIAPP_API_URL")[0])
    except Exception:
        fixa = ""
    if fixa:
        return fixa
    return _https(_ler(base_dir or suite_dir()).get("url") or "")


def start_cloudflared(port: int, base_dir=None) -> Optional[int]:
    """`cloudflared tunnel --url http://127.0.0.1:<port>`; uma thread le o stdout ate achar a URL.

    stdout via pipe (nao via arquivo) porque a URL do quick tunnel so aparece la; depois de
    capturada o resto vai para o miniapp.log.
    """
    base = base_dir or suite_dir()
    comando = ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{int(port)}", "--no-autoupdate"]
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
                    "stderr": subprocess.STDOUT, "text": True, "errors": "replace"}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(comando, **kwargs)
    except OSError:
        return None

    def _ler_saida() -> None:
        try:
            with open(base / "miniapp.log", "a", encoding="utf-8") as log:
                for linha in proc.stdout:  # type: ignore[union-attr]
                    achado = QUICK_URL_RE.search(linha)
                    if achado:
                        record_public_url(achado.group(0), base)
                        log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [TUNNEL] url publica anunciada\n")
        except Exception:
            pass

    threading.Thread(target=_ler_saida, daemon=True).start()
    return proc.pid


def ensure_tunnel(base_dir=None, *, port: int, starter: Callable[[], Optional[int]] = None,
                  clock: Callable[[], float] = time.time) -> dict:
    base = base_dir or suite_dir()
    try:
        modo = str(_effective("GATEKEEPER_MINIAPP_TUNNEL")[0] or "none").strip().lower()
    except Exception:
        modo = "none"
    if modo != "cloudflared":
        return {"ok": True, "code": "external", "reason": "tunel gerido fora da suite (ou ausente)"}
    atual = _ler(base)
    try:
        pid = int(atual.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid and pid_alive(pid):
        return {"ok": True, "code": "running", "reason": f"cloudflared vivo (pid {pid})"}
    pid_novo = (starter or (lambda: start_cloudflared(port, base)))()
    if pid_novo is None:
        return {"ok": False, "code": "spawn_failed", "reason": "cloudflared nao iniciou (instalado? no PATH?)"}
    atual["pid"] = pid_novo
    atual.setdefault("url", "")
    atual["ts"] = clock()
    atomic_write_json(base / TUNNEL_FILE, atual, mode=0o600)
    return {"ok": True, "code": "spawned", "reason": f"cloudflared iniciado (pid {pid_novo})"}
