"""Sessao parada pede decisao pelo chat e pela Mini App (GATE-20261223-08)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import stop_verifier as sv  # noqa: E402
from governor import config_trigger  # noqa: E402
from suite_core import session_auto, session_outcome as so, session_registry, stopped_card as sc  # noqa: E402
from suite_core.manifest_bootstrap import on_prompt  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox, routes  # noqa: E402
from suite_core.session_inbox import inbox_dir  # noqa: E402

PERGUNTA = "Achei dois caminhos.\n\n**Uso o banco A ou o banco B?**"


class SessaoParadaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parada-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "gatekeeper_secret.key").write_text("k" * 64, encoding="utf-8")
        for alvo in (mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "GATEKEEPER_UI_LANGUAGE": "pt",
                                                  "GATEKEEPER_REMOTE_CHAT_ID": "42"}),
                     mock.patch.object(session_registry, "find", side_effect=lambda s, **_k: self.viva)):
            alvo.start()
            self.addCleanup(alvo.stop)
        self.viva = session_registry.LiveSession("s1", 1, "/p", "n", "idle", 0, "cli")
        self.avisos, self.tg = [], []

    def para(self, texto=PERGUNTA, reentrante=False):
        def avisa(t, **k):
            self.avisos.append((t, k))
            return True
        return sv.run({"session_id": "s1", "cwd": str(self.tmp), "last_assistant_message": texto,
                       "stop_hook_active": reentrante}, notifier=avisa, publisher=lambda _m: True)

    def cartao(self):
        abertos = [c for c in inbox.list_open() if c["kind"] == sc.KIND]
        return abertos[0]["id"] if abertos else ""

    def entregues(self):
        return [json.loads(p.read_text(encoding="utf-8"))["text"] for p in inbox_dir("s1").glob("*.json")]

    def clica(self, letra, card):
        return config_trigger._handle({"callback_query": {"id": "q", "from": {"id": 42}, "data": f"z:{letra}:{card}",
                                                          "message": {"message_id": 7}}},
                                      lambda m, p, _t: self.tg.append((m, p)) or {"ok": True})

    def test_pergunta_em_prosa_gera_um_card_com_botoes(self):
        self.para()
        card = self.cartao()
        self.assertTrue(card)
        self.assertIn("banco A ou o banco B?", self.avisos[0][0])
        botoes = [b["callback_data"] for b in self.avisos[0][1]["reply_markup"]["inline_keyboard"][0]]
        self.assertEqual(botoes, [f"z:c:{card}", f"z:s:{card}"])
        self.assertTrue(all(len(b) <= 64 for b in botoes))
        self.assertEqual(so.load("s1")["outcome"], so.NEEDS_USER)
        self.para()
        self.assertEqual(len(self.avisos), 1, "o mesmo card aberto nao avisa de novo")

    def test_sem_a_fala_no_payload_le_o_fim_do_transcript(self):
        t = self.tmp / "t.jsonl"
        t.write_text("\n".join(json.dumps({"type": quem, "message": {"content": [{"type": "text", "text": txt}]}})
                               for quem, txt in (("user", "e isso?"), ("assistant", PERGUNTA), ("user", "não é?"))),
                     encoding="utf-8")
        self.assertEqual(sc.last_message({"transcript_path": str(t)}), PERGUNTA)

    def test_card_velho_some_quando_a_sessao_segue_ou_pergunta_outra_coisa(self):
        self.para()
        velho = self.cartao()
        self.para("Outra dúvida: **sigo com o plano B?**")
        self.assertNotEqual(self.cartao(), velho)
        self.assertEqual(len(self.avisos), 2)
        self.para("Tudo pronto.")
        self.assertEqual(self.cartao(), "")

    def test_falha_na_entrega_mantem_o_pedido(self):
        self.para()
        with mock.patch("suite_core.session_inbox.post", side_effect=OSError("disco")):
            self.assertFalse(sc.resolve(self.cartao(), "continue")[0])
        self.assertTrue(self.cartao())

    def test_clique_duplo_entrega_uma_vez(self):
        self.para()
        card = self.cartao()
        self.assertTrue(self.clica("c", card) and self.clica("c", card))
        self.assertEqual(self.entregues(), ["continue"])
        self.assertIn("já foi resolvido", self.tg[2][1]["text"])

    def test_parar_nao_reabre_a_sessao(self):
        self.para()
        self.clica("s", self.cartao())
        self.assertEqual((self.entregues(), self.cartao()), ([], ""))

    def test_clique_de_outra_pessoa_nao_vale(self):
        self.para()
        q = {"id": "q", "from": {"id": 7}, "data": f"z:c:{self.cartao()}"}
        self.assertFalse(sc.answer_callback(q, "42", lambda *_a: {"ok": True}))
        self.assertTrue(self.cartao())

    def test_texto_livre_pela_mini_app_chega_a_sessao(self):
        self.para()
        card, dono = self.cartao(), SimpleNamespace(user_id=42)
        self.assertEqual(routes.card_answer(dono, {"value": "continue", "text": "use o banco B"}, card)[0], 200)
        self.assertEqual(self.entregues(), ["use o banco B"])
        self.assertEqual(routes.card_answer(dono, {"value": "continue", "text": "x"}, card)[0], 409)

    def test_sessao_fechada_explica_e_guarda_o_card(self):
        self.para()
        self.viva = None
        dono = SimpleNamespace(user_id=42)
        self.assertEqual(routes.card_answer(dono, {"value": "continue"}, self.cartao())[1]["code"], "no_session")
        self.assertTrue(self.cartao())

    def test_acoes_so_mostra_parada_de_sessao_aberta(self):
        self.para()
        for vivas, esperado in (([self.viva], 1), ([], 0)):
            with mock.patch.object(session_registry, "live_sessions", return_value=vivas):
                self.assertEqual(len(routes.pending(None, {})[1]["cards"]), esperado)

    def test_continuar_em_sessao_que_ja_voltou_a_trabalhar_diz_isso(self):
        self.para()
        card = self.cartao()
        self.viva = session_registry.LiveSession("s1", 1, "/p", "n", "busy", 0, "cli")
        self.clica("c", card)
        self.assertIn("voltou a trabalhar", self.tg[0][1]["text"])
        self.assertEqual((self.entregues(), self.cartao()), ([], ""))

    def test_responder_no_terminal_fecha_o_card(self):
        self.para()
        on_prompt({"session_id": "s1", "prompt": "<task-notification>x</task-notification>"})
        self.assertTrue(self.cartao(), "aviso automatico nao e resposta do dono")
        on_prompt({"session_id": "s1", "prompt": "banco B"})
        self.assertEqual(self.cartao(), "")

    def test_fim_de_cortesia_ou_sem_pergunta_nao_gera_card(self):
        for texto in ("Tudo pronto.", "Há próximos passos ou posso considerar esta tarefa concluída?", "Usei `a?b`."):
            self.para(texto)
        self.assertEqual((self.cartao(), self.avisos), ("", []))

    def test_card_aberto_nao_faz_a_sessao_parecer_ocupada(self):
        self.para()
        self.assertEqual(routes._atividade(self.viva, routes._pendentes_por_sessao()), "idle")

    def test_no_autonomo_manda_decidir_e_seguir_uma_vez(self):
        with mock.patch.object(session_auto, "effective_enabled", return_value=True):
            r = self.para()
            self.assertEqual(r.response["decision"], "block")
            self.assertEqual(self.cartao(), "")
            self.assertIsNone(self.para(reentrante=True).response)
        self.assertTrue(self.cartao(), "insistiu na pergunta: ai sim vai ao dono")

    def test_no_autonomo_total_so_avisa_sem_card(self):
        with mock.patch.object(session_auto, "effective_enabled", return_value=True), \
                mock.patch.object(session_auto, "floor_for", return_value="open"):
            self.assertEqual(self.para().response["decision"], "block")
            self.assertEqual(self.avisos, [])
            self.assertIsNone(self.para(reentrante=True).response)
        self.assertEqual((self.cartao(), len(self.avisos)), ("", 1))
        self.assertNotIn("reply_markup", self.avisos[0][1])
        self.assertIn("banco A ou o banco B", self.avisos[0][0])
        self.assertEqual(so.load("s1")["outcome"], so.INCOMPLETE)

    def test_lista_travada_no_autonomo_total_so_avisa(self):
        on_prompt({"session_id": "s1", "prompt": "1. corrigir o login\n2. criar a tela"})
        with mock.patch.object(session_auto, "effective_enabled", return_value=True), \
                mock.patch.object(session_auto, "floor_for", return_value="open"):
            for i in range(3):
                self.para("parei", reentrante=i > 0)
        self.assertEqual((self.cartao(), len(self.avisos)), ("", 1))
        self.assertNotIn("reply_markup", self.avisos[0][1])

    def test_total_exige_ligado_e_piso_open(self):
        casos = ((True, "open", "", True), (True, "balanced", "open", False), (True, None, "open", True),
                 (True, None, "", False), (False, "open", "open", False))
        for ligado, piso, ambiente, esperado in casos:
            with self.subTest(ligado=ligado, piso=piso, ambiente=ambiente), \
                    mock.patch.object(session_auto, "effective_enabled", return_value=ligado), \
                    mock.patch.object(session_auto, "floor_for", return_value=piso), \
                    mock.patch.dict(os.environ, {"GATEKEEPER_AUTO_FLOOR": ambiente}):
                self.assertIs(session_auto.is_total("s1"), esperado)

    def test_lista_travada_vira_card_com_o_que_falta(self):
        on_prompt({"session_id": "s1", "prompt": "1. corrigir o login\n2. criar a tela"})
        for i in range(3):
            self.para("parei", reentrante=i > 0)
        self.assertEqual(inbox.read(self.cartao())["payload"]["pending"], ["corrigir o login", "criar a tela"])
        self.assertEqual(len(self.avisos), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
