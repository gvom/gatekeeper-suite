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
        # Default do produto virou en (2026-08-20); os asserts destas classes sao
        # literais pt, entao o idioma e FIXADO aqui (o teste dedicado ao en seta
        # a variavel por conta propria e sobrescreve este valor).
        self._lang_anterior = os.environ.get("GATEKEEPER_UI_LANGUAGE")
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        self.addCleanup(lambda: (os.environ.update(
            {"GATEKEEPER_UI_LANGUAGE": self._lang_anterior})
            if self._lang_anterior else
            os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)))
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

    def test_a_reentrant_stop_still_verifies_and_announces_the_result(self):
        # Medido em execucao real: o `Stop` seguinte a um bloqueio chega com `stop_hook_active`
        # verdadeiro. Voltar imediatamente calava a conclusao do trabalho que a propria retomada
        # pediu — o bloqueio funcionava e o resultado nunca era anunciado.
        self._manifesto()
        resultado = sv.run({"session_id": "s1", "stop_hook_active": True},
                           collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        self.assertEqual(resultado.verdict.state, cc.COMPLETED)
        self.assertEqual(len(self.notificador.mensagens), 1)

    def test_a_payload_without_a_session_id_does_nothing(self):
        self._manifesto()
        resultado = sv.run({"cwd": str(self.tmp)}, collector=lambda **_: cc.Evidence(),
                           notifier=self.notificador)
        self.assertIsNone(resultado.verdict)

    def test_an_accented_reason_survives_a_cp1252_console(self):
        # O `reason` e acentuado e o Claude Code le este stdout como JSON UTF-8. Sem forcar a
        # codificacao, o `print` morre no Windows e a retomada desaparece.
        import subprocess
        self._manifesto((("f1", "planned"),))
        resultado = subprocess.run(
            [sys.executable, str(ROOT / "stop_verifier.py")],
            input=json.dumps({"session_id": "s1", "cwd": str(self.tmp)}).encode("utf-8"),
            capture_output=True, timeout=120,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.tmp),
                 "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(resultado.returncode, 0, resultado.stderr.decode("utf-8", "replace"))
        resposta = json.loads(resultado.stdout.decode("utf-8"))
        self.assertEqual(resposta["decision"], "block")
        self.assertIn("f1", resposta["reason"])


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
    def test_the_completion_preference_silences_the_notice(self):
        """Critério verificável da Fase 6: preferência desligada → zero mensagens. A preferência
        é própria (`completion`), não carona no `recovery`."""
        import os as _os
        from unittest import mock
        from suite_core.notifications import NotificationPreferences
        with mock.patch.dict(_os.environ, {"GATEKEEPER_NOTIFY_COMPLETION": "false"},
                             clear=False):
            prefs = NotificationPreferences.from_env()
        self.assertFalse(prefs.allows("completion"),
                         "a preferencia de conclusao desligada nao calou o evento")

    def test_the_completion_message_is_a_label_not_content(self):
        """ETAPA-B Fase 6: a conclusão é RÓTULO — id curto da sessão + contagem de fases. O
        objetivo e os resultados de teste NÃO viajam: o chat tem superfície de acesso maior que
        o terminal, e um nome de cliente dentro do objetivo não tem por que chegar lá."""
        self._manifesto()
        self._executa()
        texto = self.notificador.mensagens[0]["texto"]
        self.assertNotIn("entregar a coisa", texto,
                         "o objetivo do manifesto vazou na notificacao de conclusao")
        self.assertNotIn("pytest tests/", texto)
        self.assertIn("s1", texto)
        self.assertIn("1/1", texto)

    def test_all_three_completion_states_are_label_only(self):
        """Parametrizada pelos TRÊS estados: uma guarda que só exercite COMPLETED deixaria a
        mutação que tira COMPLETED_WITH_WARNINGS da tupla devolver o objetivo ao chat exatamente
        na execução com ressalva."""
        from types import SimpleNamespace
        self._manifesto()
        manifesto = self.store.load("s1")
        for estado in ("COMPLETED", "COMPLETED_WITH_WARNINGS",
                       "COMPLETED_PENDING_SUGGESTIONS"):
            with self.subTest(estado=estado):
                veredito = SimpleNamespace(state=estado, reasons=("motivo interno",),
                                           pending_phases=(), warnings=("detalhe interno",),
                                           pending_suggestions=1)
                texto = sv.build_message(manifesto, veredito, lang="pt")
                self.assertNotIn("entregar a coisa", texto,
                                 f"{estado}: objetivo vazou")
                self.assertNotIn("motivo interno", texto, f"{estado}: reason vazou")
                self.assertNotIn("detalhe interno", texto, f"{estado}: warning vazou")

    def test_a_suggestion_count_that_becomes_text_fails_loudly(self):
        """O ramo label-only interpola `pending_suggestions` com `int(...)` de propósito: se o
        campo um dia virar tupla de TEXTOS, falhar alto é o contrato — interpolar despejaria o
        conteúdo no chat."""
        from types import SimpleNamespace
        self._manifesto()
        manifesto = self.store.load("s1")
        veredito = SimpleNamespace(state="COMPLETED", reasons=(), pending_phases=(),
                                   warnings=(), pending_suggestions=("texto de sugestao",))
        with self.assertRaises((TypeError, ValueError)):
            sv.build_message(manifesto, veredito, lang="pt")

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
        # Fase 6: conclusao (mesmo com ressalvas) e rotulo — a CONTAGEM de ressalvas viaja, o
        # conteudo delas nao.
        self.assertNotIn("harness", texto)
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


class ResumeTests(StopVerifierTestCase):
    """Retomada automática por `decision: block`, confirmada pela sonda da Fase 1."""

    def test_pending_work_reopens_the_execution(self):
        self._manifesto((("f1", "done"), ("f2", "planned")))
        resposta = self._executa().response
        self.assertEqual(resposta["decision"], "block")

    def test_the_reason_names_exactly_what_is_missing(self):
        self._manifesto((("f1", "done"), ("f2", "planned")))
        motivo = self._executa().response["reason"]
        self.assertIn("f2", motivo)
        self.assertNotIn("f1", motivo, "nomear fase concluida convidaria a refazer trabalho")

    def test_the_reason_names_a_test_that_was_never_run(self):
        self.store.open_run(session_id="s1", goal="g", plan_path="/p.md",
                            phases=[{"id": "f1", "title": "f1"}],
                            planned_tests=["pytest tests/"], acceptance=[])
        self.store.record_phase("s1", "f1", "done")
        motivo = self._executa().response["reason"]
        self.assertIn("pytest tests/", motivo)

    def test_the_reason_carries_the_last_error_of_a_blocked_phase(self):
        self._manifesto((("f1", "planned"),))
        self.store.record_phase("s1", "f1", "blocked", error="ImportError: falta modulo x")
        motivo = self._executa().response["reason"]
        self.assertIn("ImportError", motivo)

    def test_the_reason_forbids_widening_the_scope(self):
        self._manifesto((("f1", "planned"),))
        motivo = self._executa().response["reason"].lower()
        self.assertIn("escopo", motivo)

    def test_a_completed_run_is_not_reopened(self):
        self._manifesto()
        self.assertIsNone(self._executa().response)

    def test_a_governor_pause_never_reopens_the_execution(self):
        # Quem retoma da pausa e o governor. Bloquear aqui faria o agente girar contra o limite.
        self._manifesto((("f1", "planned"),))
        resultado = self._executa(evidencia=cc.Evidence(governor_paused=True,
                                                        governor_reason="usage_threshold"))
        self.assertIsNone(resultado.response)

    def test_a_pending_permission_never_reopens_the_execution(self):
        # Retomar por cima de um pedido aberto contornaria a autorizacao.
        self._manifesto((("f1", "planned"),))
        resultado = self._executa(evidencia=cc.Evidence(pending_permission="Edit x.py"))
        self.assertIsNone(resultado.response)

    def test_a_live_subagent_never_reopens_the_execution(self):
        self._manifesto((("f1", "planned"),))
        resultado = self._executa(evidencia=cc.Evidence(live_subagents=1,
                                                        subagent_detection_reliable=True))
        self.assertIsNone(resultado.response)

    def test_a_reentrant_stop_never_reopens_the_execution(self):
        self._manifesto((("f1", "planned"),))
        resultado = sv.run({"session_id": "s1", "stop_hook_active": True},
                           collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        self.assertIsNone(resultado.response)


class LoopGuardIntegrationTests(StopVerifierTestCase):
    """Os tetos só valem se as assinaturas de erro forem realmente persistidas entre ciclos."""

    def test_the_same_failure_twice_stops_instead_of_resuming_again(self):
        self._manifesto((("f1", "planned"),))
        self.store.record_phase("s1", "f1", "blocked", error="mesma falha exata")
        self.assertEqual(self._executa().response["decision"], "block")
        # Segunda volta: nada mudou, e insistir seria o laco.
        self.store.record_phase("s1", "f1", "blocked", error="mesma falha exata")
        segundo = self._executa()
        self.assertIsNone(segundo.response)
        self.assertEqual(segundo.verdict.state, cc.BLOCKED)

    def test_a_different_failure_is_still_worth_one_more_try(self):
        self._manifesto((("f1", "planned"),))
        self.store.record_phase("s1", "f1", "blocked", error="primeira falha")
        self._executa()
        self.store.record_phase("s1", "f1", "blocked", error="falha diferente")
        self.assertEqual(self._executa().response["decision"], "block")

    def test_waiting_does_not_burn_the_cycle_budget(self):
        # Esperar ferramenta ou pausa nao e ciclo de verificacao-retomada. Contar gastaria o teto
        # sem que nenhuma tentativa tivesse acontecido.
        self._manifesto((("f1", "planned"),))
        for _ in range(6):
            self._executa(evidencia=cc.Evidence(background_tasks=("bash-1",)))
        self.assertEqual(self.store.load("s1").verify_cycles, 0)
        self.assertEqual(self._executa().response["decision"], "block")

    def test_a_counter_that_does_not_persist_refuses_to_resume(self):
        # Um teto que nao persiste nao e teto: a execucao voltaria ao mesmo ponto para sempre.
        self._manifesto((("f1", "planned"),))
        original = rm.atomic_write_json
        rm.atomic_write_json = lambda *a, **k: None
        try:
            resultado = self._executa()
        finally:
            rm.atomic_write_json = original
        self.assertIsNone(resultado.response)
        self.assertEqual(self.store.load("s1").verify_cycles, 0)

    def test_the_reentrant_flag_is_recorded_for_audit(self):
        self._manifesto((("f1", "planned"),))
        sv.run({"session_id": "s1", "stop_hook_active": True},
               collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        texto = (self.tmp / "gatekeeper-suite" / "telemetry.jsonl").read_text(encoding="utf-8")
        self.assertIn('"reentrant":true', texto.replace(" ", ""))

    def test_pending_work_after_a_resume_goes_to_the_owner(self):
        # Nao posso bloquear de novo neste encadeamento, entao a pendencia e encaminhada em vez
        # de a sessao terminar em silencio.
        self._manifesto((("f1", "planned"),))
        resultado = sv.run({"session_id": "s1", "stop_hook_active": True},
                           collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        self.assertIsNone(resultado.response)
        self.assertEqual(len(self.notificador.mensagens), 1)
        self.assertIn("Retomada tentada", self.notificador.mensagens[0]["texto"])
        self.assertIn("f1", self.notificador.mensagens[0]["texto"])

    def test_the_post_resume_notice_is_sent_once_per_run_not_once_per_cycle(self):
        self._manifesto((("f1", "planned"),))
        for _ in range(4):
            sv.run({"session_id": "s1", "stop_hook_active": True},
                   collector=lambda **_: cc.Evidence(), notifier=self.notificador)
        self.assertEqual(len(self.notificador.mensagens), 1)

    def test_the_run_cycle_cap_hands_the_problem_over(self):
        self._manifesto((("f1", "planned"),))
        estados = []
        for _ in range(7):
            resultado = self._executa()
            estados.append(resultado.verdict.state)
        self.assertEqual(estados[-1], cc.BLOCKED)
        self.assertEqual(estados.count(cc.PENDING_WORK), 5,
                         "cinco retomadas e o teto declarado, nem mais nem menos")

    def test_reaching_the_cap_notifies_the_owner(self):
        self._manifesto((("f1", "planned"),))
        for _ in range(7):
            self._executa()
        self.assertEqual(len(self.notificador.mensagens), 1)
        self.assertIn("Bloqueado", self.notificador.mensagens[0]["texto"])


class RunStateTests(StopVerifierTestCase):
    def test_a_completed_run_records_the_completed_state(self):
        self._manifesto()
        self._executa()
        self.assertEqual(self.store.load("s1").state, "COMPLETED")

    def test_pending_work_records_pending_automatic_work(self):
        self._manifesto((("f1", "planned"),))
        self._executa()
        self.assertEqual(self.store.load("s1").state, "PENDING_AUTOMATIC_WORK")

    def test_a_governor_pause_records_the_pause_state(self):
        self._manifesto((("f1", "planned"),))
        self._executa(evidencia=cc.Evidence(governor_paused=True, governor_reason="x"))
        self.assertEqual(self.store.load("s1").state, "PAUSED_BY_GOVERNOR")

    def test_a_refused_transition_does_not_break_the_turn(self):
        # Depois de concluir, um `Stop` novo tentaria VERIFYING_COMPLETION a partir de COMPLETED,
        # que a tabela recusa de proposito. O veredito continua saindo.
        self._manifesto()
        self._executa()
        resultado = self._executa()
        self.assertEqual(resultado.verdict.state, cc.COMPLETED)
        self.assertEqual(self.store.load("s1").state, "COMPLETED")


class ScopeTests(StopVerifierTestCase):
    """O verificador não pode ampliar o que foi autorizado."""

    def test_a_phase_added_behind_the_store_refuses_to_resume(self):
        self._manifesto((("f1", "planned"),))
        manifesto = self.store.load("s1")
        adulterado = manifesto.to_dict()
        adulterado["phases"].append({"id": "intrusa", "title": "fase que ninguem aprovou",
                                     "status": "planned"})
        rm.manifest_path("s1").write_text(json.dumps(adulterado), encoding="utf-8")
        resultado = self._executa()
        self.assertEqual(resultado.verdict.state, cc.BLOCKED)
        self.assertIsNone(resultado.response)
        self.assertTrue(any("escopo" in r for r in resultado.verdict.reasons))

    def test_an_unchanged_scope_still_resumes(self):
        self._manifesto((("f1", "planned"),))
        self.assertTrue(self.store.load("s1").scope_intact())
        self.assertEqual(self._executa().response["decision"], "block")

    def test_a_pending_suggestion_is_never_turned_into_pending_work(self):
        self._manifesto()
        self.store.add_suggestion("s1", title="trocar X", why="mais simples")
        resultado = self._executa()
        self.assertIsNone(resultado.response, "sugestao nao autorizada nao vira requisito")
        self.assertEqual(resultado.verdict.state, cc.COMPLETED_PENDING_SUGGESTIONS)

    def test_a_manifest_without_a_recorded_scope_says_so(self):
        # Manifesto legado ou construido a mao: nao ha assinatura para comparar, e o veredito
        # registra a limitacao em vez de fingir que conferiu.
        self._manifesto((("f1", "planned"),))
        dados = self.store.load("s1").to_dict()
        dados["planSignature"] = ""
        rm.manifest_path("s1").write_text(json.dumps(dados), encoding="utf-8")
        resultado = self._executa()
        self.assertEqual(resultado.verdict.state, cc.PENDING_WORK)
        self.assertTrue(any("escopo" in w for w in resultado.verdict.warnings))


if __name__ == "__main__":
    unittest.main()
