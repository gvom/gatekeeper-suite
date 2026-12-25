"""O comando age fora desta máquina, ou reinicia serviço? (GATE-20261223-24)

Leitura determinística, usada só em turno influenciado por par. Cada função devolve o nome do que
contou, ou '' quando nada conta. Na dúvida, conta: programa que só se sabe na hora, script que não
dá para ler e linha que não dá para dividir.
"""
from __future__ import annotations

import os
import re
from typing import List, Sequence

from . import gh_policy, production_args
from .delivery_policy import _RUNNER, git_only_reads, irreversible, mcp_kind
from .guard_policy import _reads_only
from .production_args import RISKY_NAME as _RISKY_NAME, free as _free, is_local
from .shell_split import Segment, program_name, split_strict, unwrap, walk

_MAX_DEPTH = 4
_SCRIPT_BYTES = 256 * 1024
UNKNOWN = "?"

# Acesso remoto: só ajuda e versão não contam.
_REMOTE = frozenset({"ssh", "sftp", "plink", "pscp", "psftp", "mosh", "telnet", "fab", "cap", "capistrano",
                     "ansible", "ansible-playbook", "ansible-pull", "salt", "kamal", "dokku", "eb", "winrs", "psexec"})
_COPY = frozenset({"scp", "rsync"})
_REMOTE_PATH = re.compile(r"^(?:[\w.-]+@)?(?:[\w.-]{2,}|\[[\da-f:]+\]):|^(?:rsync|scp|sftp|ssh)://", re.IGNORECASE)
# Nuvem e orquestração: vale a lista do que só lê; o resto conta.
_CLOUD = frozenset({"kubectl", "oc", "helm", "terraform", "tofu", "terragrunt", "pulumi", "aws", "gcloud", "gsutil",
                    "bq", "az", "doctl", "heroku", "fly", "flyctl", "vercel", "netlify", "railway", "wrangler",
                    "firebase", "supabase", "serverless", "sls", "sam", "cdk", "nomad", "consul", "vault", "argocd",
                    "flux", "render", "hcloud", "linode-cli", "oci", "ibmcloud", "cf"})
_SERVICES = frozenset({"systemctl", "service", "launchctl", "sc", "net", "pm2", "supervisorctl", "initctl", "rc-service",
                       "nginx", "apachectl", "apache2ctl", "iisreset", "nssm", "forever", "monit"})
_SERVICE_READ = frozenset({"status", "list", "ls", "show", "is-active", "is-enabled", "is-failed", "list-units",
                           "list-unit-files", "query", "queryex", "logs", "print", "-t", "-v", "view", "use", "user",
                           "--version", "--help", "cat"})
_POWER = frozenset({"reboot", "shutdown", "halt", "poweroff"})
_PUBLISH = re.compile(r"^(?:twine upload|nuget push|dotnet nuget push|vsce publish|ovsx publish|flutter pub publish"
                      r"|dart pub publish|hatch publish|flit publish|pod trunk push|mix hex\.publish|conda upload)\b")
_DB = frozenset({"psql", "mysql", "mariadb", "mongosh", "mongo", "redis-cli", "sqlcmd", "clickhouse-client",
                 "pg_restore", "pg_dump", "mysqldump", "cqlsh"})
_MIGRATE = re.compile(r"^(?:alembic (?:upgrade|downgrade)|flyway (?:migrate|clean|repair|undo)|liquibase \S*update"
                      r"|sequelize\S* db:|knex migrate:|dbmate (?:up|down|drop))")
