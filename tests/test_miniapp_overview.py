"""Rota `overview` (tela Status): leitura incremental da telemetria e nenhum zero inventado."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import overview  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402
from suite_core.miniapp.telemetry_window import TelemetryWindow  # noqa: E402

V = VerifiedInitData(user_id=1, auth_date=1)
AGORA = datetime(2027, 1, 10, 15, 30, tzinfo=timezone.utc)
TS = AGORA.timestamp()


def linha(h_atras=0.0, decision="allow", backend=None, latency=None, event="gatekeeper_decision"):
    props = {"decision": decision, "event": "PreToolUse", "backend": backend, "latencyMs": latency}
    return json.dumps({"timestamp": (AGORA - timedelta(hours=h_atras)).isoformat(), "event": event,
                       "properties": props}, separators=(",", ":")) + "\n"


class TelemetryWindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tele-"))
        self.arq = self.tmp / "telemetry.jsonl"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def total(self, foto):
        return {k: sum(h[k] for h in foto["hours"]) for k in ("allow", "deny", "ask")}

    def test_sem_arquivo_e_none_nunca_zero(self):
        self.assertIsNone(TelemetryWindow(self.arq).snapshot(TS))

    def test_conta_por_hora_e_deixa_de_fora_o_que_passou_de_24h(self):
        self.arq.write_text(linha(30) + linha(3, "deny") + linha(0.1) + linha(0.1, "ask")
                            + linha(0.1, "allow", event="outra_coisa"), encoding="utf-8")
        foto = TelemetryWindow(self.arq).snapshot(TS)
        self.assertEqual(len(foto["hours"]), 24)
        self.assertEqual(self.total(foto), {"allow": 1, "deny": 1, "ask": 1})
        self.assertEqual((foto["hours"][-1]["allow"], foto["hours"][-4]["deny"]), (1, 1))
        self.assertTrue(foto["complete"])

    def test_linha_corrompida_e_pulada_e_contada(self):
        self.arq.write_bytes(linha(1).encode() + b'{"timestamp": "20\xff\n[1]\n{"event": 3}\n' + linha(0).encode())
        foto = TelemetryWindow(self.arq).snapshot(TS)
        self.assertEqual(self.total(foto)["allow"], 2)
        self.assertEqual(foto["corrupt"], 3)

    def test_le_so_o_trecho_novo(self):
        self.arq.write_text(linha(1) * 2000, encoding="utf-8")
        j = TelemetryWindow(self.arq)
        j.snapshot(TS)
        antes = j.bytes_read
        j.snapshot(TS)
        self.assertEqual(j.bytes_read, antes, "sem novidade nao le nada")
        with open(self.arq, "a", encoding="utf-8") as f:
            f.write(linha(0, "deny") + '{"timestamp": "incompl')
        foto = j.snapshot(TS)
        self.assertEqual(self.total(foto)["deny"], 1)
        self.assertLess(j.bytes_read - antes, 1000)
        with open(self.arq, "a", encoding="utf-8") as f:
            f.write('eta"}\n' + linha(0, "deny"))
        self.assertEqual(self.total(j.snapshot(TS))["deny"], 2)

    def test_arquivo_grande_nao_e_lido_inteiro(self):
        velho, novo = linha(200) * 60_000, linha(1) * 300
        self.arq.write_bytes((velho + novo).encode("utf-8"))
        j = TelemetryWindow(self.arq)
        foto = j.snapshot(TS)
        self.assertEqual(self.total(foto)["allow"], 300)
        self.assertLess(j.bytes_read, 1_500_000)
        self.assertGreater(self.arq.stat().st_size, 8_000_000)

    def test_teto_de_leitura_vira_contagem_parcial_declarada(self):
        self.arq.write_bytes((linha(20) * 3000 + linha(1) * 3000).encode("utf-8"))
        foto = TelemetryWindow(self.arq, max_bytes=200_000, chunk=50_000).snapshot(TS)
        self.assertFalse(foto["complete"])
        self.assertGreater(self.total(foto)["allow"], 0)

    def test_arquivo_trocado_por_um_menor_recomeca(self):
        self.arq.write_text(linha(1) * 50, encoding="utf-8")
        j = TelemetryWindow(self.arq)
        j.snapshot(TS)
        self.arq.write_text(linha(1, "ask"), encoding="utf-8")
        self.assertEqual(self.total(j.snapshot(TS)), {"allow": 0, "deny": 0, "ask": 1})

    def test_latencia_por_backend(self):
        self.arq.write_text(linha(1, backend="ollama", latency=100) + linha(1, backend="ollama", latency=300)
                            + linha(1, backend="cache", latency=None), encoding="utf-8")
        lat = TelemetryWindow(self.arq).snapshot(TS)["latency"]
        self.assertEqual(lat, {"ollama": {"samples": 2, "avgMs": 200.0, "maxMs": 300.0}})


class OverviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="overview-"))
        limpo = {k: v for k, v in os.environ.items() if not k.startswith(("GATEKEEPER_", "GOVERNOR_"))}
        self.env = mock.patch.dict(os.environ, {**limpo, "CLAUDE_CONFIG_DIR": str(self.tmp)}, clear=True)
        self.env.start()
        # A politica da maquina que roda os testes nao entra no resultado.
        politica = mock.patch("suite_core.observability.policy_hooks", return_value={})
        politica.start()
        self.addCleanup(politica.stop)
        self.agora = [TS]
        self.relogio = mock.patch.object(overview, "_now", lambda: self.agora[0])
        self.relogio.start()
        overview.reset_cache()

    def tearDown(self):
        self.relogio.stop()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def corpo(self):
        status, corpo = overview.overview_handler(V, {})
        self.assertEqual(status, 200)
        json.dumps(corpo, allow_nan=False)  # Infinity quebraria o JSON.parse da pagina
        return corpo

    def config(self, env, **resto):
        (self.tmp / "settings.json").write_text(json.dumps({"env": env, **resto}), encoding="utf-8")

    def estado(self, windows, vivo=True, **campos):
        from governor.config import load_config
        from governor.state_store import GlobalPauseStateStore
        loja = GlobalPauseStateStore(load_config())
        loja.record_windows(windows)
        dados = json.loads(Path(loja.path).read_text(encoding="utf-8"))
        real = datetime.now(timezone.utc)
        dados.update({"monitorHeartbeatAt": real.isoformat() if vivo else None,
                      "monitorPid": os.getpid() if vivo else 0, "updatedAt": AGORA.isoformat(), **campos})
        Path(loja.path).write_text(json.dumps(dados), encoding="utf-8")

    def janela(self, uso=50.0, ritmo=0.5, horas=2.0, limite=92.0):
        return {"utilization": uso, "threshold": limite, "burnRatePerMin": ritmo, "metricsAgeS": 5,
                "minutesTo100": float("inf"), "resetsAt": (AGORA + timedelta(hours=horas)).isoformat()}

    def telemetria(self, texto):
        p = self.tmp / "gatekeeper-suite"
        p.mkdir(exist_ok=True)
        (p / "telemetry.jsonl").write_text(texto, encoding="utf-8")

    def test_instalacao_vazia_diz_o_que_nao_leu(self):
        c = self.corpo()
        self.assertEqual(c["decisions"], {"ok": False, "code": "no_data"})
        self.assertEqual(c["usage"]["code"], "no_data")
        self.assertNotIn("windows", c["usage"])
        self.assertEqual(c["verdict"]["level"], "problem")
        self.assertIn("hook_missing", c["verdict"]["reasons"])

    def test_bloco_que_falha_nao_derruba_os_outros(self):
        with mock.patch.object(overview, "_llm", side_effect=RuntimeError("C:\\Users\\alguem")):
            c = self.corpo()
        self.assertEqual(c["llm"], {"ok": False, "code": "unreadable"})
        self.assertTrue(c["connections"]["ok"])
        self.assertNotIn("alguem", json.dumps(c))
        self.assertIn("unreadable", c["verdict"]["reasons"])

    def test_previsao_ate_o_limiar_e_se_o_reset_chega_antes(self):
        self.estado({"five_hour": self.janela(uso=50, ritmo=0.5, horas=2, limite=92),
                     "seven_day": self.janela(uso=50, ritmo=0.01, horas=2, limite=97)})
        j = self.corpo()["usage"]["windows"]
        self.assertEqual((j["fiveHour"]["minutesToThreshold"], j["fiveHour"]["forecast"]), (84.0, "hits"))
        self.assertEqual(j["sevenDay"]["forecast"], "resets_first")
        self.assertEqual(j["fiveHour"]["threshold"], 92.0)

    def test_sem_amostras_nao_ha_previsao(self):
        self.estado({"five_hour": self.janela(ritmo=None), "seven_day": self.janela(ritmo=0)})
        j = self.corpo()["usage"]["windows"]
        self.assertEqual((j["fiveHour"]["forecast"], j["sevenDay"]["forecast"]), ("unknown", "steady"))

    def test_janela_ja_reiniciada_nao_mostra_numero_velho(self):
        self.estado({"five_hour": self.janela(uso=99, horas=-1)})
        c = self.corpo()["usage"]["windows"]
        self.assertEqual((c["fiveHour"]["utilization"], c["fiveHour"]["forecast"]), (None, "expired"))
        self.assertIsNone(c["sevenDay"])

    def test_governor_desligado_nao_mostra_uso_velho(self):
        self.estado({"five_hour": self.janela(uso=99)}, state="PAUSED_WAITING_FOR_RESET")
        self.config({"GOVERNOR_ENABLED": "false"})
        c = self.corpo()
        self.assertEqual(c["usage"], {"ok": True, "enabled": False})
        self.assertIn("governor_off", c["verdict"]["reasons"])
        self.assertNotIn("paused", c["verdict"]["reasons"])
        self.assertNotIn("99", json.dumps(c["usage"]))

    def test_monitor_parado_marca_o_uso_como_antigo(self):
        self.estado({"five_hour": self.janela()}, vivo=False)
        c = self.corpo()
        self.assertTrue(c["usage"]["stale"])
        self.assertIn("monitor_down", c["verdict"]["reasons"])

    def test_decisoes_e_backends(self):
        self.config({"GATEKEEPER_BACKEND_CHAIN": "ollama,gemini"})
        self.telemetria(linha(1, backend="ollama", latency=120) + linha(2, "deny") + linha(2, None))
        (self.tmp / "gatekeeper_cb.json").write_text(json.dumps({"backends": {
            "gemini": {"failures": 0, "openUntil": TS + 40, "lastFailureAt": TS - 10}}}), encoding="utf-8")
        c = self.corpo()
        self.assertEqual(c["decisions"]["totals"], {"allow": 1, "deny": 1, "ask": 0})
        por = {b["name"]: b for b in c["llm"]["backends"]}
        self.assertEqual(por["ollama"]["avgMs"], 120.0)
        self.assertIsNone(por["gemini"]["avgMs"], "sem amostra nao e latencia zero")
        self.assertEqual(por["gemini"]["openForS"], 40)
        self.assertIn("llm_open", c["verdict"]["reasons"])

    def test_instalacao_padrao_analisa_com_o_ollama(self):
        # Sem cadeia escolhida o Gatekeeper usa o Ollama; o Status dizia que nao havia modelo.
        c = self.corpo()
        self.assertEqual([b["name"] for b in c["llm"]["backends"]], ["ollama"])
        self.assertNotIn("llm_none", c["verdict"]["reasons"])

    def test_todos_os_backends_desativados_e_sem_modelo(self):
        self.config({"GATEKEEPER_BACKEND_DISABLED": "ollama"})
        self.assertIn("llm_none", self.corpo()["verdict"]["reasons"])

    def test_sessoes_vivas_com_fases_e_sem_caminho_completo(self):
        from suite_core.run_manifest import ManifestStore
        loja = ManifestStore()
        loja.open_run(session_id="sess-1", goal="g", plan_path="p", planned_tests=(), acceptance=(),
                      phases=[{"id": "f1", "title": "Fase 1"}, {"id": "f2", "title": "Fase 2"}])
        loja.record_phase("sess-1", "f1", "running")
        pasta = self.tmp / "sessions"
        pasta.mkdir()
        (pasta / "1.json").write_text(json.dumps({
            "pid": os.getpid(), "sessionId": "sess-1", "cwd": "C:\\Users\\alguem\\projeto",
            "kind": "interactive", "entrypoint": "cli", "status": "busy", "startedAt": 1}), encoding="utf-8")
        c = self.corpo()
        s = c["sessions"]["items"][0]
        self.assertEqual((s["title"], s["activity"]), ("projeto", "busy"))
        self.assertEqual([(f["id"], f["status"]) for f in s["phases"]], [("f1", "running"), ("f2", "planned")])
        texto = json.dumps(c)
        self.assertNotIn("alguem", texto)
        self.assertNotIn(str(self.tmp).replace("\\", "\\\\"), texto)

    def test_tudo_certo_vira_veredito_saudavel(self):
        self.config({"GATEKEEPER_BACKEND_CHAIN": "ollama", "GATEKEEPER_REMOTE": "telegram",
                     "GATEKEEPER_REMOTE_MODE": "legacy",
                     "GATEKEEPER_REMOTE_CHAT_ID": "1", "GATEKEEPER_REMOTE_TOKEN": "t"},
                    hooks={"PreToolUse": [{"hooks": [{"command": "python gatekeeper.py"}]}]})
        self.estado({"five_hour": self.janela(), "seven_day": self.janela()})
        self.telemetria(linha(1))
        self.assertEqual(self.corpo()["verdict"], {"level": "ok", "reasons": []})

    def test_broker_parado_e_problema_e_remoto_desligado_e_escolha(self):
        base = {"GATEKEEPER_REMOTE": "telegram", "GATEKEEPER_REMOTE_MODE": "hybrid"}
        self.config({**base, "GATEKEEPER_REMOTE_TOKEN": "t", "GATEKEEPER_REMOTE_CHAT_ID": "1"})
        c = self.corpo()
        self.assertEqual(c["connections"]["items"]["telegram"], {"status": "down", "code": "broker_down"})
        self.assertIn("telegram_down", c["verdict"]["reasons"])
        overview.reset_cache()
        self.config(base)
        self.assertEqual(self.corpo()["connections"]["items"]["telegram"]["code"], "no_credentials")
        overview.reset_cache()
        self.config({})
        c = self.corpo()
        self.assertEqual(c["connections"]["items"]["telegram"], {"status": "off", "code": "remote_off"})
        self.assertNotIn("telegram_down", c["verdict"]["reasons"])

    def test_tunel_sem_endereco_nao_e_confundido_com_falta_de_sinal(self):
        from suite_core.miniapp.health_probe import STATUS_FILE
        pasta = self.tmp / "gatekeeper-suite"
        pasta.mkdir()
        real = datetime.now(timezone.utc).timestamp()
        for url, ts, esperado in (("", real, "no_public_url"), ("https://a.b", real - 500, "heartbeat_old"),
                                  ("https://a.b", real, "reachable")):
            (pasta / STATUS_FILE).write_text(json.dumps({"ts": ts, "public_url": url, "pid": os.getpid()}), encoding="utf-8")
            overview.reset_cache()
            c = self.corpo()
            self.assertEqual(c["connections"]["items"]["tunnel"]["code"], esperado)
            self.assertEqual(esperado in c["verdict"]["reasons"], esperado != "reachable")

    def test_conexao_ilegivel_nao_parece_saudavel(self):
        with mock.patch.object(overview, "_governor", side_effect=OSError):
            c = self.corpo()
        self.assertEqual(c["connections"]["items"]["governor"]["status"], "unknown")
        self.assertIn("unreadable", c["verdict"]["reasons"])

    def test_limiar_passado_e_limiar_perto(self):
        self.estado({"five_hour": self.janela(uso=93), "seven_day": self.janela(uso=96, ritmo=0.1, limite=97)})
        razoes = self.corpo()["verdict"]["reasons"]
        self.assertIn("usage_over", razoes)
        self.assertIn("usage_soon", razoes)

    def test_todos_os_backends_em_pausa_e_problema(self):
        self.config({"GATEKEEPER_BACKEND_CHAIN": "gemini"})
        (self.tmp / "gatekeeper_cb.json").write_text(json.dumps({"backends": {"gemini": {"openUntil": TS + 9}}}),
                                                     encoding="utf-8")
        self.assertIn("llm_all_open", self.corpo()["verdict"]["reasons"])

    def test_diagnostico_sai_sem_caminho_e_com_cache(self):
        from suite_core import health
        casa = os.path.expanduser("~")
        itens = [health.HealthItem("config_dir", "ok", str(self.tmp)),
                 health.HealthItem("x", "error", f"falta {casa}\\a b\\c.py e /home/fulano/x.log",
                                   "veja https://exemplo.dev/ajuda/1 e D:\\Dados\\fulano\\y.json")]
        relatorio = health.SuiteHealthReport("agora", "error", itens)
        with mock.patch.object(health, "build_health_report", return_value=relatorio) as gerar:
            _st, c = overview.diagnostics_handler(V, {})
            overview.diagnostics_handler(V, {})
        self.assertEqual(gerar.call_count, 1)
        texto = json.dumps(c, ensure_ascii=False)
        for proibido in (casa.split("\\")[-1], "fulano", str(self.tmp.parent)):
            self.assertNotIn(proibido, texto)
        self.assertIn("https://exemplo.dev/ajuda/1", texto)
        self.assertIn("x.log", texto)
        self.assertEqual(c["overall"], "error")

    def test_cache_de_10s_mas_entrada_nova_aparece(self):
        self.telemetria(linha(1))
        with mock.patch.object(overview, "_montar", wraps=overview._montar) as montar:
            self.corpo()
            self.agora[0] += 5
            self.corpo()
            self.assertEqual(montar.call_count, 1)
            self.telemetria(linha(1) + linha(1, "deny"))
            self.agora[0] += 2
            self.assertEqual(self.corpo()["decisions"]["totals"]["deny"], 1)
            self.agora[0] += 11
            self.corpo()
            self.assertEqual(montar.call_count, 3)

    def test_versao_so_muda_com_a_entrada(self):
        v = overview.version()
        self.agora[0] += 2
        self.assertEqual(overview.version(), v)
        self.telemetria(linha(1))
        self.agora[0] += 2
        self.assertNotEqual(overview.version(), v)


if __name__ == "__main__":
    unittest.main(verbosity=2)
