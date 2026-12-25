"""Backend lento e repetido vai para o fim da fila, e as latencias aparecem com p50/p95."""
import tempfile
import time
import unittest
from pathlib import Path

from suite_core import telemetry
from suite_core.backend_health import SLOW_MS, SLOW_SECONDS, SLOW_STREAK, BackendCircuitStore


class SlowBackendTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.loja = BackendCircuitStore(Path(tmp.name) / "cb.json")

    def ordem(self, depois=0.0):
        return self.loja.slow_last(["a", "b"], str, now=time.time() + depois)

    def respostas(self, backend, *tempos):
        for ms in tempos:
            self.assertTrue(self.loja.success(backend, ms))

    def test_so_rebaixa_depois_de_repetir(self):
        self.respostas("a", *[SLOW_MS + 1] * (SLOW_STREAK - 1))
        self.assertEqual(self.ordem(), ["a", "b"])
        self.respostas("a", SLOW_MS + 1)
        self.assertEqual(self.ordem(), ["b", "a"])

    def test_volta_com_o_tempo_ou_com_uma_resposta_rapida(self):
        self.respostas("a", *[SLOW_MS + 1] * SLOW_STREAK)
        self.assertEqual(self.ordem(SLOW_SECONDS + 1), ["a", "b"])
        self.respostas("a", 100)
        self.assertEqual(self.ordem(), ["a", "b"])

    def test_todos_lentos_mantem_a_ordem_configurada(self):
        for backend in "ab":
            self.respostas(backend, *[SLOW_MS + 1] * SLOW_STREAK)
        self.assertEqual(self.ordem(), ["a", "b"])

    def test_sucesso_sem_medida_nao_apaga_a_sequencia(self):
        self.respostas("a", *[SLOW_MS + 1] * (SLOW_STREAK - 1))
        self.respostas("a", None, SLOW_MS + 1)
        self.assertEqual(self.ordem(), ["b", "a"])

    def test_o_guardiao_usa_a_fila_reordenada(self):
        import importlib.util
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.loja.path.parent),
                                          "GATEKEEPER_BACKEND_CHAIN": "gemini,cerebras",
                                          "GEMINI_API_KEY": "x", "CEREBRAS_API_KEY": "y"}):
            caminho = Path(__file__).resolve().parent.parent / "gatekeeper" / "gatekeeper.py"
            spec = importlib.util.spec_from_file_location("qg_lento", caminho)
            qg = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(qg)
            qg._backend_has_credentials = lambda _b: True
            self.assertEqual(qg._build_backend_chain_verbose()[0], ["gemini", "cerebras"])
            for _ in range(SLOW_STREAK):
                qg._backend_circuit_success("gemini", SLOW_MS / 1000 + 1)
            self.assertEqual(qg._build_backend_chain_verbose()[0], ["cerebras", "gemini"])

    def test_percentis(self):
        eventos = [{"event": "x", "properties": {"backend": "a", "latencyMs": n}} for n in range(1, 101)]
        medidas = telemetry.summarize(eventos)["backendLatencies"]["a"]
        self.assertEqual((medidas["p50Ms"], medidas["p95Ms"], medidas["maxMs"]), (50, 95, 100))


if __name__ == "__main__":
    unittest.main()
