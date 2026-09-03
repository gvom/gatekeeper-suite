"""Probe de disponibilidade da Mini App: arquivo de heartbeat, sem rede (Arco C, Fase 7)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import health_probe as hp  # noqa: E402

NOW = 1_800_000_000.0


class WriteReadTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-probe-"))

    def test_write_grava_ts_url_e_pid(self):
        hp.write_status(self.base, public_url="https://api.exemplo.test", clock=lambda: NOW)
        dados = json.loads((self.base / hp.STATUS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(dados, {"ts": NOW, "public_url": "https://api.exemplo.test", "pid": os.getpid()})

    def test_read_ausente_e_vazio(self):
        self.assertEqual(hp.read_status(self.base), {})

    def test_read_ilegivel_e_vazio(self):
        (self.base / hp.STATUS_FILE).write_text("{nao e json", encoding="utf-8")
        self.assertEqual(hp.read_status(self.base), {})


class IsAvailableTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-probe2-"))

    def _grava(self, **campos):
        dados = {"ts": NOW, "public_url": "https://api.exemplo.test", "pid": os.getpid()}
        dados.update(campos)
        (self.base / hp.STATUS_FILE).write_text(json.dumps(dados), encoding="utf-8")

    def test_fresco_com_url_https_e_pid_vivo(self):
        self._grava()
        self.assertTrue(hp.is_available(self.base, clock=lambda: NOW + 10))

    def test_sem_arquivo(self):
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_velho_alem_do_ttl(self):
        self._grava()
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW + hp.TTL_S + 1))

    def test_no_limite_do_ttl_ainda_vale(self):
        self._grava()
        self.assertTrue(hp.is_available(self.base, clock=lambda: NOW + hp.TTL_S - 1))

    def test_ts_no_futuro_nao_vale(self):
        # Relogio andou para tras (ou arquivo forjado): idade negativa e suspeita, nao "fresco".
        self._grava(ts=NOW + 3600)
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_url_vazia_ou_http(self):
        for url in ("", "http://x.y"):
            self._grava(public_url=url)
            self.assertFalse(hp.is_available(self.base, clock=lambda: NOW), url)

    def test_pid_morto(self):
        self._grava(pid=9_999_999)
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_ilegivel(self):
        (self.base / hp.STATUS_FILE).write_text("[]", encoding="utf-8")
        self.assertFalse(hp.is_available(self.base, clock=lambda: NOW))

    def test_nunca_levanta(self):
        # base_dir inexistente: devolve False em vez de OSError.
        self.assertFalse(hp.is_available(self.base / "nao" / "existe", clock=lambda: NOW))


if __name__ == "__main__":
    unittest.main(verbosity=2)
