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

    def test_resposta_sem_stream_respeita_o_prazo_com_sinais_de_vida(self):
        # OpenRouter: espacos enquanto o modelo pensa. Medido: 256s com orcamento de 130s.
        import http.server
        import threading

        class Servidor(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(200)
                self.end_headers()
                try:
                    for _ in range(40):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        time.sleep(0.2)
                    self.wfile.write(b"{}")
                except OSError:
                    pass  # o cliente desistiu, que e o esperado

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        inicio = time.time()
        try:
            with self.assertRaises(Exception):
                self.qg._http_post_json_httpx(
                    f"http://127.0.0.1:{srv.server_address[1]}/", {"a": 1}, {}, 2,
                    ("openai_compat", "x"), False, None)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertLess(time.time() - inicio, 5)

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


class OllamaUltimoFallbackTests(unittest.TestCase):
    """Rodada 9: Ollama vai por ultimo e com prazo proprio, fora do orcamento da cadeia.

    Antes ele dividia o prazo da cadeia (240 - 105 de reserva = 135s) com os remotos e recebia
    so o resto (~90-117s): ReadTimeout em todos os casos do log de 30/09 a 10/10.
    """

    TETO_OLLAMA = 240

    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def setUp(self):
        import os
        self._env_antigo = os.environ.get("GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA")
        os.environ["GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA"] = str(self.TETO_OLLAMA)
        qg = self.qg
        nomes = ("_build_backend_chain", "_build_backend_chain_verbose", "_dispatch_backend",
                 "_backend_circuit_is_open", "_backend_circuit_failure",
                 "_backend_circuit_success", "_ollama_is_reachable", "_risk_tier",
                 "_claude_headless_fallback", "_claude_headless_raw",
                 "CLAUDE_HEADLESS_FALLBACK", "log", "_hook_remaining")
        self._salvos = {n: getattr(qg, n) for n in nomes}
        self.chamadas = []
        self.respostas = {}
        cadeia = ["ollama", "openrouter"]
        qg._build_backend_chain = lambda: list(cadeia)
        qg._build_backend_chain_verbose = lambda: (list(cadeia), [])
        qg._backend_circuit_is_open = lambda b: False
        qg._backend_circuit_failure = lambda b, **k: None
        qg._backend_circuit_success = lambda b: None
        qg._ollama_is_reachable = lambda: True
        qg.log = lambda *a, **k: None
        # O prazo da cauda so e limitado pelo hook; aqui o hook tem folga de sobra.
        qg._hook_remaining = lambda: 1000.0

        def despacho(backend, system, prompt, timeout, **_kw):
            self.chamadas.append((backend, timeout))
            r = self.respostas.get(backend)
            if isinstance(r, Exception) or r is None:
                raise r or ConnectionError("mock morto")
            return r

        def headless(*a, **k):
            self.chamadas.append(("headless", None))
            return None

        qg._dispatch_backend = despacho
        qg._claude_headless_fallback = headless
        qg._claude_headless_raw = lambda *a, **k: (headless(), None, "falhou")

    def tearDown(self):
        import os
        for n, v in self._salvos.items():
            setattr(self.qg, n, v)
        if self._env_antigo is None:
            os.environ.pop("GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA", None)
        else:
            os.environ["GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA"] = self._env_antigo

    def _ev(self, cmd="echo hi"):
        return {"tool_name": "Bash", "tool_input": {"command": cmd}, "session_id": "s",
                "cwd": str(RAIZ)}

    def test_smart_review_ollama_por_ultimo_com_prazo_proprio(self):
        self.respostas["ollama"] = '{"decision":"allow","reason":"edicao benigna"}'
        ev = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": "s",
              "tool_input": {"file_path": "C:/tmp/notas.md", "old_string": "a",
                             "new_string": "b"}, "cwd": "C:/tmp"}
        self.qg._smart_review(ev, "suspicious")
        self.assertEqual(self._ordem()[:2], ["openrouter", "ollama"])
        self.assertGreaterEqual(self._timeout_ollama(), self.TETO_OLLAMA - 5)

    def test_prazo_da_cauda_respeita_o_que_resta_do_hook(self):
        self.qg._hook_remaining = lambda: 90.0
        self.assertEqual(self.qg._local_tail_timeout("ollama"), 90)

    def _ordem(self):
        return [b for b, _ in self.chamadas]

    def _timeout_ollama(self):
        return [t for b, t in self.chamadas if b == "ollama"][0]

    def test_remoto_vem_antes_do_ollama(self):
        self.qg._risk_tier = lambda ev: "low"
        self.respostas["openrouter"] = '{"decision":"allow","reason":"ok"}'
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=60)
        self.assertEqual(self._ordem(), ["openrouter"])
        self.assertEqual(decisao, "allow")
        self.assertIn("[openrouter]", motivo)

    def test_ollama_tem_prazo_proprio_mesmo_com_cadeia_curta(self):
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = False
        self.respostas["ollama"] = '{"decision":"allow","reason":"local ok"}'
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=20)
        self.assertEqual(self._ordem(), ["openrouter", "ollama"])
        self.assertGreaterEqual(self._timeout_ollama(), self.TETO_OLLAMA - 5)
        self.assertEqual(decisao, "allow")
        self.assertIn("[ollama]", motivo)

    def test_risco_alto_tenta_headless_e_depois_ollama(self):
        self.qg._risk_tier = lambda ev: "high"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self.respostas["ollama"] = '{"decision":"allow","reason":"local ok"}'
        decisao, _ = self.qg.query_llm(self._ev("rm build.txt"), timeout=240)
        self.assertEqual(self._ordem(), ["openrouter", "headless", "ollama"])
        self.assertEqual(decisao, "allow")

    def _headless_responde(self, resposta):
        def headless(prompt, system, timeout):
            self.chamadas.append(("headless", timeout))
            return resposta
        self.qg._claude_headless_fallback = headless

    def test_risco_baixo_tenta_headless_depois_do_ollama(self):
        """127 comandos de risco baixo passaram sem analise em 4 dias, com o headless funcionando."""
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self._headless_responde(("ask", "melhor confirmar"))
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=60)
        self.assertEqual(self._ordem(), ["openrouter", "ollama", "headless"])
        self.assertEqual(decisao, "ask")
        self.assertIn("[claude-headless]", motivo)

    def test_risco_baixo_headless_tem_prazo_proprio(self):
        """O Ollama gasta a reserva da cadeia; sem prazo proprio o headless seria sempre pulado."""
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self._headless_responde(("allow", "ok"))
        self.qg.query_llm(self._ev(), timeout=20)
        prazo = dict(self.chamadas).get("headless")
        self.assertIsNotNone(prazo)
        self.assertGreaterEqual(prazo, self.qg.CLAUDE_HEADLESS_TIMEOUT - 5)

    def test_risco_baixo_segue_passando_quando_o_headless_tambem_falha(self):
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        decisao, _ = self.qg.query_llm(self._ev(), timeout=60)
        self.assertEqual(self._ordem(), ["openrouter", "ollama", "headless"])
        self.assertEqual(decisao, "allow")

    def _circuito(self, fechado=True):
        eventos = []
        self.qg._backend_circuit_is_open = lambda b: b == "claude-headless" and not fechado
        self.qg._backend_circuit_failure = lambda b, **k: eventos.append(("falha", b, k))
        self.qg._backend_circuit_success = lambda b: eventos.append(("ok", b))
        return eventos

    def test_risco_baixo_headless_em_pausa_nao_segura_o_comando(self):
        """Headless travado custaria o prazo inteiro em cada comando de risco baixo."""
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self._circuito(fechado=False)
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=60)
        self.assertNotIn("headless", self._ordem())
        self.assertEqual(decisao, "allow")
        self.assertIn(self.qg._t("headless_cooldown"), motivo)

    def test_risco_baixo_falha_e_sucesso_do_headless_contam_para_a_pausa(self):
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        eventos = self._circuito()
        _, motivo = self.qg.query_llm(self._ev(), timeout=60)
        falhas = [e for e in eventos if e[:2] == ("falha", "claude-headless")]
        self.assertEqual(len(falhas), 1)
        self.assertEqual(falhas[0][2]["reset_seconds"], self.qg.CB_PERMANENT_COOLDOWN)
        self.assertIn(self.qg._t("headless_invalid"), motivo)
        self._headless_responde(("allow", "ok"))
        self.qg.query_llm(self._ev(), timeout=60)
        self.assertIn(("ok", "claude-headless"), eventos)

    def test_risco_alto_ignora_a_pausa_do_headless(self):
        self.qg._risk_tier = lambda ev: "high"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self._circuito(fechado=False)
        self.qg.query_llm(self._ev("rm build.txt"), timeout=240)
        self.assertIn("headless", self._ordem())

    def test_risco_baixo_sem_tempo_no_hook_nao_chama_headless(self):
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self.qg._hook_remaining = lambda: 20.0
        decisao, _ = self.qg.query_llm(self._ev(), timeout=20)
        self.assertNotIn("headless", self._ordem())
        self.assertEqual(decisao, "allow")

    def test_ollama_inalcancavel_nao_espera(self):
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = False
        self.qg._ollama_is_reachable = lambda: False
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=20)
        self.assertNotIn("ollama", self._ordem())
        self.assertIn("ollama skip(health)", motivo + str(self.qg._GATEKEEPER_LAST_CHAIN.summary()))

    def test_cadeia_so_com_ollama(self):
        self.qg._build_backend_chain_verbose = lambda: (["ollama"], [])
        self.qg._risk_tier = lambda ev: "low"
        self.qg.CLAUDE_HEADLESS_FALLBACK = False
        self.respostas["ollama"] = '{"decision":"allow","reason":"local ok"}'
        decisao, motivo = self.qg.query_llm(self._ev(), timeout=20)
        self.assertEqual(self._ordem(), ["ollama"])
        self.assertGreaterEqual(self._timeout_ollama(), self.TETO_OLLAMA - 5)
        self.assertIn("[ollama]", motivo)

    def test_resolvedor_ollama_por_ultimo_com_prazo_proprio(self):
        self.qg.CLAUDE_HEADLESS_FALLBACK = True
        self.respostas["ollama"] = '{"verdict":"approve","reason":"ok"}'
        v = self.qg._resolver_llm_call(self._ev(), "base", "open", timeout=20)
        self.assertEqual(self._ordem(), ["openrouter", "headless", "ollama"])
        self.assertGreaterEqual(self._timeout_ollama(), self.TETO_OLLAMA - 5)
        self.assertEqual((v or {}).get("verdict"), "approve")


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