_URL_HOST = re.compile(r"\b[a-z][\w+.-]*://(?:[^\s/@\"']*@)?(\[[^\]]+\]|[^\s/:\"'?#]*)", re.IGNORECASE)
_HTTP = frozenset({"curl", "wget", "http", "https", "xh", "invoke-restmethod", "invoke-webrequest", "irm", "iwr"})
# Só mostram, procuram ou guardam o texto que recebem.
_INERT = frozenset({"grep", "rg", "cat", "head", "tail", "echo", "printf", "ls", "wc", "test", "[", "cd", "jq", "diff",
                    "true", "false", "mkdir", "touch", "for", "done", "fi", "esac", "case", "in", "which", "where", "type",
                    "man", "sed", "awk", "sort", "uniq", "cut", "tr", "tee", "cp", "mv", "ln", "rm", "chmod", "stat",
                    "file", "du", "df", "pwd", "export", "set", "unset", "alias", "sleep", "read", "code", "ssh-keygen",
                    "write-output", "write-host", "select-string", "get-content", "get-command", "set-content",
                    "add-content", "test-path", "get-childitem", "git", "gh", "glab", "apt", "apt-get", "brew", "choco",
                    "winget", "scoop", "pip", "pip3"})
_NODE_PM = frozenset({"npm", "pnpm", "yarn", "bun"})
_TASKS = frozenset({"just", "task", "rake", "nx", "turbo", "gradle", "gradlew", "mvn", "mvnw", "grunt", "gulp"})
_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "source", "."})
_PWSH = frozenset({"powershell", "pwsh"})
_CODE = re.compile(r"^(?:python[\d.]*|py|node|deno|ruby|perl|php|tsx|ts-node)$")
_LAUNCHERS = frozenset({"wsl", "start", "start-process", "saps", "cmd", "setsid", "watch", "parallel", "find"})
_RISKY_CODE = re.compile(
    r"\b(?:paramiko|fabric|asyncssh|netmiko|boto3|kubernetes|ssh2|node-ssh|smtplib|ftplib|psycopg2?|pymysql|pymongo"
    r"|scp|sftp|ssh|kubectl|terraform|rsync|systemctl)\b|requests\.(?:post|put|patch|delete)"
    r"|method\s*[:=]\s*['\"](?:POST|PUT|PATCH|DELETE)|axios\.(?:post|put|patch|delete)"
    r"|\b(?:npm|cargo|docker)\W+(?:publish|push)\b|\bdeploy\b", re.IGNORECASE)
# Outro agente: a sessão que ele abre não tem o vínculo nem a trava.
_AGENTS = frozenset({"claude", "codex", "gemini", "opencode", "aider", "cursor-agent"})
_AWK = frozenset({"awk", "gawk", "mawk", "nawk"})
_AWK_RUNS = re.compile(r"system\s*\(|\|&?\s*getline|\|&?\s*\"|\"\s*\|")
# Comando `e` do sed e a opção `e` do `s///`: os dois executam.
_SED_RUNS = re.compile(r"(?:^|[;{\n])[ \t]*(?:(?:[\d,$~+]+|/(?:[^/\\]|\\.)*/I?)[ \t]*)?(?:![ \t]*)?"
                       r"(?:e(?:\s|$)|s([^\w\s\\])(?:\\.|(?!\1)[^\\])*\1(?:\\.|(?!\1)[^\\])*\1[gIipmMw\d]*e)")
_SCRIPT = re.compile(r"\.(?:sh|bash|ps1|bat|cmd|py|m?js|cjs|ts|rb|pl|php)$", re.IGNORECASE)

_PY_TOOLS = frozenset({"pytest", "unittest", "pip", "venv", "http.server", "json.tool", "compileall", "py_compile",
                       "mypy", "ruff", "black", "isort", "flake8", "build", "coverage", "pdb", "timeit"})
_NET = frozenset({"nc", "ncat", "socat"})
_UNC_WORD = re.compile(r"^(?://|\\\\)[\w.$-]+[/\\]")
_PS_REMOTE = re.compile(r"^-(?:ToSession|FromSession|ComputerName|CimSession|Session)$", re.IGNORECASE)

_PS_ACTION = re.compile(
    r"^(?:(?:restart|stop|start|set|new|remove|suspend|resume)-(?:service|computer|website|webapppool|vm\w*|pssession|az\w+|aws\w*)"
    r"|(?:invoke-command|enter-pssession|icm|publish-\S+|connect-\S+|copy-vmfile|invoke-expression|iex|invoke-sqlcmd))$")
