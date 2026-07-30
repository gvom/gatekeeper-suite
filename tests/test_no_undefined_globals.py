"""Nenhuma função lê um nome global que não existe.

Existe por causa de um defeito real: `main()` do guardião lia `cwd` como global, nenhum global com
esse nome existia, e **toda** decisão `ask`/`deny` levantava `NameError`. O hook saía 1 sem output — e
hook que quebra faz o Claude Code LIBERAR a ferramenta. `rm -rf /` passava pelo guardião, e nada
chegava ao `remote_ask`, que era a causa dominante de "o Telegram não recebe nada".

O que torna essa classe de bug perigosa aqui é o caminho: o nome só é resolvido quando a linha
executa, a linha só executa numa decisão `ask`/`deny`, e o traceback vai para o stderr — não para o
log da suíte. Então o guardião podia estar morto por meses sem nenhum sinal no arquivo que a gente
lê para saber se ele está vivo.

`symtable` responde isso sem executar nada: o compilador já classificou cada nome como local,
global-explícito ou global-implícito, e global-implícito que não existe no módulo nem em `builtins` é
exatamente o defeito.
"""
from __future__ import annotations

import builtins
import symtable
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent

# Nomes que existem em tempo de execução sem estar no módulo: injetados por ferramenta, por
# `exec`/`globals()`, ou por convenção do interpretador.
TOLERADOS = frozenset({"__file__", "__name__", "__doc__", "__package__", "__spec__",
                       "__builtins__", "__loader__", "reveal_type"})


def _arquivos() -> list[Path]:
    alvos: list[Path] = []
    for pasta in ("gatekeeper", "governor", "suite_core", "plan_review", "scripts"):
        alvos.extend(sorted((RAIZ / pasta).rglob("*.py")))
    alvos.extend(sorted(RAIZ.glob("*.py")))
    # Testes ficam fora: fixture e monkeypatch legitimamente mexem em escopo.
    return [a for a in alvos if "test" not in a.name and "/tests/" not in a.as_posix()]


def _nomes_do_modulo(tabela: symtable.SymbolTable) -> set[str]:
    """Tudo que existe no escopo do módulo, incluindo o que só é criado por `global x` num função."""
    nomes = {s.get_name() for s in tabela.get_symbols()
             if s.is_assigned() or s.is_imported() or s.is_parameter()}

    def varrer(t: symtable.SymbolTable) -> None:
        for filho in t.get_children():
            for s in filho.get_symbols():
                # `global x` seguido de atribuição cria o nome no módulo, mesmo que nenhuma linha
                # de topo o atribua.
                if s.is_global() and s.is_assigned():
                    nomes.add(s.get_name())
            varrer(filho)

    varrer(tabela)
    return nomes


def _pendentes(caminho: Path) -> list[tuple[str, str]]:
    fonte = caminho.read_text(encoding="utf-8", errors="replace")
    tabela = symtable.symtable(fonte, str(caminho), "exec")
    do_modulo = _nomes_do_modulo(tabela)
    achados: list[tuple[str, str]] = []

    def varrer(t: symtable.SymbolTable, trilha: str) -> None:
        for filho in t.get_children():
            nome_escopo = f"{trilha}.{filho.get_name()}" if trilha else filho.get_name()
            if filho.get_type() == "function":
                for s in filho.get_symbols():
                    nome = s.get_name()
                    if not s.is_global() or s.is_assigned() or s.is_imported():
                        continue
                    if nome in do_modulo or nome in TOLERADOS or hasattr(builtins, nome):
                        continue
                    achados.append((nome_escopo, nome))
            varrer(filho, nome_escopo)

    varrer(tabela, "")
    return achados


@pytest.mark.parametrize("caminho", _arquivos(), ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_sem_global_inexistente(caminho: Path) -> None:
    pendentes = _pendentes(caminho)
    assert not pendentes, "nome global inexistente: " + ", ".join(
        f"{escopo} le '{nome}'" for escopo, nome in pendentes)
