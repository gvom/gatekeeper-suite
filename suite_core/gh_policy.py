"""Comandos `gh`/`glab`: o que so le, o que e entrega da tarefa e o que nao tem volta.

Lista fechada: subcomando ou opcao fora dela conta como desconhecido, nunca como inofensivo.
"""
from __future__ import annotations

import os
import re
from typing import Callable, List, Optional, Sequence, Tuple

_READ = {
    "pr": {"list", "view", "status", "diff", "checks"},
    "issue": {"list", "view", "status"},
    "repo": {"list", "view"},
    "run": {"list", "view", "watch"},
    "workflow": {"list", "view"},
    "release": {"list", "view"},
    "label": {"list"}, "extension": {"list"}, "auth": {"status"},
    "cache": {"list"}, "secret": {"list"}, "variable": {"list"}, "config": {"get", "list"},
    "ruleset": {"view", "list", "check"},
}
_DELIVERY = {"pr": {"create", "edit", "comment", "ready"}, "issue": {"create", "edit", "comment"}}
# Mudam algo, mas da para desfazer: seguem para a analise comum.
_REVERSIBLE = {"pr": {"checkout", "close", "reopen", "review", "update-branch", "lock", "unlock"},
               "issue": {"close", "reopen", "develop", "pin", "unpin"}, "repo": {"clone"},
               "label": {"create"}, "run": {"download"}}
_FINAL = {
    ("pr", "merge"): "merge", ("mr", "merge"): "merge", ("repo", "delete"): "delete",
    ("repo", "archive"): "delete", ("release", "create"): "deploy", ("release", "edit"): "deploy",
    ("release", "upload"): "deploy", ("release", "delete"): "delete", ("workflow", "run"): "deploy",
    ("issue", "delete"): "delete", ("run", "rerun"): "deploy",
}
_VALUE_FLAGS = frozenset({
    "--title", "-t", "--body", "-b", "--base", "-B", "--head", "-H", "--assignee", "-a", "--label",
    "-l", "--reviewer", "-r", "--milestone", "-m", "--body-file", "-F", "--add-label",
    "--remove-label", "--add-reviewer", "--remove-reviewer", "--add-assignee", "--remove-assignee"})
_PLAIN_FLAGS = frozenset({"--draft", "-d", "--fill", "-f", "--fill-first", "--fill-verbose", "--undo"})
_API_READ_VALUE = frozenset({"--jq", "-q", "--template", "-t", "--cache"})
_API_READ_PLAIN = frozenset({"--paginate", "--slurp", "--include", "-i", "--silent", "--verbose"})
_API_VALUE_FLAGS = _API_READ_VALUE | {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header",
                                      "--input", "--hostname", "-p", "--preview"}
_API_TARGET = re.compile(r"/pulls/(\d+)/merge$|/git/refs/(?:heads|tags)/(.+)$")
_API_COMMENT = re.compile(r"^/?repos/[^/]+/[^/]+/(?:pulls|issues)/\d+(?:/(?:comments|reviews|labels"
                          r"|assignees|requested_reviewers))?(?:/\d+/replies)?$")
_GRAPHQL_SAFE = frozenset({"resolveReviewThread", "unresolveReviewThread", "addComment",
                           "addPullRequestReviewThreadReply", "addPullRequestReviewComment"})


def _without_repo(argv: Sequence[str]) -> Tuple[List[str], bool]:
    """Argumentos sem `-R/--repo`, e se havia um."""
    saida, i, achou = [], 1, False
    while i < len(argv):
        a = argv[i]
        if a in ("-R", "--repo"):
            achou, i = True, i + 2
            continue
        if re.match(r"-R.|--repo=", a):
            achou, i = True, i + 1
            continue
        saida.append(a)
        i += 1
    return saida, achou


def _api_route(args: Sequence[str]) -> str:
    """Rota do `gh api`, em qualquer posicao; '' se nao houver exatamente uma."""
    rotas, i = [], 0
    while i < len(args):
        a = args[i]
        if not a.startswith("-"):
            rotas.append(a)
        elif a in _API_VALUE_FLAGS:
            i += 1
        i += 1
    return rotas[0] if len(rotas) == 1 else ""


