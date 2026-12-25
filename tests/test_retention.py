"""Backups de instalação, logs e telemetria têm limite (auditoria 2026-12-25, A2)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import support, telemetry  # noqa: E402
from suite_core.miniapp.telemetry_window import TelemetryWindow  # noqa: E402
from suite_core.transaction import (InstallationTransaction, latest_committed_transaction,  # noqa: E402
                                    prune_transactions, rollback_transaction)


class _Pasta(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.base = Path(pasta.name)


class BackupsDeInstalacao(_Pasta):
    def _instala(self, texto):
        alvo = self.base / "alvo.txt"
        with InstallationTransaction(self.base / "tx") as tx:
            # O id tem precisão de segundo: um prefixo crescente mantém a ordem no teste.
            novo = tx.directory.with_name(f"2026010{texto}T000000Z-x")
            tx.directory.rename(novo)
            tx.directory, tx.backup_dir, tx.journal_path = novo, novo / "backup", novo / "journal.json"
            fonte = self.base / "fonte.txt"
            fonte.write_text(texto, encoding="utf-8")
            tx.copy_file(fonte, alvo)
        return alvo

    def test_ficam_os_mais_novos_e_o_rollback_funciona(self):
        for n in range(1, 9):
            alvo = self._instala(str(n))
        self.assertEqual(prune_transactions(self.base / "tx", keep=5), 3)
        restantes = sorted(d.name[7] for d in (self.base / "tx").iterdir())
        self.assertEqual(restantes, ["4", "5", "6", "7", "8"])
        self.assertTrue(rollback_transaction(latest_committed_transaction(self.base / "tx")))
        self.assertEqual(alvo.read_text(encoding="utf-8"), "7")

    def test_inacabada_recente_e_pasta_estranha_ficam(self):
        raiz = self.base / "tx"
        for nome, estado, idade in (("a", "pending", 0), ("b", "pending", 8 * 86400), ("c", "rolled_back", 0)):
            (raiz / nome).mkdir(parents=True)
            diario = raiz / nome / "journal.json"
            diario.write_text(json.dumps({"status": estado}), encoding="utf-8")
            os.utime(diario, (time.time() - idade,) * 2)
        (raiz / "minhas-coisas").mkdir()
        prune_transactions(raiz)
        self.assertEqual(sorted(d.name for d in raiz.iterdir()), ["a", "minhas-coisas"])

    def test_sem_pasta_nao_falha(self):
        self.assertEqual(prune_transactions(self.base / "nada"), 0)


class LogsComLimite(_Pasta):
    def test_o_log_gira_e_guarda_dois(self):
        log = self.base / "broker.log"
        for n in range(200):
            support.append_log(log, f"linha {n:04d}\n", max_bytes=200)
        self.assertLess(log.stat().st_size, 400)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["broker.log", "broker.log.1", "broker.log.2"])
        self.assertIn("linha 0199", log.read_text(encoding="utf-8"))

    def test_caminho_impossivel_nao_derruba_quem_registra(self):
        support.append_log(self.base / "nao" / "existe.log", "x\n")


class TelemetriaComLimite(_Pasta):
    def setUp(self):
        super().setUp()
        self.arq = self.base / "telemetry.jsonl"

    def _decisoes(self, quantas):
        for _ in range(quantas):
            telemetry.record_event("gatekeeper_decision", {"decision": "allow"}, path=self.arq)

    def test_evento_raro_e_achado_atras_de_milhares(self):
        telemetry.record_event("completion_verified", {"state": "COMPLETED"}, path=self.arq)
        self._decisoes(1200)
        achado = telemetry.last_event("completion_verified", path=self.arq)
        self.assertEqual(achado["properties"]["state"], "COMPLETED")
        self.assertIsNone(telemetry.last_event("nunca", path=self.arq))

    def test_gira_uma_vez_e_a_leitura_junta_os_dois(self):
        with mock.patch.object(telemetry, "MAX_BYTES", 2000):
            self._decisoes(25)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["telemetry.jsonl", "telemetry.jsonl.1"])
        no_atual = len(self.arq.read_text(encoding="utf-8").splitlines())
        self.assertGreater(len(telemetry.read_events(path=self.arq)), no_atual)
        self.assertEqual(len(telemetry.read_events(limit=3, path=self.arq)), 3)
        tempos = [e["timestamp"] for e in telemetry.read_events(path=self.arq)]
        self.assertEqual(tempos, sorted(tempos))

    def test_a_janela_do_dia_soma_o_arquivo_girado(self):
        self._decisoes(4)
        os.replace(self.arq, telemetry.rotated_path(self.arq))
        self._decisoes(3)
        janela = TelemetryWindow(self.arq)
        for _ in range(2):
            retrato = janela.snapshot(time.time())
            self.assertEqual(sum(h["allow"] for h in retrato["hours"]), 7)


if __name__ == "__main__":
    unittest.main()
