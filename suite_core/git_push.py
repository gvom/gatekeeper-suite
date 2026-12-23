"""Leitura de um `git push`: para onde vai e se tem volta. Nada aqui publica nem altera o repo."""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from . import no_window

_PROTECTED = re.compile(
    r"^(?:master|main|trunk|develop|development|production|prod|producao|staging|stage|homolog"
    r"|homologacao|release|gh-pages|(?:release|hotfix)/.+)$", re.IGNORECASE)
_DANGER_LONG = ("--force", "--force-with-lease", "--force-if-includes", "--delete", "--mirror",
                "--all", "--branches", "--prune", "--tags", "--follow-tags")
_KIND_LONG = {"--all": "protected", "--branches": "protected", "--tags": "deploy", "--follow-tags": "deploy"}
_SAFE_LONG = frozenset({"--set-upstream", "--verbose", "--quiet", "--progress", "--no-progress",
                        "--porcelain", "--dry-run", "--atomic", "--ipv4", "--ipv6"})
_PLAIN_REMOTE = re.compile(r"^[\w][\w.-]*$")
PLAIN_REF = re.compile(r"^[\w][\w./-]*$")
_VERSION = re.compile(r"^v?\d+(?:\.\d+)+")
_VALUE_FLAGS = frozenset({"--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix",
                          "--config-env"})


@dataclass(frozen=True)
class Irreversible:
    """`kind`: force, protected, delete, merge, deploy ou unknown. `target`: o que sera afetado."""
    kind: str
    target: str = ""


@dataclass(frozen=True)
class Git:
    op: str
    args: Tuple[str, ...]
    folder: str
    plain: bool
    config: str = ""


def parse_git(argv: Sequence[str], cwd: str) -> Git:
    i, folder, plain, config = 1, cwd, True, []
    while i < len(argv) and argv[i].startswith("-"):
        a = argv[i]
        if a == "-C" and i + 1 < len(argv):
            folder, i = join_path(folder, argv[i + 1]), i + 2
        elif a == "-c" or a in _VALUE_FLAGS:
            config += list(argv[i + 1:i + 2])
            plain, i = False, i + 2
        else:
            plain, i = plain and a in ("--no-pager",), i + 1
    return Git(argv[i].lower() if i < len(argv) else "", tuple(argv[i + 1:]), folder, plain, " ".join(config))


def join_path(base: str, sub: str) -> str:
    sub = os.path.expanduser(re.sub(r"^/([A-Za-z])/", r"\1:/", sub) if os.name == "nt" else sub)
    return os.path.normpath(os.path.join(base or ".", sub))


# Ligado so pelo hook, que vive uma decisao: o repo nao muda no meio dela.
MEMO: Optional[dict] = None


def run_git(folder: str, *args: str) -> Optional[str]:
    if MEMO is None:
        return _run_git(folder, *args)
    chave = (folder, args)
    if chave not in MEMO:
        MEMO[chave] = _run_git(folder, *args)
    return MEMO[chave]


