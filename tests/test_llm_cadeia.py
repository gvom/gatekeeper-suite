"""Rodada 8: "LLM indisponivel" toda hora no modo autonomo, com LLM disponivel.

R1: `openrouter/free` sorteia modelos de raciocinio e `max_tokens: 512` acabava no pensamento
(`finish_reason=length`, `content` vazio) - 1 JSON valido em 8 chamadas medidas em 2026-09-30.
R2: o stream do Ollama com orcamento >= 150s rodava com `read=None` e levou ate 583s numa
revisao de conteudo de 180s.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carregar():
    spec = importlib.util.spec_from_file_location(
        "qg_llm_cadeia", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_llm_cadeia"] = mod
    spec.loader.exec_module(mod)
    return mod


class OpenRouterPayloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def _capturar(self, model, base_url, resposta=None):
        capturado = {}
        corpo = resposta or '{"choices":[{"message":{"content":"{}"}}]}'

        def espiao(url, payload, headers, total_timeout, provider_key=None,
                   accept_stream=False, stream_parser=None, **_kw):
            capturado.update(payload)
            return corpo, False

        real = self.qg._http_post_json
        self.qg._http_post_json = espiao
        try:
            self.qg._call_openai_compat("sys", "user", model, "k", base_url, 10)
        finally:
            self.qg._http_post_json = real
        return capturado

    def test_openrouter_limita_raciocinio_e_amplia_tokens(self):
        p = self._capturar("openrouter/free", self.qg.OPENROUTER_BASE_URL)
        self.assertEqual(p["max_tokens"], self.qg.OPENROUTER_MAX_TOKENS)
        self.assertGreaterEqual(p["max_tokens"], 2048)
        self.assertEqual(p["reasoning"], {"effort": "low", "exclude": True})

    def test_outro_provedor_fica_igual(self):
        p = self._capturar("modelo-x", "https://api.exemplo/v1")
        self.assertEqual(p["max_tokens"], 512)
        self.assertNotIn("reasoning", p)
        self.assertNotIn("models", p)

    def test_lista_de_modelos_vira_fallback_nativo(self):
        p = self._capturar("a/um:free, b/dois:free", self.qg.OPENROUTER_BASE_URL)
        self.assertEqual(p["model"], "a/um:free")
        self.assertEqual(p["models"], ["a/um:free", "b/dois:free"])

    def test_modelo_unico_nao_manda_models(self):
        p = self._capturar("a/um:free", self.qg.OPENROUTER_BASE_URL)
        self.assertEqual(p["model"], "a/um:free")
        self.assertNotIn("models", p)

    def test_content_vazio_por_length_registra_motivo(self):
        resposta = json.dumps({"model": "m:free", "choices": [
            {"finish_reason": "length", "message": {"content": "", "reasoning": "pensando..."}}]})
        with self.assertRaises(ValueError) as ctx:
            self._capturar("openrouter/free", self.qg.OPENROUTER_BASE_URL, resposta)
        self.assertIn("content vazio", str(ctx.exception))
        self.assertIn("finish_reason=length", str(ctx.exception))


class StreamPrazoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def test_linhas_lentas_sao_cortadas_no_prazo(self):
        def lento():
            for i in range(50):
                time.sleep(0.05)
                yield f"linha {i}"

        inicio = time.time()
        with self.assertRaises(self.qg.httpx.ReadTimeout):
            list(self.qg._stream_with_deadline(lento(), time.time() + 0.3))
        self.assertLess(time.time() - inicio, 1.5)

    def test_stream_rapido_passa_inteiro(self):
        linhas = list(self.qg._stream_with_deadline(iter(["a", "b", "c"]), time.time() + 5))
        self.assertEqual(linhas, ["a", "b", "c"])

    def test_ollama_stream_nunca_fica_sem_teto_de_leitura(self):
        capturado = []

        class FalsoClient:
            def __init__(self, timeout=None):
                capturado.append(timeout)

            def __enter__(self):
                raise self.qg_stop()

            def __exit__(self, *a):
                return False

        class Parar(Exception):
            pass

        FalsoClient.qg_stop = Parar
        real = self.qg.httpx.Client
        self.qg.httpx.Client = FalsoClient
        try:
            with self.assertRaises(Exception):
                self.qg._http_post_json(
                    url="http://localhost:11434/api/chat", payload={"x": 1}, headers={},
                    total_timeout=180, provider_key=("ollama", "http://localhost:11434"),
                    accept_stream=True, stream_parser=self.qg._parse_stream_ollama)
        finally:
            self.qg.httpx.Client = real
        self.assertTrue(capturado)
        self.assertIsNotNone(capturado[0].read)
        self.assertLessEqual(capturado[0].read, 180)


class SchemaInvalidoTests(unittest.TestCase):
    """Resposta fora do schema registra um trecho redigido (antes: nenhuma pista)."""

    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def test_log_traz_trecho_redigido(self):
        qg = self.qg
        nomes = ("_build_backend_chain", "_dispatch_backend", "_backend_circuit_is_open",
                 "_backend_circuit_failure", "_backend_circuit_success",
                 "CLAUDE_HEADLESS_FALLBACK", "log")
        salvos = {n: getattr(qg, n) for n in nomes}
        linhas = []
        qg._build_backend_chain = lambda: ["openrouter"]
        qg._dispatch_backend = lambda *a, **k: '{"decision":"deny","reason":"password=hunter2hunter2"}'
        qg._backend_circuit_is_open = lambda b: False
        qg._backend_circuit_failure = lambda b, **k: None
        qg._backend_circuit_success = lambda b: None
        qg.CLAUDE_HEADLESS_FALLBACK = False
        qg.log = lambda m, *a, **k: linhas.append(str(m))
        try:
            qg.query_llm({"tool_name": "Bash", "tool_input": {"command": "echo hi"}}, timeout=60)
        finally:
            for n, v in salvos.items():
                setattr(qg, n, v)
        alvo = [l for l in linhas if "fora do schema" in l]
        self.assertTrue(alvo, linhas)
        self.assertIn('"decision":"deny"', alvo[0])
        self.assertNotIn("hunter2hunter2", alvo[0])


class RazaoAutonomoTests(unittest.TestCase):
    """O allow do piso open embutia o `ask` da cadeia ("confirmacao necessaria")."""

    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def test_allow_do_open_nao_pede_confirmacao(self):
        qg = self.qg
        base = qg._t("reason_exhausted", tier="high", detail="candidatos: gemini quota")
        salvos = (qg._resolver_llm_call, qg._auto_floor)
        qg._auto_floor = lambda *a, **k: "open"
        qg._resolver_llm_call = lambda *a, **k: None
        try:
            ev = {"cwd": str(RAIZ), "tool_name": "Bash", "session_id": "s",
                  "tool_input": {"command": "rm -rf ~/docs"}}
            decisao, motivo, _ = qg._autonomous_resolve(ev, "ask", base)
        finally:
            qg._resolver_llm_call, qg._auto_floor = salvos
        self.assertEqual(decisao, "allow")
        self.assertNotIn("confirmacao necessaria", motivo)
        self.assertNotIn("confirmation required", motivo)
        self.assertIn("candidatos: gemini quota", motivo)

    def test_texto_nao_afirma_llm_indisponivel(self):
        for chave in ("reason_failopen", "reason_exhausted"):
            texto = self.qg._t(chave, tier="low", detail="x")
            self.assertNotIn("indisponivel", texto)
            self.assertTrue(self.qg._is_infra_reason(texto), chave)


if __name__ == "__main__":
    unittest.main()
