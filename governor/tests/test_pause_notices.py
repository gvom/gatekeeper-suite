"""Notificações de pausa e retomada: uma por transição, e dizendo o que você precisa saber.

O ponto de idempotência já estava certo por construção — as chamadas ficam dentro do ramo que faz
a transição, não no laço de monitoramento, então vários ciclos pausados não multiplicam mensagem.
O que faltava era o **conteúdo**: motivo, recurso envolvido, o que ficou preservado, que a pausa
abrange subagentes, o reset previsto quando existe, e que pausa não é conclusão.

Uma limitação está explícita nos testes: a suite não sabe **contar agentes**. Ela conta chamadas
de ferramenta retidas na barreira, e a mensagem diz exatamente isso em vez de inventar um número
de subagentes reativados.
"""
from datetime import datetime, timedelta, timezone

from governor.metrics import UsageSnapshot, UsageWindow
from governor.monitor import Monitor
from governor.remote import RemoteInteractionBridge
from governor.state_store import GlobalPauseStateStore
from governor.tests.base import GovernorTestCase
from governor.tests.fakes import FakeProvider


class Notificador:
    """Bridge falso: guarda texto, evento e criticidade."""

    def __init__(self):
        self.mensagens = []

    def notify(self, text, event="pause", critical=False, reply_markup=None):
        self.mensagens.append({"texto": text, "event": event, "critical": critical})
        return True

    @property
    def enabled(self):
        return True

    def _get_transport(self):
        return None

    def ask(self, *_a, **_k):
        return None

    def por_evento(self, evento):
        return [m for m in self.mensagens if m["event"] == evento]


class _Clock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, segundos):
        self.now += segundos


def snapshot(util, *, window="five_hour", reset=None):
    import time as _time
    return UsageSnapshot(windows={window: UsageWindow(window, util, reset)},
                         fetched_at_monotonic=_time.monotonic())


class PauseNoticeTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.remote = Notificador()
        self.provider = FakeProvider()
        self.clock = _Clock()
        self.monitor = Monitor(config=self.cfg, provider=self.provider, store=self.store,
                              remote=self.remote, clock=self.clock)

    def _pausa(self, util=99.0, reset=None):
        reset = reset or (datetime.now(timezone.utc) + timedelta(hours=2))
        self.provider.set(util, reset)
        self.monitor.run_once()
        return self.remote.por_evento("pause")

    def test_pausing_sends_exactly_one_message(self):
        self.assertEqual(len(self._pausa()), 1)

    def test_several_paused_cycles_do_not_multiply_the_message(self):
        # A chave de idempotencia e a transicao, nao o ciclo de 30s. Foi assim que o incidente de
        # 27/07 gerou 1736 pausas: a transicao acontecia toda hora.
        self._pausa()
        for _ in range(5):
            self.clock.advance(30)
            self.monitor.run_once()
        self.assertEqual(len(self.remote.por_evento("pause")), 1)

    def test_the_message_says_it_is_preventive_and_not_the_end(self):
        texto = self._pausa()[0]["texto"]
        self.assertIn("preventiva", texto.lower())
        self.assertIn("não representa conclusão", texto)

    def test_the_message_names_the_reason_and_the_resource(self):
        # `five_hour` é chave interna do provider, não texto de interface — a mensagem
        # deve mostrar o rótulo humano ("5 horas"/"5 hours"), nunca a chave crua.
        texto = self._pausa(util=99.0)[0]["texto"]
        self.assertNotIn("five_hour", texto)
        self.assertIn("5 h", texto)
        self.assertIn("99", texto)

    def test_the_message_says_what_was_preserved(self):
        texto = self._pausa()[0]["texto"]
        self.assertIn("preservado", texto.lower())

    def test_the_message_says_the_pause_covers_subagents(self):
        texto = self._pausa()[0]["texto"]
        self.assertIn("subagente", texto.lower())

    def test_the_expected_reset_is_included_when_it_exists(self):
        """O instante aparece no FUSO LOCAL de quem lê, não em UTC.

        Este teste afirmava `18:30`, que é a hora UTC — e passava porque o formatador não convertia
        fuso nenhum. Para quem está em GMT-3 a mensagem dizia 18:30 quando o reset era às 15:30, o
        que é pior que não formatar: o ISO cru pelo menos declarava o `+00:00`. Agora a expectativa é
        calculada a partir do mesmo instante, então o teste vale em qualquer fuso.
        """
        reset = datetime(2026, 7, 30, 18, 30, tzinfo=timezone.utc)
        texto = self._pausa(reset=reset)[0]["texto"]
        esperado = reset.astimezone().strftime("%H:%M")
        self.assertIn(esperado, texto, texto)
        self.assertIn(str(reset.astimezone().year), texto)
        self.assertNotIn("+00:00", texto, "voltou a imprimir ISO cru")

    def test_an_absent_reset_is_not_invented(self):
        self.provider.set_snapshot(snapshot(99.0, reset=None))
        self.monitor.run_once()
        texto = self.remote.por_evento("pause")[0]["texto"]
        self.assertNotIn("None", texto)
        self.assertIn("desconhecido", texto.lower())


class ResumeNoticeTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.remote = Notificador()
        self.provider = FakeProvider()
        self.clock = _Clock()
        self.monitor = Monitor(config=self.cfg, provider=self.provider, store=self.store,
                              remote=self.remote, clock=self.clock)

    def _pausa_e_retoma(self):
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        self.provider.set(99.0, reset)
        self.monitor.run_once()
        # Reset genuino: o instante avanca e o uso cai.
        self.clock.advance(self.cfg.pause_min_dwell_ms / 1000.0 + 60)
        self.provider.set(3.0, reset + timedelta(hours=5))
        self.monitor.run_once()
        return self.remote.por_evento("resume")

    def test_resuming_sends_exactly_one_message(self):
        self.assertEqual(len(self._pausa_e_retoma()), 1)

    def test_several_running_cycles_after_the_resume_do_not_repeat_it(self):
        self._pausa_e_retoma()
        for _ in range(4):
            self.clock.advance(30)
            self.monitor.run_once()
        self.assertEqual(len(self.remote.por_evento("resume")), 1)

    def test_the_message_says_why_it_could_resume(self):
        texto = self._pausa_e_retoma()[0]["texto"]
        self.assertTrue("reset" in texto.lower() or "capacidade" in texto.lower())

    def test_the_message_counts_the_released_calls_not_invented_agents(self):
        # A suite conta chamadas retidas na barreira. Dizer "N subagentes reativados" seria um
        # numero que ela nao tem.
        texto = self._pausa_e_retoma()[0]["texto"]
        self.assertIn("chamada", texto.lower())

    def test_the_message_reports_work_that_needs_replanning(self):
        from suite_core.recovery_journal import RecoveryJournal
        diario = RecoveryJournal()
        diario.create(session_id="s", transcript_path=None, tool="Bash", repository={})
        diario.mark_all_abandoned()
        texto = self._pausa_e_retoma()[0]["texto"]
        self.assertIn("replanej", texto.lower())

    def test_nothing_to_replan_is_not_reported_as_a_problem(self):
        texto = self._pausa_e_retoma()[0]["texto"]
        self.assertNotIn("replanej", texto.lower())

    def test_a_pause_and_resume_cycle_can_happen_twice(self):
        self._pausa_e_retoma()
        reset = datetime.now(timezone.utc) + timedelta(hours=9)
        self.provider.set(99.0, reset)
        self.clock.advance(30)
        self.monitor.run_once()
        self.clock.advance(self.cfg.pause_min_dwell_ms / 1000.0 + 60)
        self.provider.set(2.0, reset + timedelta(hours=5))
        self.monitor.run_once()
        self.assertEqual(len(self.remote.por_evento("pause")), 2)
        self.assertEqual(len(self.remote.por_evento("resume")), 2)


