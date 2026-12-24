"""Intenção original vinda do transcript. A forma foi medida, não suposta.

Numa sessão real com 9439 registros: 1279 `user` são resultados de ferramenta, 11 são meta, e 81
são humanos com `promptId` e `promptSource`. Os testes reproduzem essa forma, e um deles roda contra
o transcript **real** desta máquina quando ele existe — porque schema copiado de suposição é o
defeito que este módulo existe para não ter.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import transcript as tr  # noqa: E402


def humano(prompt_id, texto, fonte="typed"):
    return {"type": "user", "promptId": prompt_id, "promptSource": fonte,
            "message": {"role": "user", "content": texto}}


def resultado_de_ferramenta():
    return {"type": "user", "toolUseResult": {"stdout": "saida"},
            "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}}


class TranscriptTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tr-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _escreve(self, registros):
        alvo = self.tmp / "t.jsonl"
        alvo.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in registros) + "\n",
                        encoding="utf-8")
        return str(alvo)


class FilterTests(TranscriptTestCase):
    def test_tool_results_are_not_human_messages(self):
        caminho = self._escreve([resultado_de_ferramenta(), humano("p1", "o pedido real")])
        mensagens = tr.read_messages(caminho)
        self.assertEqual([m.text for m in mensagens], ["o pedido real"])

    def test_meta_records_are_skipped(self):
        registros = [dict(humano("p0", "meta"), isMeta=True), humano("p1", "o pedido")]
        mensagens = tr.read_messages(self._escreve(registros))
        self.assertEqual([m.text for m in mensagens], ["o pedido"])

    def test_system_injected_text_is_not_your_intent(self):
        # `promptSource: system` e texto injetado por hook.
        registros = [humano("p0", "[Model Advisor] considere Opus", fonte="system"),
                     humano("p1", "o pedido")]
        mensagens = tr.read_messages(self._escreve(registros))
        self.assertEqual([m.text for m in mensagens], ["o pedido"])

    def test_suggestion_accepted_counts_as_yours(self):
        mensagens = tr.read_messages(self._escreve(
            [humano("p1", "aceitei a sugestao", fonte="suggestion_accepted")]))
        self.assertEqual(len(mensagens), 1)

    def test_empty_messages_are_skipped(self):
        mensagens = tr.read_messages(self._escreve([humano("p1", "   "), humano("p2", "ok real")]))
        self.assertEqual(len(mensagens), 1)

    def test_a_missing_file_is_not_an_error(self):
        self.assertEqual(tr.read_messages(str(self.tmp / "nao-existe.jsonl")), [])

    def test_a_corrupt_line_does_not_break_the_read(self):
        alvo = self.tmp / "t.jsonl"
        alvo.write_text('{"type":"user" truncado\n' + json.dumps(humano("p1", "vale")) + "\n",
                        encoding="utf-8")
        self.assertEqual([m.text for m in tr.read_messages(str(alvo))], ["vale"])

    def test_content_as_blocks_is_read_too(self):
        registro = {"type": "user", "promptId": "p1", "promptSource": "typed",
                    "message": {"content": [{"type": "text", "text": "em blocos"}]}}
        self.assertEqual([m.text for m in tr.read_messages(self._escreve([registro]))],
                         ["em blocos"])


class ClassifyTests(unittest.TestCase):
    def test_continuations_are_recognised(self):
        for texto in ("sim", "ok", "continue", "Sim.", "prossiga", "yes"):
            with self.subTest(texto=texto):
                self.assertEqual(tr.classify(texto), tr.CONTINUATION)

    def test_commands_are_recognised(self):
        self.assertEqual(tr.classify("gk auto on"), tr.COMMAND)
        self.assertEqual(tr.classify("/plan algo"), tr.COMMAND)

    def test_modification_feedback_is_recognised(self):
        self.assertEqual(tr.classify("troque a etapa 2 por outra"), tr.MODIFICATION_FEEDBACK)

    def test_a_substantive_request_is_a_clarification_by_default(self):
        self.assertEqual(tr.classify("implemente revisao obrigatoria de planos"),
                         tr.CLARIFICATION)

    def test_an_empty_message_is_a_continuation(self):
        self.assertEqual(tr.classify(""), tr.CONTINUATION)


class IntentTests(TranscriptTestCase):
    def test_the_matching_prompt_is_the_original_request(self):
        caminho = self._escreve([humano("p1", "faca um gate de plano"),
                                 humano("p2", "outra coisa qualquer")])
        intencao = tr.extract_intent(caminho, "p1")
        self.assertTrue(intencao.available)
        self.assertEqual(intencao.original_request, "faca um gate de plano")

    def test_a_continuation_walks_back_to_the_real_request(self):
        # Medido: a mensagem casada pode ser literalmente "sim". Tomar isso como intencao seria
        # inutil, e e justamente o caso que §12 quer evitar.
        caminho = self._escreve([
            humano("p1", "implemente revisao obrigatoria de planos com fail-closed"),
            humano("p2", "sim")])
        intencao = tr.extract_intent(caminho, "p2")
        self.assertIn("revisao obrigatoria", intencao.original_request)

    def test_earlier_substantive_messages_become_clarifications(self):
        caminho = self._escreve([
            humano("p1", "quero um gate de plano"),
            humano("p2", "sem wrapper nem alias"),
            humano("p3", "faca a fase 5")])
        intencao = tr.extract_intent(caminho, "p3")
        self.assertEqual(intencao.original_request, "faca a fase 5")
        self.assertIn("sem wrapper nem alias", intencao.clarifications)

    def test_commands_do_not_become_the_original_request(self):
        caminho = self._escreve([humano("p1", "quero um gate"), humano("p2", "gk auto on")])
        intencao = tr.extract_intent(caminho, "p2")
        self.assertEqual(intencao.original_request, "quero um gate")

    def test_an_unmatched_prompt_id_says_it_approximated(self):
        caminho = self._escreve([humano("p1", "o pedido")])
        intencao = tr.extract_intent(caminho, "nao-existe")
        self.assertTrue(intencao.available)
        self.assertIn("nao encontrado", intencao.note)

    def test_an_unavailable_transcript_is_reported_not_faked(self):
        intencao = tr.extract_intent(str(self.tmp / "nada.jsonl"), "p1")
        self.assertFalse(intencao.available)
        self.assertEqual(intencao.original_request, "")
        self.assertTrue(intencao.note)

    def test_only_continuations_reports_the_limitation(self):
        caminho = self._escreve([humano("p1", "sim"), humano("p2", "ok")])
        intencao = tr.extract_intent(caminho, "p2")
        self.assertIn("nenhum pedido substantivo", intencao.note)


class RealTranscriptTests(unittest.TestCase):
    """Contra o transcript real, quando existe. Schema suposto é o defeito a evitar."""

    def _real(self):
        base = Path(os.path.expanduser("~/.claude/projects"))
        if not base.is_dir():
            return None
        candidatos = sorted((p for p in base.glob("*/*.jsonl") if p.stat().st_size <= 64 << 20),
                            key=lambda p: p.stat().st_size, reverse=True)
        return next((p for p in candidatos if self._de_terminal(p)), None)

    @staticmethod
    def _de_terminal(caminho):
        """Sessao de SDK (observadores, `claude -p`) so tem texto automatico: nao serve de amostra."""
        with open(caminho, encoding="utf-8", errors="replace") as f:
            for linha in f:
                if '"type":"user"' in linha and '"promptSource":"typed"' in linha:
                    return '"entrypoint":"sdk' not in linha
        return False

    def test_the_real_transcript_yields_human_messages(self):
        alvo = self._real()
        if alvo is None:
            self.skipTest("nenhum transcript real disponivel")
        mensagens = tr.read_messages(str(alvo))
        self.assertTrue(mensagens, "nenhuma mensagem humana extraida de um transcript real")
        for mensagem in mensagens:
            self.assertTrue(mensagem.text.strip())
            self.assertIn(mensagem.kind, (tr.INITIAL_REQUEST, tr.CLARIFICATION,
                                          tr.MODIFICATION_FEEDBACK, tr.COMMAND,
                                          tr.ANSWER, tr.CONTINUATION))

    def test_no_tool_result_leaks_into_the_real_extraction(self):
        alvo = self._real()
        if alvo is None:
            self.skipTest("nenhum transcript real disponivel")
        for mensagem in tr.read_messages(str(alvo)):
            self.assertNotIn("tool_use_id", mensagem.text)


if __name__ == "__main__":
    unittest.main()
