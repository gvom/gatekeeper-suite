from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import tunnel as tn  # noqa: E402


def _eff(valores):
    from suite_core import config_registry as reg
    def f(key, *, cwd=""):
        return (str(valores[key]), "settings.json:env") if key in valores else (reg.SETTINGS[key].default, "default")
    return f


class PublicUrlTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-tn-"))

    def test_url_fixa_vence(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_API_URL": "https://api.fixa.test/"})):
            tn.record_public_url("https://abc.trycloudflare.com", self.base)
            self.assertEqual(tn.public_url(self.base), "https://api.fixa.test")

    def test_url_fixa_sem_https_e_ignorada(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_API_URL": "http://x/"})):
            self.assertEqual(tn.public_url(self.base), "")

    def test_url_descoberta(self):
        with mock.patch.object(tn, "_effective", _eff({})):
            tn.record_public_url("https://abc.trycloudflare.com", self.base)
            self.assertEqual(tn.public_url(self.base), "https://abc.trycloudflare.com")
            dados = json.loads((self.base / tn.TUNNEL_FILE).read_text())
            self.assertEqual(dados["url"], "https://abc.trycloudflare.com")

    def test_regex_do_quick_tunnel(self):
        linha = "INF +--------+ https://gentle-otter-12ab.trycloudflare.com |"
        self.assertEqual(tn.QUICK_URL_RE.search(linha).group(0), "https://gentle-otter-12ab.trycloudflare.com")


class EnsureTunnelTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-tn2-"))

    def test_none_e_external(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "none"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "external")

    def test_cloudflared_sobe_quando_nao_ha_pid_vivo(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: 4242)
        self.assertEqual((r["ok"], r["code"]), (True, "spawned"))
        self.assertEqual(json.loads((self.base / tn.TUNNEL_FILE).read_text())["pid"], 4242)

    def test_cloudflared_com_pid_vivo_e_running(self):
        import os
        (self.base / tn.TUNNEL_FILE).write_text(json.dumps({"pid": os.getpid(), "url": ""}))
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: self.fail("nao devia subir"))
        self.assertEqual(r["code"], "running")

    def test_start_falha(self):
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: None)
        self.assertEqual(r["code"], "spawn_failed")

    def test_partida_libera_a_lease_pra_proxima_chamada(self):
        import os
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: os.getpid())
        self.assertEqual(r["code"], "spawned")
        self.assertFalse((self.base / f"{tn.START_LEASE}.lock").exists(),
                         "lease deveria ter sido liberada apos a partida")

    def test_lease_ocupada_e_sem_tunel_vivo_da_start_lease_busy(self):
        """Achado ao vivo (Rodada 5): sem esta trava, duas chamadas quase simultaneas liam o
        mesmo pid morto e cada uma subia a sua propria copia de cloudflared -- 27 medidos."""
        import json
        import os
        caminho_lock = self.base / f"{tn.START_LEASE}.lock"
        caminho_lock.write_text(json.dumps({"pid": os.getpid(), "createdAt": 1000.0}),
                                encoding="utf-8")
        relogio = {"t": 1000.0}
        def clock(): return relogio["t"]
        def sleep(s): relogio["t"] += s
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1,
                                 starter=lambda: self.fail("nao devia subir -- lease ocupada"),
                                 clock=clock, sleep=sleep)
        self.assertEqual(r["code"], "start_lease_busy")

    def test_lease_ocupada_mas_concorrente_ja_subiu_e_running(self):
        """Enquanto esperava a lease, outro processo (o dono real dela) ja terminou de subir --
        double-check depois do timeout evita subir uma copia extra."""
        import json
        import os
        caminho_lock = self.base / f"{tn.START_LEASE}.lock"
        caminho_lock.write_text(json.dumps({"pid": os.getpid(), "createdAt": 1000.0}),
                                encoding="utf-8")
        (self.base / tn.TUNNEL_FILE).write_text(json.dumps({"pid": os.getpid(), "url": ""}),
                                                encoding="utf-8")
        relogio = {"t": 1000.0}
        def clock(): return relogio["t"]
        def sleep(s): relogio["t"] += s
        with mock.patch.object(tn, "_effective", _eff({"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"})):
            r = tn.ensure_tunnel(self.base, port=1,
                                 starter=lambda: self.fail("nao devia subir -- concorrente ja subiu"),
                                 clock=clock, sleep=sleep)
        self.assertEqual(r["code"], "running")


if __name__ == "__main__":
    unittest.main(verbosity=2)
