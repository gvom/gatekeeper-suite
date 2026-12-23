"""Leitura dos argumentos de cada programa para `production_detect` (GATE-20261223-24).

Nada é executado. Quem precisa olhar um comando que está dentro de outro (receita do Makefile,
script do package.json, `git rebase --exec`) recebe `run(comando, pasta)`, que devolve o que contou
como produção, ou ''. Na dúvida, conta.
"""
from __future__ import annotations

import json
import os
import re
import shlex
from typing import AbstractSet, Callable, Dict, List, Optional, Sequence, Tuple

Run = Callable[[str, str], str]

RISKY_NAME = re.compile(r"(?:^|[^a-z])(?:deploy|release|publish|rollout|rollback|restart|prod|production|migrat\w*"
                        r"|provision|promote)(?:[^a-z]|$)", re.IGNORECASE)
# Opções cujo valor vem na palavra seguinte e não é o verbo do comando.
_VALUED = frozenset({"-n", "--namespace", "--context", "--cluster", "--profile", "--region", "--project", "--kubeconfig",
                     "--prefix", "-w", "--workspace", "-C", "--filter", "-F", "--cwd", "--dir", "--subscription", "-f",
                     "--file", "--output", "--query", "--format", "--endpoint-url"})
_PM_VALUED = frozenset({"-C", "--dir", "--cwd", "--prefix", "--filter", "-F", "--workspace"})
_MAKE_VALUED = frozenset({"-C", "--directory", "-f", "--file", "--makefile", "-I", "-o", "-W"})


def free(args: Sequence[str], valued: AbstractSet[str] = _VALUED) -> List[str]:
    """As palavras que não são opção nem valor de opção."""
    return [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in valued)]


def _option(args: Sequence[str], *nomes: str) -> str:
    """Valor de `--opcao valor` ou `--opcao=valor`."""
    for i, a in enumerate(args):
        if a in nomes:
            return args[i + 1] if i + 1 < len(args) else ""
        if a.startswith("--") and a.partition("=")[0] in nomes:
            return a.partition("=")[2]
    return ""


# ─── endereço ───────────────────────────────────────────────────────────────────

_LOCAL_HOST = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|::1|\[::1\]|host\.docker\.internal)$", re.IGNORECASE)
_HOST = re.compile(r"^(?:[a-z][\w+.-]*://)?(?:[^\s/@]*@)?(\[[^\]]+\]|[^\s/:?#]*)", re.IGNORECASE)


def is_local(host: str) -> bool:
    return bool(_LOCAL_HOST.match(host))


def url_is_local(url: str) -> bool:
    return is_local(_HOST.match(url).group(1))


# ─── HTTP ───────────────────────────────────────────────────────────────────────

_CURL_VALUED = frozenset("AbBcCdDeEFhHKmoPQrtTuUwxXyYz")
_CURL_LONG_VALUED = re.compile(
    r"^--(?:request|header|output|user|user-agent|url|cookie|cookie-jar|connect-timeout|max-time|retry\S*|write-out"
    r"|proxy|cacert|cert|key|referer|range|config|data\S*|form\S*|json|upload-file|connect-to|resolve|dump-header"
    r"|output-dir|limit-rate|interface|variable|expand-\S+)$")
# O endereço da linha não é para onde a conexão vai, ou o pedido está noutro arquivo.
_CURL_ELSEWHERE = ("--connect-to", "--resolve", "--config", "--proxy", "--unix-socket", "--expand-")
_CURL_LONG_WRITE = ("--dat", "--form", "--json", "--upl")


