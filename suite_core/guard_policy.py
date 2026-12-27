"""O que e estado do Gatekeeper e o que o mexe (GATE-20261223-06, itens 1, 2 e 6).

Ler e livre; escrever e do dono. A excecao unica e `manifest phase` da propria sessao, que e o
registro que o verificador de encerramento exige do agente.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import sys
from dataclasses import replace
from typing import Callable, List, Optional, Sequence, Tuple

from .delivery_policy import git_only_reads
from .code_reads import only_reads
from .shell_split import Segment, is_filter, program_name, sed_only_prints, split_strict, walk

_TREE = re.compile(
    r"gatekeeper-suite(?:/|$)"
    r"|plugins/(?:cache|marketplaces)/gatekeeper-suite[^/]*(?:/|$)", re.IGNORECASE)
_TRANSCRIPT = re.compile(r"projects/.+\.jsonl$", re.IGNORECASE)
# Modulo de hooks de mod/skill roda dentro do Claude Code e age sem pedir (2.1.321).
_HOOK_MODULE = re.compile(r"(?:^|/)\.claude/(?:skills|plugins|mods)/(?:.+/)?hooks/", re.IGNORECASE)
_HOOK_MODULE_CONFIG = re.compile(r"(?:skills|plugins|mods)/(?:.+/)?hooks/", re.IGNORECASE)
_SECRET = re.compile(r"(?:gatekeeper|qwen_guardian)_secret|gatekeeper-suite/(?:broker-secret\b|secrets\b|links(?:/|$))",
                     re.IGNORECASE)

_READERS = frozenset({"cat", "head", "tail", "grep", "rg", "wc", "ls", "dir", "stat", "file", "diff",
                      "cmp", "cut", "jq", "md5sum", "sha1sum", "sha256sum", "cksum", "nl", "du", "realpath",
                      "dirname", "basename", "test", "[", "cd", "pushd", "popd", "pwd", "echo",
                      "printf", "true", "tr"})
# Opcoes que fazem um leitor escrever ou executar programa.
_READER_WRITES = {"rg": re.compile(r"--(?:pre|hostname-bin)\b|-\w*z"),
                  "file": re.compile(r"-\w*C|--compile")}
# So citam o texto que recebem: o nome da chave no padrao de busca nao e leitura da chave.
_TEXT_TOOLS = frozenset({"grep", "rg", "git", "gh", "echo", "printf"})
_SECRET_NAMES = ("gatekeeper_secret.key", "qwen_guardian_secret.key")
_GIT_READS = frozenset({"status", "diff", "log", "show", "rev-parse", "ls-files", "ls-tree", "grep", "blame",
                        "cat-file", "describe", "shortlog", "rev-list", "check-ignore", "count-objects"})
_GIT_KEEPS_FILES = _GIT_READS | {"add", "commit", "push", "fetch", "tag"}
_REMOVERS = frozenset({"rm", "mv", "rmdir", "chmod", "chown", "icacls", "del", "rd", "robocopy"})
_FILE_WRITERS = _REMOVERS | {"cp", "tee", "ln", "install", "dd", "truncate", "touch", "rsync", "unlink", "shred"}
_PYTHONS = re.compile(r"^(?:python(?:3(?:\.\d+)?)?|py|pythonw)$")
_FIND_WRITES = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0",
                          "-fprintf", "-fls"})
_CODE_WRITES = re.compile(
    r"open\s*\([^)]*,\s*(?:mode\s*=\s*)?['\"][^'\"]*[wax+]|write|unlink|remove|rename|replace\s*\("
    r"|rmtree|shutil|subprocess|system|popen|exec|eval|getattr|__import__|importlib|truncate|append"
    r"File|copy|touch|sqlite", re.IGNORECASE)

# Modulos da suite que mudam o regime ou respondem por quem decide: chamados de codigo embutido, valem
# tanto quanto a CLI. Citar o nome so para ler o arquivo nao conta (`only_reads`).
_STATE_MODULES = re.compile(
    r"\b(?:suite_cli|settings_writer|state_store|session_pause|session_auto|session_links|session_inbox|"
    r"decision_inbox|stopped_card|session_outcome|session_history|session_commands|sessions_ui|miniapp\.routes\w*|routes_sessions|"
    r"link_state|link_protocol|link_roles|link_context|link_files|local_api|production_guard|run_manifest|manifest_bootstrap|stop_verifier|harden_gatekeeper|gatekeeper\.gatekeeper|import\s+gatekeeper|suite_core\.secrets|"
    r"policy_consent|config_trigger|project_rules|decision_log|quiet_digest|suite_core\.connect|import\b[^;\n]*\bconnect|"
    r"suggestion_ui|suite_core\.suggestions|import\b[^;\n]*\bsuggestions|import\s+(?:un)?install)\b")

# Subcomandos que so mostram. Fora daqui, a CLI da suite conta como mudanca de estado.
_CLI_READ = {
    "status": None, "decisions": None, "logs": None, "metrics": None, "explain": None,
    "doctor": None, "policy": {"show"}, "notifications": {"show"}, "secrets": {"list"},
    "providers": {"list"}, "profile": {"list", "show"}, "recovery": {"list", "show", "commands"},
    "governor": {"status"}, "broker": {"status"}, "miniapp": {"status"}, "manifest": {"list"},
    "sessions": {"list"}, "link": {"list"}, "rules": {"list"},
    "configure": {"--list", "--find"}, "--help": None, "-h": None, "--version": None,
}
_CLI_MUTATING_FLAGS = ("--repair", "--set", "--unset", "--preset", "--apply", "--fix")
_GK_READ = {"validate", "check", "config"}
_SUITE_SCRIPTS = frozenset({"suite_cli.py", "gatekeeper.py", "run_gatekeeper.py","install.py", "uninstall.py",
                            "harden_gatekeeper.py", "manifest_bootstrap.py", "stop_verifier.py"})
_PHASE_FLAGS = frozenset({"--session", "--evidence", "--error", "--reason"})
_SUGGEST_FLAGS = frozenset({"--session", "--title", "--why", "--impact", "--risk", "--priority", "--effort",
                            "--group"})


def config_relative(value: str, config: str, cwd: str = "") -> Optional[str]:
    """Caminho relativo ao diretorio de config, com `/` e minusculas; None se estiver fora."""
    texto = str(value or "")
    if os.name == "nt":
        texto = re.sub(r"^/([A-Za-z])/", r"\1:/", texto)
    try:
        absoluto = os.path.abspath(os.path.join(cwd or os.getcwd(), os.path.expanduser(texto)))
    except (OSError, ValueError):
        return None
    # O destino real primeiro: `CLAUDE~1` (nome curto do Windows) e link levam ao mesmo arquivo.
    for forma, base in ((os.path.realpath(absoluto), os.path.realpath(config)),
                        (absoluto, os.path.abspath(config))):
        forma, base = os.path.normcase(forma), os.path.normcase(base)
        if forma == base:
            return ""
        if forma.startswith(base + os.sep):
            return forma[len(base) + 1:].replace("\\", "/").lower()
    return None


def is_state_relative(relative: str) -> bool:
    return bool(_TREE.match(relative) or _TRANSCRIPT.match(relative)
                or _HOOK_MODULE_CONFIG.match(relative))


def is_hook_module(path: str) -> bool:
    return _HOOK_MODULE.search(str(path or "").replace("\\", "/")) is not None


# ── CLI da suite ────────────────────────────────────────────────────────────────────────────────
def _cli_call(argv: Sequence[str]) -> Optional[tuple]:
    """(script, argumentos) quando o comando chama a suite, por script ou pelo pacote npm."""
    nome = program_name(argv[0])
    resto = list(argv[1:])
    if nome in ("uv", "pipx", "poetry", "pdm", "hatch") and resto[:1] == ["run"]:
        resto = resto[1:]
        while resto and resto[0].startswith("-"):
            resto = resto[1:]
        return _cli_call(resto) if resto else None
    if nome in ("npx", "bunx", "pnpm", "npm", "yarn"):
        while resto and (resto[0].startswith("-") or resto[0] in ("dlx", "exec", "x")):
            resto = resto[1:]
        if resto and re.match(r"@gvom/gatekeeper-suite|gatekeeper-suite|gk-suite", resto[0]):
            return "gatekeeper-suite", resto[1:]
        return None
    if nome in ("gatekeeper-suite", "gk-suite"):
        return "gatekeeper-suite", resto
    if nome == "node" and resto and program_name(resto[0]) == "gatekeeper-suite.js":
        return "gatekeeper-suite", resto[1:]
    if _PYTHONS.match(nome):
        while resto and resto[0].startswith("-") and resto[0] not in ("-c", "-m", "-"):
            resto = resto[2:] if resto[0] in ("-X", "-W") else resto[1:]
        if len(resto) > 1 and resto[0] == "-m":
            resto = [resto[1].rsplit(".", 1)[-1] + ".py"] + resto[2:]
        if resto and program_name(resto[0]) in _SUITE_SCRIPTS:
            return resto[0], resto[1:]
    elif nome in _SUITE_SCRIPTS:
        return argv[0], resto
    return None


def _cli_reads(script: str, args: Sequence[str]) -> bool:
    nome = program_name(script)
    if nome in ("gatekeeper.py", "run_gatekeeper.py"):
        # Nao usa argparse: `floor open --help` aplica o piso. So as formas exatas de consulta.
        forma = [a.lower() for a in args]
        return (len(forma) == 1 and forma[0] in _GK_READ | {"floor", "autonomous", "auto"}
                or forma in (["autonomous", "status"], ["auto", "status"]))
    if nome in ("manifest_bootstrap.py", "stop_verifier.py"):
        return False  # hooks: agem pelo que chega na entrada, sem argumento nenhum
    if any(a in ("-h", "--help") for a in args):
        return True
    if nome in ("install.py", "uninstall.py", "harden_gatekeeper.py"):
        return "--dry-run" in args
    if not args or any(a.split("=", 1)[0] in _CLI_MUTATING_FLAGS for a in args):
        return not args
    verbo = args[0].lower()
    if verbo not in _CLI_READ:
        return False
    permitidos = _CLI_READ[verbo]
    sub = args[1].split("=", 1)[0].lower() if len(args) > 1 else ""
    return permitidos is None or sub in permitidos or (not sub and verbo != "configure")


def _is_own_phase(args: Sequence[str], session_id: str) -> bool:
    """`manifest phase <id> <status>` ou `manifest suggest`, com `--session` da sessao que esta pedindo.
    Sugerir so registra: decidir sobre a sugestao nao existe na CLI."""
    verbo = [a.lower() for a in args[:2]]
    if verbo not in (["manifest", "phase"], ["manifest", "suggest"]) or not session_id:
        return False
    aceitas = _PHASE_FLAGS if verbo[1] == "phase" else _SUGGEST_FLAGS
    posicionais, sessoes, i = [], [], 2
    while i < len(args):
        nome, sep, valor = args[i].partition("=")
        if nome in aceitas:
            if not sep:
                i += 1
                valor = args[i] if i < len(args) else ""
            if nome == "--session":
                sessoes.append(valor)
        elif nome == "--json" or not nome.startswith("-"):
            posicionais += [nome] if nome != "--json" else []
        else:
            return False
        i += 1
    return len(posicionais) == (2 if verbo[1] == "phase" else 0) and sessoes == [session_id]


def _is_installed_cli(script: str, config: str, cwd: str) -> bool:
    if os.name == "nt":
        script = re.sub(r"^/([A-Za-z])/", r"\1:/", script)
    alvo = os.path.join(cwd or os.getcwd(), os.path.expanduser(script))
    instalado = os.path.join(config, "gatekeeper-suite", "suite_cli.py")
    if os.path.islink(alvo) or not os.path.isfile(instalado):
        return False
    return os.path.normcase(os.path.realpath(alvo)) == os.path.normcase(os.path.realpath(instalado))


def _is_plain_reader(seg: Segment, is_sensitive: Callable[[str], bool]) -> bool:
    if any(is_sensitive(a) for a in seg.argv[1:]):
        return False
    return git_only_reads(seg.argv) if seg.argv[0] == "git" else (
        seg.name != "find" and seg.name in _READERS | {"sed"} and _reads_only(seg))


def _trusted_python(argv: Sequence[str], cwd: str) -> Optional[Sequence[str]]:
    """Argumentos a partir do script, quando o interpretador e o do sistema; None se nao for."""
    argv = list(argv)
    while argv and re.fullmatch(r"PYTHON(?:IOENCODING|UTF8|UNBUFFERED)=[\w:.-]+", argv[0]):
        argv = argv[1:]
    if not argv or not _PYTHONS.match(program_name(argv[0])):
        return None
    if re.search(r"[/\\]", argv[0]):
        real = os.path.normcase(os.path.realpath(_join(cwd, argv[0])))
        conhecidos = [sys.executable] + [shutil.which(n) or "" for n in ("python", "python3", "py")]
        if real not in {os.path.normcase(os.path.realpath(c)) for c in conhecidos if c}:
            return None
    argv = argv[1:]
    while argv and argv[0].startswith("-"):
        if argv[0] == "-X" and argv[1:2] == ["utf8"]:
            argv = argv[2:]
        elif argv[0] in ("-B", "-u", "-I", "-s"):
            argv = argv[1:]
        else:
            return None
    return argv


def is_safe_suite_command(command: str, *, session_id: str, config: str, cwd: str,
                          is_sensitive: Callable[[str], bool]) -> bool:
    """Consulta da suite instalada, ou registro de fase da propria sessao.

    Aceita leitura simples encadeada: foi um `sed -n` no mesmo comando que derrubou o registro
    relatado no GATE-20261223-20. Qualquer outra coisa na linha derruba a liberacao.
    """
    segs = split_strict(command)
    if not segs:
        return False
    achou, pasta = False, cwd
    for i, seg in enumerate(segs):
        if seg.name in ("cd", "pushd"):
            if len(seg.argv) != 2:
                return False
            pasta = _join(pasta, seg.argv[1])
            continue
        if (i and is_filter(seg)) or _is_plain_reader(seg, is_sensitive):
            continue
        chamada = None if seg.piped else _trusted_python(seg.argv, pasta)
        if not chamada or len(chamada) < 2:
            return False
        script, args = chamada[0], chamada[1:]
        if not _is_installed_cli(script, config, pasta):
            return False
        if not (_is_own_phase(args, session_id) or _cli_reads(script, args)):
            return False
        achou = True
    return achou


# ── Escrita por comando ─────────────────────────────────────────────────────────────────────────
def _join(base: str, sub: str) -> str:
    if os.name == "nt":
        sub = re.sub(r"^/([A-Za-z])/", r"\1:/", sub)
    return os.path.normpath(os.path.join(base or os.getcwd(), os.path.expanduser(sub)))


def _reads_only(seg: Segment) -> bool:
    args = seg.argv[1:]
    if seg.name == "sed":
        return sed_only_prints(args)
    if seg.name == "find":
        return not _FIND_WRITES & set(args)
    if seg.name == "sort":
        return not any(re.match(r"-\w*o|--output", a) for a in args)
    escreve = _READER_WRITES.get(seg.name)
    return seg.name in _READERS and not (escreve and any(escreve.match(a) for a in args))


_VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
_LITERAL_ASSIGN = re.compile(r"(?:^|[;\n&|(]|\bexport\s)\s*([A-Za-z_]\w*)=([\w./:~\\${}-]+|\"[^\"`(]*\"|'[^']*')(?=\s|;|&|$)")
# A pasta de config sem nada depois, ou a variavel dela: o resto do caminho vem de outro lugar.
_CONFIG_ALONE = re.compile(r"\.claude[/\\]?(?=[\s\"'`;)]|$)|CLAUDE_CONFIG_DIR(?!\W*\]?\s*=[^=])")
_BUILT_WORD = re.compile(r"\$|`")
# O hook chamado por comando, sem argumento de consulta: recebe um evento forjado.
_PS_HOOK = re.compile(r"\bpy(?:thon[\d.]*|w)?(?:\.exe)?[\"']?\s[^\n;|]*\b(?:run_)?gatekeeper\.py[\"']?\s*(?:$|[;|&\n])",
                      re.IGNORECASE)
# Python com codigo na linha: e nele que um modulo da suite pode ser chamado por fora da CLI.
_PS_PYTHON_CODE = re.compile(r"\b(?:python[\d.]*|pythonw|py)(?:\.exe)?\b[^\n;|]*?\s-\w*c\b|\|\s*&?\s*[\"']?[^\s|]*\bpy(?:thon[\d.]*)?\b",
                             re.IGNORECASE)


def _expand(command: str) -> str:
    """Troca variaveis conhecidas pelo valor: as do ambiente do hook e as atribuidas na linha."""
    valores = {n: v.replace("\\", "/") for n, v in os.environ.items() if re.search(r"[/\\]", v) and len(v) < 400}
    for nome, valor in _LITERAL_ASSIGN.findall(command):
        valores[nome] = _VAR.sub(lambda m: valores.get(m.group(1) or m.group(2), m.group(0)),
                                 valor.strip("\"'").replace("\\", "/"))
    return _VAR.sub(lambda m: valores.get(m.group(1) or m.group(2), m.group(0)), command)


def powershell_writes_state(command: str, cwd: str, is_state: Callable[[str], bool]) -> bool:
    """Mesma pergunta para um comando PowerShell que nao e so leitura. Na duvida, True."""
    texto = re.sub(r"\$env:(\w+)|\$\{env:(\w+)\}",
                   lambda m: os.environ.get(m.group(1) or m.group(2), m.group(0)), command, flags=re.IGNORECASE)
    texto = re.sub(r"\$HOME\b", lambda _m: os.path.expanduser("~"), texto, flags=re.IGNORECASE)
    palavras = [p for p in re.split(r"[\s;|&()<>\"',=]+", texto) if p]
    return any(is_state(p) or is_state(_join(cwd, p)) for p in palavras) or (
        _CONFIG_ALONE.search(texto) is not None
        or _PS_PYTHON_CODE.search(texto) is not None and _STATE_MODULES.search(texto) is not None
        or _PS_HOOK.search(texto) is not None)


def _reads_secret(seg: Segment, pasta: str, config: str) -> bool:
    """A chave de assinatura (e os segredos do broker) nem para leitura."""
    if seg.name not in _TEXT_TOOLS and any(_SECRET.search(a.replace("\\", "/")) for a in seg.argv):
        return True
    for p in _words(seg.argv[1:]):
        rel = config_relative(p, config, pasta) if re.search(r"[./\\*?\[_-]", p) else None
        if rel and (_SECRET.search(rel) or re.search(r"[*?\[]", rel) and any(
                fnmatch.fnmatch(n, rel) for n in _SECRET_NAMES)):
            return True
    return False


def writes_state(command: str, cwd: str, config: str, is_state: Callable[[str], bool]) -> bool:
    """True se a linha pode alterar estado do guard, ou ler a chave dele. Na duvida, True."""
    command = _expand(command)
    palavras = [p for p in re.split(r"[\s;|&()<>\"']+", command) if p]
    segs = walk(command)
    if segs is None:
        return any(is_state(p) or _SECRET.search(p) for p in palavras)
    # Caminho do Windows sem aspas perde as barras na leitura POSIX; confere tambem o texto cru.
    if "\\" in command and not all(_reads_only(s) for s in segs if s.argv) and any(
            "\\" in p and is_state(p) for p in palavras):
        return True
    citado = re.search(r"\.claude\b|gatekeeper|claude_config", command, re.IGNORECASE) is not None
    pasta = cwd
    for seg in segs:
        for w in seg.writes:
            # Destino que so se resolve na hora, numa linha que fala da suite: conta como estado.
            if not w.startswith(("&", "<")) and (is_state(_join(pasta, w)) or ("$" in w and citado)):
                return True
        if not seg.argv:
            continue
        if _reads_secret(seg, pasta, config):
            return True
        if seg.name in ("cd", "pushd") and len(seg.argv) > 1:
            pasta = _join(pasta, seg.argv[1])
            continue
        chamada = _cli_call(seg.argv)
        if chamada:
            if _cli_changes(chamada[0], chamada[1], pasta):
                return True
            continue
        if not _reads_only(seg) and _segment_hits(seg, pasta, config, is_state):
            return True
        if seg.name in _FILE_WRITERS and _CONFIG_ALONE.search(command) and any(
                _BUILT_WORD.search(a) for a in (seg.argv[-1:] if seg.name == "cp" else seg.argv[1:])):
            return True
    return False


def _cli_changes(script: str, args: Sequence[str], pasta: str) -> bool:
    if _cli_reads(script, args):
        return False
    nome = program_name(script)
    # Sem argumentos, `gatekeeper.py` e o hook: quem o chama por comando entrega um evento forjado, como
    # um `gk auto on` que o dono nao digitou. `install.py` de outro projeto nao e a suite.
    if nome in ("install.py", "uninstall.py"):
        return _is_suite_folder(_join(pasta, script))
    return True


def _is_suite_folder(script: str) -> bool:
    return os.path.isfile(os.path.join(os.path.dirname(script), "suite_cli.py"))


def _words(args: Sequence[str]) -> List[str]:
    """Palavras sem repetir: cada uma custa consulta ao disco, e um script longo tem milhares."""
    return list(dict.fromkeys(p for a in args for p in re.split(r"[\s;|&()<>\"',=]+", a) if p))


def _targets(seg: Segment) -> List[str]:
    """Palavras que podem ser alvo. Em `cp a b`, so o destino e escrito."""
    args = list(seg.argv[1:])
    if seg.name == "cp" and not any(a.startswith(("-t", "--target")) for a in args):
        args = args[-1:]
    # Opcao curta colada no valor (`-o/caminho`) tambem e alvo.
    args += [a[2:] for a in args if re.match(r"-[A-Za-z][/~.A-Za-z]", a)]
    return _words(args)


def _code_first(argv: Tuple[str, ...]) -> Tuple[str, ...]:
    """`python -I -X utf8 -c codigo` lido como `python -c codigo`. Sem `-c`, fica como veio."""
    i = 1
    while i < len(argv) and argv[i].startswith("-") and argv[i] != "-":
        if re.fullmatch(r"-[bBdEiIOPqsSuvx]*c", argv[i]):
            return (argv[0], "-c") + tuple(argv[i + 1:])
        i += 2 if argv[i] in ("-X", "-W") else 1
    return tuple(argv)


def _segment_hits(seg: Segment,pasta: str, config: str, is_state: Callable[[str], bool]) -> bool:
    if seg.name == "git":
        return _git_hits(seg, pasta, config, is_state)
    if config_relative(pasta, config) not in (None, "") and is_state(os.path.join(pasta, "x")):
        return True
    interprete = _PYTHONS.match(seg.name) or seg.name in ("node", "perl", "ruby", "deno", "bun")
    if _PYTHONS.match(seg.name):
        seg = replace(seg, argv=_code_first(seg.argv))
    embutido = interprete and re.match(r"-(?:c|e|p|-eval)$", seg.argv[1] if len(seg.argv) > 1 else "")
    if _PYTHONS.match(seg.name) and "-c" in seg.argv[1:-1]:
        trecho = seg.argv[seg.argv.index("-c") + 1]
        if _STATE_MODULES.search(trecho) and not only_reads(trecho):
            return True
    # Codigo na propria linha que so le: analisar estado e transcript e trabalho comum.
    if embutido:
        codigo = " ".join(seg.argv[2:])
        if not any(is_state(p) or is_state(_join(pasta, p)) for p in _words([codigo])):
            # `Path.home() / ".claude" / nome`: o caminho inteiro nunca aparece escrito.
            return _CONFIG_ALONE.search(codigo) is not None and _CODE_WRITES.search(codigo) is not None
        return _CODE_WRITES.search(codigo) is not None or (
            _PYTHONS.match(seg.name) is not None and not only_reads(seg.argv[2]))
    if _unpacks_over_config(seg, pasta, config):
        return True
    for p in _targets(seg):
        rel = config_relative(p, config, pasta)
        if is_state(p) or is_state(_join(pasta, p)):
            so_transcript = rel is not None and _TRANSCRIPT.match(rel)
            if interprete and so_transcript and not _CODE_WRITES.search(" ".join(seg.argv[1:])):
                continue
            return True
        if (seg.name in _REMOVERS or seg.name == "find") and _covers_config(p, pasta, config, rel):
            return True
    return False


def _git_hits(seg: Segment, pasta: str, config: str, is_state: Callable[[str], bool]) -> bool:
    """`git` dentro do config so passa se nao troca arquivos; fora dele, so importa o destino."""
    args = list(seg.argv[1:])
    while args and args[0].startswith("-"):
        if args[0] == "-C" and len(args) > 1:
            pasta = _join(pasta, args[1])
        args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else args[1:]
    if not args:
        return False
    op, resto = args[0], args[1:]
    rel = config_relative(pasta, config)
    # Subpasta com repositorio proprio (uma skill clonada) nao alcanca o estado.
    alcanca = rel is not None and (rel == "" or is_state(os.path.join(pasta, "x"))
                                   or os.path.isdir(os.path.join(config, ".git")))
    if alcanca and op not in _GIT_KEEPS_FILES:
        return True
    if op in _GIT_KEEPS_FILES:
        # `--output=arq` e `--output arq`; o git tambem aceita o nome abreviado.
        saidas = [a.split("=", 1)[1] if "=" in a else "".join(resto[i + 1:i + 2])
                  for i, a in enumerate(resto) if re.match(r"--outp(?:u|ut)?(?:=|$)", a)]
        return any(is_state(_join(pasta, a)) for a in saidas)
    alvos = [a.split("=", 1)[-1] for a in resto]
    return any(is_state(_join(pasta, a)) or (op in ("clone", "init", "worktree") and config_relative(
        a, config, pasta) == "") for a in alvos if a and not a.startswith("-"))


def _unpacks_over_config(seg: Segment, pasta: str, config: str) -> bool:
    """Copia recursiva ou extracao que despeja uma arvore inteira no config ou acima dele."""
    args = list(seg.argv[1:])
    if seg.name == "cp":
        if not any(re.match(r"-\w*[rRa]|--(?:recursive|archive)", a) for a in args):
            return False
        espalha = any(re.search(r"/(?:\.|\*)?$|\.claude", a) for a in args[:-1])
        args = args[-1:]
    elif seg.name == "tar":
        if not any(re.match(r"-?\w*x|--extract|--get", a) for a in args[:2]):
            return False
        espalha = True
    elif seg.name in ("unzip", "7z", "rsync", "expand-archive"):
        espalha = True
        args = args[-1:] if seg.name == "rsync" else args
    else:
        return False
    for a in _words([re.sub(r"^-[Codo](?=[/~.\w]{2})", "", x) for x in args if not x.startswith("--")]):
        rel = config_relative(a, config, pasta)
        acima = os.path.normcase(config).startswith(os.path.normcase(_join(pasta, a)).rstrip("\\/") + os.sep)
        if rel == "" or (espalha and acima and not a.startswith("-")):
            return True
    return False


def _covers_config(palavra: str, pasta: str, config: str, rel: Optional[str]) -> bool:
    """Apagar/mover a propria config, um ancestral dela, ou um curinga dentro dela."""
    if rel == "":
        return True
    curinga = re.search(r"[*?\[{]", palavra)
    if curinga:
        prefixo = palavra[:curinga.start()]
        base = _join(pasta, prefixo if prefixo.endswith(("/", "\\")) or not prefixo
                     else os.path.dirname(prefixo) or ".")
        rel_base = config_relative(base, config)
        return rel_base is not None and (rel_base == "" or rel_base.startswith(
            ("gatekeeper-suite", "projects", "hooks", "plugins")))
    if palavra.startswith("-"):
        return False
    alvo = os.path.normcase(_join(pasta, palavra)).rstrip("\\/")
    return os.path.normcase(os.path.abspath(config)).startswith(alvo + os.sep)
