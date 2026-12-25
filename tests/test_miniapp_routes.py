"""Handlers HTTP da Mini App, testados como funcoes puras (sem socket)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

PLANO = "# Plano\n\nfazer.\n"
UID = 987654321
VERIFIED = VerifiedInitData(user_id=UID, auth_date=1)


def _registra_viva(session_id: str) -> None:
    """Rodada 10: sessao aberta = processo vivo no registro do Claude Code, nao manifesto."""
    import json as _json
    base = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "sessions"
    base.mkdir(parents=True, exist_ok=True)
    (base / f"{session_id}.json").write_text(_json.dumps({
        "pid": os.getpid(), "sessionId": session_id, "cwd": "C:\\p", "kind": "interactive",
        "entrypoint": "cli", "status": "idle", "startedAt": 1000}), encoding="utf-8")


class PlanCurrentRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_plano_e_404_com_code(self):
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 404)
        self.assertEqual(corpo, {"ok": False, "code": "no_cycle"})

    def test_com_plano_devolve_texto_e_hash(self):
        arquivo = self.tmp / "p.md"
        arquivo.write_text(PLANO, encoding="utf-8")
        ciclo, rev, _ = self.store.capture(session_id="s", prompt_id="p", cwd="", plan=PLANO,
                                           plan_file_path=str(arquivo))
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.store.close()
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["hash"], rev.revision_hash)
        self.assertEqual(corpo["plan"], PLANO)
        self.assertEqual(corpo["round"], 1)
        self.assertTrue(corpo["ok"])

    def test_register_all_registra_plan_current(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/plan/current"), s.rotas)


class ConfigRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cfg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        os.environ.pop("GATEKEEPER_LIVE", None)
        self.set = routes.make_config_set(str(UID))
        self.undo = routes.make_config_undo(str(UID))

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_toggle_bool_editavel_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 200, corpo)
        self.assertTrue(corpo["ok"])
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "true")

    def test_chave_nao_editavel_e_403(self):
        status, corpo = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_REMOTE_CHAT_ID")
        self.assertEqual(status, 403)
        self.assertFalse(corpo["ok"])

    def test_chave_desconhecida_e_404(self):
        status, _c = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_NAO_EXISTE")
        self.assertEqual(status, 404)

    def test_critica_sem_confirm_e_409(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced"}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 409)
        self.assertEqual(corpo["code"], "confirm_required")

    def test_critica_com_confirm_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced", "confirm": True}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 200, corpo)

    def test_usuario_diferente_do_autorizado_e_403(self):
        outro = VerifiedInitData(user_id=1, auth_date=1)
        status, _c = self.set(outro, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 403)

    def test_valor_invalido_e_400(self):
        status, corpo = self.set(VERIFIED, {"value": "talvez"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 400)
        self.assertFalse(corpo["ok"])

    def test_undo_reaplica_o_anterior(self):
        self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        status, corpo = self.undo(VERIFIED, {"index": 0})
        self.assertEqual(status, 200, corpo)
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "false")

    def test_undo_indice_invalido_e_404(self):
        status, _c = self.undo(VERIFIED, {"index": 99})
        self.assertEqual(status, 404)

    def test_daemon_restart_chama_monitor(self):
        with mock.patch("governor.monitor.restart_daemon", return_value="daemon reiniciado") as r:
            status, corpo = routes.daemon_restart(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "detail": "daemon reiniciado"}))
        r.assert_called_once()

    def test_register_all_registra_config(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("POST", "/v1/miniapp/config/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/config/undo"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/daemon/restart"), s.rotas)


class CardRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cards-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _card(self, kind="question", options=None, payload=None):
        from suite_core.miniapp import decision_inbox as inbox
        opts = options if options is not None else [["A", "B"]]
        carga = payload if payload is not None else {"questions": [{"header": "H", "options": ["A", "B"]}]}
        return inbox.post_card(kind, carga, opts, 60.0)

    def test_get_card_open(self):
        card = self._card()
        status, corpo = routes.card_get(VERIFIED, {}, card.id)
        self.assertEqual(status, 200)
        self.assertEqual((corpo["id"], corpo["kind"], corpo["state"]), (card.id, "question", "open"))

    def test_get_card_inexistente_e_404(self):
        self.assertEqual(routes.card_get(VERIFIED, {}, "x" * 20)[0], 404)

    def test_get_card_expoe_acao_de_estado_pendente(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = self._card(kind="permission", options=["a", "d", "l"], payload={"auto": False, "floor": "strict"})
        self.assertIsNone(routes.card_get(VERIFIED, {}, card.id)[1]["pending_state_action"])
        inbox.post_state_action(card.id, "U")
        self.assertEqual(routes.card_get(VERIFIED, {}, card.id)[1]["pending_state_action"], "U")

    def test_answer_question_valida_forma(self):
        card = self._card()
        self.assertEqual(routes.card_answer(VERIFIED, {"answers": {"0": [5]}}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"answers": {}}, card.id)[0], 400)
        status, corpo = routes.card_answer(VERIFIED, {"answers": {"0": [1]}}, card.id)
        self.assertEqual((status, corpo["ok"]), (200, True))
        status, corpo = routes.card_answer(VERIFIED, {"answers": {"0": [0]}}, card.id)
        self.assertEqual((status, corpo["code"]), (409, "not_open"))

    def test_answer_question_outro_e_nota(self):
        # Rodada 11: "Outro" com texto livre e nota por pergunta, como no prompt do Claude Code.
        from suite_core.miniapp import decision_inbox as inbox
        card = self._card()
        corpo = {"answers": {"0": {"options": [], "other": "nenhuma, use X", "notes": "pensei\nmelhor"}}}
        self.assertEqual(routes.card_answer(VERIFIED, corpo, card.id)[0], 200)
        carga = inbox.take(card.id)
        self.assertEqual(carga["answers"], {"0": []})
        self.assertEqual(carga["other"], {"0": "nenhuma, use X"})
        self.assertEqual(carga["notes"], {"0": "pensei\nmelhor"})

    def test_answer_question_formato_novo_recusa_o_invalido(self):
        card = self._card()
        for ruim in ({"0": {"options": []}},                          # nada escolhido nem escrito
                     {"0": {"options": [0], "other": "x" * 2001}},   # texto acima do teto
                     {"0": {"options": [0], "notes": 5}},             # nota nao e texto
                     {"0": {"options": [9]}}):                        # indice fora
            self.assertEqual(routes.card_answer(VERIFIED, {"answers": ruim}, card.id)[0], 400, ruim)

    def test_answer_question_remove_controles_do_texto(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = self._card()
        corpo = {"answers": {"0": {"options": [1], "other": "a\x1b[31mb\x00c"}}}
        self.assertEqual(routes.card_answer(VERIFIED, corpo, card.id)[0], 200)
        self.assertEqual(inbox.take(card.id)["other"], {"0": "a[31mbc"})

    def test_answer_plan(self):
        card = self._card(kind="plan", options=["execute", "modify"], payload={})
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "auto_review"}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "modify", "feedback": "x" * 12001}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "modify", "feedback": "trocar y"}, card.id)[0], 200)

    def test_answer_permission(self):
        card = self._card(kind="permission", options=["a", "d", "l"], payload={})
        self.assertEqual(routes.card_answer(VERIFIED, {"decision": "A"}, card.id)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"decision": "d"}, card.id)[0], 200)

    def test_answer_permission_com_feedback_opcional(self):
        # Fase 12 do redesign de UX (Rodada 2): permission ganha anotacao de texto livre opcional,
        # mesmo padrao ja usado por plan -- nunca decide nada, so acompanha a decisao.
        card = self._card(kind="permission", options=["a", "d", "l"], payload={})
        self.assertEqual(
            routes.card_answer(VERIFIED, {"decision": "d", "feedback": "x" * 5000}, card.id)[0],
            400, "feedback acima do limite rejeita a resposta inteira")
        card2 = self._card(kind="permission", options=["a", "d", "l"], payload={})
        status, corpo = routes.card_answer(VERIFIED, {"decision": "a", "feedback": "contexto extra"}, card2.id)
        self.assertEqual(status, 200)
        from suite_core.miniapp import decision_inbox as inbox
        self.assertEqual(inbox.read(card2.id)["answer"]["payload"],
                         {"decision": "a", "feedback": "contexto extra"})

    def test_answer_permission_sem_feedback_continua_funcionando(self):
        card = self._card(kind="permission", options=["a", "d", "l"], payload={})
        status, corpo = routes.card_answer(VERIFIED, {"decision": "l"}, card.id)
        self.assertEqual(status, 200)
        from suite_core.miniapp import decision_inbox as inbox
        self.assertEqual(inbox.read(card.id)["answer"]["payload"], {"decision": "l", "feedback": ""})

    def test_get_card_answered_mostra_estado(self):
        card = self._card(kind="plan", options=["execute"], payload={})
        routes.card_answer(VERIFIED, {"value": "execute"}, card.id)
        self.assertEqual(routes.card_get(VERIFIED, {}, card.id)[1]["state"], "answered")

    def test_register_all_registra_cards(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/cards/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/cards-answer/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/cards-action/*"), s.rotas)


class CardActionRouteTests(unittest.TestCase):
    """Fase 2 do redesign de UX: canal de estado (A/U/B/C) — nao decide, so enfileira."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cardaction-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _card(self, kind="permission", options=None, payload=None):
        from suite_core.miniapp import decision_inbox as inbox
        opts = options if options is not None else ["a", "d", "l"]
        carga = payload if payload is not None else {"auto": False, "floor": "strict"}
        return inbox.post_card(kind, carga, opts, 60.0)

    def test_acao_valida_em_card_permission_open_e_200(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = self._card()
        status, corpo = routes.card_action(VERIFIED, {"action": "A"}, card.id)
        self.assertEqual((status, corpo["ok"]), (200, True))
        self.assertEqual(inbox.take_state_action(card.id), "A")

    def test_acao_fora_do_conjunto_e_400(self):
        card = self._card()
        self.assertEqual(routes.card_action(VERIFIED, {"action": "X"}, card.id)[0], 400)
        self.assertEqual(routes.card_action(VERIFIED, {}, card.id)[0], 400)

    def test_card_inexistente_e_404(self):
        self.assertEqual(routes.card_action(VERIFIED, {"action": "A"}, "x" * 20)[0], 404)

    def test_card_nao_permission_e_404(self):
        card = self._card(kind="question", options=[["A", "B"]], payload={})
        self.assertEqual(routes.card_action(VERIFIED, {"action": "A"}, card.id)[0], 404)

    def test_card_fechado_e_409(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = self._card()
        inbox.answer(card.id, {"decision": "a"}, str(UID))
        self.assertEqual(routes.card_action(VERIFIED, {"action": "A"}, card.id)[0], 409)


class PollCapTests(unittest.TestCase):
    def test_default_e_grampeado(self):
        from suite_core.miniapp import poll_cap
        with mock.patch("suite_core.config_registry.effective", return_value=("5", "default")):
            self.assertEqual(poll_cap.poll_cap_s(), 5)
        with mock.patch("suite_core.config_registry.effective", return_value=("1", "x")):
            self.assertEqual(poll_cap.poll_cap_s(), 2)
        with mock.patch("suite_core.config_registry.effective", return_value=("99", "x")):
            self.assertEqual(poll_cap.poll_cap_s(), 25)
        with mock.patch("suite_core.config_registry.effective", side_effect=RuntimeError):
            self.assertEqual(poll_cap.poll_cap_s(), 25)


class PendingRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-pending-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_card_e_lista_vazia(self):
        status, corpo = routes.pending(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "cards": []}))

    def test_com_card_aberto_devolve_id_e_kind(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = inbox.post_card("permission", {}, ["a", "d", "l"], 300.0)
        status, corpo = routes.pending(VERIFIED, {})
        self.assertEqual(status, 200)
        [item] = corpo["cards"]
        self.assertEqual({k: item[k] for k in ("id", "kind", "sessionId", "label")},
                         {"id": card.id, "kind": "permission", "sessionId": "", "label": ""})

    def test_com_varios_cards_abertos_devolve_todos(self):
        # Fase 11 do redesign de UX (Rodada 2): Home lista TODAS as decisoes pendentes, nao so a
        # mais recente -- pending() nao pode mais colapsar list_open() num item so.
        from suite_core.miniapp import decision_inbox as inbox
        a = inbox.post_card("permission", {}, ["a", "d", "l"], 300.0, session_id="sess-a")
        b = inbox.post_card("question", {}, [["x"]], 300.0, session_id="sess-b")
        status, corpo = routes.pending(VERIFIED, {})
        self.assertEqual(status, 200)
        ids = {c["id"] for c in corpo["cards"]}
        self.assertEqual(ids, {a.id, b.id})

    def test_register_all_registra_pending(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/pending"), s.rotas)


class SessionsRouteTests(unittest.TestCase):
    """Fase 11 do redesign de UX (Rodada 2): Status lista TODAS as sessoes ativas, nao so a
    'melhor' entre elas -- ManifestStore.open_runs() ja devolve a lista completa."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-sessions-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_sessao_aberta_e_lista_vazia(self):
        status, corpo = routes.sessions(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "sessions": []}))

    def test_lista_sessoes_abertas_com_fase_corrente(self):
        from suite_core.run_manifest import ManifestStore
        loja = ManifestStore()
        loja.open_run(session_id="sess-1", goal="objetivo um", plan_path="p",
                      phases=[{"id": "f1", "title": "Fase 1"}], planned_tests=(), acceptance=())
        loja.record_phase("sess-1", "f1", "running")
        loja.open_run(session_id="sess-2", goal="objetivo dois", plan_path="p",
                      phases=[{"id": "f1", "title": "Fase A"}], planned_tests=(), acceptance=())
        _registra_viva("sess-1")
        _registra_viva("sess-2")
        status, corpo = routes.sessions(VERIFIED, {})
        self.assertEqual(status, 200)
        por_sessao = {s["sessionId"]: s for s in corpo["sessions"]}
        self.assertEqual(set(por_sessao), {"sess-1", "sess-2"})
        self.assertEqual(por_sessao["sess-1"]["goal"], "objetivo um")
        self.assertIn("f1: Fase 1", por_sessao["sess-1"]["currentPhase"])


class DashboardRouteTests(unittest.TestCase):
    """Rodada 5, Fase 3: agrega janelas de uso da conta + sessoes ativas com status/tempo/
    tokens/% estimado numa chamada so."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-dashboard-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _abre_sessao(self, session_id, *, created_at=None, updated_at=None, viva=True):
        from suite_core.run_manifest import ManifestStore, manifest_path
        if viva:
            _registra_viva(session_id)
        loja = ManifestStore()
        loja.open_run(session_id=session_id, goal="g-" + session_id, plan_path="p",
                      phases=[{"id": "f1", "title": "Fase 1"}], planned_tests=(), acceptance=())
        if created_at or updated_at:
            # `_persist()` sempre reescreve `updatedAt` pra agora -- pra simular um manifesto de
            # verdade zumbi (processo morto, ninguem mais toca o arquivo), edita o JSON no disco
            # direto, sem passar por `ManifestStore._write()`.
            import json
            caminho = manifest_path(session_id)
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            if created_at:
                dados["createdAt"] = created_at
            if updated_at:
                dados["updatedAt"] = updated_at
            caminho.write_text(json.dumps(dados), encoding="utf-8")

    def test_sem_janela_gravada_e_sem_sessao_devolve_vazio(self):
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertIsNone(corpo["usage"]["fiveHour"])
        self.assertIsNone(corpo["usage"]["sevenDay"])
        self.assertFalse(corpo["waitingReset"])
        self.assertEqual(corpo["sessions"], [])

    def test_janelas_gravadas_aparecem_reais(self):
        from governor.config import load_config
        from governor.state_store import GlobalPauseStateStore
        GlobalPauseStateStore(load_config()).record_windows({
            "five_hour": {"utilization": 12.5, "resetsAt": "2026-09-17T20:00:00+00:00"},
            "seven_day": {"utilization": 40.0, "resetsAt": "2026-09-20T00:00:00+00:00"},
        })
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["usage"]["fiveHour"]["utilization"], 12.5)
        self.assertEqual(corpo["usage"]["sevenDay"]["utilization"], 40.0)

    def test_governor_desligado_avisa_e_nao_mostra_uso_velho(self):
        from governor.config import load_config
        from governor.state_store import GlobalPauseStateStore
        from suite_core.paths import atomic_write_json, settings_path
        loja = GlobalPauseStateStore(load_config())
        loja.record_windows({"five_hour": {"utilization": 99.0}, "seven_day": {"utilization": 40.0}})
        loja.mark_waiting_for_reset(99.0, None)
        self.assertTrue(routes.dashboard(VERIFIED, {})[1]["governorEnabled"])
        atomic_write_json(settings_path(), {"env": {"GOVERNOR_ENABLED": "false"}})
        corpo = routes.dashboard(VERIFIED, {})[1]
        self.assertEqual((corpo["governorEnabled"], corpo["waitingReset"]), (False, False))
        self.assertEqual(corpo["usage"], {"fiveHour": None, "sevenDay": None})

    def test_estado_esperando_reset_marca_todas_as_sessoes(self):
        from governor.config import load_config
        from governor.state_store import GlobalPauseStateStore
        GlobalPauseStateStore(load_config()).mark_waiting_for_reset(99.0, "2026-09-20T00:00:00+00:00")
        self._abre_sessao("sess-1")
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertTrue(corpo["waitingReset"])
        self.assertEqual(corpo["sessions"][0]["status"], "waiting_reset")

    def test_sessao_parada_diz_como_terminou(self):
        from suite_core import session_outcome as so
        self._abre_sessao("sess-1")

        def lida(atividade):
            with mock.patch.object(routes, "_atividade", return_value=atividade):
                return routes.dashboard(VERIFIED, {})[1]["sessions"][0]
        self.assertEqual(lida("idle")["outcome"], "unverified", "sem veredito nunca vira concluida")
        so.record("sess-1", so.INCOMPLETE, reason="faltou", pending=["criar a tela"])
        self.assertEqual((lida("idle")["outcome"], lida("idle")["outcomePending"]), ("incomplete", ["criar a tela"]))
        self.assertEqual(lida("busy")["outcome"], "")
        so.note_prompt("sess-1")
        self.assertEqual(lida("idle")["outcome"], "unverified")

    def test_sessao_pausada_por_sessao_aparece_paused(self):
        from suite_core.miniapp import session_pause
        self._abre_sessao("sess-1")
        session_pause.pause("sess-1")
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(corpo["sessions"][0]["status"], "paused")

    def test_sessao_sem_pausa_aparece_running(self):
        self._abre_sessao("sess-1")
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(corpo["sessions"][0]["status"], "running")

    def test_sessao_zumbi_sem_atualizacao_recente_e_excluida(self):
        # Rodada 10: o criterio deixou de ser a idade do manifesto. Zumbi = sem processo vivo.
        self._abre_sessao("sess-velha", updated_at="2020-01-01T00:00:00+0000", viva=False)
        self._abre_sessao("sess-nova")
        status, corpo = routes.dashboard(VERIFIED, {})
        ids = {s["sessionId"] for s in corpo["sessions"]}
        self.assertEqual(ids, {"sess-nova"})

    def test_percentual_estimado_e_proporcional_aos_tokens_e_rotulado(self):
        from suite_core.miniapp import session_usage as su
        from governor.config import load_config
        from governor.state_store import GlobalPauseStateStore
        GlobalPauseStateStore(load_config()).record_windows({
            "seven_day": {"utilization": 40.0, "resetsAt": None},
        })
        self._abre_sessao("sess-a")
        self._abre_sessao("sess-b")

        def _tokens(session_id):
            total = {"sess-a": 300, "sess-b": 100}.get(session_id, 0)
            return su.SessionTokens(session_id=session_id, input_tokens=total, available=True)

        with mock.patch("suite_core.miniapp.session_usage.tokens_for_session", side_effect=_tokens):
            status, corpo = routes.dashboard(VERIFIED, {})
        por_sessao = {s["sessionId"]: s for s in corpo["sessions"]}
        # sess-a: 300/400 * 40 = 30.0 ; sess-b: 100/400 * 40 = 10.0
        self.assertEqual(por_sessao["sess-a"]["estimatedPercent"], 30.0)
        self.assertEqual(por_sessao["sess-b"]["estimatedPercent"], 10.0)
        self.assertTrue(por_sessao["sess-a"]["estimated"])
        self.assertEqual(por_sessao["sess-a"]["tokens"], 300)

    def test_sem_utilizacao_semanal_percentual_e_none_nao_zero(self):
        self._abre_sessao("sess-1")
        status, corpo = routes.dashboard(VERIFIED, {})
        self.assertIsNone(corpo["sessions"][0]["estimatedPercent"])
        self.assertFalse(corpo["sessions"][0]["estimated"])

    def test_register_all_registra_dashboard(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/dashboard"), s.rotas)


class SessionsPauseRouteTests(unittest.TestCase):
    """Rodada 5, Fase 1: trava por sessao, aditiva -- essas rotas nunca tocam a pausa global."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-sessions-pause-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _abre_sessao(self, session_id):
        from suite_core.run_manifest import ManifestStore
        _registra_viva(session_id)
        ManifestStore().open_run(session_id=session_id, goal="g", plan_path="p",
                                 phases=[{"id": "f1", "title": "Fase 1"}], planned_tests=(),
                                 acceptance=())

    def test_pause_sessao_desconhecida_404(self):
        status, corpo = routes.sessions_pause(VERIFIED, {}, "nao-existe")
        self.assertEqual((status, corpo["ok"]), (404, False))

    def test_pause_e_resume_de_sessao_existente(self):
        from suite_core.miniapp import session_pause
        self._abre_sessao("sess-1")
        status, corpo = routes.sessions_pause(VERIFIED, {"reason": "teste"}, "sess-1")
        self.assertEqual((status, corpo), (200, {"ok": True}))
        self.assertTrue(session_pause.is_paused("sess-1"))
        status, corpo = routes.sessions_resume(VERIFIED, {}, "sess-1")
        self.assertEqual((status, corpo), (200, {"ok": True, "continued": False}))
        self.assertFalse(session_pause.is_paused("sess-1"))

    def _inbox(self, sid):
        pasta = self.tmp / "gatekeeper-suite" / "inbox" / sid
        return sorted(pasta.glob("*.json")) if pasta.is_dir() else []

    def test_retomar_depois_do_turno_encerrado_manda_continue(self):
        # GATE-20261104-01: a barreira encerrou o turno no teto; retomar devolve o fio.
        from suite_core.miniapp import session_pause
        (self.tmp / "gatekeeper_secret.key").write_text("k" * 64, encoding="utf-8")
        self._abre_sessao("sess-1")
        session_pause.pause("sess-1")
        self.assertTrue(session_pause.mark_stopped("sess-1"))
        status, corpo = routes.sessions_resume(VERIFIED, {}, "sess-1")
        self.assertEqual((status, corpo), (200, {"ok": True, "continued": True}))
        self.assertEqual(len(self._inbox("sess-1")), 1)
        self.assertFalse(session_pause.stopped_turn("sess-1"))

    def test_retomar_sem_turno_encerrado_nao_manda_nada(self):
        (self.tmp / "gatekeeper_secret.key").write_text("k" * 64, encoding="utf-8")
        self._abre_sessao("sess-1")
        routes.sessions_pause(VERIFIED, {}, "sess-1")
        routes.sessions_resume(VERIFIED, {}, "sess-1")
        self.assertEqual(self._inbox("sess-1"), [])

    def test_sessao_ocupada_nao_recebe_continue(self):
        import json as _json
        from suite_core.miniapp import session_pause
        (self.tmp / "gatekeeper_secret.key").write_text("k" * 64, encoding="utf-8")
        self._abre_sessao("sess-1")
        arq = self.tmp / "sessions" / "sess-1.json"
        dados = _json.loads(arq.read_text(encoding="utf-8"))
        arq.write_text(_json.dumps({**dados, "status": "busy"}), encoding="utf-8")
        session_pause.pause("sess-1")
        session_pause.mark_stopped("sess-1")
        _status, corpo = routes.sessions_resume(VERIFIED, {}, "sess-1")
        self.assertFalse(corpo["continued"])
        self.assertEqual(self._inbox("sess-1"), [])

    def test_pausar_uma_sessao_nao_aparece_na_outra(self):
        from suite_core.miniapp import session_pause
        self._abre_sessao("sess-1")
        self._abre_sessao("sess-2")
        routes.sessions_pause(VERIFIED, {}, "sess-1")
        self.assertTrue(session_pause.is_paused("sess-1"))
        self.assertFalse(session_pause.is_paused("sess-2"))

    def test_register_all_registra_as_rotas_novas(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("POST", "/v1/miniapp/sessions-pause/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/sessions-resume/*"), s.rotas)

    def test_register_all_registra_sessions(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/sessions"), s.rotas)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class PlanoPorSessaoTests(unittest.TestCase):
    """Rodada 10: o card mostra o plano da PROPRIA sessao. Baseline: o mais recente global."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-plan-sess-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plano(self, sessao, texto):
        caminho = self.tmp / f"{sessao}.md"
        caminho.write_text(texto, encoding="utf-8")
        ciclo, _rev, _ = self.store.capture(session_id=sessao, prompt_id="p", cwd="", plan=texto,
                                            plan_file_path=str(caminho))
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)

    def test_cada_sessao_ve_o_proprio_plano(self):
        self._plano("sess-a", "# Plano A\n")
        self._plano("sess-b", "# Plano B\n")
        _st, a = routes.plan_current(VERIFIED, {}, "sess-a")
        _st, b = routes.plan_current(VERIFIED, {}, "sess-b")
        self.assertIn("Plano A", a["plan"])
        self.assertIn("Plano B", b["plan"])
        self.assertEqual(routes.plan_current(VERIFIED, {}, "sess-c")[0], 404)