def _curl(args: Sequence[str]) -> Tuple[bool, List[str]]:
    """(escreve?, endereços). Entende opções juntas (`-sXPOST`) e coladas ao valor (`-d@p.json`)."""
    escreve, urls, i = False, [], 0
    while i < len(args):
        a = args[i]
        seguinte = args[i + 1] if i + 1 < len(args) else ""
        if a.startswith("--"):
            nome, tem, valor = a.partition("=")
            valor = valor if tem else seguinte
            if nome.startswith(_CURL_ELSEWHERE):
                return True, [""]
            if nome == "--url":
                urls.append(valor)
            escreve |= nome.startswith(_CURL_LONG_WRITE) or (
                nome.startswith("--req") and nome != "--request-target" and valor.upper() not in ("GET", "HEAD"))
            i += 1 if tem or not _CURL_LONG_VALUED.match(nome) else 2
            continue
        if a.startswith("-") and len(a) > 1:
            passo = 1
            for k, letra in enumerate(a[1:], 2):
                if letra not in _CURL_VALUED:
                    continue
                valor, passo = (a[k:], 1) if a[k:] else (seguinte, 2)
                if letra in "Kx":
                    return True, [""]
                escreve |= letra in "dFT" or (letra == "X" and valor.upper() not in ("GET", "HEAD"))
                break
            i += passo
            continue
        urls.append(a)
        i += 1
    return escreve, urls


_HTTP_WRITE = re.compile(
    r"(?:^|\s)(?:(?:--request|-Me\w*|--method)[ =:]?\s*(?!(?:GET|HEAD)\b)\w|(?:POST|PUT|PATCH|DELETE)(?:\s|$)"
    r"|(?:-Bo\w*|-InF\w*|-Form|--post-\S+|--body-\S+|--raw|--form|-f)(?:\s|=|:|$))", re.IGNORECASE)
_HTTPIE_ITEM = re.compile(r"^[\w.\[\]-]+(?:=|:=|@|=@|:=@)")


