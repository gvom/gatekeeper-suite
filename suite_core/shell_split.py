"""Divide uma linha de shell em comandos, sem executar nem expandir nada.

Duas leituras, para dois usos opostos:

- `split_strict` serve para LIBERAR: devolve None diante de qualquer coisa que nao da para
  resolver parado (substituicao, variavel, redirecionamento para arquivo, subshell).
- `walk` serve para BARRAR: enxerga o maximo possivel, inclusive dentro de `bash -c`, `$(...)`,
  `timeout`, `xargs` e lacos.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple

_PUNCT = ";&|<>()\n"
_ASSIGN = re.compile(r"^[A-Za-z_]\w*\+?=")
_HEREDOC_ABRE = re.compile(r"\"\$\(cat <<-?'([A-Za-z_]\w*)'[ \t]*\n")
_HEREDOC_OP = re.compile(r"<<(-?)[ \t]*(?:(['\"])([\w.-]+)\2|\\\\?([\w.-]+))")
# Unicos programas que so guardam o que recebem na entrada; o resto pode executar.
_HEREDOC_SINK = re.compile(r"^(?:rtk\s+)?(?:cat|tee|git|gh)\b")
_INTERPRETER = re.compile(r"\b(python(?:3(?:\.\d+)?)?|py|node|perl|ruby|php|deno|bun)\b")
_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
_KEYWORDS = frozenset({"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}"})
# Programas que so repassam o comando que vem depois.
_WRAPPERS = frozenset({"rtk", "proxy", "env", "command", "nohup", "time", "sudo", "exec", "builtin",
                       "xargs", "timeout", "nice", "stdbuf", "winpty", "doas"})
# Opcoes desses programas cujo valor vem na palavra seguinte.
_WRAPPER_VALUES = {
    "timeout": {"-s", "--signal", "-k", "--kill-after"}, "sudo": {"-u", "-g", "-h", "-p", "-C", "-U"},
    "env": {"-u", "-C", "-S"}, "nice": {"-n"}, "stdbuf": {"-i", "-o", "-e"}, "doas": {"-u", "-C"},
    "xargs": {"-I", "-n", "-P", "-L", "-d", "-a", "-s", "-E"}, "exec": {"-a"},
}
_FILTERS = frozenset({"head", "tail", "grep", "wc", "cat"})
_MAX_DEPTH = 5
_SED_PRINT = re.compile(r"(?:\d+|\$|/[^/]*/)?(?:,(?:\d+|\$|/[^/]*/))?p")
_SED_SUBST = re.compile(r"s([/|#,@])(?:(?!\1)[^\\\n]|\\.)*\1(?:(?!\1)[^\\\n]|\\.)*\1[gpI\d]*")
# Valores que nao mudam o que o comando faz: codigo de saida e a pasta atual.
_KNOWN_VARS = ((re.compile(r"\$\?"), "0"), (re.compile(r"\$(?:PWD\b|\{PWD\})"), "."))


@dataclass(frozen=True)
class Segment:
    """Um comando simples. `piped` = recebe a saida do anterior por `|`. `op` = operador antes dele.
    `alone` = roda num shell a parte (`&` ou meio de pipeline): um `cd` ali nao vale para o resto.
    `reads` = arquivos entregues na entrada (`< arquivo`)."""
    argv: Tuple[str, ...]
    piped: bool = False
    writes: Tuple[str, ...] = ()
    op: str = ""
    alone: bool = False
    reads: Tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return program_name(self.argv[0]) if self.argv else ""


def program_name(word: str) -> str:
    base = str(word).replace("\\", "/").rsplit("/", 1)[-1].lower()
    return re.sub(r"\.(?:exe|cmd|bat)$", "", base)


def drop_comments(command: str) -> str:
    """Tira os comentarios `# ...`. Com heredoc, crase ou `$'` na linha nao mexe em nada: ali um
    `#` pode estar dentro de texto que o shell expande."""
    if "#" not in command or re.search(r"<<|`|\$'", command):
        return command
    out: List[str] = []
    quote, i, n = "", 0, len(command)
    while i < n:
        c = command[i]
        if c == "\\" and quote != "'":
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            nl = command.find("\n", i)
            i = n if nl < 0 else nl
            continue
        out.append(c)
        i += 1
    return command if quote else "".join(out)


def sed_only_prints(args: Sequence[str]) -> bool:
    """`sed` que so imprime ou troca texto na saida. `w`, `e` e `-i` gravam ou executam."""
    livres = [a for a in args if not a.startswith("-")]
    if not livres or any(a not in ("-n", "-E", "-r", "-nE", "-nr") for a in args if a.startswith("-")):
        return False
    return bool(_SED_PRINT.fullmatch(livres[0]) or _SED_SUBST.fullmatch(livres[0]))


def inline_quoted_heredocs(command: str) -> Optional[str]:
    """Troca `"$(cat <<'EOF' ... EOF )"` por texto inerte: com o delimitador entre aspas o shell
    nao expande nada ali. None quando o estado das aspas nao e certo."""
    out: List[str] = []
    i, n, quote = 0, len(command), ""
    while i < n:
        c = command[i]
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == "\\":
            out.append(command[i:i + 2])
            i += 2
            continue
        elif not quote and c == "$" and command[i + 1:i + 2] == "'":
            return None
        elif not quote and c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            return None
        elif not quote and c == '"':
            m = _HEREDOC_ABRE.match(command, i)
            if m:
                fim = _heredoc_end(command, m.end(), m.group(1))
                resto = re.compile(r"\s*\)\"").match(command, fim) if fim >= 0 else None
                if not resto:
                    return None
                out.append('"TEXTO_LITERAL"')
                i = resto.end()
                continue
            quote = '"'
        elif c == '"':
            quote = ""
        elif not quote and c == "'":
            quote = "'"
        out.append(c)
        i += 1
    return None if quote else "".join(out)


def _heredoc_end(text: str, start: int, delim: str) -> int:
    """Posicao logo apos a PRIMEIRA linha igual ao delimitador; -1 se nao houver."""
    pos = start
    while pos <= len(text):
        nl = text.find("\n", pos)
        linha = text[pos:] if nl < 0 else text[pos:nl]
        if linha.strip("\t") == delim:
            return len(text) if nl < 0 else nl
        if nl < 0:
            return -1
        pos = nl + 1
    return -1


def _tokens(command: str) -> Optional[List[str]]:
    lex = shlex.shlex(command.replace("\\\n", ""), posix=True, punctuation_chars=_PUNCT)
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    # O padrao trata `#` no meio da palavra como comentario e esconderia o resto da linha.
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return None


def _is_op(token: str) -> bool:
    return bool(token) and all(c in _PUNCT for c in token)


def _segments(tokens: List[str]) -> List[Segment]:
    segs: List[Segment] = []
    argv: List[str] = []
    writes: List[str] = []
    reads: List[str] = []
    op = ""
    i = 0

    def fecha(proximo: str = "") -> None:
        if argv or writes:
            sozinho = op in ("|", "|&") or proximo in ("|", "|&", "&")
            segs.append(Segment(tuple(argv), op in ("|", "|&"), tuple(writes), op, sozinho, tuple(reads)))
        argv.clear()
        writes.clear()
        reads.clear()

    while i < len(tokens):
        t = tokens[i]
        if not _is_op(t):
            argv.append(t)
        elif "<" in t or ">" in t:
            if argv and argv[-1] in ("0", "1", "2"):
                argv.pop()
            alvo = tokens[i + 1] if i + 1 < len(tokens) else ""
            if ">" in t:
                writes.append(("&" if t.endswith("&") else "") + alvo)
            elif t != "<":
                writes.append("<<")
            else:
                reads.append(alvo)
            i += 2
            continue
        else:
            limpo = t.strip("\n") or ";"
            fecha(limpo)
            op = limpo
        i += 1
    fecha()
    return segs


def split_strict(command: str) -> Optional[List[Segment]]:
    """Comandos da linha, ou None se algo nela so se resolve em execucao."""
    texto = inline_quoted_heredocs(drop_comments(command))
    for var, valor in _KNOWN_VARS:
        texto = var.sub(valor, texto) if texto else texto
    if texto is None or re.search(r"[`$]", _sem_aspas_simples(texto)):
        return None
    toks = _tokens(texto)
    if toks is None or any(_is_op(t) and ("(" in t or ")" in t or "<" in t) for t in toks):
        return None
    segs = _segments(toks)
    for s in segs:
        if not s.argv or any(w not in ("/dev/null", "&1", "&2") for w in s.writes):
            return None
    return [replace(s, argv=unwrap_rtk(s.argv)) for s in segs]


def _sem_aspas_simples(texto: str) -> str:
    """Remove trechos entre aspas simples (inertes), respeitando aspas duplas em volta."""
    out: List[str] = []
    quote, i = "", 0
    while i < len(texto):
        c = texto[i]
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == "\\":
            i += 2
            continue
        elif c == "'" and not quote:
            quote = "'"
        else:
            quote = ("" if quote else '"') if c == '"' else quote
            out.append(c)
        i += 1
    return "".join(out)


def unwrap_rtk(argv: Tuple[str, ...]) -> Tuple[str, ...]:
    while len(argv) > 1 and program_name(argv[0]) == "rtk":
        argv = argv[1:]
        if argv[0] == "proxy" and len(argv) > 1:
            argv = argv[1:]
    return argv


def is_filter(seg: Segment) -> bool:
    """Fim de pipeline que so recorta a saida (`| tail -5`)."""
    return (seg.piped and seg.name in _FILTERS
            and all(a.startswith("-") or not re.search(r"[/\\~]", a) for a in seg.argv[1:]))


def unwrap(argv: Tuple[str, ...]) -> Tuple[str, ...]:
    """Tira atribuicoes e programas que so repassam (`FOO=1 timeout 30 git push`)."""
    argv = tuple(argv)
    while argv:
        nome = program_name(argv[0])
        if _ASSIGN.match(argv[0]) or argv[0] in _KEYWORDS:
            argv = argv[1:]
        elif nome in _WRAPPERS:
            com_valor = _WRAPPER_VALUES.get(nome, ())
            argv = argv[1:]
            while argv and (argv[0].startswith("-") or _ASSIGN.match(argv[0])
                            or re.fullmatch(r"\d+(?:\.\d+)?[smhd]?|\{\}", argv[0])):
                argv = argv[2:] if argv[0] in com_valor else argv[1:]
        else:
            break
    return argv


def _heredoc_ops(command: str) -> Optional[List[Tuple[int, "re.Match"]]]:
    """Aberturas de heredoc reais: fora de aspas, comentario e aritmetica. None na duvida."""
    achados = []
    quote, i, n = "", 0, len(command)
    while i < n:
        c = command[i]
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == "\\":
            i += 2
            continue
        elif c == "`" or command.startswith(("$'", "$((", "${"), i) or (quote and command.startswith("$(", i)):
            return None
        elif quote:
            quote = "" if c == '"' else quote
        elif c in "'\"":
            quote = c
        elif command.startswith("((", i):
            return None
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            nl = command.find("\n", i)
            i = n if nl < 0 else nl
            continue
        elif command.startswith("<<<", i):
            i += 3
            continue
        elif command.startswith("<<", i):
            m = _HEREDOC_OP.match(command, i)
            if not m:
                return None
            achados.append((i, m))
            i = m.end()
            continue
        i += 1
    return None if quote else achados


def drop_inert_heredocs(command: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(linha sem os corpos que nada executa, [(interpretador, corpo)]).

    So some da linha o corpo com delimitador entre aspas entregue a `cat`, `tee`, `git` ou `gh`
    sem pipe. O corpo que vai a um interpretador sai como codigo. Em qualquer duvida a linha volta
    inteira: sobrar texto so faz barrar mais.
    """
    codigos: List[Tuple[str, str]] = []
    pos = 0
    while True:
        # Refeito a cada corpo: as aspas de um corpo nao podem contar para a linha seguinte.
        nl = command.find("\n", pos)
        ops = _heredoc_ops(command[:nl]) if nl >= 0 else []
        if ops is None:
            return command, codigos
        ops = [o for o in ops if o[0] >= pos]
        if nl < 0:
            return command, codigos
        if not ops:
            pos = nl + 1
            continue
        if len(ops) > 1:
            return command, codigos
        inicio, m = ops[0]
        fim = _heredoc_end(command, nl + 1, m.group(3) or m.group(4))
        if fim < 0:
            return command, codigos
        linha = command[command.rfind("\n", 0, inicio) + 1:nl]
        antes = re.split(r"[;&|(]", command[command.rfind("\n", 0, inicio) + 1:inicio])[-1].strip()
        resto = linha.replace(m.group(0), "", 1)
        corpo = command[nl + 1:fim]
        interp = _INTERPRETER.search(antes)
        if m.group(3) and _HEREDOC_SINK.match(antes) and "|" not in resto and "(" not in resto:
            pass
        elif m.group(3) and interp and "|" not in resto:
            codigos.append((interp.group(1), corpo))
        else:
            return command, codigos
        # O delimitador sai junto com o corpo; o operador vira espaco para a divisao em palavras.
        command = command[:inicio] + " " * len(m.group(0)) + command[inicio + len(m.group(0)):nl] + command[fim:]
        pos = nl


