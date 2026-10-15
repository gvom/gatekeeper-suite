"""Rodada 6: `suite_cli.py providers enable|disable|list` -- ligar/desligar um backend
individualmente pelo CLI, sem precisar saber/reescrever o CSV inteiro de GATEKEEPER_BACKEND_DISABLED.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import suite_cli  # noqa: E402
from suite_core.paths import settings_path  # noqa: E402


def _ns(**kw):
    base = {"provider_command": "list", "json": False, "backend": None}
    base.update(kw)
    return argparse.Namespace(**base)


def _run(args):
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        rc = suite_cli.command_providers(args)
    return rc, saida.getvalue()


def _settings_env():
    caminho = settings_path()
    if not caminho.is_file():
        return {}
    return json.loads(caminho.read_text(encoding="utf-8")).get("env") or {}


class TestProvidersEnableDisable(unittest.TestCase):
    def tearDown(self):
        # A suite inteira compartilha o CLAUDE_CONFIG_DIR da sessao (conftest.py) -- limpa pra
        # nao vazar estado pro proximo teste.
        _run(_ns(provider_command="enable", backend="openrouter"))

    def test_disable_grava_o_backend_no_csv(self):
        rc, saida = _run(_ns(provider_command="disable", backend="openrouter"))
        self.assertEqual(rc, 0)
        self.assertIn("disabled", saida)
        self.assertIn("openrouter", _settings_env().get("GATEKEEPER_BACKEND_DISABLED", ""))

    def test_enable_remove_do_csv(self):
        _run(_ns(provider_command="disable", backend="openrouter"))
        rc, saida = _run(_ns(provider_command="enable", backend="openrouter"))
        self.assertEqual(rc, 0)
        self.assertIn("enabled", saida)
        self.assertNotIn("openrouter", _settings_env().get("GATEKEEPER_BACKEND_DISABLED", ""))

    def test_disable_preserva_outros_ja_desativados(self):
        _run(_ns(provider_command="disable", backend="ollama"))
        _run(_ns(provider_command="disable", backend="openrouter"))
        csv = _settings_env().get("GATEKEEPER_BACKEND_DISABLED", "")
        self.assertIn("ollama", csv)
        self.assertIn("openrouter", csv)
        _run(_ns(provider_command="enable", backend="ollama"))

    def test_backend_desconhecido_e_recusado(self):
        rc, saida = _run(_ns(provider_command="disable", backend="nao-existe"))
        self.assertEqual(rc, 2)
        self.assertIn("unknown backend", saida)

    def test_disable_e_idempotente(self):
        _run(_ns(provider_command="disable", backend="openrouter"))
        rc, _ = _run(_ns(provider_command="disable", backend="openrouter"))
        self.assertEqual(rc, 0)
        csv = _settings_env().get("GATEKEEPER_BACKEND_DISABLED", "")
        self.assertEqual(csv.split(",").count("openrouter"), 1)

    def test_list_mostra_o_roster_completo_com_estado(self):
        _run(_ns(provider_command="disable", backend="openrouter"))
        rc, saida = _run(_ns(provider_command="list"))
        self.assertEqual(rc, 1)  # cadeia vazia neste ambiente isolado -- comportamento de sempre
        self.assertIn("Backends:", saida)
        self.assertIn("[OFF] openrouter", saida)
        self.assertIn("[on ] ollama", saida)

    def test_list_json_inclui_o_roster(self):
        rc, saida = _run(_ns(provider_command="list", json=True))
        dados = json.loads(saida)
        self.assertIn("backends", dados)
        nomes = {item["backend"] for item in dados["backends"]}
        self.assertIn("openrouter", nomes)
        self.assertEqual(len(dados["backends"]), 9)  # + omniroute (Rodada 11)


if __name__ == "__main__":
    unittest.main(verbosity=2)
