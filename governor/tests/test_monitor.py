import os
import time
import unittest
from datetime import timedelta

from governor.monitor import Monitor, SingleInstanceLock, _pid_alive
import governor.monitor as mon
from governor.inflight import InflightTracker
from governor.state_store import GlobalPauseStateStore, PAUSED_WAITING_FOR_RESET
from .base import GovernorTestCase
from .fakes import FakeProvider, base_dt


class TestSingleInstanceLock(GovernorTestCase):
    def test_pid_alive(self):
        self.assertTrue(_pid_alive(os.getpid()))
        self.assertFalse(_pid_alive(999999))

    def test_acquire_and_release(self):
        p = os.path.join(self.tmpdir, "x.lock")
        lk = SingleInstanceLock(p)
        self.assertTrue(lk.acquire())
        self.assertEqual(lk.existing_pid(), os.getpid())
        lk.release()
        self.assertIsNone(lk.existing_pid())

    def test_takeover_stale(self):
        p = os.path.join(self.tmpdir, "x.lock")
        with open(p, "w") as f:
            f.write("999999")
        lk = SingleInstanceLock(p)
        self.assertFalse(lk.is_another_instance_running())
        self.assertTrue(lk.acquire())

    def test_blocked_by_live_instance(self):
        p = os.path.join(self.tmpdir, "x.lock")
        with open(p, "w") as f:
            f.write(str(os.getpid() + 1))
        orig = mon._pid_alive
        mon._pid_alive = lambda pid: True
        try:
            lk = SingleInstanceLock(p)
            self.assertTrue(lk.is_another_instance_running())
            self.assertFalse(lk.acquire())
        finally:
            mon._pid_alive = orig


