"""Tokens gastos por sessao (Rodada 5, Fase 2): soma message.usage de todo o transcript.jsonl."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import session_usage as su  # noqa: E402


def _linha(tipo, usage=None):
    registro = {"type": tipo}
    if usage is not None:
        registro["message"] = {"usage": usage}
    return json.dumps(registro)


class TokensForTranscriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="session-usage-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _escreve(self, *linhas):
        caminho = self.tmp / "t.jsonl"
        caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        return caminho

    def test_transcript_inexistente_available_false(self):
        resultado = su.tokens_for_transcript(self.tmp / "nao-existe.jsonl")
        self.assertFalse(resultado.available)
        self.assertEqual(resultado.total, 0)

    def test_soma_todas_as_linhas_assistant(self):
        caminho = self._escreve(
            _linha("assistant", {"input_tokens": 100, "output_tokens": 20}),
            _linha("assistant", {"input_tokens": 50, "output_tokens": 10}),
        )
        resultado = su.tokens_for_transcript(caminho)
        self.assertTrue(resultado.available)
        self.assertEqual(resultado.input_tokens, 150)
        self.assertEqual(resultado.output_tokens, 30)
        self.assertEqual(resultado.total, 180)

    def test_ignora_linhas_user_e_tool_result(self):
        caminho = self._escreve(
            _linha("user", {"input_tokens": 999}),  # nao deve contar -- so assistant conta
            _linha("assistant", {"input_tokens": 10, "output_tokens": 5}),
        )
        resultado = su.tokens_for_transcript(caminho)
        self.assertEqual(resultado.input_tokens, 10)

    def test_conta_cache_read_e_cache_creation(self):
        caminho = self._escreve(
            _linha("assistant", {"input_tokens": 1, "output_tokens": 1,
                                 "cache_read_input_tokens": 200,
                                 "cache_creation_input_tokens": 300}),
        )
        resultado = su.tokens_for_transcript(caminho)
        self.assertEqual(resultado.cache_read_tokens, 200)
        self.assertEqual(resultado.cache_creation_tokens, 300)
        self.assertEqual(resultado.total, 502)

    def test_linha_sem_usage_nao_estoura(self):
        caminho = self._escreve(_linha("assistant", None), _linha("assistant", {"input_tokens": 5}))
        resultado = su.tokens_for_transcript(caminho)
        self.assertEqual(resultado.input_tokens, 5)

    def test_linha_json_invalida_e_pulada_sem_estourar(self):
        caminho = self.tmp / "t.jsonl"
        caminho.write_text('{"type": "assistant", "message":\n' +
                           _linha("assistant", {"input_tokens": 7}) + "\n", encoding="utf-8")
        resultado = su.tokens_for_transcript(caminho)
        self.assertTrue(resultado.available)
        self.assertEqual(resultado.input_tokens, 7)

    def test_session_id_e_carimbado_no_resultado(self):
        caminho = self._escreve(_linha("assistant", {"input_tokens": 1}))
        resultado = su.tokens_for_transcript(caminho, session_id="sess-x")
        self.assertEqual(resultado.session_id, "sess-x")


class TokensForSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="session-usage-cfg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sessao_sem_transcript_available_false(self):
        resultado = su.tokens_for_session("sess-sem-transcript")
        self.assertFalse(resultado.available)
        self.assertEqual(resultado.session_id, "sess-sem-transcript")

    def test_sessao_com_transcript_real_soma_tokens(self):
        projeto = self.tmp / "projects" / "algum-projeto"
        projeto.mkdir(parents=True, exist_ok=True)
        (projeto / "sess-y.jsonl").write_text(
            _linha("assistant", {"input_tokens": 42, "output_tokens": 8}) + "\n",
            encoding="utf-8")
        resultado = su.tokens_for_session("sess-y")
        self.assertTrue(resultado.available)
        self.assertEqual(resultado.total, 50)


if __name__ == "__main__":
    unittest.main()
