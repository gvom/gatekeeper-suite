"""Hook `Stop`: verifica ao fim do turno e notifica uma vez.

O `Stop` dispara a CADA fim de turno — 58 vezes na sessão em que a sonda foi medida. Duas
consequências governam este arquivo:

  * sem manifesto o hook não faz nada. Notificar por evidência pura a cada turno seria spam, e
    pior: apresentaria "nada pendente no disco" como se fosse verificação de plano;
  * a notificação é reivindicada antes do envio e liberada se o envio falhar, então reinício não
    perde nem duplica a mensagem.

O transporte e a coleta são injetados. Nenhum teste toca rede.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import stop_verifier as sv  # noqa: E402
from suite_core import completion_check as cc  # noqa: E402
from suite_core import run_manifest as rm  # noqa: E402


class Enviadas:
    """Notificador falso que conta e pode falhar."""

    def __init__(self, ok=True):
        self.ok = ok
        self.mensagens = []

    def __call__(self, texto, *, event, critical):
        self.mensagens.append({"texto": texto, "event": event, "critical": critical})
        return self.ok


class StopVerifierTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sv-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = rm.ManifestStore()
        self.notificador = Enviadas()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _manifesto(self, fases=(("f1", "done"),), **extra):
        self.store.open_run(session_id="s1", goal="entregar a coisa", plan_path="/p/plan.md",
                            phases=[{"id": f[0], "title": f"fase {f[0]}"} for f in fases],
                            planned_tests=["pytest tests/"], acceptance=["tudo verde"])
        for f in fases:
            if f[1] != "planned":
                self.store.record_phase("s1", f[0], f[1], **extra)
        self.store.record_test("s1", "pytest tests/", exit_code=0, summary="471 passed")

    def _executa(self, payload=None, evidencia=None):
        return sv.run(payload or {"session_id": "s1", "cwd": str(self.tmp)},
                      collector=lambda **_: evidencia or cc.Evidence(),
                      notifier=self.notificador)


class FastPathTests(StopVerifierTestCase):
    def test_without_a_manifest_the_hook_does_nothing(self):
        # O caminho mais frequente: 58 disparos por sessao. Verificar e notificar aqui daria
        # spam a cada fim de turno.
        resultado = self._executa()
        self.assertIsNone(resultado.verdict)
        self.assertEqual(self.notificador.mensagens, [])

    def test_a_reentrant_call_stops_immediately(self):
        # `stop_hook_active` vem do proprio payload, medido na sonda. E a primeira defesa contra
        # um hook `Stop` que se realimenta.
        self._manifesto()
        resultado = sv.run({"session_id": "s1", "stop_hook_active": True},
                           collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        self.assertIsNone(resultado.verdict)
        self.assertEqual(self.notificador.mensagens, [])

    def test_a_payload_without_a_session_id_does_nothing(self):
        self._manifesto()
        resultado = sv.run({"cwd": str(self.tmp)}, collector=lambda **_: cc.Evidence(),
                           notifier=self.notificador)
        self.assertIsNone(resultado.verdict)

    def test_the_hook_never_blocks_in_this_phase(self):
        # A retomada automatica e a Fase 5. Aqui o hook so observa e avisa.
        self._manifesto((("f1", "planned"),))
        self.assertIsNone(self._executa().response)


class NotificationTests(StopVerifierTestCase):
    def test_a_completed_run_notifies_once(self):
        self._manifesto()
        self.assertEqual(self._executa().verdict.state, cc.COMPLETED)
        self.assertEqual(len(self.notificador.mensagens), 1)

    def test_a_second_stop_on_the_same_state_does_not_notify_again(self):
        self._manifesto()
        self._executa()
        self._executa()
        self.assertEqual(len(self.notificador.mensagens), 1,
                         "o Stop dispara a cada turno; repetir seria spam")

    def test_pending_work_is_not_notified(self):
        # Avisar "falta coisa" em todo fim de turno, sem retomar, seria ruido.
        self._manifesto((("f1", "planned"),))
        self.assertEqual(self._executa().verdict.state, cc.PENDING_WORK)
        self.assertEqual(self.notificador.mensagens, [])

    def test_a_failed_send_is_released_so_the_next_stop_retries(self):
        self._manifesto()
        self.notificador = Enviadas(ok=False)
        self._executa()
        self.assertEqual(len(self.notificador.mensagens), 1)
        self.notificador = Enviadas(ok=True)
        self._executa()
        self.assertEqual(len(self.notificador.mensagens), 1,
                         "envio que falhou tem de poder ser tentado de novo")

    def test_a_restart_after_a_confirmed_send_does_not_resend(self):
        self._manifesto()
        self._executa()
        segundo = Enviadas()                         # processo novo, mesmo manifesto em disco
        resultado = sv.run({"session_id": "s1", "cwd": str(self.tmp)},
                           collector=lambda **_: cc.Evidence(), notifier=segundo)
        self.assertFalse(resultado.notified)
        self.assertEqual(segundo.mensagens, [], "o envio nem chegou a ser tentado de novo")

    def test_a_blocked_run_is_critical_so_quiet_hours_do_not_swallow_it(self):
        self._manifesto((("f1", "done"),), evidence=["nao_existe.py"])
        veredito = self._executa(evidencia=cc.Evidence(missing_files=("nao_existe.py",)))
        self.assertEqual(veredito.verdict.state, cc.BLOCKED)
        self.assertTrue(self.notificador.mensagens[0]["critical"])

    def test_a_completion_is_not_critical_so_quiet_hours_apply(self):
        self._manifesto()
        self._executa()
        self.assertFalse(self.notificador.mensagens[0]["critical"])

    def test_a_new_pause_window_notifies_again(self):
        # A chave da pausa inclui o reset previsto: uma janela nova e um evento novo, e travar
        # tudo na primeira pausa esconderia a segunda.
        self._manifesto()
        primeira = cc.Evidence(governor_paused=True, governor_reason="usage_threshold",
                               governor_reset_at="2026-07-29T18:00:00Z")
        self._executa(evidencia=primeira)
        self._executa(evidencia=primeira)
        self.assertEqual(len(self.notificador.mensagens), 1)
        self._executa(evidencia=replace(primeira, governor_reset_at="2026-07-30T01:00:00Z"))
        self.assertEqual(len(self.notificador.mensagens), 2)

    def test_the_completion_event_has_its_own_preference(self):
        # Pegar carona no `recovery` faria "desligar aviso de sessao retomavel" calar tambem a
        # conclusao do trabalho, que e outra coisa.
        self._manifesto()
        self._executa()
        self.assertEqual(self.notificador.mensagens[0]["event"], "completion")

    def test_the_pause_notification_uses_the_pause_preference(self):
        self._manifesto()
        self._executa(evidencia=cc.Evidence(governor_paused=True, governor_reason="x"))
        self.assertEqual(self.notificador.mensagens[0]["event"], "pause")

    def test_the_preference_can_switch_the_completion_notice_off(self):
        from suite_core.notifications import NotificationPreferences
        self.assertFalse(NotificationPreferences(completion=False).allows("completion"))
        self.assertTrue(NotificationPreferences().allows("completion"))

    def test_a_notifier_that_raises_does_not_break_the_turn(self):
        self._manifesto()

        def explode(*_a, **_k):
            raise RuntimeError("telegram caiu")

        resultado = sv.run({"session_id": "s1"}, collector=lambda **_: cc.Evidence(),
                           notifier=explode)
        self.assertEqual(resultado.verdict.state, cc.COMPLETED)
        self.assertFalse(resultado.notified)


class MessageTests(StopVerifierTestCase):
    def test_the_completion_message_names_the_task_and_the_test_result(self):
        self._manifesto()
        self._executa()
        texto = self.notificador.mensagens[0]["texto"]
        self.assertIn("entregar a coisa", texto)
        self.assertIn("pytest tests/", texto)
        self.assertIn("471 passed", texto)

    def test_the_message_states_the_final_state_in_words(self):
        self._manifesto()
        self._executa()
        self.assertIn("Concluído com sucesso", self.notificador.mensagens[0]["texto"])

    def test_a_warning_run_says_so_instead_of_claiming_plain_success(self):
        self._manifesto()
        self.store.record_test("s1", "harness", exit_code=None, status="unavailable",
                               summary="sem rede")
        self._executa()
        texto = self.notificador.mensagens[0]["texto"]
        self.assertIn("ressalvas", texto)
        self.assertIn("harness", texto)
        self.assertNotIn("Concluído com sucesso", texto)

    def test_a_blocked_message_says_what_is_missing(self):
        self._manifesto((("f1", "done"),), evidence=["falta.py"])
        self._executa(evidencia=cc.Evidence(missing_files=("falta.py",)))
        texto = self.notificador.mensagens[0]["texto"]
        self.assertIn("Bloqueado", texto)
        self.assertIn("falta.py", texto)

    def test_the_message_counts_pending_suggestions(self):
        self._manifesto()
        self.store.add_suggestion("s1", title="trocar X", why="mais simples")
        self._executa()
        texto = self.notificador.mensagens[0]["texto"]
        self.assertIn("1", texto)
        self.assertIn("sugest", texto)

    def test_the_pause_message_says_it_is_not_the_end_of_the_task(self):
        self._manifesto()
        self._executa(evidencia=cc.Evidence(governor_paused=True,
                                            governor_reason="usage_threshold",
                                            governor_reset_at="2026-07-29T18:00:00Z"))
        texto = self.notificador.mensagens[0]["texto"]
        self.assertIn("não representa conclusão", texto)
        self.assertIn("18:00", texto)

    def test_the_message_is_translated_when_the_interface_is_in_english(self):
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "en"
        try:
            self._manifesto()
            self._executa()
            self.assertIn("Completed successfully", self.notificador.mensagens[0]["texto"])
        finally:
            os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)

    def test_the_message_stays_within_the_telegram_limit(self):
        self._manifesto((("f1", "done"),), evidence=[f"arquivo_{i}.py" for i in range(400)])
        self._executa(evidencia=cc.Evidence(
            missing_files=tuple(f"arquivo_{i}.py" for i in range(400))))
        self.assertLessEqual(len(self.notificador.mensagens[0]["texto"]), 4096)


class AuditTests(StopVerifierTestCase):
    def test_every_cycle_is_recorded_with_its_decision(self):
        self._manifesto()
        self._executa()
        linhas = [json.loads(l) for l in
                  (self.tmp / "gatekeeper-suite" / "telemetry.jsonl").read_text(
                      encoding="utf-8").splitlines() if l.strip()]
        ciclos = [l for l in linhas if l.get("event") == "completion_verified"]
        self.assertEqual(len(ciclos), 1)
        propriedades = ciclos[0]["properties"]
        self.assertEqual(propriedades["state"], cc.COMPLETED)
        self.assertIn("notified", propriedades)
        self.assertIn("evidenceCount", propriedades)

    def test_the_audit_records_the_reason_the_run_was_not_completed(self):
        self._manifesto((("f1", "planned"),))
        self._executa()
        texto = (self.tmp / "gatekeeper-suite" / "telemetry.jsonl").read_text(encoding="utf-8")
        self.assertIn("PENDING_WORK", texto)

    def test_the_verify_cycle_counter_advances(self):
        self._manifesto((("f1", "planned"),))
        self._executa()
        self._executa()
        self.assertEqual(self.store.load("s1").verify_cycles, 2)

    def test_a_completed_run_does_not_keep_counting_cycles(self):
        # Contar ciclo em execucao encerrada gastaria o teto sem trabalho nenhum acontecendo.
        self._manifesto()
        self._executa()
        self._executa()
        self.assertEqual(self.store.load("s1").verify_cycles, 0)


class FailSafeTests(StopVerifierTestCase):
    def test_a_collector_that_raises_never_breaks_the_turn(self):
        self._manifesto()

        def explode(**_):
            raise RuntimeError("disco sumiu")

        resultado = sv.run({"session_id": "s1"}, collector=explode, notifier=self.notificador)
        self.assertEqual(resultado.verdict.state, cc.BLOCKED,
                         "coleta que falhou nao pode virar conclusao")

    def test_a_corrupt_manifest_is_treated_as_absent(self):
        self._manifesto()
        rm.manifest_path("s1").write_text("{ truncado", encoding="utf-8")
        self.assertIsNone(self._executa().verdict)

    def test_main_returns_zero_even_on_a_broken_payload(self):
        self.assertEqual(sv.main(stdin_text="{ nao e json"), 0)


if __name__ == "__main__":
    unittest.main()
