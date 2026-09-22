"""Rodada 6: backend desativado pelo dono (GATEKEEPER_BACKEND_DISABLED) e pulado em qualquer
cadeia -- gatekeeper.py (decisao real), providers.py (probe/health/CLI) e
plan_review/backends.py (painel de auto-revisao), inclusive `build_callers(backends=[...])`
explicito.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


class BackendChainDisabledTests(unittest.TestCase):
    """`gatekeeper.py::_build_backend_chain_verbose()` -- a cadeia real de decisao."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "qg_backend_disabled", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        cls.qg = importlib.util.module_from_spec(spec)
        sys.modules["qg_backend_disabled"] = cls.qg
        spec.loader.exec_module(cls.qg)

    def setUp(self):
        self.qg = type(self).qg
        self._chain_raw_anterior = self.qg._BACKEND_CHAIN_RAW
        self._cred_anterior = self.qg._backend_has_credentials
        self._disabled_anterior = self.qg._disabled_backends
        # Foca so no filtro novo -- credencial sempre ok, nada desativado por padrao.
        self.qg._backend_has_credentials = lambda b: True
        self.qg._disabled_backends = lambda: frozenset()

    def tearDown(self):
        self.qg._BACKEND_CHAIN_RAW = self._chain_raw_anterior
        self.qg._backend_has_credentials = self._cred_anterior
        self.qg._disabled_backends = self._disabled_anterior

    def test_backend_desativado_e_pulado_com_motivo_logado(self):
        self.qg._BACKEND_CHAIN_RAW = "gemini,ollama"
        self.qg._disabled_backends = lambda: frozenset({"gemini"})
        chain, dropped = self.qg._build_backend_chain_verbose()
        self.assertEqual(chain, ["ollama"])
        self.assertEqual(dropped, [("gemini", "desativado pelo dono (GATEKEEPER_BACKEND_DISABLED)")])

    def test_sem_nada_desativado_a_cadeia_fica_intacta(self):
        self.qg._BACKEND_CHAIN_RAW = "gemini,ollama"
        chain, dropped = self.qg._build_backend_chain_verbose()
        self.assertEqual(chain, ["gemini", "ollama"])
        self.assertEqual(dropped, [])

    def test_desativar_todos_esvazia_a_cadeia_sem_quebrar(self):
        # Mesmo comportamento de hoje quando a cadeia fica vazia por outro motivo (ex. sem
        # credencial em nenhum) -- cai pra 'ask', nao levanta excecao.
        self.qg._BACKEND_CHAIN_RAW = "gemini,ollama"
        self.qg._disabled_backends = lambda: frozenset({"gemini", "ollama"})
        chain, dropped = self.qg._build_backend_chain_verbose()
        self.assertEqual(chain, [])
        self.assertEqual(len(dropped), 2)

    def test_desativado_vence_mesmo_com_credencial_valida(self):
        # Nao e "sem credencial" -- e desativado por decisao do dono, motivo diferente.
        self.qg._BACKEND_CHAIN_RAW = "openrouter"
        self.qg._disabled_backends = lambda: frozenset({"openrouter"})
        chain, dropped = self.qg._build_backend_chain_verbose()
        self.assertEqual(chain, [])
        self.assertEqual(dropped, [("openrouter", "desativado pelo dono (GATEKEEPER_BACKEND_DISABLED)")])

    def test_desativado_vence_o_motivo_mesmo_sem_credencial(self):
        # Achado ao vivo do gate (Rodada 6, Fase 6): a checagem de credencial rodava ANTES da de
        # desativado, entao um backend desativado E sem credencial saia relatado como "sem
        # credencial" -- verdade incompleta, escondia a decisao real do dono. Desativado precisa
        # vencer o motivo relatado, nao so o resultado (fora da cadeia de qualquer jeito).
        self.qg._backend_has_credentials = lambda b: False
        self.qg._BACKEND_CHAIN_RAW = "openrouter"
        self.qg._disabled_backends = lambda: frozenset({"openrouter"})
        chain, dropped = self.qg._build_backend_chain_verbose()
        self.assertEqual(chain, [])
        self.assertEqual(dropped, [("openrouter", "desativado pelo dono (GATEKEEPER_BACKEND_DISABLED)")])


class ConfiguredChainDisabledTests(unittest.TestCase):
    """`suite_core/providers.py::configured_chain()` -- usado por health/probe/CLI."""

    def test_backend_desativado_nao_aparece_na_cadeia(self):
        from suite_core.providers import configured_chain
        env = {"GATEKEEPER_BACKEND_CHAIN": "gemini,ollama,openrouter",
              "GATEKEEPER_BACKEND_DISABLED": "gemini,openrouter"}
        self.assertEqual(configured_chain(env), ("ollama",))

    def test_sem_nada_desativado_comportamento_intacto(self):
        from suite_core.providers import configured_chain
        env = {"GATEKEEPER_BACKEND_CHAIN": "gemini,ollama"}
        self.assertEqual(configured_chain(env), ("gemini", "ollama"))

    def test_espacos_e_maiusculas_no_csv_de_desativados_sao_normalizados(self):
        from suite_core.providers import configured_chain
        env = {"GATEKEEPER_BACKEND_CHAIN": "gemini,ollama",
              "GATEKEEPER_BACKEND_DISABLED": " GEMINI , "}
        self.assertEqual(configured_chain(env), ("ollama",))


if __name__ == "__main__":
    unittest.main()