def _api_kind(args: Sequence[str]) -> Optional[str]:
    """Tipo da chamada `gh api` que escreve; None se ela so le ou so comenta."""
    if api_reads(args):
        return None
    texto = " ".join(args)
    if "graphql" in args and any(re.match(r"--input", a) for a in args):
        return "unknown"  # a consulta esta num arquivo
    metodo = re.search(r"(?:^|\s)-\w*X[ =]?(\w+)|--method[ =](\w+)", texto)
    verbo = (metodo.group(1) or metodo.group(2)).upper() if metodo else "POST"
    if verbo == "DELETE":
        return "delete"
    rota = _api_route(args)
    graphql = rota == "graphql"
    onde = texto if graphql or not rota else rota
    if re.search(r"/merges?\b|mergePullRequest|mergeBranch", onde):
        return "merge"
    if "/dispatches" in onde:
        return "deploy"
    if graphql:
        mutacoes = set(re.findall(r"\b([a-z]\w+)\s*\(\s*input\s*:", texto))
        return None if "mutation" in texto and mutacoes and mutacoes <= _GRAPHQL_SAFE else (
            "unknown" if "mutation" in texto or "@" in texto else None)
    if args and verbo in ("POST", "PATCH", "PUT") and _API_COMMENT.match(rota):
        return None
    return "unknown"


def irreversible_kind(argv: Sequence[str]) -> Optional[Tuple[str, str]]:
    """(tipo, alvo) quando o comando nao tem volta ou nao esta na lista; None se esta tudo bem."""
    args, _ = _without_repo(argv)
    pos = [a for a in args if not a.startswith("-")]
    if not args or args[0] in ("--version", "--help", "help", "version") or "--help" in args:
        return None
    if args[0] != (pos[0] if pos else ""):
        return "unknown", "gh"
    grupo, sub = pos[0].lower(), (args[1].lower() if len(args) > 1 else "")
    if grupo == "api":
        tipo = _api_kind(args[1:])
        alvo = _API_TARGET.search(_api_route(args[1:]))
        return (tipo, next(g for g in alvo.groups() if g) if alvo else "gh api") if tipo else None
    if (grupo, sub) in _FINAL:
        return _FINAL[(grupo, sub)], " ".join(pos[2:3])
    if any(re.match(r"--delete|--yes$", a) for a in args) or (
            sub == "close" and any(re.match(r"-\w*d", a) for a in args)):
        return "delete", " ".join(pos[2:3])
    if is_read_only(argv) or sub in _DELIVERY.get(grupo, ()) or sub in _REVERSIBLE.get(grupo, ()):
        return None
    if grupo in _READ and not sub:
        return None
    return "unknown", " ".join(pos[:2])


def api_reads(args: Sequence[str]) -> bool:
    """`gh api <rota>` so com opcoes de leitura. Opcoes combinadas (`-iXDELETE`) nao entram."""
    rota, i = 0, 0
    while i < len(args):
        a = args[i]
        nome, sep, valor = a.partition("=")
        if a in _API_READ_PLAIN:
            i += 1
        elif nome in _API_READ_VALUE:
            i += 1 if sep else 2
        elif nome in ("-X", "--method"):
            valor = valor if sep else (args[i + 1] if i + 1 < len(args) else "")
            if valor.upper() != "GET":
                return False
            i += 1 if sep else 2
        elif not a.startswith("-"):
            rota, i = rota + 1, i + 1
        else:
            return False
    return rota == 1 and "graphql" not in args


def is_read_only(argv: Sequence[str]) -> bool:
    if len(argv) < 2:
        return False
    grupo, resto = argv[1].lower(), argv[2:]
    if grupo in ("status", "search"):
        return True
    if grupo == "api":
        return api_reads(resto)
    if grupo == "auth" and any(re.match(r"--show-token|-\w*t", a) for a in resto):
        return False
    return bool(resto) and resto[0].lower() in _READ.get(grupo, ())


def _safe_file(arquivo: str, cwd: str, is_sensitive: Callable[[str], bool]) -> bool:
    """Arquivo do proprio projeto. `os.path.isabs('/etc/x')` e False no Windows, dai o prefixo."""
    if not arquivo or arquivo[0] in "-/\\~" or ":" in arquivo or is_sensitive(arquivo):
        return False
    base = os.path.normcase(os.path.realpath(cwd or os.getcwd()))
    alvo = os.path.normcase(os.path.realpath(os.path.join(base, arquivo)))
    return alvo.startswith(base + os.sep) and not is_sensitive(alvo)


def is_delivery(argv: Sequence[str], cwd: str, is_sensitive: Callable[[str], bool]) -> bool:
    """Abrir, editar ou comentar PR/issue do proprio repositorio, so com opcoes conhecidas."""
    if len(argv) < 3 or argv[2].lower() not in _DELIVERY.get(argv[1].lower(), ()):
        return False
    i = 3
    while i < len(argv):
        nome, sep, valor = argv[i].partition("=") if argv[i].startswith("--") else (argv[i], "", "")
        if nome in _PLAIN_FLAGS and not sep:
            i += 1
        elif nome in _VALUE_FLAGS:
            if not sep:
                i += 1
                valor = argv[i] if i < len(argv) else ""
            if nome in ("--body-file", "-F") and not _safe_file(valor, cwd, is_sensitive):
                return False
            i += 1
        elif re.fullmatch(r"#?\d+", nome):
            i += 1
        else:
            return False
    return True
