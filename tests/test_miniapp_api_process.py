"""Ciclo de vida do processo da API da Mini App — sem processo real, com starter/prober fakes."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import api_process as ap  # noqa: E402
from suite_core.miniapp import api_server as srv  # noqa: E402


class Relogio:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s


class EnsureTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-proc-"))
        self.rel = Relogio()
        self.ligada = mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True)
        self.ligada.start()

    def tearDown(self):
        self.ligada.stop()

    def _anunciar(self, pid, port=47831):
        (self.base / srv.PORT_FILE).write_text(json.dumps({"port": port, "pid": pid, "protocol_version": 1}))

    def test_desligada_nao_faz_nada(self):
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            r = ap.ensure_miniapp(self.base, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "disabled")
        self.assertFalse(r["ok"])

    def test_saudavel_e_adotado(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: True, starter=lambda: self.fail("nao devia subir"),
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual((r["ok"], r["code"]), (True, "adopted"))

    def test_sobe_e_fica_saudavel(self):
        estado = {"n": 0}
        def prober():
            estado["n"] += 1
            return estado["n"] > 2
        r = ap.ensure_miniapp(self.base, prober=prober, starter=lambda: 4242,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual((r["ok"], r["code"]), (True, "spawned"))
        self.assertIn("4242", r["reason"])

    def test_start_falha(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: False, starter=lambda: None,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawn_failed")

    def test_sobe_mas_nao_responde_no_prazo(self):
        r = ap.ensure_miniapp(self.base, prober=lambda: False, starter=lambda: 1,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawn_unhealthy")

    def test_anunciado_vivo_sem_health_nao_sobe_outro(self):
        self._anunciar(os.getpid())
        r = ap.ensure_miniapp(self.base, prober=lambda: False,
                              starter=lambda: self.fail("nao devia subir com pid vivo anunciado"),
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "announced_unhealthy")

    def test_anunciado_morto_e_limpo_e_sobe(self):
        self._anunciar(999_999_9)
        chamado = {"ok": False}
        def starter():
            chamado["ok"] = True
            return 7
        r = ap.ensure_miniapp(self.base, prober=lambda: chamado["ok"], starter=starter,
                              clock=self.rel, sleep=self.rel.sleep)
        self.assertEqual(r["code"], "spawned")


class StatusTests(unittest.TestCase):
    def test_status_sem_anuncio(self):
        base = Path(tempfile.mkdtemp())
        s = ap.miniapp_status(base, prober=lambda: False)
        self.assertEqual(s, {"announced": False, "pid": None, "pid_alive": False,
                             "healthy": False, "port": None})

    def test_status_com_anuncio_vivo(self):
        base = Path(tempfile.mkdtemp())
        (base / srv.PORT_FILE).write_text(json.dumps({"port": 1, "pid": os.getpid(), "protocol_version": 1}))
        s = ap.miniapp_status(base, prober=lambda: True)
        self.assertEqual((s["announced"], s["pid_alive"], s["healthy"], s["port"]), (True, True, True, 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