def _run_git(folder: str, *args: str) -> Optional[str]:
    try:
        r = subprocess.run(["git", "-C", folder or ".", *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=5,
                           stdin=subprocess.DEVNULL, **no_window.run_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip("\n") if r.returncode == 0 else None


def current_branch(folder: str) -> str:
    return run_git(folder, "symbolic-ref", "--short", "HEAD") or ""


def _push_config(folder: str) -> dict:
    saida = run_git(folder, "config", "--get-regexp",
                    r"^(push\.default|remote\..*\.(push|mirror)|branch\..*\.merge)$") or ""
    return dict(linha.partition(" ")[::2] for linha in saida.splitlines())


def _implicit_target(folder: str, branch: str, named: bool = False) -> str:
    """Branch remota de um push sem destino explicito; '' quando nao da para saber.

    Vale tambem para `git push origin feat/x` (`named`): sem `:`, o git ainda aplica
    `remote.<nome>.push` e, com `push.default=upstream`, a branch de merge configurada.
    """
    config = _push_config(folder)
    if not branch or any(re.match(r"remote\..*\.(?:push|mirror)$", k) for k in config):
        return ""
    modo = config.get("push.default", "simple").lower()
    if modo in ("upstream", "tracking"):
        return _short(config.get(f"branch.{branch}.merge", branch if named else ""))
    return branch if named or modo in ("simple", "current") else ""


def _short(ref: str) -> str:
    """`refs/heads/x` e `heads/x` sao a branch `x`."""
    return re.sub(r"^(?:refs/)?heads/", "", ref)


def is_protected_name(branch: str) -> bool:
    return _PROTECTED.match(_short(branch)) is not None


def _is_protected(folder: str, remote: str, branch: str) -> bool:
    if is_protected_name(branch):
        return True
    padrao = run_git(folder, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD") or ""
    return bool(padrao) and padrao.partition("/")[2].lower() == branch.lower()


def _is_tag(folder: str, nome: str, criadas: Sequence[str]) -> bool:
    return (nome in criadas or nome.startswith("tags/") or _VERSION.match(nome) is not None
            or run_git(folder, "show-ref", "--verify", f"refs/tags/{nome}") is not None)


def _split_args(args: Sequence[str]) -> Tuple[List[str], str, bool]:
    """(posicionais, tipo perigoso pedido por opcao, so opcoes conhecidas)."""
    posicionais: List[str] = []
    tipo, livre = "", True
    for i, a in enumerate(args):
        if a == "--":
            posicionais.extend(args[i + 1:])
            break
        if a.startswith("--"):
            nome = a.split("=", 1)[0].lower()
            # O git aceita abreviacao (`--forc`), entao o prefixo tambem conta.
            perigo = next((d for d in _DANGER_LONG if len(nome) > 3 and d.startswith(nome)), "")
            if perigo and nome not in _SAFE_LONG:
                tipo = tipo or _KIND_LONG.get(perigo) or (
                    "force" if perigo.startswith("--force") else "delete")
            livre = livre and nome in _SAFE_LONG
        elif a.startswith("-") and len(a) > 1:
            if not a.startswith("-o"):
                tipo = tipo or ("force" if "f" in a[1:] else "delete" if "d" in a[1:] else "")
            livre = livre and re.fullmatch(r"-[uvqn46]+", a) is not None
        else:
            posicionais.append(a)
    return posicionais, tipo, livre


def _ref_verdict(git: Git, remoto: str, ref: str, atuais: Sequence[str],
                 tags: Sequence[str]) -> Tuple[str, List[str], bool]:
    """(tipo, branches de destino, resolvido) de um refspec."""
    tipo = "force" if ref.startswith("+") else ""
    origem, sep, destino = ref.lstrip("+").partition(":")
    if sep and not origem:
        return "delete", [_short(destino)], True
    if "*" in ref:
        return tipo or "protected", [], False
    if sep:
        destinos = list(atuais) if destino in ("HEAD", "@") else [_short(destino)]
    elif origem in ("HEAD", "@"):
        destinos = list(atuais)
    else:
        destinos = [_implicit_target(git.folder, _short(origem), named=True)]
    if not tipo and any(_is_tag(git.folder, d, tags) for d in {*destinos, _short(origem)}):
        return "deploy", destinos, True
    ok = bool(destinos) and all(PLAIN_REF.match(d) and not d.startswith("refs/") for d in destinos)
    if not tipo and any(_is_protected(git.folder, remoto, d) for d in destinos):
        tipo = "protected"
    return tipo, destinos, ok


def push_verdict(git: Git, branches: Optional[Sequence[str]] = None,
                 tags: Sequence[str] = ()) -> Tuple[Optional[Irreversible], bool]:
    """(irreversivel, destino resolvido e livre). `branches`: onde a linha pode estar na hora."""
    posicionais, tipo, livre = _split_args(git.args)
    livre = livre and git.plain
    remoto = posicionais[0] if posicionais else "origin"
    if re.search(r"://|^[\w.-]+@[\w.-]+:", remoto):
        return Irreversible(tipo or "protected", remoto), False
    livre = livre and _PLAIN_REMOTE.match(remoto) is not None
    atuais = list(branches) if branches is not None else [current_branch(git.folder)]
    alvos: List[str] = []
    for ref in posicionais[1:]:
        t, destinos, ok = _ref_verdict(git, remoto, ref, atuais, tags)
        tipo, livre = tipo or t, livre and ok
        alvos += [d for d in destinos if d]
    if len(posicionais) < 2:
        alvos = [_implicit_target(git.folder, b) for b in atuais]
        livre = livre and bool(alvos) and all(alvos)
        if not tipo and any(a and _is_protected(git.folder, remoto, a) for a in alvos):
            tipo = "protected"
    if tipo:
        return Irreversible(tipo, " ".join(a for a in alvos if a)), False
    return None, livre
