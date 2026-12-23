"""Plano editado, anotado e comparado (GATE-20261223-07, Fase 8)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import plan_gate  # noqa: E402
from plan_review import edits, protocol, texts  # noqa: E402
from plan_review.store import PlanReviewStore  # noqa: E402
from plan_review.telegram import Answer, PlanDecisionChannel  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402

PLANO = "# Plano\n\n## Fase 1\nFazer A.\nFazer B.\n"
QUEM = SimpleNamespace(user_id=1)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="plano-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp)})
        p.start()
        self.addCleanup(p.stop)
        (self.tmp / "plans").mkdir()
        self.arquivo = self.tmp / "plans" / "p.md"
        self.arquivo.write_bytes(PLANO.encode())
        self.loja = PlanReviewStore()
        self.addCleanup(self.loja.close)

    def pedido(self, plano=PLANO, caminho=None):
        return protocol.build_request({
            "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s1", "prompt_id": "p1",
            "cwd": str(self.tmp / "proj"), "tool_input": {"plan": plano, "planFilePath": str(caminho or self.arquivo)}})

    def decide(self, resposta, pedido=None):
        canal = SimpleNamespace(available=lambda: True, ask_decision=lambda *_a, **_k: resposta)
        return plan_gate.resolve(pedido or self.pedido(), store=self.loja, channel=canal)


class EditarTests(Base):
    def test_edicao_vai_para_o_arquivo_e_so_ela_fica_autorizada(self):
        d = self.decide(Answer("execute", "Sem mexer no login.", ({"from": 4, "to": 5, "text": "Fazer C.\nFazer D."},)))
        self.assertEqual(d.kind, protocol.ALLOW)
        texto = self.arquivo.read_text(encoding="utf-8")
        self.assertEqual(d.plan, texto)
        self.assertIn("Fazer A.\nFazer C.\nFazer D.", texto)
        self.assertTrue(texto.rstrip().endswith("Sem mexer no login."))
        self.assertEqual(self.decide(Answer(), self.pedido(texto)).kind, protocol.ALLOW)
        self.assertNotEqual(self.decide(Answer()).kind, protocol.ALLOW, "o texto antigo nao foi aprovado")

    def test_arquivo_que_nao_e_de_plano_mudou_ou_e_atalho_nao_e_gravado(self):
        fora = self.tmp / "codigo.md"
        fora.write_bytes(PLANO.encode())
        r = Answer("execute", "", ({"from": 3, "to": 4, "text": "X"},))
        d = self.decide(r, self.pedido(caminho=fora))
        self.assertEqual((d.kind, fora.read_bytes()), (protocol.DENY, PLANO.encode()))
        self.assertIn("+X", d.additional_context)
        self.arquivo.write_text("outro texto", encoding="utf-8")
        self.assertEqual(self.decide(r).kind, protocol.DENY)
        self.assertEqual(self.arquivo.read_text(encoding="utf-8"), "outro texto")

    def test_alteracao_que_nao_casa_vai_por_extenso(self):
        d = self.decide(Answer("execute", "sem login", ({"from": 4, "to": 99, "text": "Fazer Z"},)))
        self.assertEqual(d.kind, protocol.DENY)
        self.assertIn("Fazer Z", d.additional_context)
        self.assertIn("sem login", d.additional_context)

    def test_fim_de_linha_do_arquivo_e_mantido(self):
        self.arquivo.write_bytes(PLANO.replace("\n", "\r\n").encode())
        self.assertEqual(self.decide(Answer("execute", "", ({"from": 3, "to": 4, "text": "X"},))).kind, protocol.ALLOW)
        dados = self.arquivo.read_bytes()
        self.assertEqual(dados.count(b"\n"), dados.count(b"\r\n"))

    def test_trechos_invalidos(self):
        bom = {"from": 0, "to": 1, "text": "a"}
        for ruim in ("x", [1], [{**bom, "from": -1}], [{**bom, "to": True}], [bom, bom], [{**bom, "text": None}],
                     [{"from": 2, "to": 1, "text": ""}], [{"from": 0, "to": 3, "text": ""}, {"from": 2, "to": 4, "text": ""}],
                     [{**bom, "text": "a" * (edits.MAX_EDIT_CHARS + 1)}]):
            self.assertIsNone(edits.parse_edits(ruim), str(ruim)[:60])
        self.assertIsNone(edits.apply(PLANO, [(0, 99, "x")]))
        self.assertIsNone(edits.apply(PLANO, [(0, 6, "")]), "plano vazio nao e aprovavel")

    def test_hook_antigo_nao_recebe_edicao_que_ele_ignoraria(self):
        card = inbox.post_card("plan", {}, ["execute", "modify"], 60.0)
        for corpo in ({"value": "execute", "feedback": "nota"},
                      {"value": "execute", "edits": [{"from": 0, "to": 1, "text": "x"}]}):
            self.assertEqual(routes.card_answer(QUEM, corpo, card.id)[0], 400)
        self.assertEqual(routes.card_answer(QUEM, {"value": "execute"}, card.id)[0], 200)

    def test_da_tela_ate_o_canal(self):
        card = inbox.post_card("plan", {"edits": True}, ["execute", "modify"], 60.0)
        corpo = {"value": "modify", "edits": [{"from": 0, "to": 1, "text": "x"}]}
        self.assertEqual(routes.card_answer(QUEM, corpo, card.id)[0], 400)
        self.assertEqual(routes.card_answer(QUEM, {**corpo, "value": "execute", "feedback": "nota"}, card.id)[0], 200)
        ponte = SimpleNamespace(ask=lambda *_a, **_k: "execute", _last_inbox_answer=inbox.take(card.id))
        canal = PlanDecisionChannel(ponte)
        with mock.patch.object(canal, "_miniapp_card", return_value=(card.id, [])):
            r = canal.ask_decision("p")
        self.assertEqual((r.kind, r.feedback, r.edits[0]["text"]), ("execute", "nota", "x"))


class VersoesTests(Base):
    def test_compara_com_a_versao_anterior_sem_guardar_segredo(self):
        segredo = "sk_" + "a1B2" * 8
        self.decide(Answer("modify", "troque B"), self.pedido(PLANO + f"token {segredo}\n"))
        novo = PLANO.replace("Fazer B.", "Fazer C.")
        self.arquivo.write_text(novo, encoding="utf-8")
        self.decide(Answer(), self.pedido(novo))
        self.assertFalse([a for a in (self.tmp / "gatekeeper-suite").rglob("*.json") if segredo in a.read_text("utf-8")])
        status, r = routes.plan_changes(QUEM, {}, "s1")
        self.assertEqual((status, r["fromRound"], r["round"]), (200, 1, 2))
        ops = [(l["op"], l["text"]) for l in r["lines"]]
        self.assertIn(("-", "Fazer B."), ops)
        self.assertIn(("+", "Fazer C."), ops)

    def test_volta_do_que_voce_tirou_aparece_na_comparacao(self):
        self.decide(Answer("execute", "", ({"from": 4, "to": 5, "text": ""},)))
        novo = PLANO + "Fazer E.\n"
        self.arquivo.write_text(novo, encoding="utf-8")
        self.decide(Answer(), self.pedido(novo))
        somado = [l["text"] for l in routes.plan_changes(QUEM, {}, "s1")[1]["lines"] if l["op"] == "+"]
        self.assertEqual(somado, ["Fazer B.", "Fazer E."])

    def test_voltar_ao_texto_antigo_tambem_e_versao(self):
        for n, (h, plano) in enumerate((("a1", "A"), ("b2", "B"), ("a1", "A")), 1):
            texts.keep("s7", h, n, plano)
            time.sleep(0.02)
        r = texts.changes("s7", "a1")
        self.assertEqual((r["fromRound"], r["round"]), (2, 3))

    def test_primeira_versao_ou_sessao_desconhecida(self):
        self.decide(Answer())
        self.assertEqual(routes.plan_changes(QUEM, {}, "s1")[1]["code"], "no_previous")
        self.assertEqual(routes.plan_changes(QUEM, {}, "outra")[0], 404)

    def test_some_depois_de_30_dias(self):
        self.decide(Answer())
        self.assertEqual(texts.prune(), 0)
        self.assertEqual(texts.prune(time.time() + texts.KEEP_S + 60), 1)
        self.assertEqual(list((self.tmp / "gatekeeper-suite" / "plan-texts").iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