_PS_READ = re.compile(r"^(?:(?:get|select|where|sort|measure|format|test|resolve|compare|convertto|convertfrom|group"
                      r"|show|find|split|join)-\w+|out-(?:string|host|null)|write-(?:output|host)|foreach-object|cd|pwd"
                      r"|set-location|ls|dir|gci|gc|cat|echo|type|sls|where|select|sort|measure|ft|fl|\$[\w.]+|try|catch|finally|else|begin|process|end)$")


def _service(args: Sequence[str]) -> bool:
    return not any(a.lower() in _SERVICE_READ for a in args[:3])


def _docker(args: Sequence[str]) -> bool:
    if any(re.match(r"-H|--host|--context|-c$", a) for a in args[:2]):
        return True
    livres = _free(args)
    return "push" in livres[:2] or "--push" in args or livres[:1] in (["stack"], ["service"], ["swarm"], ["context"])


def _database(args: Sequence[str]) -> bool:
    texto = " ".join(args)
    if "://" in texto:
        return not all(is_local(h) for h in _URL_HOST.findall(texto))
    alvo = re.search(r"(?:^|\s)(?:-h|-S|--host|--server|-H)[ =]?(\S+)", texto)
    # Sem host na linha, o destino vem do ambiente: não dá para saber.
    return not (alvo and is_local(alvo.group(1)))


def _script_file(caminho: str, cwd: str, depth: int) -> str:
    """Lê o script e procura ação em produção nele. Nome suspeito ou arquivo ilegível conta."""
    nome = os.path.basename(caminho.replace("\\", "/"))
    if _RISKY_NAME.search(nome):
        return nome
    try:
        with open(os.path.join(cwd or ".", os.path.expanduser(caminho)), "rb") as f:
            bruto = f.read(_SCRIPT_BYTES + 1)
    except (OSError, ValueError):
        return nome
    texto = bruto.decode("utf-8", "replace")
    if len(bruto) > _SCRIPT_BYTES:
        return nome
    if nome.lower().endswith((".sh", ".bash")):
        return production_bash(texto, cwd, depth + 1)
    if nome.lower().endswith(".ps1"):
        return production_powershell(texto, cwd, depth + 1)
    return nome if _RISKY_CODE.search(texto) else ""


def _interpreter(nome: str, args: Sequence[str], cwd: str, depth: int, fed: bool) -> str:
    """`bash x.sh`, `python x.py`, `python -c "..."`, `powershell -Command ...`."""
    if nome in _PWSH:
        for i, a in enumerate(args):
            if re.match(r"-e(?:nc|ncodedcommand|c)?$", a, re.IGNORECASE):
                return nome
            if re.match(r"-(?:c|command)$", a, re.IGNORECASE):
                return production_powershell(" ".join(args[i + 1:]), cwd, depth + 1)
            if re.match(r"-f(?:ile)?$", a, re.IGNORECASE) and i + 1 < len(args):
                return _script_file(args[i + 1], cwd, depth)
        return production_powershell(" ".join(args), cwd, depth + 1)
    if nome in _SHELLS:
        # `-c` já foi aberto por `walk`; sem argumento, o programa vem da entrada.
        if any(re.fullmatch(r"-[a-z]*c", a) for a in args):
            return nome if any(re.search(r"^\s*[$`]", a) for a in args) else ""
        livres = _free(args)
        return (nome if fed else "") if not livres else ("" if "-n" in args else _script_file(livres[0], cwd, depth))
    if "-m" in args[:3]:
        modulo = "".join(args[args.index("-m") + 1:][:1])
        return "" if modulo in _PY_TOOLS else modulo or nome
    if "--test" in args or list(args) in ([], ["-"]):
        return nome if fed else ""
    for i, a in enumerate(args):
        if a in ("-c", "-e", "-p", "--eval", "-r"):
            return nome if _RISKY_CODE.search(" ".join(args[i + 1:])) else ""
        if not a.startswith("-"):
            return _script_file(a, cwd, depth)
    return "" if any(a in ("--version", "-V", "-v", "--help") for a in args) else nome