class TestMonitorCycle(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.fp = FakeProvider()
        self.m = Monitor(config=self.cfg, provider=self.fp, store=self.store)
        self.base = base_dt()

    def test_normal_running(self):
        self.fp.set(50.0, self.base)
        self.m.run_once()
        s = self.store.read()
        self.assertTrue(s.allows_execution())
        self.assertFalse(s.is_paused())

    def test_pause_on_threshold(self):
        self.fp.set(96.0, self.base)
        self.m.run_once()
        s = self.store.read()
        self.assertEqual(s.state, PAUSED_WAITING_FOR_RESET)
        self.assertFalse(s.allows_execution())

    def test_stays_paused_same_window(self):
        self.fp.set(96.0, self.base); self.m.run_once()
        self.fp.set(96.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().is_paused())

    def test_resume_on_resets_advanced(self):
        # The post-reset reading has to be genuinely low. It used to be 94, which cleared the
        # single 95 ceiling; `five_hour` now has its own ceiling of 92, so 94 is still over it
        # and resuming there would re-pause on the very next cycle.
        self.fp.set(96.0, self.base); self.m.run_once()
        self.fp.set(20.0, self.base + timedelta(hours=5)); self.m.run_once()
        self.assertTrue(self.store.read().allows_execution())

    def test_resume_on_resource_available(self):
        self.fp.set(97.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().is_paused())
        self.fp.set(30.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().allows_execution())

    def test_inflight_pushes_over_threshold(self):
        # util 90 sozinho não pausa; com 2 chamadas in-flight (2*1.0%) vira 92 ≥ 92 → pausa.
        # Os números mudaram com o teto próprio de `five_hour` (92, antes 95 para todas as
        # janelas); a propriedade sob teste é a mesma.
        tr = InflightTracker(self.cfg)
        m = Monitor(config=self.cfg, provider=self.fp, store=self.store, inflight=tr)
        self.fp.set(90.0, self.base)
        m.run_once()
        self.assertFalse(self.store.read().is_paused())  # 90 < 92
        tr.record_start(); tr.record_start()
        self.fp.set(90.0, self.base)
        m.run_once()
        self.assertTrue(self.store.read().is_paused())    # 90 + 2 = 92 ≥ 92

    def test_metrics_unavailable_fail_open(self):
        self.store.mark_running()
        v = self.store.read().version
        self.fp.fail()
        self.m.run_once()
        self.assertEqual(self.store.read().version, v)
        self.assertTrue(self.store.read().allows_execution())


class TestPublicacaoDoMenu(GovernorTestCase):
    """SUB-ETAPA-B-20260814-01-04: no híbrido, o broker pode não existir no start do daemon —
    a publicação do menu falhava UMA vez, em silêncio, para sempre (célula B8 do gate)."""

    def setUp(self):
        super().setUp()
        self.m = Monitor(config=self.cfg, provider=FakeProvider(),
                         store=GlobalPauseStateStore(self.cfg))

    def test_falha_devolve_false_para_o_retry_por_ciclo(self):
        from unittest import mock
        with mock.patch("governor.config_trigger.register_commands",
                        side_effect=RuntimeError("broker ainda nao subiu")):
            self.assertFalse(self.m._publicar_menu_do_bot(primeira=True))
        with mock.patch("governor.config_trigger.register_commands", return_value=False):
            self.assertFalse(self.m._publicar_menu_do_bot())

    def test_sucesso_devolve_true_e_encerra_o_retry(self):
        from unittest import mock
        with mock.patch("governor.config_trigger.register_commands", return_value=True):
            self.assertTrue(self.m._publicar_menu_do_bot())


class TestWatchdogDeInatividade(GovernorTestCase):
    """SUB-ETAPA-B-20260814-01-03 (rota b, decisão do dono 2026-08-17): sessão morta não produz
    mais `Stop` — 2 de 8 sessões medidas morreram em WAITING_TOOL em silêncio. O daemon é o
    único processo que sobrevive à sessão; UM aviso-rótulo, dedup pelo livro do manifesto."""

    class _RemotoFake:
        def __init__(self, ok=True):
            self.ok = ok
            self.enviados = []

        def notify(self, text, event="pause", critical=False, reply_markup=None):
            self.enviados.append((text, event))
            return self.ok

    def setUp(self):
        super().setUp()
        self.remoto = self._RemotoFake()
        self.m = Monitor(config=self.cfg, provider=FakeProvider(),
                         store=GlobalPauseStateStore(self.cfg), remote=self.remoto)

    def _sessao_parada(self, session_id="sess-idle", state="WAITING_TOOL",
                       idade_s=30 * 60.0):
        from suite_core.run_manifest import ManifestStore, manifest_path
        loja = ManifestStore()
        loja.open_run(session_id=session_id, goal="objetivo sigiloso", plan_path="/p/x.md",
                      phases=[{"id": "f1", "title": "fase f1"}],
                      planned_tests=[], acceptance=[])
        loja.set_state(session_id, "RUNNING")
        if state != "RUNNING":
            loja.set_state(session_id, state)
        caminho = manifest_path(session_id)
        velho = time.time() - idade_s
        os.utime(caminho, (velho, velho))
        return loja

    def _checar(self):
        self.m._last_idle_notice_check = 0.0
        self.m._notice_idle_runs()

    def test_sessao_parada_recebe_um_aviso_rotulo(self):
        self._sessao_parada()
        self._checar()
        self.assertEqual(len(self.remoto.enviados), 1)
        texto, evento = self.remoto.enviados[0]
        self.assertEqual(evento, "completion")
        self.assertIn("sess-idle"[:12], texto)
        self.assertIn("WAITING_TOOL", texto)
        self.assertNotIn("sigiloso", texto,
                         "o aviso e rotulo, nao conteudo — objetivo nao pode vazar")
        # Dedup: segunda varredura não repete.
        self._checar()
        self.assertEqual(len(self.remoto.enviados), 1,
                         "o watchdog pingou a mesma sessao duas vezes")

    def test_sessao_fresca_nao_recebe_aviso(self):
        self._sessao_parada(idade_s=60.0)
        self._checar()
        self.assertEqual(self.remoto.enviados, [])

    def test_estado_ja_coberto_pelo_verificador_nao_duplica(self):
        # BLOCKED esta em NOTIFIABLE do stop_verifier: o verificador ja avisou (ou vai avisar
        # com release/retry) — o watchdog avisar tambem seria a mesma sessao pingando 2x.
        self._sessao_parada(session_id="sess-blocked", state="BLOCKED")
        self._checar()
        self.assertEqual(self.remoto.enviados, [])

    def test_envio_falhado_devolve_o_direito_de_tentar(self):
        from suite_core.run_manifest import manifest_path
        self.remoto.ok = False
        loja = self._sessao_parada()
        self._checar()
        self.assertEqual(len(self.remoto.enviados), 1)
        m = loja.load("sess-idle")
        self.assertNotIn("IDLE_WATCHDOG", m.notified,
                         "envio falhado prendeu a chave (SUB-09)")
        # O claim/release reescreveu o manifesto (mtime renovado): o retry real acontece só
        # após NOVO prazo de inatividade — anti-spam natural quando o Telegram está fora.
        # O teste reenvelhece o arquivo para exercitar o retry.
        velho = time.time() - 30 * 60.0
        os.utime(manifest_path("sess-idle"), (velho, velho))
        self.remoto.ok = True
        self._checar()
        self.assertEqual(len(self.remoto.enviados), 2,
                         "envio falhado prendeu a chave e calou o watchdog")
        m = loja.load("sess-idle")
        self.assertIn("IDLE_WATCHDOG", m.notified)


class TestAmbienteDoFilho(GovernorTestCase):
    """SUB-ETAPA-B-20260814-01-05: `spawn_detached` tem de compor `{**os.environ,
    **settings.json:env}` — a MESMA leitura de `health.py` — ou restart de shell puro sobe o
    daemon em `legacy` com `hybrid` gravado no arquivo (medido no Bloco B do gate)."""

    def _com_settings(self, env_block):
        import json
        # A raiz que `settings_path()` resolve: o CLAUDE_CONFIG_DIR isolado do GovernorTestCase.
        raiz = os.environ["CLAUDE_CONFIG_DIR"]
        os.makedirs(raiz, exist_ok=True)
        with open(os.path.join(raiz, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"env": env_block}, f)

    def test_bloco_env_do_settings_entra_no_ambiente_do_filho(self):
        self._com_settings({"GATEKEEPER_REMOTE_MODE": "hybrid", "GATEKEEPER_TESTE_INT": 7})
        ambiente = mon._ambiente_do_filho()
        self.assertEqual(ambiente.get("GATEKEEPER_REMOTE_MODE"), "hybrid")
        # Popen(env=...) recusa não-string no Windows: valores viram str.
        self.assertEqual(ambiente.get("GATEKEEPER_TESTE_INT"), "7")

    def test_sem_settings_o_ambiente_e_o_do_processo(self):
        ambiente = mon._ambiente_do_filho()
        self.assertEqual(ambiente.get("CLAUDE_CONFIG_DIR"), os.environ["CLAUDE_CONFIG_DIR"])

    def test_settings_tem_precedencia_sobre_o_processo(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}):
            self._com_settings({"GATEKEEPER_REMOTE_MODE": "hybrid"})
            self.assertEqual(mon._ambiente_do_filho().get("GATEKEEPER_REMOTE_MODE"), "hybrid")


if __name__ == "__main__":
    unittest.main()
