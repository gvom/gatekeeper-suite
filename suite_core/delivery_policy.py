"""Publicacao: o que e entrega normal de tarefa e o que nao tem volta (GATE-20261223-06).

Entrega normal (commit, push de branch de trabalho, abrir/editar/comentar PR) segue sem pergunta.
O que muda branch protegida, reescreve historico, faz merge, publica ou apaga e marcado como
irreversivel: no modo manual vira pergunta; no autonomo, so roda se o dono pediu com todas as letras.

A regra e fechada: uma linha que fala de publicar e nao pode ser lida por inteiro (variavel, branch
que so se sabe na hora, comando dentro de outro programa) sai como `unknown`, que tambem barra.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Set, Tuple

from . import gh_policy, git_push
from .git_push import Git, Irreversible, current_branch, join_path, parse_git, push_verdict, run_git
from .shell_split import (Segment, drop_comments, drop_inert_heredocs, inline_quoted_heredocs, is_filter,
                          program_name, sed_only_prints, split_strict, unwrap, walk)

__all__ = ["Irreversible", "irreversible", "routine_delivery", "gh_is_read_only", "mcp_kind",
           "mcp_irreversible", "mcp_ticket", "git_only_reads"]
gh_is_read_only = gh_policy.is_read_only

_SECRET_FILE = re.compile(r"(?:^|[/\\])(?:\.env(?:\.(?!example|sample|template)[\w.-]+)?|id_(?:rsa|ed25519|ecdsa|dsa)"
                          r"|\.npmrc|\.netrc|credentials(?:\.json)?|[^/\\]+\.(?:pem|key|p12|pfx|jks|keystore))$",
                          re.IGNORECASE)

# ── A linha fala de publicar? ───────────────────────────────────────────────────────────────────
_GIT_WORD = re.compile(r"\bgit\b", re.IGNORECASE)
_GIT_PUBLISH = re.compile(r"\b(?:push|send-pack|dcommit)\b", re.IGNORECASE)
_GIT_BUILT = re.compile(
    r"\bgit(?:\s+-\S+(?:\s+[^-\s]\S*)?)*\s+\$|[$*?\[\])}@]\S*\s+(?:-\S+\s+)*push\b|\$\{?\w+\}?\s+push\b",
    re.IGNORECASE)
_GH_WORD = re.compile(r"\b(?:gh|glab)\b", re.IGNORECASE)
_GH_PUBLISH = re.compile(
    r"\b(?:merge|merges|delete|archive|release|workflow|rerun|transfer|rename|secret|variable|mutation)\b"
    r"|--delete|\bapi\b[\s\S]*?\s(?:-\w*[XfF]|--(?:method|field|raw-field|input))", re.IGNORECASE)
_DEPLOY = re.compile(
    r"\b(npm|pnpm|yarn|bun|cargo|poetry|uv|lerna|gradle|gradlew)\b(?:\s+\S+)*?\s+:?publish\b"
    r"|\b(docker|podman)\b(?=.*(?:\s(?:push)\b|\s--push\b))|\b(gem)\s+push\b|\b(twine)\s+upload\b"
    r"|\b(vercel|netlify)\b(?=.*(?:\s--prod\b|\s(?:deploy|promote|rollback)\b))"
    r"|\b(terraform|tofu|terragrunt)\b(?=.*\s(?:apply|destroy)\b)|\b(pulumi)\s+(?:up|destroy)\b"
    r"|\b(kubectl|oc)\b(?=.*\s(?:apply|delete|rollout|scale|patch|replace|set)\b)"
    r"|\b(helm)\b(?=.*\s(?:install|upgrade|uninstall|rollback)\b)"
    r"|\b(serverless|sls|sam|cdk|firebase|fly|flyctl|railway|gcloud|wrangler|mvn|mvnw)\b(?=.*\sdeploy\b)"
    r"|\b(ansible-playbook)\b", re.IGNORECASE)
# So mostram o texto que recebem.
_INERT = frozenset({"grep", "rg", "cat", "head", "tail", "echo", "printf", "ls", "wc", "test", "[",
                    "cd", "jq", "diff", "true", "mkdir", "touch", "for", "done", "fi", "esac", "case", "in"})
_CD = frozenset({"cd", "pushd", "set-location", "sl", "push-location", "chdir"})
# Palavra que o shell ainda vai montar: variavel, substituicao ou curinga.
_DYNAMIC = re.compile(r"[$`*?\[{]")
_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "eval", "source", ".", "powershell", "pwsh", "cmd"})


def _plain(texto: str) -> str:
    """Sem aspas nem escapes: `g''it` e `g\\it` sao `git` para o shell."""
    return re.sub(r"\\\n|['\"\\`^]", "", texto)


def _talks(texto: str) -> bool:
    # Procura a partir da primeira ocorrencia: repetir por ocorrencia ficava quadratico.
    for palavra, publica in ((_GIT_WORD, _GIT_PUBLISH), (_GH_WORD, _GH_PUBLISH)):
        inicio = palavra.search(texto)
        if inicio and publica.search(texto, inicio.end()):
            return True
    return bool(_GIT_BUILT.search(texto) or _DEPLOY.search(texto))


# ── git ─────────────────────────────────────────────────────────────────────────────────────────
# Nao publicam. Fora daqui, `git <op>` e apelido ou comando que nao conheco.
_KNOWN_OPS = frozenset(
    "add am apply archive bisect blame branch cat-file checkout cherry cherry-pick clean clone commit "
    "config describe diff difftool fetch for-each-ref format-patch fsck gc grep help init log ls-files "
    "ls-remote ls-tree maintenance merge merge-base merge-file mergetool mv name-rev notes pull push "
    "range-diff rebase reflog remote reset restore rev-list rev-parse revert rm shortlog show show-ref "
    "sparse-checkout stash status switch symbolic-ref tag update-index update-ref var verify-commit "
    "version whatchanged worktree".split())
_KEEPS_BRANCH = frozenset(
    "add am apply blame cat-file cherry-pick commit describe diff fetch for-each-ref grep log ls-files "
    "ls-remote ls-tree merge merge-base mv pull push rebase reset restore rev-list rev-parse revert rm "
    "shortlog show show-ref stash status clean reflog".split())


@dataclass(frozen=True)
class _State:
    """Onde a linha pode estar: pasta, branches possiveis (None = a atual) e tags criadas nela."""
    folder: str
    branches: Optional[Tuple[str, ...]] = None
    known: bool = True
    tags: Tuple[str, ...] = ()

    def possible(self) -> Tuple[str, ...]:
        return self.branches if self.branches is not None else (current_branch(self.folder),)


def _join_states(antes: _State, depois: _State) -> _State:
    """Fim de uma cadeia de `&&`: ela pode ter parado em qualquer ponto, entao vale o antes e o depois."""
    pasta_ok = antes.folder == depois.folder or os.path.isdir(depois.folder)
    branches = depois.branches
    if antes.branches != depois.branches:
        branches = tuple(dict.fromkeys(antes.possible() + depois.possible()))
    return replace(depois, branches=branches, known=depois.known and pasta_ok)


def _after_git(git: Git, st: _State) -> _State:
    """Estado depois do comando: quem troca de branch ou mexe no remoto muda o destino do push."""
    args = git.args
    livres = [a for a in args if not a.startswith("-")]
    if git.op in ("checkout", "switch"):
        if len(args) in (2, 3) and args[0] in ("-b", "-B", "-c", "-C") and not args[1].startswith("-"):
            return replace(st, branches=(args[1],))
        if len(args) == 1 and livres:
            return replace(st, branches=tuple(b for b in st.possible() if b) + (args[0],))
        return st if "--" in args[:1] else replace(st, known=False)
    if git.op == "tag":
        return replace(st, tags=st.tags + tuple(livres))
    if git.op == "rebase" and len(livres) > 1:
        return replace(st, known=False)  # `git rebase <base> <branch>` troca de branch
    leitura = (not args or args[0] in ("-v", "show", "get-url", "--get", "--list", "-l", "--show-current",
                                       "-a", "-r", "-vv", "list"))
    if git.op in _KEEPS_BRANCH and args[:1] != ("branch",) or leitura:
        return st
    return replace(st, known=False)


def _alias_publishes(op: str, folder: str) -> bool:
    valor = run_git(folder, "config", f"alias.{op}")
    return valor is not None and (valor.startswith("!") or re.search(r"push|send-pack", valor) is not None)


def _scan_git(git: Git, st: _State, texto: str, piped: bool) -> Optional[Irreversible]:
    if _DYNAMIC.search(git.op) or (piped and git.op in ("", "push")):
        return Irreversible("unknown", "git")  # subcomando ou destino so se sabe na hora
    if git.op == "push":
        achado, livre = push_verdict(git, st.branches, st.tags)
        if achado:
            return achado
        return None if livre and st.known else Irreversible("unknown", "git push")
    if git.op not in _KNOWN_OPS and git.op:
        return Irreversible("unknown", f"git {git.op}") if (
            _talks(texto) or _alias_publishes(git.op, git.folder)) else None
    corpo = " ".join(git.args)
    if (git.config or git.op in ("rebase", "bisect", "difftool", "mergetool")) and re.search(
            r"\bpush\b", _plain(f"{git.config} {corpo}")):
        return Irreversible("unknown", f"git {git.op}")
    return None


def _scan_gh(argv: Sequence[str], piped: bool) -> Optional[Irreversible]:
    tipo = gh_policy.irreversible_kind(argv)
    if tipo:
        return Irreversible(*tipo)
    sem_alvo = len(argv) < 3 or argv[1].lower() == "api"
    return Irreversible("unknown", "gh") if piped and sem_alvo else None


def _scan(segs: Sequence[Segment], cwd: str, texto: str) -> Optional[Irreversible]:
    st = inicio = _State(cwd)
    for s in segs:
        if s.op != "&&":
            st = inicio = _join_states(inicio, st)
        argv = unwrap(s.argv)
        if any(re.match(r"GIT_\w+=", a) for a in s.argv[:len(s.argv) - len(argv)] + argv[1:2]):
            st = replace(st, known=False)
        if not argv:
            continue
        nome = program_name(argv[0])
        achado, novo = None, st
        if nome in _CD:
            novo = (replace(st, folder=join_path(st.folder, argv[1])) if len(argv) == 2
                    else replace(st, known=False))
        elif nome in ("popd", "pop-location"):
            novo = replace(st, known=False)
        elif nome == "git":
            git = parse_git(argv, st.folder)
            achado = _scan_git(git, st, texto, s.piped)
            novo = _after_git(git, st)
        elif nome in ("gh", "glab"):
            achado = _scan_gh(argv, s.piped)
            if argv[1:3] == ("pr", "checkout"):
                novo = replace(st, known=False)
        else:
            achado = _scan_other(argv, nome, s.piped or "<<" in s.writes, texto)
        if achado:
            return achado
        if not s.alone:
            st = novo
        elif nome == "git" and novo != st:
            st = replace(st, known=False)  # troca de branch correndo em paralelo
    return None


def _only_quotes(argv: Sequence[str], nome: str) -> bool:
    """Programa que so mostra ou procura o texto que recebe."""
    if nome in _INERT:
        return True
    if nome == "sed":
        return sed_only_prints(argv[1:])
    if nome == "awk":
        return not re.search(r"system|getline|[|>]", " ".join(argv[1:]))
    return nome == "pytest" or (nome.startswith("python") and argv[1:2] == ("-m",)
                                and argv[2:3] in (("pytest",), ("unittest",)))


def _scan_other(argv: Sequence[str], nome: str, fed: bool, texto: str) -> Optional[Irreversible]:
    if _only_quotes(tuple(argv), nome):
        return None
    linha = _plain(" ".join((nome,) + tuple(argv[1:])))
    deploy = _DEPLOY.match(re.sub(r"^(?:npx|bunx|uvx|pnpx)\s+(?:-\S+\s+)*", "", linha))
    if deploy:
        return None if "--dry-run" in argv else Irreversible(
            "deploy", next(g for g in deploy.groups() if g).lower())
    fala = _talks(texto)
    if _talks(linha) or (fala and (_DYNAMIC.search(argv[0]) or (nome in _SHELLS and fed))):
        return Irreversible("unknown", nome)
    return None


def _runs_what_it_wrote(segs: Sequence[Segment]) -> bool:
    """`echo 'git push -f' > x.sh; bash x.sh`, ou texto gravado como hook do git."""
    gravados = [w.replace("\\", "/") for s in segs for w in s.writes if not w.startswith(("&", "<"))]
    if any("hooks/" in w for w in gravados):
        return True
    nomes = {w.rsplit("/", 1)[-1] for w in gravados if w != "/dev/null"}
    return any(a.replace("\\", "/").rsplit("/", 1)[-1] in nomes
               for s in segs if s.argv and s.name not in ("git", "gh") and not _only_quotes(s.argv, s.name)
               for a in s.argv)


def irreversible(command: str, cwd: str = "") -> Optional[Irreversible]:
    """Primeira publicacao sem volta, ou que nao da para provar inofensiva, em qualquer nivel."""
    command = drop_comments(command)
    limpo = inline_quoted_heredocs(command)
    visivel, codigos = drop_inert_heredocs(command if limpo is None else limpo)
    texto = _plain("\n".join([visivel] + [corpo for _p, corpo in codigos]))
    fala = _talks(texto) or (visivel != command and _talks(_plain(command)))
    if not fala and not re.search(r"\b(?:git|gh|glab)\b", texto, re.IGNORECASE):
        return None
    segs = split_strict(command)
    if segs is not None:
        return _scan(segs, cwd, texto)
    segs = walk(command)
    if segs is None:
        return Irreversible("unknown") if _talks(texto) else None
    achado = _scan(segs, cwd, texto)
    if achado:
        return achado
    return Irreversible("unknown") if fala and _runs_what_it_wrote(segs) else None


# ── Entrega normal ──────────────────────────────────────────────────────────────────────────────
_LOOK = r"-\d+|-[pnsU]\d*|--(?:stat|shortstat|oneline|name-only|name-status|cached|staged|check|graph" \
        r"|decorate|all|no-color|no-merges|(?:format|pretty|max-count|since|grep)=.*|grep)"
_SAFE_FLAGS = {
    "status": r"-[sbuv]+|--(?:short|branch|long|porcelain(?:=v?[12])?|untracked-files(?:=\w+)?)",
    "diff": _LOOK, "log": _LOOK, "show": _LOOK,
    "fetch": r"-[pqt]+|--(?:prune|quiet|tags|all)",
    "pull": r"-[qr]|--(?:rebase|ff-only|no-rebase|quiet|autostash)",
    "add": r"-[AuNv]+|--(?:all|update|intent-to-add|verbose)?",
    "rev-parse": r"--(?:abbrev-ref|short|show-toplevel|verify|symbolic-full-name)(?:=\w+)?",
    "ls-files": r"-[momcdst]+|--(?:others|modified|cached|deleted|exclude-standard|stage)",
    "branch": r"-[arv]+|--(?:show-current|list|all)",
}
_READ_OPS = frozenset({"status", "diff", "log", "show", "rev-parse", "ls-files", "branch"})
_COMMIT_FLAG = re.compile(r"-[aqsv]+|--(?:all|quiet|signoff|verbose|allow-empty|no-edit)|--message=.*")


def _safe_git_args(git: Git, is_sensitive) -> bool:
    if git.op == "commit":
        return _safe_commit(git, is_sensitive)
    if git.op in ("checkout", "switch"):
        return (len(git.args) in (2, 3) and git.args[0] in ("-b", "-c")
                and all(git_push.PLAIN_REF.match(a) for a in git.args[1:]))
    padrao = _SAFE_FLAGS.get(git.op)
    if padrao is None:
        return False
    livres = [a for a in git.args if not a.startswith("-")]
    if any(a.startswith("-") and not re.fullmatch(padrao, a) for a in git.args):
        return False
    if git.op == "branch":
        return not livres
    if git.op in ("fetch", "pull"):
        return all(git_push.PLAIN_REF.match(a) for a in livres)
    if git.op == "add":
        return not any(_SECRET_FILE.search(a) for a in livres) and not _secret_pending(git.folder)
    return True


def _safe_commit(git: Git, is_sensitive) -> bool:
    i = 0
    while i < len(git.args):
        a = git.args[i]
        i += 1
        if re.fullmatch(r"-[aqsv]*m|--message", a):
            i += 1
        elif a in ("-F", "--file"):
            if not gh_policy._safe_file(git.args[i] if i < len(git.args) else "", git.folder, is_sensitive):
                return False
            i += 1
        elif a.startswith("-") and not _COMMIT_FLAG.fullmatch(a) and a != "--":
            return False
        elif _SECRET_FILE.search(a):
            return False
    return True


def _secret_pending(folder: str) -> bool:
    """Ha arquivo de credencial novo ou alterado que um `git add` geral levaria? Na duvida, sim."""
    saida = run_git(folder, "status", "--porcelain", "-uall")
    return saida is None or any(_SECRET_FILE.search(l[2:].strip().strip('"')) for l in saida.splitlines())


def git_only_reads(argv: Sequence[str]) -> bool:
    git = parse_git(argv, "")
    return git.plain and git.op in _READ_OPS and _safe_git_args(git, lambda _w: False)


def routine_delivery(command: str, cwd: str, is_sensitive) -> str:
    """'commit', 'push' ou 'gh <grupo>' quando a linha inteira e entrega normal; '' se nao for."""
    segs = split_strict(command)
    if not segs or irreversible(command, cwd):
        return ""
    feitos: Set[str] = set()
    pasta = cwd
    for i, s in enumerate(segs):
        if i and is_filter(s):
            continue
        if s.piped:
            return ""
        nome = s.argv[0]
        if nome == "cd" and len(s.argv) == 2:
            pasta = join_path(pasta, s.argv[1])
        elif nome == "gh":
            if not (gh_policy.is_read_only(s.argv) or gh_policy.is_delivery(s.argv, pasta, is_sensitive)):
                return ""
            feitos.add(f"gh {s.argv[1]}")
        elif nome == "git":
            git = parse_git(s.argv, pasta)
            if not git.plain or not (git.op == "push" or _safe_git_args(git, is_sensitive)):
                return ""
            feitos.add(git.op)
        else:
            return ""
    for op in ("push", "commit"):
        if op in feitos:
            return op
    return next((f for f in sorted(feitos) if f.startswith("gh ")), "")


# ── MCP ─────────────────────────────────────────────────────────────────────────────────────────
_MCP_READ = frozenset({"get", "list", "search", "read", "find", "view", "describe", "explore",
                       "resolve", "lookup", "status", "check", "guide", "outline", "unfold",
                       "timeline", "whoami", "usage", "profiles", "docs", "important", "query"})
_MCP_DELETE = frozenset({"delete", "remove", "drop", "purge", "destroy", "prune"})
_MCP_WRITE = frozenset({"create", "replace", "update", "set", "add", "write", "send", "post", "edit",
                        "insert", "upsert", "execute", "exec", "run", "put", "patch", "push", "apply"})
_MCP_DEPLOY = frozenset({"deploy", "publish", "promote", "release", "rollback", "migration"})
_MCP_TICKET = frozenset({"jira_add_comment", "jira_edit_comment", "jira_transition_issue",
                         "jira_add_worklog", "addcommenttojiraissue", "transitionjiraissue",
                         "addworklogtojiraissue"})
_TICKET_FIELDS = ("issue_key", "issueIdOrKey", "issueKey", "issue_id_or_key")
_TICKET_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]*-\d+$")


def _mcp_words(tool: str) -> List[str]:
    nome = tool.split("__", 2)[-1]
    return [w for w in re.split(r"[_\-]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", nome).lower()) if w]


def mcp_kind(tool: str) -> str:
    """'read', 'write', 'delete', 'merge' ou 'deploy' pelo nome. Desconhecido conta como escrita."""
    if tool == "mcp__gatekeeper-session__link_send":
        return "read"  # canal assinado da propria suite; o vinculo e criado pelo dono
    palavras = _mcp_words(tool)
    conjunto = set(palavras)
    if conjunto & _MCP_DELETE:
        return "delete"
    # `query` sozinho costuma ser SQL livre; `query-docs` e consulta.
    le = bool(set(palavras[:2]) & _MCP_READ) and not conjunto & _MCP_WRITE and palavras != ["query"]
    if le:
        return "read"
    if "merge" in palavras:
        return "merge"
    return "deploy" if conjunto & _MCP_DEPLOY else "write"


def mcp_irreversible(tool: str, tool_input: dict) -> Optional[Tuple[str, str]]:
    """(tipo, alvo) da chamada MCP sem volta, inclusive gravar direto em branch protegida."""
    tipo = mcp_kind(tool)
    if tipo in ("delete", "merge", "deploy"):
        return tipo, tool
    if tipo == "write" and re.search(r"push_files|create_or_update_file|commit_files", tool):
        branch = str((tool_input or {}).get("branch") or "")
        if not branch or git_push.is_protected_name(branch):
            return "protected", branch or tool
    return None


def mcp_ticket(tool: str, tool_input: dict) -> str:
    """Chave do ticket que a chamada comenta ou transiciona; '' se for outra coisa."""
    if not tool.startswith("mcp__") or not isinstance(tool_input, dict):
        return ""
    if tool.split("__", 2)[-1].lower() not in _MCP_TICKET:
        return ""
    chaves = {str(tool_input[c]) for c in _TICKET_FIELDS if tool_input.get(c)}
    chave = chaves.pop() if len(chaves) == 1 else ""
    return chave.upper() if _TICKET_KEY.match(chave) else ""
