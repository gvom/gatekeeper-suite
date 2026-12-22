"""Rodada 11, Fase 7: pergunta na Mini App com "Outro", nota e previa, como no Claude Code."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

PERGUNTAS = [
    {"question": "Qual banco?", "header": "Banco", "multiSelect": False,
     "options": [{"label": "Postgres", "description": "relacional", "preview": "CREATE TABLE x"},
                 {"label": "SQLite", "description": "arquivo"}]},
    {"question": "Quais extras?", "header": "Extras", "multiSelect": True,
     "options": [{"label": "Cache"}, {"label": "Fila"}]},
]


def _carregar():
    spec = importlib.util.spec_from_file_location("qg_pergunta_r11",
                                                  str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_pergunta_r11"] = mod
    spec.loader.exec_module(mod)
    return mod


class PerguntaMiniAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="perg-r11-")
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp
        self.qg = _carregar()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _responde(self, respostas):
        from suite_core.miniapp import decision_inbox as inbox
        from suite_core.miniapp import routes
        from suite_core.miniapp.initdata import VerifiedInitData
        opcoes = [[o["label"] for o in q["options"]] for q in PERGUNTAS]
        card = inbox.post_card("question", {"questions": PERGUNTAS}, opcoes, 60.0)
        verificado = VerifiedInitData(user_id=1, auth_date=0)
        status, _ = routes.card_answer(verificado, {"answers": respostas}, card.id)
        self.assertEqual(status, 200)
        return self.qg._miniapp_take_answers(card.id, PERGUNTAS)

    def test_outro_vira_a_resposta_e_nota_vira_annotation(self):
        escolhidos = self._responde({
            "0": {"options": [], "other": "MySQL", "notes": "ja temos licenca"},
            "1": {"options": [0], "other": "Busca"}})
        self.assertEqual(escolhidos, {0: [], 1: [0]})
        answers = self.qg._question_answers(PERGUNTAS, escolhidos,
                                            self.qg._QUESTION_EXTRAS["other"])
        self.assertEqual(answers, {"Qual banco?": "MySQL", "Quais extras?": ["Cache", "Busca"]})
        self.assertEqual(self.qg._question_annotations(PERGUNTAS, self.qg._QUESTION_EXTRAS["notes"]),
                         {"Qual banco?": {"notes": "ja temos licenca"}})

    def test_formato_antigo_continua_valendo(self):
        escolhidos = self._responde({"0": [1], "1": [0, 1]})
        self.assertEqual(escolhidos, {0: [1], 1: [0, 1]})
        self.assertEqual(self.qg._question_answers(PERGUNTAS, escolhidos),
                         {"Qual banco?": "SQLite", "Quais extras?": ["Cache", "Fila"]})
        self.assertEqual(self.qg._QUESTION_EXTRAS["notes"], {})

    def test_pergunta_simples_com_duas_opcoes_e_recusada_pelo_hook(self):
        self.assertIsNone(self._responde({"0": [0, 1], "1": [0]}))

    def test_payload_do_card_leva_a_previa(self):
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        self.assertIn('"preview": redact(str(o.get("preview") or ""))[:2000]', fonte)


class PreviewNaDevolucaoTests(unittest.TestCase):
    """GATE-20261222-03: o Claude Code recusa `preview` na pergunta devolvida e descarta a resposta."""

    setUp = PerguntaMiniAppTests.setUp
    tearDown = PerguntaMiniAppTests.tearDown

    def _emitir(self, output):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), self.assertRaises(SystemExit):
            self.qg._emit_question_output(output)
        return json.loads(saida.getvalue())

    def test_devolucao_sai_sem_preview_e_com_o_resto_intacto(self):
        for evento in ("PreToolUse", "PermissionRequest"):
            with self.subTest(evento=evento):
                entrada = {"questions": [
                    {"question": "Banco?", "header": "DB", "multiSelect": False,
                     "options": [{"label": "Postgres", "description": "relacional", "preview": "CREATE"},
                                 {"label": "Mongo", "description": "documento"}]}],
                    "answers": {"Banco?": "Postgres"},
                    "annotations": {"Banco?": {"notes": "ok"}}}
                texto = json.dumps(self._emitir(self.qg.build_output(evento, "allow", "r", entrada)))
                self.assertNotIn("preview", texto)
                for parte in ("Postgres", "relacional", "Mongo", "answers", "notes"):
                    self.assertIn(parte, texto)
                self.assertEqual(entrada["questions"][0]["options"][0]["preview"], "CREATE",
                                 "a entrada original nao pode mudar")

    def test_saida_sem_updated_input_nao_muda(self):
        saida = self.qg.build_output("PreToolUse", "allow", "r", None)
        self.assertEqual(self._emitir(saida), saida)


if __name__ == "__main__":
    unittest.main()
