"""Um trecho de Python so le? Lista fechada de chamadas; o que nao esta nela conta como escrita.

Usado para codigo na propria linha (`python -c`, heredoc) que cita o estado do Gatekeeper: ler
telemetria e transcript e trabalho comum, mas `os.mkdir` ou `open(..., "w")` escondido nao e.
"""
from __future__ import annotations

import ast
from typing import Optional

_FUNCTIONS = frozenset({
    "open", "print", "len", "sorted", "set", "dict", "list", "tuple", "str", "int", "float", "bool", "sum",
    "min", "max", "enumerate", "range", "zip", "any", "all", "isinstance", "repr", "round", "abs", "next",
    "iter", "reversed", "type", "hasattr", "Path", "Counter", "defaultdict", "OrderedDict"})
_METHODS = frozenset({
    "read", "readline", "readlines", "read_text", "read_bytes", "splitlines", "split", "rsplit", "partition",
    "rpartition", "strip", "lstrip", "rstrip", "get", "items", "keys", "values", "join", "startswith", "endswith",
    "format", "lower", "upper", "title", "count", "append", "extend", "add", "update", "setdefault", "pop",
    "sort", "index", "find", "ljust", "rjust", "zfill", "encode", "decode", "most_common", "glob", "rglob",
    "iterdir", "exists", "is_file", "is_dir", "isfile", "isdir", "stat", "getsize", "getmtime", "listdir", "walk",
    "expanduser", "expandvars", "resolve", "home", "cwd", "getcwd", "basename", "dirname", "abspath", "realpath",
    "splitext", "relative_to", "with_suffix", "load", "loads", "dumps", "search", "match", "fullmatch", "findall",
    "finditer", "compile", "group", "groups", "sub", "Counter", "defaultdict", "Path", "seek", "tell", "close",
    "now", "utcnow", "fromtimestamp", "fromisoformat", "strftime", "isoformat", "timestamp", "time", "date",
    "total_seconds", "exit", "reconfigure"})
_MODULES = frozenset({"json", "re", "os", "os.path", "sys", "pathlib", "collections", "glob", "datetime", "itertools",
                      "time", "math", "statistics"})
_OS = frozenset({"path", "environ", "listdir", "walk", "getcwd", "sep", "stat"})


def _mode(call: ast.Call, posicao: int) -> Optional[ast.expr]:
    for k in call.keywords:
        if k.arg == "mode":
            return k.value
    return call.args[posicao] if len(call.args) > posicao else None


def _call_reads(call: ast.Call, locais: frozenset) -> bool:
    f = call.func
    if any(k.arg is None or k.arg in ("file", "opener", "key") for k in call.keywords):
        return False
    if isinstance(f, ast.Name):
        if f.id == "open":
            modo = _mode(call, 1)
            return modo is None or _read_mode(modo)
        return f.id in _FUNCTIONS or f.id in locais
    if isinstance(f, ast.Attribute):
        if f.attr == "open":
            modo = _mode(call, 0)
            return modo is None or _read_mode(modo)
        if f.attr == "write":
            return isinstance(f.value, ast.Attribute) and f.value.attr in ("stdout", "stderr")
        return f.attr in _METHODS
    return False


def _read_mode(modo: ast.expr) -> bool:
    return isinstance(modo, ast.Constant) and isinstance(modo.value, str) and not set(modo.value) - set("rbtU")


def only_reads(code: str) -> bool:
    try:
        arvore = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    nos = list(ast.walk(arvore))
    locais = frozenset(n.name for n in nos if isinstance(n, ast.FunctionDef))
    chamados = {id(n.func) for n in nos if isinstance(n, ast.Call)}
    for n in nos:
        if isinstance(n, ast.Import):
            if any(a.name not in _MODULES for a in n.names):
                return False
        elif isinstance(n, ast.ImportFrom):
            # `from os import mkdir as get` traria a escrita com nome de leitura.
            if n.module not in _MODULES or n.module == "os" or any(a.asname for a in n.names):
                return False
        elif isinstance(n, ast.Call):
            if not _call_reads(n, locais):
                return False
        elif isinstance(n, ast.Name):
            # `open` passado adiante (`map(open, ...)`) ou nome conhecido trocado por outra coisa.
            if (n.id == "open" and id(n) not in chamados) or (
                    isinstance(n.ctx, ast.Store) and n.id in _FUNCTIONS):
                return False
        elif isinstance(n, ast.Attribute):
            if isinstance(n.ctx, ast.Store) or (
                    isinstance(n.value, ast.Name) and n.value.id == "os" and n.attr not in _OS):
                return False
        elif isinstance(n, (ast.Delete, ast.ClassDef, ast.AsyncFunctionDef)):
            return False
    return True
