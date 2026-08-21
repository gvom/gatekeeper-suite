"""Orçamento dinâmico do hook gatekeeper (P07).

O timeout externo do hook (settings.json) e o orçamento interno do processo
derivam da configuração REAL: cada backend na cadeia soma seu teto, headless
e remoto somam os seus, e o timeout externo embrulha tudo com margem de
segurança. Cadastrar backend aumenta o teto; remover/desativar diminui.
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import hook_budget as hb  # noqa: E402

BASE_ENV = {
    "GATEKEEPER_BACKEND_CHAIN": "ollama,gemini",
    "GATEKEEPER_CLAUDE_HEADLESS": "false",
}


def _timeout_esperado(budget: int) -> int:
    margem = max(hb.MIN_MARGIN_S, math.ceil(budget * hb.MARGIN_RATIO))
    return max(hb.MIN_TIMEOUT_S, min(hb.MAX_TIMEOUT_S, budget + margem))


class AffectsTests(unittest.TestCase):
    def test_budget_keys_are_recognized(self):
        self.assertTrue(hb.affects_hook_budget("GATEKEEPER_BACKEND_CHAIN"))
        self.assertTrue(hb.affects_hook_budget("GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT"))

    def test_per_backend_prefix_is_recognized(self):
        self.assertTrue(hb.affects_hook_budget("GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA"))

    def test_unrelated_key_is_not(self):
        self.assertFalse(hb.affects_hook_budget("GATEKEEPER_TIMEOUT"))
        self.assertFalse(hb.affects_hook_budget("GATEKEEPER_UI_LANGUAGE"))


class BudgetTests(unittest.TestCase):
    def test_each_backend_in_the_chain_adds_its_ceiling(self):
        dois = hb.compute_hook_budget(BASE_ENV)
        tres = hb.compute_hook_budget({**BASE_ENV,
                                       "GATEKEEPER_BACKEND_CHAIN": "ollama,gemini,cerebras"})
        self.assertEqual(tres - dois, hb.DEFAULT_PER_BACKEND_TIMEOUT,
                         "cadastrar um backend deve somar exatamente um teto")

    def test_removing_a_backend_shrinks_the_budget(self):
        um = hb.compute_hook_budget({**BASE_ENV, "GATEKEEPER_BACKEND_CHAIN": "ollama"})
        self.assertEqual(hb.compute_hook_budget(BASE_ENV) - um,
                         hb.DEFAULT_PER_BACKEND_TIMEOUT)

    def test_per_backend_override_wins_over_the_global_ceiling(self):
        env = {**BASE_ENV, "GATEKEEPER_BACKEND_CHAIN": "ollama",
               "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA": "90"}
        self.assertEqual(hb.compute_hook_budget(env) - hb.compute_hook_budget(
            {**env, "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA": "20"}), 70)

    def test_headless_enabled_adds_its_timeout(self):
        com = hb.compute_hook_budget({**BASE_ENV, "GATEKEEPER_CLAUDE_HEADLESS": "true"})
        self.assertEqual(com - hb.compute_hook_budget(BASE_ENV),
                         hb.DEFAULT_HEADLESS_TIMEOUT)

    def test_remote_telegram_adds_the_remote_timeout(self):
        com = hb.compute_hook_budget({**BASE_ENV, "GATEKEEPER_REMOTE": "telegram"})
        self.assertEqual(com - hb.compute_hook_budget(BASE_ENV),
                         hb.DEFAULT_REMOTE_TIMEOUT)

    def test_budget_never_falls_below_the_floor(self):
        env = {"GATEKEEPER_BACKEND_CHAIN": "ollama",
               "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA": "5",
               "GATEKEEPER_CLAUDE_HEADLESS": "false"}
        self.assertGreaterEqual(hb.compute_hook_budget(env), hb.MIN_BUDGET_S)


class TimeoutTests(unittest.TestCase):
    def test_timeout_is_budget_plus_margin(self):
        budget = hb.compute_hook_budget(BASE_ENV)
        self.assertEqual(hb.compute_hook_timeout(BASE_ENV), _timeout_esperado(budget))

    def test_explicit_budget_still_rules(self):
        env = {**BASE_ENV, "GATEKEEPER_HOOK_BUDGET": "380"}
        self.assertEqual(hb.compute_hook_timeout(env), _timeout_esperado(380))

    def test_margin_floor_protects_short_chains(self):
        env = {**BASE_ENV, "GATEKEEPER_HOOK_BUDGET": "100"}
        # 15% de 100 = 15 < MIN_MARGIN_S: vale o piso.
        self.assertEqual(hb.compute_hook_timeout(env), 100 + hb.MIN_MARGIN_S)

    def test_ratio_margin_protects_long_chains(self):
        env = {**BASE_ENV, "GATEKEEPER_HOOK_BUDGET": "1000"}
        self.assertEqual(hb.compute_hook_timeout(env), 1000 + math.ceil(1000 * hb.MARGIN_RATIO))

    def test_timeout_is_clamped_at_the_ceiling(self):
        env = {**BASE_ENV, "GATEKEEPER_HOOK_BUDGET": "100000"}
        self.assertEqual(hb.compute_hook_timeout(env), hb.MAX_TIMEOUT_S)


class SyncTests(unittest.TestCase):
    def _dados(self) -> dict:
        return {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [
                        {"command": "python gatekeeper.py", "timeout": 420},
                        {"command": "python outro_script.py", "timeout": 420},
                    ]},
                ],
                "UserPromptSubmit": [
                    {"hooks": [{"command": "python gatekeeper.py --prompt", "timeout": 10}]},
                ],
            },
        }

    def test_only_dynamic_gatekeeper_entries_are_retimed(self):
        dados = self._dados()
        self.assertTrue(hb.sync_hook_timeouts(dados, 290))
        pre = dados["hooks"]["PreToolUse"][0]["hooks"]
        self.assertEqual(pre[0]["timeout"], 290, "entrada dinamica do gatekeeper acompanha")
        self.assertEqual(pre[1]["timeout"], 420, "script de terceiros fica intacto")
        barato = dados["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(barato["timeout"], 10, "hook barato (< piso dinamico) fica intacto")

    def test_no_change_returns_false(self):
        dados = self._dados()
        self.assertFalse(hb.sync_hook_timeouts(dados, 420))
        self.assertFalse(hb.sync_hook_timeouts({}, 290))
        self.assertFalse(hb.sync_hook_timeouts({"hooks": "corrompido"}, 290))


if __name__ == "__main__":
    unittest.main()