def http_writes(nome: str, args: Sequence[str]) -> bool:
    """Pedido HTTP que escreve em outra máquina."""
    if nome == "curl":
        escreve, urls = _curl(args)
        return escreve and not (urls and all(url_is_local(u) for u in urls))
    httpie = nome in ("http", "https", "xh")
    sem_cabecalho = [a for i, a in enumerate(args)
                     if i == 0 or args[i - 1].lower() not in ("-headers", "--header", "-contenttype", "-useragent")]
    livres = [a for a in free(sem_cabecalho) if a.upper() not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")]
    itens = [a for a in livres[1:] if httpie and _HTTPIE_ITEM.match(a) and "==" not in a]
    if not itens and not _HTTP_WRITE.search(" ".join(sem_cabecalho)):
        return False
    alvos = [a for a in livres if "://" in a] or livres[:1]
    return not (alvos and all(url_is_local(u) for u in alvos))


# ─── nuvem e orquestração: vale a lista do que só lê ─────────────────────────────

_READ = (r"get|get-.+|list|list-.+|ls|describe|describe-.+|show|status|logs?|tail|top|explain|version|help|whoami"
         r"|validate|--version|--help|-h|-v")
_CLOUD_READ = re.compile(rf"^(?:{_READ}|plan|fmt|diff|template|lint|history|search|api-resources|api-versions"
                         r"|cluster-info|dev|build|output|current-context|graph|inspect)$")
# `gcloud run services list`: o verbo vem depois do serviço, numa posição que varia.
_CLOUD_DEEP = frozenset({"gcloud", "az", "doctl", "oci"})
_DEEP_READ = re.compile(rf"^(?:{_READ})$")
_DEEP_WRITE = re.compile(
    r"^(?:cp|mv|rsync|sync|rm|deploy|create|delete|update|set|set-.+|add|add-.+|remove|remove-.+|start|stop|restart|reset"
    r"|apply|ssh|scp|submit|call|execute|invoke|import|export|publish|enable|disable|patch|replace|resize|upgrade|up"
    r"|promote|rollback|attach|detach|run-command|copy|upload\S*|sql|connect)$")


def cloud_writes(nome: str, args: Sequence[str]) -> bool:
    if not args:
        return False
    if any(a in ("--prod", "--delete", "--force") for a in args):
        return True
    palavras = [p.lower() for p in free(args)] or [args[0]]
    if nome == "aws":
        # Sempre `aws <serviço> <operação>`; o que vem depois é operando.
        return not _DEEP_READ.match(palavras[min(1, len(palavras) - 1)])
    if nome in _CLOUD_DEEP:
        for p in palavras[:5]:
            if _DEEP_WRITE.match(p):
                return True
            if _DEEP_READ.match(p):
                return False
        return True
    return not _CLOUD_READ.match(palavras[0])


# ─── git que executa outro programa ─────────────────────────────────────────────

_GIT_RUNS = re.compile(
    r"^(?:alias\.[^=]*=!|(?:core\.(?:sshcommand|editor|pager|fsmonitor|hookspath)|sequence\.editor|diff\.external"
    r"|[^=]*\.(?:textconv|cmd|helper|proxycommand|driver|process|clean|smudge))=(?!(?:cat|less|true|false)?$))",
    re.IGNORECASE)
_GIT_EXEC_OPTION = {"rebase": ("-x", "--exec"), "difftool": ("-x", "--extcmd"), "grep": ("-O", "--open-files-in-pager")}
_GIT_PROGRAM = ("--upload-pack", "--receive-pack", "--exec=")
GIT_ENV = re.compile(r"\b(?:GIT_SSH|GIT_SSH_COMMAND|GIT_EDITOR|GIT_SEQUENCE_EDITOR|GIT_PAGER|GIT_EXTERNAL_DIFF|GIT_ASKPASS"
                     r"|GIT_PROXY_COMMAND|GIT_CONFIG_\w+|LD_PRELOAD|BASH_ENV)=(?!(?:true|cat|less|:|\"\"|'')?(?:[\s;&]|$))")


def git_runs(args: Sequence[str], cwd: str, run: Run) -> str:
    if any(_GIT_RUNS.match(a) for a in args) or ("config" in args[:3] and any(a.startswith("!") for a in args)):
        return "git"
    if any(a.startswith("ext::") for a in args):
        return "git"
    sub = next((i for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in ("-c", "-C"))), None)
    if sub is None:
        return ""
    verbo, resto = args[sub], list(args[sub + 1:])
    if verbo in ("clone", "fetch", "pull", "push", "ls-remote", "archive") and (
            any(a.startswith(_GIT_PROGRAM) for a in resto) or (verbo == "clone" and "-u" in resto)):
        return "git"
    if verbo == "filter-branch":
        return "git"
    if verbo == "submodule" and "foreach" in resto:
        return run(" ".join(a for a in resto[resto.index("foreach") + 1:] if a != "--recursive"), cwd)
    if verbo == "bisect" and resto[:1] == ["run"]:
        return run(shlex.join(resto[1:]), cwd)
    for nome in _GIT_EXEC_OPTION.get(verbo, ()):
        for i, a in enumerate(resto):
            dentro = (resto[i + 1] if i + 1 < len(resto) else "") if a == nome else (
                a[len(nome):].lstrip("=") if a.startswith(nome) else "")
            achado = run(dentro, cwd) if dentro else ""
            if achado:
                return achado
    return ""


# ─── scripts do package.json ────────────────────────────────────────────────────

_PM_BUILTIN = frozenset({
    "install", "i", "ci", "add", "remove", "rm", "uninstall", "un", "update", "up", "upgrade", "outdated", "audit", "list", "ls",
    "why", "view", "info", "init", "create", "config", "get", "set", "cache", "link", "unlink", "pack", "root", "bin", "prefix",
    "version", "help", "login", "logout", "whoami", "search", "doctor", "dedupe", "prune", "store", "import", "fetch",
    "rebuild", "approve-builds", "patch", "licenses", "ping", "fund", "explain", "pm", "node", "global", "workspaces"})
_PM_ELSEWHERE = ("--filter", "--workspace", "--recursive", "--workspaces")


def _scripts(pasta: str) -> Dict[str, str]:
    try:
        with open(os.path.join(pasta, "package.json"), encoding="utf-8") as f:
            corpo = json.load(f)
        scripts = corpo.get("scripts") if isinstance(corpo, dict) else None
        return {str(k): str(v) for k, v in scripts.items()} if isinstance(scripts, dict) else {}
    except (OSError, ValueError):
        return {}