def _inert_runs(nome: str, args: Sequence[str]) -> bool:
    """Programa que costuma só mostrar, mas aqui executa outro (`awk system()`, `sed e`)."""
    if nome in _AWK:
        return any(_AWK_RUNS.search(a) for a in args)
    if nome == "sed":
        return any(_SED_RUNS.search(re.sub(r"^--expression=", "", a)) for a in args)
    return False


def _segment(seg: Segment, argv: Sequence[str], cwd: str, depth: int, ps: bool) -> str:
    fed = seg.piped or "<<" in seg.writes

    def dentro(comando: str, pasta: str) -> str:
        return production_bash(comando, pasta, depth + 1)

    linha = _RUNNER.sub("", " ".join(argv)).strip()
    if linha != " ".join(argv):
        argv = tuple(linha.split())
    if not argv:
        return ""
    nome, args = program_name(argv[0]), list(argv[1:])
    if argv[0].startswith(("$", "`")) and (not ps or seg.op == "&"):
        return UNKNOWN
    if nome == "eval":
        return UNKNOWN if re.search(r"[$`]", " ".join(args)) else ""
    if nome in _REMOTE:
        return "" if args and args[0] in ("-V", "--version", "--help") else nome
    if nome in _COPY:
        return nome if any(_REMOTE_PATH.match(a) or a.startswith("$") for a in args) else ""
    if nome in _POWER or (nome in _SERVICES and _service(args)):
        return nome
    if nome in _CLOUD:
        return nome if production_args.cloud_writes(nome, args) else ""
    if nome in ("docker", "podman"):
        return nome if _docker(args) else ""
    if nome in _NET:
        return "" if any(is_local(a) for a in args) else nome
    if nome in _DB:
        return nome if _database(args) else ""
    if nome in _HTTP:
        # No Windows PowerShell, `curl` é outro nome do `Invoke-WebRequest`.
        como = (nome, "iwr") if ps and argv[0].lower() == "curl" else (nome,)
        return nome if any(production_args.http_writes(n, args) for n in como) else ""
    if _PUBLISH.match(linha) or _MIGRATE.match(linha):
        return nome
    if nome in _NODE_PM:
        if nome == "bun" and args and _SCRIPT.search(args[0]):
            return _script_file(args[0], cwd, depth)
        return production_args.package_script(nome, args, cwd, dentro)
    if nome in ("make", "gmake"):
        return production_args.make_target(args, cwd, dentro)
    if nome in _TASKS:
        return production_args.task_target(nome, args)
    if nome == "git":
        return production_args.git_runs(args, cwd, dentro)
    if nome in _SHELLS or nome in _PWSH or _CODE.match(nome):
        for arquivo in seg.reads:
            achado = _script_file(arquivo, cwd, depth)
            if achado:
                return achado
        return _interpreter(nome, args, cwd, depth, fed)
    if nome in _LAUNCHERS:
        return _launched(args, cwd, depth)
    if nome in _AGENTS:
        return "" if args[:1] and args[0] in ("--version", "-v", "--help", "-h", "doctor") else nome
    if _inert_runs(nome, args):
        return nome
    if nome in _INERT or nome in _AWK:
        return ""
    if _RISKY_NAME.search(nome):
        return nome
    if _SCRIPT.search(argv[0]):
        return _script_file(argv[0], cwd, depth)
    # Programa desconhecido que recebe outro como argumento (`meu-wrapper ssh host`).
    return next((program_name(a) for a in args if program_name(a) in _REMOTE | _COPY | _CLOUD), "")


def _launched(args: Sequence[str], cwd: str, depth: int) -> str:
    """O comando que o programa inicia: a partir da primeira palavra que não é opção dele."""
    if "-exec" in args or "-execdir" in args:
        args = args[next(i for i, a in enumerate(args) if a in ("-exec", "-execdir")) + 1:]
    resto = [a for a in args if not re.match(r"/[a-z]$|-", a, re.IGNORECASE)]
    if not resto:
        return ""
    corte = list(args).index(resto[0])
    return _segment(Segment(tuple(args[corte:])), unwrap(tuple(args[corte:])), cwd, depth + 1, False)


