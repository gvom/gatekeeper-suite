"""A retomada só é anunciada quando o limite realmente mudou (Rodada 10, Fase 1).

Antes, toda saída de pausa notificava. Em 30/09 foram 14 "execução retomada" em 40 min com o uso
parado entre 73 e 81%: um registro de limite antigo no transcript de outra sessão re-pausava o
governor, e o ciclo seguinte soltava por `condition_cleared`.
"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from governor.config import load_config
from governor.decision import PauseDecisionEngine
from governor.limit_detector import ObservedLimit, detect_limit, enforce_observed_limit
from governor.metrics import UsageSnapshot, UsageWindow
from governor.monitor import Monitor
from governor.state_store import GlobalPauseStateStore


class FakeProvider:
    def __init__(self, snapshots):
        self.snapshots = list(snapshots)

    def fetch_usage(self):
        return self.snapshots.pop(0)


class _Base(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="gk-resume-"))
        self.previous = dict(os.environ)
        os.environ.update({
            "CLAUDE_CONFIG_DIR": str(self.temp),
            "GOVERNOR_STATE_FILE_PATH": str(self.temp / "governor" / "state.json"),
            "GOVERNOR_LOCK_FILE_PATH": str(self.temp / "governor" / "monitor.lock"),
            "GOVERNOR_LOG_FILE_PATH": str(self.temp / "governor" / "governor.log"),
            "GOVERNOR_CHECKPOINT_PATH": str(self.temp / "governor" / "checkpoint.json"),
            "GOVERNOR_INFLIGHT_DIR_PATH": str(self.temp / "governor" / "inflight"),
            "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": "5",
            "GOVERNOR_PAUSE_MIN_DWELL_MS": "0",
            "GATEKEEPER_REMOTE": "",
            "GATEKEEPER_REMOTE_TOKEN": "",
            "GATEKEEPER_REMOTE_CHAT_ID": "",
        })

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.previous)
        shutil.rmtree(self.temp, ignore_errors=True)

    @staticmethod
    def snapshot(windows):
        return UsageSnapshot(windows=windows, fetched_at_monotonic=1.0,
                             fetched_at_wall=datetime.now(timezone.utc))

    def monitor(self, cfg, snapshots, store):
        m = Monitor(config=cfg, provider=FakeProvider(snapshots), store=store)
        enviados = []
        m._notify = lambda text, event, critical=False: enviados.append(event)
        return m, enviados


class ResumeNotifyTests(_Base):
    def test_condition_cleared_sem_mudar_teto_retoma_sem_notificar(self):
        # Baseline: notificava "resume" a cada liberação por condition_cleared.
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "90"
        cfg = load_config()
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        store = GlobalPauseStateStore(cfg)
        m, enviados = self.monitor(cfg, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 95.0, reset)}),
            self.snapshot({"five_hour": UsageWindow("five_hour", 80.0, reset)}),
        ], store)
        m.run_once()
        self.assertTrue(store.read().is_paused())
        m.run_once()
        self.assertFalse(store.read().is_paused())
        self.assertNotIn("resume", enviados)

    def test_reset_da_janela_notifica(self):
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "90"
        cfg = load_config()
        reset = datetime.now(timezone.utc) + timedelta(minutes=5)
        store = GlobalPauseStateStore(cfg)
        m, enviados = self.monitor(cfg, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 95.0, reset)}),
            self.snapshot({"five_hour": UsageWindow("five_hour", 3.0, reset + timedelta(hours=5))}),
        ], store)
        m.run_once()
        m.run_once()
        self.assertFalse(store.read().is_paused())
        self.assertIn("resume", enviados)

    def test_restart_com_teto_maior_notifica(self):
        # O dono subiu o teto: a config muda e o monitor reinicia (restart_daemon).
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "85"
        cfg = load_config()
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        store = GlobalPauseStateStore(cfg)
        m, _ = self.monitor(cfg, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 90.0, reset)})], store)
        m.run_once()
        self.assertTrue(store.read().is_paused())
        self.assertEqual(store.read().pause_ceiling, 85.0)
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "99"
        cfg2 = load_config()
        m2, enviados = self.monitor(cfg2, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 90.0, reset)})],
            GlobalPauseStateStore(cfg2))
        m2.run_once()
        self.assertFalse(store.read().is_paused())
        self.assertIn("resume", enviados)

    def test_restart_pausado_sem_mudanca_nao_notifica(self):
        # Baseline: o monitor reiniciado soltava no 1o ciclo e anunciava (09/10 20:43:13).
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "90"
        cfg = load_config()
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        store = GlobalPauseStateStore(cfg)
        m, _ = self.monitor(cfg, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 95.0, reset)})], store)
        m.run_once()
        m2, enviados = self.monitor(cfg, [
            self.snapshot({"five_hour": UsageWindow("five_hour", 70.0, reset)})], store)
        m2.run_once()
        self.assertFalse(store.read().is_paused())
        self.assertNotIn("resume", enviados)

    def test_mark_running_limpa_o_teto_da_pausa(self):
        cfg = load_config()
        store = GlobalPauseStateStore(cfg)
        store.request_pause("usage_threshold", 95.0, None, "five_hour", pause_ceiling=90.0)
        self.assertEqual(store.read().pause_ceiling, 90.0)
        store.mark_running()
        self.assertIsNone(store.read().pause_ceiling)


class HisteresseSimetricaTests(_Base):
    def test_may_resume_usa_o_mesmo_custo_em_voo_da_pausa(self):
        # Baseline: pausava com custo do burn rate e soltava com 1%/chamada.
        os.environ["GOVERNOR_MAX_USAGE_FIVE_HOUR"] = "99"
        engine = PauseDecisionEngine(load_config())
        util = {"five_hour": 90.0}
        self.assertTrue(engine.may_resume_windows("usage_threshold", util, {}, 1))
        self.assertFalse(engine.may_resume_windows(
            "usage_threshold", util, {}, 1, inflight_cost=9.6))


def _registro(texto, quando, uid):
    return json.dumps({
        "type": "assistant", "isApiErrorMessage": True, "uuid": uid,
        "timestamp": quando.isoformat().replace("+00:00", "Z"),
        "message": {"model": "<synthetic>", "content": [{"type": "text", "text": texto}]},
    })


class LimiteObservadoTests(_Base):
    def _transcript(self, nome, linhas):
        caminho = self.temp / nome
        caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        return str(caminho)

    def test_reset_semanal_com_data_e_resolvido(self):
        # Baseline: "resets Oct 13, 1pm" devolvia None.
        quando = datetime(2026, 10, 10, 15, 0, tzinfo=timezone.utc)
        obs = ObservedLimit("u", quando.isoformat(),
                            "You've hit your weekly limit · resets Oct 13, 1pm (America/Sao_Paulo)")
        alvo = obs.reset_at(quando)
        self.assertIsNotNone(alvo)
        self.assertEqual((alvo.month, alvo.day, alvo.hour), (10, 13, 13))

    def test_reset_resolvido_a_partir_do_registro_nao_de_agora(self):
        registro = datetime(2026, 9, 30, 21, 30, tzinfo=timezone.utc)  # 18:30 em SP
        obs = ObservedLimit("u", registro.isoformat(),
                            "You've hit your session limit · resets 9pm (America/Sao_Paulo)")
        agora = registro + timedelta(hours=3)  # 21:30 em SP, reset já passou
        alvo = obs.reset_at(agora)
        self.assertLess(alvo, agora)

    def test_registro_com_reset_vencido_nao_repausa(self):
        # Baseline: re-pausava (e o monitor soltava logo depois, notificando).
        agora = datetime.now(timezone.utc)
        antigo = agora - timedelta(hours=2)
        hora_reset = (antigo + timedelta(hours=1)).astimezone(timezone.utc)
        texto = f"You've hit your session limit · resets {((hora_reset.hour + 11) % 12) + 1}{'pm' if hora_reset.hour >= 12 else 'am'} (UTC)"
        caminho = self._transcript("a.jsonl", [_registro(texto, antigo, "uid-a")])
        store = GlobalPauseStateStore(load_config())
        self.assertFalse(enforce_observed_limit(caminho, store=store, now=agora))
        self.assertFalse(store.read().is_paused())

    def test_duas_sessoes_com_o_mesmo_limite_nao_fazem_ping_pong(self):
        # Replay de 30/09: cada sessão tem o registro com uuid próprio; a segunda re-pausava.
        agora = datetime.now(timezone.utc)
        recente = agora - timedelta(minutes=10)
        texto = "You've hit your session limit · resets 11pm (UTC)"
        if agora.hour >= 22:
            texto = "You've hit your session limit · resets 11am (UTC)"
        a = self._transcript("a.jsonl", [_registro(texto, recente, "uid-a")])
        b = self._transcript("b.jsonl", [_registro(texto, recente - timedelta(seconds=30), "uid-b")])
        cfg = load_config()
        store = GlobalPauseStateStore(cfg)
        self.assertTrue(enforce_observed_limit(a, store=store, now=agora))
        store.mark_running()
        pausas = sum(1 for caminho in (b, a, b) if enforce_observed_limit(caminho, store=store, now=agora))
        self.assertEqual(pausas, 0)

    def test_detect_limit_continua_achando_registro_atual(self):
        agora = datetime.now(timezone.utc)
        texto = "You've hit your session limit · resets 11pm (UTC)"
        caminho = self._transcript("c.jsonl", [_registro(texto, agora - timedelta(minutes=1), "uid-c")])
        self.assertIsNotNone(detect_limit(caminho, now=agora))


if __name__ == "__main__":
    unittest.main()
