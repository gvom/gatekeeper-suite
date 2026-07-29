"""Migrações: transacionais, idempotentes, e recusa de abrir schema pela metade.

O motivo de recusar em vez de seguir: um banco meio migrado responderia "não há aprovação para
este hash" por tabela ausente, e o gate leria isso como estado legítimo. Falha de migração tem de
ser falha visível, não resposta vazia.
"""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import migrations as mg  # noqa: E402


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-mig-"))
        self.db = self.tmp / "plan_review.db"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _conectar(self):
        return sqlite3.connect(self.db)

    def test_a_fresh_database_reaches_the_latest_version(self):
        with self._conectar() as conexao:
            self.assertEqual(mg.migrate(conexao), mg.LATEST_VERSION)
            self.assertEqual(mg.current_version(conexao), mg.LATEST_VERSION)

    def test_migrating_twice_changes_nothing(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            self.assertEqual(mg.migrate(conexao), mg.LATEST_VERSION)

    def test_every_declared_table_exists_after_migrating(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            presentes = {linha[0] for linha in conexao.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for tabela in mg.REQUIRED_TABLES:
                self.assertIn(tabela, presentes)

    def test_wal_is_enabled(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            modo = conexao.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(modo).lower(), "wal")

    def test_a_missing_table_is_refused_instead_of_tolerated(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            conexao.execute("DROP TABLE approval")
            conexao.commit()
            with self.assertRaises(mg.SchemaError):
                mg.verify(conexao)

    def test_a_version_from_the_future_is_refused(self):
        # Banco escrito por uma build mais nova: seguir seria adivinhar o formato dela.
        with self._conectar() as conexao:
            mg.migrate(conexao)
            conexao.execute("UPDATE schema_version SET version = ?", (mg.LATEST_VERSION + 5,))
            conexao.commit()
            with self.assertRaises(mg.SchemaError):
                mg.migrate(conexao)

    def test_a_failing_migration_leaves_the_version_untouched(self):
        original = dict(mg.MIGRATIONS)
        try:
            mg.MIGRATIONS[mg.LATEST_VERSION + 1] = ("CREATE TABLE isto nao e sql valido",)
            with self._conectar() as conexao:
                with self.assertRaises(Exception):
                    mg.migrate(conexao)
                self.assertEqual(mg.current_version(conexao), mg.LATEST_VERSION)
        finally:
            mg.MIGRATIONS.clear()
            mg.MIGRATIONS.update(original)

    def test_the_unique_constraints_are_real(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            conexao.execute(
                "INSERT INTO review_cycle (cycle_id, session_id, prompt_id, cwd, state, round,"
                " created_at, updated_at) VALUES ('c1','s1','p1','/x','IDLE',0,'t','t')")
            with self.assertRaises(sqlite3.IntegrityError):
                # Mesma sessao e mesmo prompt: e o MESMO ciclo, com outro id.
                conexao.execute(
                    "INSERT INTO review_cycle (cycle_id, session_id, prompt_id, cwd, state,"
                    " round, created_at, updated_at)"
                    " VALUES ('c2','s1','p1','/x','IDLE',0,'t','t')")

    def test_a_revision_is_unique_per_cycle(self):
        with self._conectar() as conexao:
            mg.migrate(conexao)
            conexao.execute(
                "INSERT INTO review_cycle (cycle_id, session_id, prompt_id, cwd, state, round,"
                " created_at, updated_at) VALUES ('c1','s1','p1','/x','IDLE',0,'t','t')")
            conexao.execute(
                "INSERT INTO plan_revision (cycle_id, revision_hash, round, plan_chars,"
                " plan_file_path, created_at) VALUES ('c1','h1',1,10,'/p','t')")
            with self.assertRaises(sqlite3.IntegrityError):
                conexao.execute(
                    "INSERT INTO plan_revision (cycle_id, revision_hash, round, plan_chars,"
                    " plan_file_path, created_at) VALUES ('c1','h1',2,10,'/p','t')")

    def test_the_schema_never_holds_the_plan_text(self):
        # §21: o plano completo nao e registrado. Aqui isso e propriedade do schema, nao
        # disciplina de quem escreve — nao existe coluna onde ele caiba.
        with self._conectar() as conexao:
            mg.migrate(conexao)
            for tabela in mg.REQUIRED_TABLES:
                colunas = {linha[1] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}
                for proibida in ("plan", "plan_text", "content", "transcript"):
                    self.assertNotIn(proibida, colunas, f"{tabela}.{proibida}")


if __name__ == "__main__":
    unittest.main()