def _scan(segs: Sequence[Segment], cwd: str, depth: int, ps: bool) -> str:
    pasta = cwd
    gravados: set = set()
    tudo = False
    for seg in segs:
        argv = unwrap(seg.argv)
        if ps and len(argv) > 2 and argv[0].startswith("$") and argv[1] == "=":
            argv = unwrap(argv[2:])
        if not argv:
            continue
        if ps and (_PS_ACTION.match(argv[0].lower()) or "::" in argv[0] and _RISKY_CODE.search(" ".join(argv))):
            return argv[0]
        if ps and any(_PS_REMOTE.match(a) for a in argv[1:]):
            return argv[0]
        if any(_UNC_WORD.match(a) for a in seg.writes) or (
                program_name(argv[0]) in ("cp", "mv", "tee", "rm", "robocopy", "xcopy", "install", "ln", "touch")
                and any(_UNC_WORD.match(a) for a in argv[1:])):
            return "UNC"
        if program_name(argv[0]) in ("cd", "pushd", "set-location") and len(argv) == 2:
            pasta = os.path.join(pasta or ".", argv[1])
            continue
        achado = _segment(seg, argv, pasta, depth, ps) or _runs_fresh(argv, seg.reads, gravados, tudo)
        if achado:
            return achado
        nomes, troca = production_args.written_names(program_name(argv[0]), argv, seg.writes)
        gravados |= nomes
        tudo = tudo or troca
    return ""


def _runs_fresh(argv: Sequence[str], reads: Sequence[str], gravados: set, tudo: bool) -> str:
    """Script que um comando anterior da mesma linha gravou: o que está no disco agora não é o que vai rodar."""
    nome = program_name(argv[0])
    if nome in _SHELLS or nome in _PWSH or _CODE.match(nome):
        alvos = [*reads, *(a for a in argv[1:] if not a.startswith("-"))]
        alvos = [a for a in alvos if _SCRIPT.search(a) or a in reads or nome in _SHELLS]
    elif _SCRIPT.search(argv[0]) or "/" in argv[0]:
        alvos = [argv[0]]
    elif nome in _NODE_PM and "package.json" in gravados:
        return nome
    elif nome in ("make", "gmake") and gravados & {"makefile", "gnumakefile"}:
        return nome
    else:
        return ""
    return next((a for a in alvos if tudo or os.path.basename(a.replace("\\", "/")).lower() in gravados), "")


def production_bash(command: str, cwd: str = "", _depth: int = 0) -> str:
    """O que na linha conta como ação em produção; '' se nada conta."""
    if _depth > _MAX_DEPTH:
        return UNKNOWN
    publica = irreversible(command, cwd)
    if publica:
        return publica.target or publica.kind
    if re.search(r"\bDOCKER_(?:HOST|CONTEXT)=", command):
        return "docker"
    if production_args.GIT_ENV.search(command):
        return "git"
    # `<(comando)` roda, mas a divisão em palavras o trata como nome de arquivo.
    for dentro in re.findall(r"[<>]\(([^)]*)\)", command):
        achado = production_bash(dentro, cwd, _depth + 1)
        if achado:
            return achado
    segs = walk(command)
    return UNKNOWN if segs is None else _scan(segs, cwd, _depth, False)


_PS_COMMENT = re.compile(r"<#.*?(?:#>|\Z)|(?<!\S)#[^\n]*", re.DOTALL)
_PS_ARGS_MAX = 50


def _closing(command: str, start: int) -> int:
    """Posição do `)` que fecha o `(` de `start`; -1 se não houver."""
    nivel, aspas = 0, ""
    for i in range(start, len(command)):
        c = command[i]
        if aspas:
            aspas = "" if c == aspas else aspas
        elif c in "'\"":
            aspas = c
        elif c in "()":
            nivel += 1 if c == "(" else -1
            if not nivel:
                return i
    return -1