def package_script(nome: str, args: Sequence[str], cwd: str, run: Run) -> str:
    """`npm run x`, `pnpm x`, `yarn x`, com os ganchos `pre` e `post`."""
    livres = free(args, _PM_VALUED | ({"-w"} if nome == "npm" else frozenset()))
    if not livres:
        return ""
    outro_pacote = any(a in ("-r", "-w", "-F") or a.startswith(_PM_ELSEWHERE) for a in args)
    if nome == "yarn" and livres[0] in ("workspace", "workspaces"):
        # `yarn workspace api x`, `yarn workspaces foreach run x`.
        livres = livres[2:] if livres[0] == "workspace" or livres[1:2] == ["foreach"] else livres[1:]
        outro_pacote = True
        if not livres:
            return ""
    if "publish" in livres[:3]:
        return "publish"
    explicito = livres[0] in ("run", "run-script", "exec", "dlx", "x")
    if livres[0] in ("exec", "dlx", "x"):
        return run(shlex.join(args[list(args).index(livres[1]):]), cwd) if len(livres) > 1 else ""
    if explicito:
        livres = livres[1:]
        if not livres:
            return ""
    elif livres[0] in _PM_BUILTIN:
        return ""
    alvo = {"t": "test", "tst": "test"}.get(livres[0], livres[0])
    if RISKY_NAME.search(alvo):
        return alvo
    if outro_pacote:
        return alvo  # o script é o de outro pacote
    pasta = os.path.join(cwd or ".", _option(args, "-C", "--dir", "--cwd", "--prefix"))
    scripts = _scripts(pasta)
    if alvo not in scripts:
        if explicito or nome == "npm":
            return alvo
        # `pnpm vitest`: sem script com esse nome, roda o programa.
        return run(shlex.join(args[list(args).index(livres[0]):]), pasta)
    return next((achado for s in ("pre" + alvo, alvo, "post" + alvo) if s in scripts
                 for achado in [run(scripts[s], pasta)] if achado), "")


# ─── Makefile e outros executores de tarefa ─────────────────────────────────────

_MAKE_VAR = re.compile(r"^([A-Za-z_]\w*)\s*[:?+]?:?=\s*(.*)$")
_MAKE_RULE = re.compile(r"^([^\s#=:][^#=:]*)::?(?!=)([^=]*)$")
_MAKE_BYTES = 256 * 1024
# Alvo que só confere ou monta. Outro nome conta: o arquivo de tarefas desses programas não é lido.
_TASK_SAFE = re.compile(r"^(?:\S*:)?(?:test|build|lint|check|fmt|format|clean|compile|assemble|verify|typecheck|package|dev"
                        r"|install|tasks|dependencies|help|validate)(?:[A-Z:_-]\S*)?$")


def _makefile(caminhos: Sequence[str]) -> Optional[str]:
    for caminho in caminhos:
        try:
            with open(caminho, encoding="utf-8", errors="replace") as f:
                texto = f.read(_MAKE_BYTES + 1)
            return texto if len(texto) <= _MAKE_BYTES else None
        except OSError:
            continue
    return None


def _make_rules(texto: str) -> Tuple[Dict[str, str], Dict[str, Tuple[List[str], List[str]]]]:
    variaveis = {"MAKE": "make", "CC": "cc", "CXX": "c++", "RM": "rm -f"}
    regras: Dict[str, Tuple[List[str], List[str]]] = {}
    atuais: List[str] = []
    for linha in texto.replace("\\\n", " ").splitlines():
        if linha.startswith("\t"):
            for alvo in atuais:
                regras[alvo][1].append(linha.strip())
            continue
        variavel, regra = _MAKE_VAR.match(linha), _MAKE_RULE.match(linha)
        if variavel:
            variaveis[variavel.group(1)] = variavel.group(2)
        elif regra:
            deps, _, na_linha = regra.group(2).partition(";")
            atuais = regra.group(1).split()
            for alvo in atuais:
                antes = regras.get(alvo, ([], []))
                regras[alvo] = (antes[0] + deps.split(), antes[1] + ([na_linha.strip()] if na_linha.strip() else []))
    return variaveis, regras