def _substitutions(token: str) -> List[str]:
    achados = re.findall(r"`([^`]*)`", token)
    i = token.find("$(")
    while i >= 0:
        nivel, j = 1, i + 2
        while j < len(token) and nivel:
            nivel += {"(": 1, ")": -1}.get(token[j], 0)
            j += 1
        achados.append(token[i + 2:j - 1 if not nivel else j])
        i = token.find("$(", j)
    return achados


def walk(command: str, _depth: int = 0) -> Optional[List[Segment]]:
    """Todos os comandos que a linha pode rodar. None se nem a divisao em palavras funciona."""
    if _depth > _MAX_DEPTH:
        return None
    command = drop_comments(command)
    limpo = inline_quoted_heredocs(command)
    texto, codigos = drop_inert_heredocs(command if limpo is None else limpo)
    toks = _tokens(texto)
    if toks is None:
        return None
    # `$(` sem aspas chega partido em `$` e `(`: o `$` solto marca "palavra que so se sabe na hora".
    segs = _segments(toks)
    saida: List[Segment] = [Segment((prog, "-c", corpo)) for prog, corpo in codigos]
    internos: List[str] = []
    for s in segs:
        argv = unwrap(s.argv)
        if not argv and not s.writes:
            continue
        saida.append(replace(s, argv=argv))
        for a in s.argv:
            internos.extend(_substitutions(a))
        nome = program_name(argv[0]) if argv else ""
        if nome in _SHELLS:
            for k, a in enumerate(argv[1:-1], 1):
                if re.fullmatch(r"-[a-z]*c", a):
                    internos.append(argv[k + 1])
        elif nome == "eval":
            internos.append(" ".join(argv[1:]))
    for trecho in internos:
        dentro = walk(trecho, _depth + 1)
        if dentro is None:
            return None
        saida.extend(dentro)
    return saida