def _open_blocks(command: str) -> str:
    """O que está entre chaves vira comando separado: `try { X }`, `ForEach-Object { X }`. `@{...}` e
    `${...}` são valores e ficam inteiros. Argumento entre parênteses vira uma palavra só, e o que há
    nele é lido depois: `irm ($base + "/x") -Method Delete` continua um comando."""
    saida: List[str] = []
    valores: List[bool] = []
    aspas, anterior = "", ";"
    i = lidos = 0
    while i < len(command):
        c = command[i]
        comentario = _PS_COMMENT.match(command, i) if c in "#<" and not aspas else None
        if comentario:
            i = comentario.end()
            continue
        if aspas:
            aspas = "" if c == aspas else aspas
        elif c in "'\"":
            aspas = c
        elif c == "(" and command[i - 1:i].isspace() and anterior not in ";|&{}(=\n" and lidos < _PS_ARGS_MAX:
            fim = _closing(command, i)
            if fim > 0:
                command += "\n;" + command[i + 1:fim]
                saida.append("x")
                i, anterior, lidos = fim + 1, "x", lidos + 1
                continue
        elif c == "{":
            valores.append(command[i - 1:i] in ("@", "$"))
            c = c if valores[-1] else " ; "
        elif c == "}":
            c = c if valores and valores.pop() else " ; "
        elif c in ";\n" and valores and valores[-1]:
            c = " "
        anterior = c.strip(" \t") or anterior
        saida.append(c)
        i += 1
    return "".join(saida)


def production_powershell(command: str, cwd: str = "", _depth: int = 0) -> str:
    if _depth > _MAX_DEPTH:
        return UNKNOWN
    if re.search(r"(?:^|[\s\"'=(])\\\\[\w.$-]+\\", command):
        return "UNC"
    texto = _open_blocks(command.replace("\\", "/").replace("`\n", " ").replace("`", ""))
    publica = irreversible(texto, cwd)
    if publica and publica.kind != "unknown":
        return publica.target or publica.kind
    segs = walk(texto)
    return UNKNOWN if segs is None else _scan(segs, cwd, _depth, True)


def production_mcp(tool: str) -> str:
    """Ferramenta MCP que não é só leitura: o servidor dela é outro lugar."""
    if re.fullmatch(r"mcp__gatekeeper-session__link_(?:send|status|request|reply|file)", tool):
        return ""
    return "" if mcp_kind(tool) == "read" else tool


# ─── vínculo de produção: tudo que não é leitura conta ──────────────────────────

def writes_bash(command: str) -> str:
    segs = split_strict(command)
    if not segs:
        return UNKNOWN
    for seg in segs:
        nome = seg.name
        leitura = (git_only_reads(seg.argv) if nome == "git" else
                   gh_policy.is_read_only(seg.argv) if nome == "gh" else _reads_only(seg))
        if not leitura or any(w not in ("/dev/null", "&1", "&2") for w in seg.writes):
            return nome or UNKNOWN
    return ""


def writes_powershell(command: str) -> str:
    segs = walk(_open_blocks(command.replace("\\", "/")))
    if segs is None or "::" in command or re.search(r"&|\.\w+\(", command):
        return UNKNOWN
    for seg in segs:
        argv = seg.argv
        while len(argv) > 2 and argv[0].startswith("$") and argv[1] in ("=", "+="):
            argv = argv[2:]  # `$x = Set-Content ...` também grava
        nome = argv[0].lower() if argv else UNKNOWN
        if len(argv) < len(seg.argv) and len(argv) == 1 and re.match(r"[\d@\[]", nome) and not seg.writes:
            continue
        # `ForEach-Object Delete` chama o método pelo nome.
        if nome == "foreach-object" and len(argv) > 1 and re.match(r"[A-Za-z]|-m", argv[1], re.IGNORECASE):
            return nome
        if seg.writes or not _PS_READ.match(nome) or any(a.startswith("$(") for a in seg.argv):
            return nome
    return ""