class RecoveryNoticeOnceTests(GovernorTestCase):
    """Rodada 11: o aviso de recuperacao saia em toda retomada, inclusive sem reset."""

    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.remote = Notificador()
        self.provider = FakeProvider()
        self.clock = _Clock()

    def _monitor(self):
        return Monitor(config=self.cfg, provider=self.provider, store=self.store,
                       remote=self.remote, clock=self.clock)

    def _abandona(self, sid="s-rec"):
        from suite_core.recovery_journal import RecoveryJournal
        diario = RecoveryJournal()
        diario.create(session_id=sid, transcript_path=None, tool="Bash", repository={})
        diario.mark_all_abandoned()

    def test_retomada_sem_reset_nao_manda_aviso_de_recuperacao(self):
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        monitor = self._monitor()
        self.provider.set(99.0, reset)
        monitor.run_once()
        self._abandona()
        # Mesmo instante de reset, uso caiu abaixo da histerese mas menos que a queda minima de
        # reset (20 pontos): condicao limpa, nao reset.
        self.clock.advance(self.cfg.pause_min_dwell_ms / 1000.0 + 60)
        self.provider.set(85.0, reset)
        monitor.run_once()
        self.assertFalse(self.store.read().is_paused())
        self.assertEqual(self.remote.por_evento("recovery"), [])

    def test_reset_com_o_monitor_parado_e_reconhecido(self):
        # A pausa previa o reset para 1h atras; o monitor reiniciou (detector sem amostra) e o
        # uso ja caiu. Antes virava `condition_cleared` sem aviso de reset.
        passado = datetime.now(timezone.utc) - timedelta(hours=1)
        self.store.request_pause("usage_threshold", 99.0, passado.isoformat(),
                                 pressure_window="five_hour", pause_ceiling=95.0)
        self._abandona()
        monitor = self._monitor()
        self.clock.advance(self.cfg.pause_min_dwell_ms / 1000.0 + 60)
        self.provider.set(2.0, passado + timedelta(hours=5))
        monitor.run_once()
        self.assertFalse(self.store.read().is_paused())
        self.assertEqual(len(self.remote.por_evento("resume")), 1)
        self.assertEqual(len(self.remote.por_evento("recovery")), 1)


class TaskContextTests(GovernorTestCase):
    """A retomada diz qual tarefa continua, quando existe manifesto para dizer."""

    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.remote = Notificador()
        self.provider = FakeProvider()
        self.clock = _Clock()
        self.monitor = Monitor(config=self.cfg, provider=self.provider, store=self.store,
                              remote=self.remote, clock=self.clock)

    def _abre_execucao(self):
        from suite_core.run_manifest import ManifestStore
        loja = ManifestStore()
        loja.open_run(session_id="sX", goal="terminar o verificador", plan_path="/p.md",
                      phases=[{"id": "f1", "title": "f1"}], planned_tests=[], acceptance=[])
        return loja

    def test_the_pause_names_the_task_that_was_interrupted(self):
        self._abre_execucao()
        self.provider.set(99.0, datetime.now(timezone.utc) + timedelta(hours=2))
        self.monitor.run_once()
        self.assertIn("terminar o verificador", self.remote.por_evento("pause")[0]["texto"])

    def test_the_resume_names_the_task_being_continued(self):
        self._abre_execucao()
        reset = datetime.now(timezone.utc) + timedelta(hours=2)
        self.provider.set(99.0, reset)
        self.monitor.run_once()
        self.clock.advance(self.cfg.pause_min_dwell_ms / 1000.0 + 60)
        self.provider.set(3.0, reset + timedelta(hours=5))
        self.monitor.run_once()
        self.assertIn("terminar o verificador", self.remote.por_evento("resume")[0]["texto"])

    def test_a_closed_run_is_not_named_as_if_it_were_open(self):
        loja = self._abre_execucao()
        loja.record_phase("sX", "f1", "done")
        self.provider.set(99.0, datetime.now(timezone.utc) + timedelta(hours=2))
        self.monitor.run_once()
        self.assertNotIn("terminar o verificador", self.remote.por_evento("pause")[0]["texto"])

    def test_no_manifest_at_all_still_produces_a_message(self):
        self.provider.set(99.0, datetime.now(timezone.utc) + timedelta(hours=2))
        self.monitor.run_once()
        self.assertEqual(len(self.remote.por_evento("pause")), 1)
