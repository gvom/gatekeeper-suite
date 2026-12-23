"""Publica `miniapp/web` do HEAD na branch gh-pages.

    python scripts/publish_miniapp.py            # so mostra o que seria publicado
    python scripts/publish_miniapp.py --push     # publica

Com `--with-api-address`, publica tambem `api.json` com GATEKEEPER_MINIAPP_API_URL: a pagina so fala
com esse host e um botao antigo do chat continua abrindo. O endereco (nome do computador e da rede)
fica PUBLICO, inclusive no historico da gh-pages; por isso nao e o padrao.
Cada publicacao e um commit novo em cima do anterior, sem force.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PAGE = "miniapp/web"
BRANCH = "gh-pages"


class PublishError(RuntimeError):
    """Publicacao recusada antes de qualquer envio."""


def _git(repo: Path, *args: str, stdin: Optional[str] = None, env: Optional[dict] = None) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", input=stdin, env={**os.environ, **(env or {})})
    if r.returncode != 0:
        raise PublishError(f"git {args[0]}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def fixed_origin(url: str) -> str:
    """`https://host[:porta]`, ou '' se nao ha endereco fixo. Mesma regra que a pagina aplica."""
    if not url:
        return ""
    p = urlsplit(url)
    if (p.scheme != "https" or not p.hostname or p.username or p.password
            or p.path not in ("", "/") or p.query or p.fragment):
        raise PublishError(f"endereco fixo invalido: {p.scheme}://{p.hostname or ''} deve ser so https e host")
    return f"https://{p.netloc}"


def _tree(repo: Path, origem: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(repo, "read-tree", f"HEAD:{PAGE}", env=env)
        if origem:
            blob = _git(repo, "hash-object", "-w", "--stdin", stdin=json.dumps({"api": origem}) + "\n")
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},api.json", env=env)
        return _git(repo, "write-tree", env=env)


def publish(repo: Path, api_url: str, *, push: bool) -> str:
    """Monta o commit da pagina e, com `push`, envia. Devolve o commit."""
    origem = fixed_origin(api_url)
    if _git(repo, "status", "--porcelain", "--", PAGE):
        raise PublishError(f"{PAGE} tem alteracao nao commitada; a pagina publicada e a do HEAD")
    pai = ""
    if _git(repo, "ls-remote", "--heads", "origin", BRANCH):
        _git(repo, "fetch", "-q", "origin", f"refs/heads/{BRANCH}")
        pai = _git(repo, "rev-parse", "FETCH_HEAD")
    commit = _git(repo, "commit-tree", _tree(repo, origem), *(("-p", pai) if pai else ()),
                  "-m", f"publish Mini App from {_git(repo, 'rev-parse', '--short', 'HEAD')}")
    if push:
        _git(repo, "push", "-q", "origin", f"{commit}:refs/heads/{BRANCH}")
    return commit


def _configured_api_url() -> str:
    sys.path.insert(0, str(ROOT))
    from suite_core.miniapp.tunnel import _effective
    return str(_effective("GATEKEEPER_MINIAPP_API_URL")[0] or "").strip()


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--push", action="store_true", help="envia para origin/gh-pages")
    args.add_argument("--with-api-address", action="store_true",
                      help="torna publico o endereco do tunel, em api.json")
    opcoes = args.parse_args()
    try:
        url = _configured_api_url() if opcoes.with_api_address else ""
        commit = publish(ROOT, url, push=opcoes.push)
    except PublishError as erro:
        print(f"nao publicado: {erro}", file=sys.stderr)
        return 1
    print(f"{'publicado' if opcoes.push else 'pronto (sem --push nada foi enviado)'}: {commit[:12]}"
          f" | api.json: {fixed_origin(url) or 'nao'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
