"""Schema do banco de revisão: migrações transacionais, idempotentes e verificadas.

Duas propriedades deliberadas.

**Recusar é melhor que tolerar.** Um banco meio migrado responderia "não existe aprovação para
este hash" por tabela ausente, e o gate leria isso como estado legítimo — liberando ou bloqueando
por motivo errado. `verify()` transforma schema incompleto em erro visível.

**O plano não cabe aqui.** Não existe coluna para o texto do plano em nenhuma tabela, e um teste
percorre o schema para garantir isso. §21 pede que o plano completo não seja registrado; fazer
disso propriedade do schema é mais forte que confiar em quem escreve o INSERT.

O DDL do SQLite é transacional, então uma migração que falha não deixa versão avançada: o
`ROLLBACK` desfaz tabela e carimbo juntos.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Dict, Tuple

LATEST_VERSION = 1

REQUIRED_TABLES: Tuple[str, ...] = (
    "schema_version", "review_cycle", "plan_revision", "approval", "user_choice",
)

# As demais tabelas de §22 (`review_job`, `review_attempt`, `review_finding`, `arbitration`,
# `user_intent`, `service_lease`) chegam junto com as features que as escrevem, nos degraus
# seguintes. Criá-las agora seria schema morto e daria a impressão de recurso pronto.
MIGRATIONS: Dict[int, Tuple[str, ...]] = {
    1: (
        """CREATE TABLE IF NOT EXISTS schema_version (
               version    INTEGER NOT NULL,
               applied_at TEXT    NOT NULL
           )""",
        # `round` pertence ao CICLO, nunca ao hash: §7 é explícita, e um contador por hash
        # reiniciaria a cada correção do plano, tornando o teto de rodadas inalcançável.
        """CREATE TABLE IF NOT EXISTS review_cycle (
               cycle_id   TEXT    PRIMARY KEY,
               session_id TEXT    NOT NULL,
               prompt_id  TEXT    NOT NULL,
               cwd        TEXT    NOT NULL DEFAULT '',
               state      TEXT    NOT NULL,
               round      INTEGER NOT NULL DEFAULT 0,
               created_at TEXT    NOT NULL,
               updated_at TEXT    NOT NULL,
               UNIQUE (session_id, prompt_id)
           )""",
        """CREATE TABLE IF NOT EXISTS plan_revision (
               cycle_id       TEXT    NOT NULL REFERENCES review_cycle(cycle_id),
               revision_hash  TEXT    NOT NULL,
               round          INTEGER NOT NULL,
               plan_chars     INTEGER NOT NULL,
               plan_file_path TEXT    NOT NULL DEFAULT '',
               created_at     TEXT    NOT NULL,
               PRIMARY KEY (cycle_id, revision_hash)
           )""",
        # Uma aprovação por revisão, e a chave é o par: é isto que faz uma aprovação valer para um
        # texto e não para uma intenção.
        """CREATE TABLE IF NOT EXISTS approval (
               cycle_id      TEXT NOT NULL,
               revision_hash TEXT NOT NULL,
               kind          TEXT NOT NULL,
               actor         TEXT NOT NULL DEFAULT '',
               created_at    TEXT NOT NULL,
               PRIMARY KEY (cycle_id, revision_hash)
           )""",
        # Histórico das suas escolhas, incluindo as negativas. Sem tabela própria, uma recusa
        # ficaria só no estado atual e um reenvio a apagaria.
        """CREATE TABLE IF NOT EXISTS user_choice (
               id            INTEGER PRIMARY KEY AUTOINCREMENT,
               cycle_id      TEXT NOT NULL,
               revision_hash TEXT NOT NULL,
               choice        TEXT NOT NULL,
               feedback      TEXT NOT NULL DEFAULT '',
               actor         TEXT NOT NULL DEFAULT '',
               created_at    TEXT NOT NULL
           )""",
        "CREATE INDEX IF NOT EXISTS idx_cycle_session ON review_cycle (session_id, prompt_id)",
        "CREATE INDEX IF NOT EXISTS idx_choice_cycle ON user_choice (cycle_id, revision_hash)",
    ),
}


class SchemaError(RuntimeError):
    """Schema ausente, incompleto ou de uma versão que esta build não conhece."""


def current_version(conexao: sqlite3.Connection) -> int:
    try:
        linha = conexao.execute("SELECT MAX(version) FROM schema_version").fetchone()
    except sqlite3.Error:
        return 0
    return int(linha[0]) if linha and linha[0] is not None else 0


def migrate(conexao: sqlite3.Connection) -> int:
    """Aplica o que falta e devolve a versão final. Idempotente."""
    conexao.execute("PRAGMA journal_mode=WAL")
    conexao.execute("PRAGMA foreign_keys=ON")
    versao = current_version(conexao)
    if versao > LATEST_VERSION:
        # Banco escrito por uma build mais nova. Seguir seria adivinhar o formato dela.
        raise SchemaError(
            f"banco na versao {versao}, esta build conhece ate {LATEST_VERSION}")
    for alvo in sorted(MIGRATIONS):
        if alvo <= versao:
            continue
        try:
            conexao.execute("BEGIN")
            for comando in MIGRATIONS[alvo]:
                conexao.execute(comando)
            conexao.execute("INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                            (alvo, time.strftime("%Y-%m-%dT%H:%M:%S%z")))
            conexao.execute("COMMIT")
        except Exception:
            # DDL do SQLite é transacional: tabela e carimbo voltam juntos, então a próxima
            # abertura tenta de novo do mesmo ponto em vez de herdar meia migração.
            try:
                conexao.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        versao = alvo
    verify(conexao)
    return versao


def verify(conexao: sqlite3.Connection) -> None:
    """Confere que o schema está inteiro. Levanta `SchemaError` quando não está."""
    presentes = {linha[0] for linha in conexao.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    faltando = [t for t in REQUIRED_TABLES if t not in presentes]
    if faltando:
        raise SchemaError("schema incompleto, tabelas ausentes: " + ", ".join(faltando))
    versao = current_version(conexao)
    if versao != LATEST_VERSION:
        raise SchemaError(f"schema na versao {versao}, esperada {LATEST_VERSION}")
