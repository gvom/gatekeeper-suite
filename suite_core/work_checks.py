"""Le um comando de shell que ja rodou: verificou o projeto? editou codigo? so olhou? (GATE-20261223-14)

O texto do comando nao basta: `cat pytest.ini` cita o pytest e nao testa nada, e `pytest | tail` sai
com 0 mesmo com teste quebrado. Vale o programa de cada trecho e o que ele imprimiu.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

from .shell_split import Segment, program_name, unwrap, walk

CODE = re.compile(r"\.(?:py|js|mjs|cjs|jsx|ts|tsx|java|kt|kts|go|rs|c|cc|cpp|h|hpp|cs|rb|php|swift|dart|"
                  r"scala|sh|ps1|sql|vue|svelte|css|scss|html)$", re.IGNORECASE)
_SCRATCH = re.compile(r"(?:^|/)(?:tmp|temp)/|/\.claude/", re.IGNORECASE)
_REGISTRO = re.compile(r"\bmanifest\s+(?:phase|test|suggest)\b")
_TESTADORES = frozenset("pytest py.test unittest tox nox jest vitest mocha playwright cypress phpunit pest rspec "
                        "ctest tsc vue-tsc ruff flake8 mypy pyright pylint eslint biome clippy".split())
_GERENTES = frozenset({"npm", "pnpm", "yarn", "bun", "composer", "deno", "make", "rake", "just", "task"})
_ALVO = re.compile(r"^(?:t|(?:[\w-]+:)?(?:test|tests|build|lint|check|typecheck|type-check|verify|compile|analyze|"
                   r"vet|clippy|package|assemble|bootJar)(?:[:\w-]*))$", re.IGNORECASE)
_FERRAMENTAS = frozenset({"mvn", "mvnw", "gradle", "gradlew", "go", "cargo", "dotnet", "flutter", "dart", "swift",
                          "mix", "ng", "nx", "turbo", "bazel", "sbt", "rails", "php", "ruby", "bundle", "terraform"})
_SCRIPT = re.compile(r"(?:^|[/\\_-])(?:tests?|check|verify|lint|build|ci|spec)(?:[_-][\w-]*)?\.(?:sh|py|js|mjs|cjs|ts|ps1|bat|cmd)$"
                     r"|[_-](?:tests?|check)\.(?:sh|py|js|mjs|cjs|ts|ps1)$", re.IGNORECASE)
_INTERPRETES = re.compile(r"^(?:python(?:3(?:\.\d+)?)?|py|node|bash|sh|zsh|pwsh|powershell|ruby|php|tsx|ts-node)$")
_REPASSA = frozenset({"npx", "bunx", "uvx", "pnpx"})
_SO_INFORMA = frozenset({"--version", "-V", "--help", "-h", "--collect-only", "--co", "--dry-run"})
_LEITORES = frozenset("cat head tail grep rg wc ls dir stat file diff cmp cut jq nl du realpath dirname basename test [ "
                      "cd pushd popd pwd echo printf true false : sleep tr sort uniq which where find tree type less more "
                      "get-content select-string get-childitem write-output write-host".split())
_SO_TEXTO = frozenset({"echo", "printf", "true", "false", ":", "write-output", "write-host", "sleep", "cd"})
_GIT_LE = frozenset("status diff log show rev-parse ls-files ls-tree grep blame cat-file describe branch remote "
                    "fetch".split())
_QUEBROU = re.compile(r"\b[1-9]\d* (?:failed|failing|failures?|errors?)\b|\b(?:Failures|Errors): [1-9]|^FAILED\b|"
                      r"BUILD FAIL|^Traceback|ℹ fail [1-9]|^# fail [1-9]|test result: FAILED|npm ERR!", re.MULTILINE)
_PASSOU = re.compile(r"\b[1-9]\d* (?:passed|passing)\b|^OK(?: \(|$)|BUILD SUCCESS|ℹ pass [1-9]|^# pass [1-9]|"
                     r"test result: ok|Tests run: [1-9]", re.MULTILINE)
_COMMIT_FEITO = re.compile(r"^\[[^\]\n]*\b([0-9a-f]{7,40})\]", re.MULTILINE)  # "[master a4a2ac5] texto"


_VALOR = frozenset({"-p", "-c", "-o", "-W", "-n", "-r", "--config", "--project", "--maxfail"})
_FILTRO = re.compile(r"^(?:-k|-m|-t|-g|--grep|--lf|--last-failed|--ff|--sw|-Dtest|-Dit|--tests?|--testNamePattern|"
                     r"--test-name-pattern|--filter|-run)(?:=|$)")


@dataclass(frozen=True)
class Check:
    """Uma verificacao: programa, o que ela cobriu e os argumentos, para comparar duas execucoes."""
    program: str
    targets: Tuple[str, ...] = ()
    narrow: bool = False                  # filtrada por nome: nao prova o resto
    args: Tuple[str, ...] = ()

    def covers(self, outra: "Check") -> bool:
        """Passar nesta desfaz a falha daquela?"""
        if self.program != outra.program:
            return False
        if self.args == outra.args:
            return True
        return not self.narrow and (not self.targets or bool(outra.targets) and all(
            any(o == t or o.startswith((t.rstrip("/") + "/", t + "::")) for t in self.targets) for o in outra.targets))


@dataclass(frozen=True)
class ShellWork:
    evidence: str = ""                    # texto que pode provar um item; vazio quando nada foi feito
    checks: bool = False                  # rodou a verificacao do projeto
    commits: int = 0
    commit_ids: Tuple[str, ...] = ()
    code_edits: Tuple[str, ...] = ()
    changes: bool = False                 # fez algo alem de olhar
    runs: Tuple[Check, ...] = ()          # verificacoes que rodaram ("pytest", "npm test")
    broke: bool = False                   # a saida diz que a verificacao falhou
    single: bool = False                  # uma verificacao so, e nada mais que imprima resultado
    masked: bool = False                  # pipe ou comando depois esconde o codigo de saida dela


def _trechos(comando: str) -> List[Segment]:
    segs = walk(comando)
    if segs is not None:
        return [s for s in segs if s.argv or s.writes]
    # Sintaxe de PowerShell ou aspas sem par: divide no que separa comandos.
    return [Segment(tuple(p.split())) for p in re.split(r"\|\||&&|[;|\n]", comando) if p.split()]


def _verifica(argv: Tuple[str, ...]) -> bool:
    argv = unwrap(argv)
    if len(argv) > 2 and argv[0] in ("uv", "poetry", "pdm", "pipenv", "hatch") and argv[1] == "run":
        argv = argv[2:]
    if argv and program_name(argv[0]) in _REPASSA:
        argv = tuple(a for a in argv[1:] if not a.startswith("-")) or argv
    if not argv or _SO_INFORMA & set(argv[1:]):
        return False
    nome, resto = program_name(argv[0]), list(argv[1:])
    if nome in _TESTADORES or _SCRIPT.search(argv[0].replace("\\", "/")):
        return True
    if _INTERPRETES.match(nome):
        if "-m" in resto[:3]:
            modulo = resto[resto.index("-m") + 1:][:1]
            return bool(modulo) and modulo[0].split(".")[0] in _TESTADORES | {"compileall", "build"}
        if nome == "node" and "--test" in resto:
            return True
        soltos = [a for a in resto if not a.startswith("-")]
        if soltos and _SCRIPT.search(soltos[0].replace("\\", "/")):
            return True
        return len(soltos) > 1 and program_name(soltos[0]) in ("manage.py", "artisan") and soltos[1] in ("test", "check")
    if nome in _GERENTES | _FERRAMENTAS:
        return any(_ALVO.match(a.lstrip(":")) for a in resto if not a.startswith("-"))
    return False


def _checagem(argv: Tuple[str, ...]) -> Check:
    """`program` e o nome curto, sem caminho nem argumento: e o que vai para o aviso de conclusao."""
    argv = unwrap(argv)
    if len(argv) > 2 and argv[0] in ("uv", "poetry", "pdm", "pipenv", "hatch") and argv[1] == "run":
        argv = argv[2:]
    if program_name(argv[0]) in _REPASSA:
        argv = tuple(a for a in argv[1:] if not a.startswith("-")) or argv
    nome, resto = program_name(argv[0]), list(argv[1:])
    if _INTERPRETES.match(nome):
        if "-m" in resto[:3]:
            i = resto.index("-m") + 1
            nome, resto = resto[i].split(".")[0], resto[i + 1:]
        elif nome == "node" and "--test" in resto:
            nome = "node --test"
        else:
            i = next((n for n, a in enumerate(resto) if not a.startswith("-")), -1)
            nome, resto = (program_name(resto[i]), resto[i + 1:]) if i >= 0 else (nome, resto)
    elif nome in _GERENTES | _FERRAMENTAS:
        i = next((n for n, a in enumerate(resto) if _ALVO.match(a.lstrip(":"))), -1)
        nome, resto = f"{nome} {resto[i].lstrip(':')}", resto[:i] + resto[i + 1:]
        resto = [a for a in resto if a != "run"]
    alvos = tuple(a.replace("\\", "/").removeprefix("./") if hasattr(a, "removeprefix") else a.replace("\\", "/")
                  for n, a in enumerate(resto)
                  if not a.startswith("-") and not a.isdigit() and a != "." and (not n or resto[n - 1] not in _VALOR))
    return Check(nome, alvos, any(_FILTRO.match(a) for a in resto), tuple(resto))


def _editados(seg: Segment) -> List[str]:
    args = [a for a in seg.argv[1:] if not a.startswith("-")]
    alvos = [w for w in seg.writes if not w.startswith(("&", "<"))]
    if seg.name in ("sed", "perl") and any(re.match(r"-\w*i", a) or a.startswith("--in-place") for a in seg.argv[1:]):
        alvos += args[1:] or args
    elif seg.name == "tee":
        alvos += args
    elif seg.name in ("cp", "mv") and len(args) > 1:
        alvos.append(args[-1])
    elif seg.name == "git" and args[:1] == ["apply"]:
        alvos.append("patch.py")
    return [a.replace("\\", "/") for a in alvos if CODE.search(a) and not _SCRATCH.search(a.replace("\\", "/"))]


def _so_olha(seg: Segment) -> bool:
    if seg.writes and any(w not in ("/dev/null", "&1", "&2", "NUL") for w in seg.writes):
        return False
    argv = unwrap(seg.argv)
    if not argv:
        return True
    nome = program_name(argv[0])
    if nome == "git":
        op = next((a for a in argv[1:] if not a.startswith("-")), "")
        return op in _GIT_LE
    return nome in _LEITORES or (nome == "sed" and not any(a.startswith("-i") for a in argv[1:]))


def read_shell(comando: str, saida: str = "") -> ShellWork:
    """O que um comando terminado sem erro significa. Registrar fase nunca e trabalho nem prova."""
    comando = str(comando or "")
    todos = _trechos(comando)
    segs = [s for s in todos if not _REGISTRO.search(" ".join(s.argv))]
    if not segs:
        return ShellWork()
    age = [s for s in segs if not _so_olha(s)]
    falhou = _QUEBROU.search(saida) is not None
    checagens = [s for s in segs if _verifica(s.argv)]
    roda = bool(checagens) or (bool(age) and _PASSOU.search(saida) is not None)
    commits = sum(1 for s in segs if program_name((unwrap(s.argv) or ("",))[0]) == "git" and "commit" in s.argv[1:])
    fala = [s for s in segs if s.argv and program_name((unwrap(s.argv) or s.argv)[0]) not in _SO_TEXTO]
    return ShellWork(evidence="\n".join([" ".join(comando.split()) if len(fala) == len(todos) else ""]
                                        + [" ".join(s.argv) for s in fala])[:4000] if fala else "",
                     checks=roda and not falhou, commits=commits,
                     commit_ids=tuple(_COMMIT_FEITO.findall(saida)) if commits else (),
                     code_edits=tuple(e for s in segs for e in _editados(s)), changes=bool(age),
                     runs=tuple(_checagem(s.argv) for s in checagens), broke=falhou,
                     single=len(checagens) == 1 and all(s in checagens or s.piped and _so_olha(s) for s in fala),
                     masked=bool(checagens) and todos[-1] is not checagens[-1])
