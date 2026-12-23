from __future__ import annotations

import json
import os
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


class TunelZumbiTests(unittest.TestCase):
    """Achado ao vivo (2026-09-29): cloudflared vivo + API local 200, mas o hostname do quick
    tunnel ja em NXDOMAIN depois de hibernacoes. So 'pid vivo' mantinha a Mini App presa em
    'Backend indisponivel' por dias."""

    URL = "https://velho-host.trycloudflare.com"

    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-tn3-"))
        self.pid = os.getpid()  # "vivo"; o killer e falso, nada e morto de verdade
        self.mortos = []
        self.subidos = []
        self.relogio = {"t": 10_000.0}

    def _estado(self, **extra):
        dados = {"pid": self.pid, "url": self.URL, "ts": 9_000.0}
        dados.update(extra)
        (self.base / tn.TUNNEL_FILE).write_text(json.dumps(dados), encoding="utf-8")

    def _rodar(self, prober, env=None):
        valores = {"GATEKEEPER_MINIAPP_TUNNEL": "cloudflared"}
        valores.update(env or {})
        with mock.patch.object(tn, "_effective", _eff(valores)):
            return tn.ensure_tunnel(self.base, port=1,
                                    starter=lambda: (self.subidos.append(1), 7777)[1],
                                    clock=lambda: self.relogio["t"], sleep=lambda s: None,
                                    prober=prober, killer=self.mortos.append)

    def _dados(self):
        return json.loads((self.base / tn.TUNNEL_FILE).read_text())

    def test_url_publica_ok_segue_running(self):
        self._estado()
        r = self._rodar(lambda url: True)
        self.assertEqual(r["code"], "running")
        self.assertEqual((self.mortos, self.subidos), ([], []))

    def test_uma_falha_ainda_nao_recria(self):
        self._estado()
        r = self._rodar(lambda url: False)
        self.assertEqual(r["code"], "running")
        self.assertEqual(self._dados()["probe_fails"], 1)
        self.assertEqual(self.mortos, [])

    def test_duas_falhas_seguidas_recriam_o_tunel(self):
        self._estado()
        self._rodar(lambda url: False)
        self.relogio["t"] += tn.PROBE_INTERVAL_S + 1
        r = self._rodar(lambda url: False)
        self.assertEqual(r["code"], "respawned")
        self.assertEqual(self.mortos, [self.pid])
        self.assertEqual(self.subidos, [1])
        dados = self._dados()
        self.assertEqual((dados["pid"], dados["url"]), (7777, ""))

    def test_reciclagens_seguidas_sem_sucesso_espacam(self):
        """GATE-20261222-01: com a Cloudflare sem publicar o DNS do quick tunnel, o daemon matava
        o tunel a cada ~2,5 min sem parar (79 vezes em 15/12), e trocava o Menu Button junto."""
        self._estado()
        reciclagens = 0
        for _ in range(60):  # 1h de sondas falhando
            self.relogio["t"] += tn.PROBE_INTERVAL_S + 1
            r = self._rodar(lambda url: False)
            if r["code"] == "respawned":
                reciclagens += 1
                self._estado(**{k: v for k, v in self._dados().items() if k not in ("pid", "url")})
        self.assertGreaterEqual(reciclagens, 3)
        self.assertLessEqual(reciclagens, 6)

    def test_sucesso_zera_o_recuo_das_reciclagens(self):
        self._estado(recycles=5, recycled_ts=self.relogio["t"] - 200)
        self._rodar(lambda url: True)
        self.assertEqual(self._dados()["recycles"], 0)

    def test_tunel_morto_sozinho_nao_deixa_a_url_velha(self):
        # A URL do tunel anterior impedia ler a nova do log; com o recuo, ficava presa ate 30 min.
        self._estado(pid=0, probe_ts=9_990.0, probe_fails=1, recycles=2, recycled_ts=9_990.0)
        self.assertEqual(self._rodar(lambda url: False)["code"], "spawned")
        dados = self._dados()
        self.assertEqual((dados["url"], dados["probe_ts"], dados["probe_fails"], dados["recycles"]),
                         ("", 0.0, 0, 2))

    def test_vivo_sem_url_respeita_o_recuo(self):
        t = self.relogio["t"]
        self._estado(url="", ts=t - tn.URL_ANNOUNCE_GRACE_S - 5, recycles=3, recycled_ts=t - 130)
        self.assertEqual(self._rodar(lambda url: False)["code"], "running")

    def test_sonda_respeita_o_intervalo(self):
        self._estado()
        chamadas = []
        self._rodar(lambda url: (chamadas.append(url), True)[1])
        self.relogio["t"] += 5
        self._rodar(lambda url: (chamadas.append(url), True)[1])
        self.assertEqual(len(chamadas), 1)

    def test_salto_de_relogio_da_hibernacao_recria_na_primeira_falha(self):
        self._estado(probe_ts=self.relogio["t"] - (tn.SUSPEND_GAP_S + 60), probe_fails=0)
        r = self._rodar(lambda url: False)
        self.assertEqual(r["code"], "respawned")
        self.assertIn("suspensão", r["reason"])

    def test_sucesso_zera_o_contador(self):
        self._estado(probe_ts=self.relogio["t"] - tn.PROBE_INTERVAL_S - 1, probe_fails=1)
        self._rodar(lambda url: True)
        self.assertEqual(self._dados()["probe_fails"], 0)

    def test_url_fixa_nao_e_sondada(self):
        self._estado()
        r = self._rodar(lambda url: self.fail("hostname fixo nao deve ser sondado"),
                        env={"GATEKEEPER_MINIAPP_API_URL": "https://api.fixa.test"})
        self.assertEqual(r["code"], "running")

    def test_vivo_sem_url_depois_da_carencia_recria(self):
        self._estado(url="", ts=self.relogio["t"] - tn.URL_ANNOUNCE_GRACE_S - 5)
        r = self._rodar(lambda url: self.fail("sem url nao ha o que sondar"))
        self.assertEqual(r["code"], "respawned")

    def test_vivo_sem_url_dentro_da_carencia_espera(self):
        self._estado(url="", ts=self.relogio["t"] - 10)
        r = self._rodar(lambda url: self.fail("sem url nao ha o que sondar"))
        self.assertEqual(r["code"], "running")

    def test_url_vem_do_log_do_cloudflared_sem_depender_de_quem_subiu(self):
        """Achado ao vivo: a URL vinha de uma thread do processo que subiu o tunel; quando ele
        saiu, a URL nunca foi gravada. Agora vem do --logfile, lido por qualquer processo."""
        self._estado(url="", ts=self.relogio["t"] - 10)
        (self.base / tn.CLOUDFLARED_LOG).write_text(
            "INF |  https://novo-host-12ab.trycloudflare.com  |\n", encoding="utf-8")
        with mock.patch.object(tn, "_effective", _eff({})):
            self.assertEqual(tn.public_url(self.base), "https://novo-host-12ab.trycloudflare.com")
        self.assertEqual(self._dados()["url"], "https://novo-host-12ab.trycloudflare.com")

    def test_sem_url_no_log_descoberta_vazia(self):
        (self.base / tn.CLOUDFLARED_LOG).write_text("INF Starting tunnel\n", encoding="utf-8")
        self.assertEqual(tn.discover_url(self.base), "")

    def test_url_descoberta_no_log_evita_recriar_depois_da_carencia(self):
        self._estado(url="", ts=self.relogio["t"] - tn.URL_ANNOUNCE_GRACE_S - 5)
        (self.base / tn.CLOUDFLARED_LOG).write_text(
            "INF |  https://novo-host-12ab.trycloudflare.com  |\n", encoding="utf-8")
        r = self._rodar(lambda url: True)
        self.assertEqual(r["code"], "running")
        self.assertEqual(self.mortos, [])

    def test_partida_limpa_o_log_e_usa_logfile(self):
        (self.base / tn.CLOUDFLARED_LOG).write_text(
            "INF https://antigo-host.trycloudflare.com\n", encoding="utf-8")
        visto = {}
        class _P:
            pid = 4321
        def _popen(cmd, **kw):
            visto["cmd"] = cmd
            return _P()
        with mock.patch.object(tn.subprocess, "Popen", _popen):
            self.assertEqual(tn.start_cloudflared(5555, self.base), 4321)
        self.assertIn("--logfile", visto["cmd"])
        self.assertEqual((self.base / tn.CLOUDFLARED_LOG).read_text(encoding="utf-8"), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
