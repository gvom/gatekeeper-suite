"""Itens do pedido, evidencia do transcript e desfecho do turno (GATE-20261223-14)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import request_items, run_evidence, session_outcome  # noqa: E402


class ItensTests(unittest.TestCase):
    def test_lista_de_tarefas_vira_itens(self):
        for texto in ("faça:\n1. corrigir o login\n2) criar a tela nova", "* corrija o botão\n* adicione o filtro",
                      "- [ ] escrever o teste\n- [x] já feito antes\n- [ ] rodar a suíte toda"):
            self.assertEqual(len(request_items.extract(texto)), 2, texto)

    def test_lista_numa_linha_so(self):
        """Pedido real de 24/12 pela Mini App: a sessao parou sem o terceiro item e ninguem cobrou."""
        self.assertEqual(request_items.extract("Faça três itens: 1. diga o nome da branch atual. 2. diga o último "
                                               "commit. 3. conte os arquivos da pasta docs/context."),
                         ["diga o nome da branch atual.", "diga o último commit.",
                          "conte os arquivos da pasta docs/context."])
        for texto in ("suba da versão 2. depois teste a 3. agora", "abra o item 1. e corrija", "use 1.5 e 2.5 no ajuste",
                      "compare 1. api 2. web"):
            self.assertEqual(request_items.extract(texto), [], texto)

    def test_o_que_nao_e_lista_de_tarefa(self):
        for texto in ("corrija o login", "1. só um item aqui", "/plan\n1. fazer isto\n2. fazer aquilo",
                      "veja:\n```\n1. linha de log\n2. outra linha\n```", "nestes arquivos:\n- a.py\n- b.py\n- c.py",
                      "arrume\n<pasted_content id=\"1\">\n1. texto colado\n2. outro colado\n</pasted_content>",
                      "explique:\n    - sub item um\n    - sub item dois"):
            self.assertEqual(request_items.extract(texto), [], texto)


class EvidenciaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="evid-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.t = self.tmp / "s.jsonl"
        self.n = 0

    def usa(self, quando, nome, entrada, erro=False, arquivo=None):
        self.n += 1
        instante = datetime.fromtimestamp(quando, timezone.utc).isoformat()
        alvo = arquivo or self.t
        alvo.parent.mkdir(parents=True, exist_ok=True)
        with open(alvo, "a", encoding="utf-8") as f:
            for bloco in ({"type": "tool_use", "id": f"t{self.n}", "name": nome, "input": entrada},
                          {"type": "tool_result", "tool_use_id": f"t{self.n}", "is_error": erro}):
                f.write(json.dumps({"timestamp": instante, "message": {"content": [bloco]}}) + "\n")

    def le(self, desde=0.0):
        return run_evidence.scan(str(self.t), desde)

    def test_edicao_depois_do_teste_fica_sem_verificacao(self):
        self.usa(10, "Edit", {"file_path": "C:\\p\\src\\a.py"})
        self.usa(20, "Bash", {"command": "rtk python -m pytest -q"})
        self.assertFalse(self.le().unverified_edit())
        self.usa(30, "Write", {"file_path": "/p/src/b.ts"})
        self.assertTrue(self.le().unverified_edit())
        self.usa(40, "Bash", {"command": "npm test"}, erro=True)
        self.assertTrue(self.le().unverified_edit(), "teste que falhou nao verifica")
        self.usa(50, "Bash", {"command": "npm test"})
        self.usa(60, "Edit", {"file_path": "/p/README.md"})
        self.assertFalse(self.le().unverified_edit(), "documento nao pede teste")

    def test_o_que_foi_feito_antes_da_abertura_nao_conta(self):
        self.usa(10, "Edit", {"file_path": "/p/src/a.py"})
        self.usa(20, "Bash", {"command": "git -C x commit -m y"})
        self.assertEqual((self.le(15).edited, self.le(15).commits), ((), 1))

    def test_edicao_que_falhou_nao_e_evidencia(self):
        self.usa(10, "Edit", {"file_path": "/p/src/a.py"}, erro=True)
        self.assertFalse(self.le().touched("src/a.py"))

    def test_caminho_e_comando_declarados(self):
        self.usa(10, "Edit", {"file_path": "C:\\p\\src\\a.py"})
        self.usa(11, "Bash", {"command": "python -m pytest -q tests/x.py"})
        e = self.le()
        self.assertTrue(e.touched("src/a.py") and e.touched("C:/p/src/a.py"))
        self.assertFalse(e.touched("a.p"))
        self.assertTrue(e.ran("pytest -q tests/x.py"))
        self.assertFalse(e.ran("npm test"))

    def test_subagente_conta_e_transcript_ausente_nao_vira_nada_feito(self):
        self.usa(10, "Bash", {"command": "ls"})
        self.usa(12, "Edit", {"file_path": "/p/z.py"}, arquivo=self.tmp / "s" / "subagents" / "a.jsonl")
        self.assertTrue(self.le().touched("/p/z.py"))
        self.assertFalse(run_evidence.scan(str(self.tmp / "nada.jsonl"), 0).readable)


class DesfechoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="desf-r12-")
        self.addCleanup(shutil.rmtree, tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp})
        env.start()
        self.addCleanup(env.stop)

    def test_pedido_novo_invalida_o_veredito(self):
        self.assertEqual(session_outcome.load("s1"), {})
        session_outcome.record("s1", session_outcome.NEEDS_USER, reason="?", card="c1")
        self.assertEqual(session_outcome.note_prompt("s1")["card"], "c1")
        self.assertEqual(session_outcome.load("s1")["outcome"], session_outcome.WORKING)
        with self.assertRaises(ValueError):
            session_outcome.record("s1", "talvez")


if __name__ == "__main__":
    unittest.main(verbosity=2)
