"""Ligar a Mini App passo a passo (`gatekeeper-suite miniapp setup`), sem editar arquivo.

A página é só tela: os dados vão do celular direto para o computador do dono, pelo túnel. Por isso uma
página oficial única serve a todos, e quem preferir publica a própria cópia.
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Dict, Optional
from urllib.parse import urlsplit

from .i18n import tr

OFFICIAL_PAGE = "https://gvom.github.io/gatekeeper-suite/"
WAIT_S = 90.0


def https_url(value: str) -> str:
    """O endereço normalizado, ou '' se não for https com host e sem credencial, busca ou fragmento."""
    texto = str(value or "").strip()
    partes = urlsplit(texto)
    limpo = (partes.scheme == "https" and partes.hostname and not partes.username and not partes.password
             and not partes.query and not partes.fragment)
    return texto if limpo else ""


def cloudflared_hint(platform: str = sys.platform) -> str:
    if platform == "win32":
        return "winget install Cloudflare.cloudflared"
    if platform == "darwin":
        return "brew install cloudflared"
    return "https://github.com/cloudflare/cloudflared/releases"


def _ask_url(prompt, label: str) -> str:
    while True:
        url = https_url(prompt.text(label, required=True))
        if url:
            return url
        prompt.error(tr("Use um endereço https completo, sem ? nem #.", "Use a full https address, without ? or #."))


def _page(prompt) -> str:
    escolha = prompt.choose(tr("De onde abrir a página da Mini App?", "Where should the Mini App page come from?"), (
        tr("Página oficial (recomendado): é só a tela; os dados vão do celular direto para este computador",
           "Official page (recommended): only the screen; the data goes from the phone straight to this computer"),
        tr("Minha própria cópia, publicada por mim", "My own copy, published by me"),
    ))
    if escolha == 1:
        return OFFICIAL_PAGE
    prompt.info(tr("Gere os arquivos com `gatekeeper-suite miniapp export <pasta>` e publique em qualquer "
                   "hospedagem https.",
                   "Create the files with `gatekeeper-suite miniapp export <folder>` and publish them on any "
                   "https host."))
    return _ask_url(prompt, tr("Endereço da sua página", "Address of your page"))


def _tunnel(prompt, which: Callable[[str], Optional[str]]) -> Dict[str, str]:
    escolha = prompt.choose(tr("Como o celular chega neste computador?", "How does the phone reach this computer?"), (
        tr("Túnel gratuito da Cloudflare, sem conta (o endereço muda quando o computador reinicia)",
           "Free Cloudflare tunnel, no account (the address changes when the computer restarts)"),
        tr("Já tenho um endereço https fixo que aponta para a porta da API",
           "I already have a fixed https address that points to the API port"),
    ))
    if escolha == 2:
        url = _ask_url(prompt, tr("Endereço fixo", "Fixed address"))
        return {"GATEKEEPER_MINIAPP_TUNNEL": "none", "GATEKEEPER_MINIAPP_API_URL": url}
    if not which("cloudflared"):
        prompt.warning(tr("Falta instalar o `cloudflared`: {c}. A Mini App abre sozinha depois disso.",
                          "`cloudflared` is not installed yet: {c}. The Mini App opens by itself after that.",
                          c=cloudflared_hint()))
    return {"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared", "GATEKEEPER_MINIAPP_API_URL": ""}


def plan(prompt, *, page_url: str = "", api_url: str = "",
         which: Callable[[str], Optional[str]] = shutil.which) -> Dict[str, str]:
    """As chaves a gravar. Endereço passado na linha de comando não é perguntado de novo."""
    for url in (page_url, api_url):
        if url and not https_url(url):
            raise ValueError(url)
    tunel = ({"GATEKEEPER_MINIAPP_TUNNEL": "none", "GATEKEEPER_MINIAPP_API_URL": api_url} if api_url
             else None)
    pagina = page_url or _page(prompt)
    return {"GATEKEEPER_MINIAPP_STATIC_URL": pagina, **(tunel or _tunnel(prompt, which)),
            "GATEKEEPER_MINIAPP_SURFACE": "auto", "GATEKEEPER_MINIAPP_ENABLED": "true"}


def wait_public(url_of: Callable[[], str], probe: Callable[[str], bool], *, timeout: float = WAIT_S,
                clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> bool:
    fim = clock() + timeout
    while clock() < fim:
        url = url_of()
        if url and probe(url):
            return True
        sleep(3.0)
    return False


def export_page(destination: str, root: Path) -> int:
    """Copia a página para `destination`. Recusa pasta com conteúdo: pode ser o site de alguém."""
    origem = root / "miniapp" / "web"
    if not (origem / "index.html").is_file():
        raise FileNotFoundError(origem)
    destino = Path(destination).expanduser()
    if destino.exists() and any(destino.iterdir()):
        raise FileExistsError(destino)
    shutil.copytree(origem, destino, dirs_exist_ok=True, ignore=shutil.ignore_patterns("README.md"))
    return sum(1 for arquivo in destino.rglob("*") if arquivo.is_file())