def _make_expand(receita: str, variaveis: Dict[str, str]) -> str:
    for _ in range(4):
        nova = re.sub(r"\$[({](\w+)[)}]", lambda m: variaveis.get(m.group(1), m.group(0))[:2000], receita)[:20000]
        if nova == receita:
            break
        receita = nova
    return re.sub(r"\$[@<^?*]", "x", receita).replace("$$", "$").lstrip("@-+ ")


def make_target(args: Sequence[str], cwd: str, run: Run) -> str:
    if any(a in ("-v", "--version", "-h", "--help", "-n", "--dry-run") for a in args):
        return ""
    pasta = os.path.join(cwd or ".", _option(args, "-C", "--directory"))
    arquivo = _option(args, "-f", "--file", "--makefile")
    texto = _makefile([os.path.join(pasta, n) for n in ([arquivo] if arquivo else ["GNUmakefile", "makefile", "Makefile"])])
    if texto is None:
        return "make"
    variaveis, regras = _make_rules(texto)
    variaveis = {**variaveis, **dict(a.split("=", 1) for a in args if re.match(r"\w+=", a))}
    pedidos = [a for a in free(args, _MAKE_VALUED) if "=" not in a and not a.isdecimal()]
    pedidos = pedidos or [next((r for r in regras if not r.startswith(".")), "")]
    fila, vistos = list(pedidos), set()
    while fila:
        alvo = fila.pop()
        if alvo in vistos:
            continue
        vistos.add(alvo)
        if RISKY_NAME.search(alvo) or (alvo in pedidos and alvo not in regras):
            return alvo or "make"
        deps, receitas = regras.get(alvo, ([], []))
        fila.extend(deps)
        for receita in receitas:
            achado = run(_make_expand(receita, variaveis), pasta)
            if achado:
                return achado
    return ""


def task_target(nome: str, args: Sequence[str]) -> str:
    """`just x`, `rake x`, `gradle x`: decide pelo nome da tarefa."""
    if any(RISKY_NAME.search(a) for a in args):
        return nome
    alvos = [a for a in free(args) if a not in ("run", "run-many", "affected")]
    if not alvos:
        return "" if any(a in ("--version", "--help", "-h", "--list", "-l", "-T") for a in args) else nome
    return "" if all(_TASK_SAFE.match(a) for a in alvos) else nome


# ─── arquivo gravado na mesma linha ─────────────────────────────────────────────

_WRITERS = frozenset({"cp", "mv", "ln", "tee", "install", "sed", "curl", "wget", "rsync", "dd", "set-content", "add-content",
                      "out-file", "copy-item", "move-item", "new-item", "sc", "ac", "copy", "move", "ni"})
_REWRITES_ALL = frozenset({"tar", "unzip", "patch", "7z", "expand-archive", "bsdtar"})
_GIT_REWRITES = frozenset({"pull", "checkout", "switch", "restore", "merge", "rebase", "reset", "apply", "am", "stash",
                           "cherry-pick", "revert", "clone"})


def written_names(nome: str, argv: Sequence[str], writes: Sequence[str]) -> Tuple[frozenset, bool]:
    """(nomes de arquivo que o comando grava, pode trocar qualquer arquivo?)."""
    alvos = [w for w in writes if w not in ("<<", "/dev/null", "&1", "&2")]
    tudo = nome in _REWRITES_ALL or (nome == "git" and any(a in _GIT_REWRITES for a in argv[1:4]))
    if nome in _WRITERS:
        alvos += [a for a in argv[1:] if not a.startswith("-")]
        tudo = tudo or any(re.match(r"-\w*[rRa]", a) for a in argv[1:] if nome in ("cp", "rsync"))
    return frozenset(os.path.basename(a.replace("\\", "/").rstrip("/")).lower() for a in alvos), tudo
