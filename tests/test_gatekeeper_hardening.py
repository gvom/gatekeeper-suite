import ast
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from harden_gatekeeper import _replace_once_after, harden_text

PER_BACKEND_CALLS = ("_backend_circuit_success", "_backend_circuit_failure")


def _bound_names(node):
    """Names bound directly inside a function body (arguments, loops, assignments)."""
    names = {argument.arg for argument in node.args.args}
    names.update(argument.arg for argument in node.args.kwonlyargs)
    for child in ast.walk(node):
        if isinstance(child, ast.For) and isinstance(child.target, ast.Name):
            names.add(child.target.id)
        elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            names.add(child.id)
    return names


class HardenedSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        cls.hardened = harden_text(cls.source)
        cls.tree = ast.parse(cls.hardened)
        cls.parents = {}
        for parent in ast.walk(cls.tree):
            for child in ast.iter_child_nodes(parent):
                cls.parents[child] = parent

    def _enclosing_functions(self, node):
        chain = []
        current = self.parents.get(node)
        while current is not None:
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
                chain.append(current)
            current = self.parents.get(current)
        return chain

    def test_hardened_source_compiles(self):
        compile(self.hardened, "gatekeeper-hardened", "exec")

    def test_per_backend_circuit_calls_always_have_backend_in_scope(self):
        """Regression: the injection used to land in _call_sr, raising NameError."""
        checked = 0
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in PER_BACKEND_CALLS:
                continue
            passes_backend = any(
                isinstance(argument, ast.Name) and argument.id == "backend"
                for argument in node.args
            )
            if not passes_backend:
                continue
            checked += 1
            enclosing = self._enclosing_functions(node)
            self.assertTrue(
                any("backend" in _bound_names(function) for function in enclosing),
                f"{node.func.id}(backend) at line {node.lineno} has no binding for `backend`",
            )
        self.assertGreaterEqual(checked, 2)

    def test_smart_review_walks_the_backend_chain(self):
        # Inverted invariant. This used to assert that _call_sr kept the chain-wide breaker,
        # because it called a single backend and had no `backend` in scope. That was the
        # problem: with the fallback backend disabled by default it was literally one
        # provider, and its failure reported "LLM sem resposta" with no trail — the live path
        # for Edit/Write at a suspicious tier, and the one place where trying another model
        # genuinely did not happen. It was also the third writer feeding the chain-wide
        # counter, which is what let one provider's failure throttle every other one.
        call_sr = next(
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_call_sr"
        )
        called = {
            node.func.id for node in ast.walk(call_sr)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("_build_backend_chain_verbose", called)
        self.assertIn("_backend_circuit_is_open", called)
        self.assertIn("_backend_circuit_failure", called)
        self.assertNotIn("_circuit_success", called)
        self.assertNotIn("_circuit_failure", called)

    def test_smart_review_is_bounded_by_the_process_budget(self):
        # It had no deadline at all: two phases of up to ~200s each, against a 420s hook
        # timeout. Blowing the hook discards the guard's decision entirely.
        call_sr = next(
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_call_sr"
        )
        called = {
            node.func.id for node in ast.walk(call_sr)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("_phase_deadline", called)

    def test_chain_loop_uses_the_per_backend_breaker(self):
        # Rodada 9: o corpo da tentativa saiu do loop para `_tentar` (remotos e cauda local).
        loop_index = self.hardened.find("    def _tentar(backend: str, per_to: int, prazo: float)")
        self.assertGreater(loop_index, 0)
        tail = self.hardened[loop_index:]
        self.assertIn("_backend_circuit_success(backend)", tail)
        self.assertIn("_backend_circuit_failure(backend)", tail)

    def test_hardening_is_idempotent(self):
        self.assertEqual(harden_text(self.hardened), self.hardened)

    def test_project_cwd_setter_is_injected(self):
        # Regression: the anchor tracked `sys.stdin.read()`. When the payload read changed to
        # `sys.stdin.buffer.read()` the guard skipped the injection in silence, leaving the two
        # readers without a setter, so the project policy resolved from the process cwd.
        self.assertIn('os.environ["GATEKEEPER_PROJECT_CWD"]', self.hardened)
        self.assertEqual(self.hardened.count('os.environ["GATEKEEPER_PROJECT_CWD"]'), 1)
        # Assert the two INJECTED readers by name rather than counting every reader. The count
        # was a proxy for "both injections landed", and it broke the moment the guard's own
        # source gained a legitimate third reader — while the thing worth checking still held.
        for injected in ('_gk_load_project_policy(os.getenv("GATEKEEPER_PROJECT_CWD"))',
                         '_gk_project_floor(os.getenv("GATEKEEPER_PROJECT_CWD"))'):
            self.assertIn(injected, self.hardened)
        self.assertGreaterEqual(self.hardened.count('os.getenv("GATEKEEPER_PROJECT_CWD")'), 2)

    def test_the_setter_is_injected_even_when_the_source_already_reads_the_variable(self):
        # The idempotency guard tested for the variable NAME, so as soon as gatekeeper.py read
        # `GATEKEEPER_PROJECT_CWD` itself the hardener silently skipped injecting the setter —
        # and without the setter the project policy resolves from the process cwd, not the
        # hook's. `_floor_pinned_by_project` is exactly such a reader.
        self.assertIn("GATEKEEPER_PROJECT_CWD", self.source, "the source must read it")
        self.assertNotIn('os.environ["GATEKEEPER_PROJECT_CWD"]', self.source,
                         "only the hardener assigns it")
        self.assertIn('os.environ["GATEKEEPER_PROJECT_CWD"]', self.hardened)

    def test_remote_ask_wrapper_is_injected_once(self):
        self.assertEqual(self.hardened.count("_gatekeeper_remote_ask_impl = remote_ask"), 1)

    def test_marker_is_not_duplicated_as_a_literal(self):
        # The marker used to be hardcoded inside `helper`, so bumping it broke the
        # `MARKER in source` short-circuit and re-hardening raised.
        from harden_gatekeeper import MARKER
        self.assertIn(MARKER, self.hardened)
        self.assertEqual(self.hardened.count(MARKER), 1)

    def test_project_policy_file_is_protected(self):
        # This injection is anchored on the sensitive-state pattern list; it used to be
        # skipped silently whenever that list changed, leaving the policy file writable.
        self.assertIn(".gatekeeper-suite", self.hardened)
        self.assertIn("remote_asks", self.hardened)

    CHAIN_WIDE_BREAKER = (
        "_circuit_is_open", "_circuit_failure", "_circuit_success",
        "_cb_save", "_cb_load", "_cb_read_payload",
        "_CB_STATE_FILE", "_CB_FAILURES", "_CB_OPEN_UNTIL", "_CB_LOADED",
    )

    def test_the_chain_wide_breaker_is_gone(self):
        # The per-backend cooldown superseded it: all three chain sites drop a backend whose
        # circuit is open before attempting it, so the chain-wide counter could only ever
        # throttle providers that had not failed. Its writers lost their last caller in that
        # refactor, and what was left behind was worse than unused — `_cb_save` did an
        # unleased read-modify-write on the very file the per-backend store owns, and
        # `_circuit_is_open` capped HTTP retries from state nobody maintained.
        # The surviving per-backend names contain the removed ones as substrings
        # (`_backend_circuit_is_open`), so a plain `in` matches them and the guard would never
        # go green. Plain booleans, not assertNotIn: a 300 KB source dumps the whole file.
        for gone in self.CHAIN_WIDE_BREAKER:
            pattern = re.compile(r"(?<!_backend)" + re.escape(gone))
            self.assertFalse(pattern.search(self.source), f"{gone} still in the source")
            self.assertFalse(pattern.search(self.hardened), f"{gone} still in the hardened copy")
        # The per-backend names must survive the deletion; they share a suffix.
        self.assertIn("_backend_circuit_is_open", self.source)
        self.assertIn("_backend_circuit_failure", self.source)
        self.assertIn("_backend_circuit_success", self.source)

    def test_http_retries_are_no_longer_gated_on_the_dead_counter(self):
        post = next(
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_http_post_json_httpx"
        )
        called = {
            node.func.id for node in ast.walk(post)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertNotIn("_circuit_is_open", called)

    def test_the_circuit_file_still_resolves_through_the_config_dir(self):
        # The literal left the guard with the chain-wide breaker; the invariant did not. The
        # per-backend store owns the file now and resolves it through config_base_dir.
        import tempfile
        from suite_core.backend_health import default_path
        previous = os.environ.get("CLAUDE_CONFIG_DIR")
        with tempfile.TemporaryDirectory(prefix="gk-cbd-") as temp:
            os.environ["CLAUDE_CONFIG_DIR"] = temp
            try:
                resolved = default_path()
            finally:
                if previous is None:
                    os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = previous
            self.assertEqual(resolved.name, "gatekeeper_cb.json")
            self.assertTrue(
                str(resolved).startswith(temp), f"{resolved} escaped {temp}"
            )

    STATE_FILES = (
        "gatekeeper.log", "gatekeeper_session.json", "gatekeeper_cache.json",
        "gatekeeper_remote_asks.json", "gatekeeper_failopen.json",
        "gatekeeper_http_cache.json", "gatekeeper_secret.key",
    )

    def test_state_paths_honour_the_config_dir_override(self):
        # Every guard state file must resolve through _gatekeeper_path, including the
        # pending remote-ask markers.
        for name in self.STATE_FILES:
            self.assertIn(f'_gatekeeper_path("{name}")', self.hardened)
        self.assertNotIn('os.path.expanduser("~/.claude/', self.hardened)

    def test_the_source_itself_resolves_through_the_helper(self):
        # The resolution used to be injected only at install time, so running the repo
        # source directly — CLI, test harness, checkout — wrote to the home directory even
        # with CLAUDE_CONFIG_DIR pointing elsewhere. An isolated test then mutated real state.
        for name in self.STATE_FILES:
            self.assertIn(f'_gatekeeper_path("{name}")', self.source)
        self.assertNotIn('os.path.expanduser("~/.claude/', self.source)
        self.assertIn("def _gatekeeper_config_dir", self.source)

    def test_the_helper_is_not_defined_twice(self):
        # It lives in the source now; injecting it again would shadow it.
        self.assertEqual(self.hardened.count("def _gatekeeper_config_dir"), 1)
        self.assertEqual(self.hardened.count("def _gatekeeper_path"), 1)

    def test_a_hardcoded_state_path_fails_the_hardening(self):
        # The eight rewrites used to be blind `str.replace` calls: a new path added without
        # the helper would ship with `~/.claude` fixed and nothing would say so.
        broken = self.source.replace(
            '_gatekeeper_path("gatekeeper_session.json")',
            'os.path.expanduser("~/.claude/gatekeeper_session.json")',
        )
        self.assertNotEqual(broken, self.source)
        with self.assertRaises(RuntimeError):
            harden_text(broken)

    def test_decision_telemetry_is_injected(self):
        self.assertIn("gatekeeper_decision", self.hardened)

    def test_git_add_is_not_treated_as_read_only(self):
        marker = self.hardened.index("GIT_READ_ONLY")
        block = self.hardened[marker:marker + 400]
        self.assertNotIn('"add",', block)


class HarnessIsolationTests(unittest.TestCase):
    """The harness must not write to the real installation.

    It cleared `GATEKEEPER_*` but never set `CLAUDE_CONFIG_DIR`, so every state path resolved
    under `~/.claude`: each run appended ~1000 lines of its own mocked traffic to the
    production log and rotated the real one away. On 27/07 that destroyed the history in the
    middle of an incident investigation — the log went from 3337 to 1081 lines.
    """

    HARNESS = ROOT / "gatekeeper" / "test_gatekeeper.py"

    def test_the_harness_isolates_state_before_importing_the_guard(self):
        source = self.HARNESS.read_text(encoding="utf-8")
        setter = source.find('os.environ["CLAUDE_CONFIG_DIR"]')
        importer = source.find("spec.loader.exec_module")
        self.assertGreater(setter, 0, "harness must set CLAUDE_CONFIG_DIR")
        self.assertLess(setter, importer,
                        "the guard reads its paths at import time, so the override must precede it")

    def test_the_harness_leaves_the_real_log_untouched(self):
        # Comparar mtime nao servia: o guardiao INSTALADO escreve neste mesmo log a cada chamada
        # de ferramenta, entao qualquer atividade concorrente na maquina reprovava o teste sem
        # que o harness tivesse escrito nada. A verificacao agora e atribuivel — le apenas os
        # bytes acrescentados e procura os `cwd` de fixture, que nenhuma sessao real produz.
        import re
        import subprocess
        log = Path(os.path.expanduser("~/.claude")) / "gatekeeper.log"
        offset = log.stat().st_size if log.is_file() else 0
        fixtures = {c for c in re.findall(r'"cwd":\s*"([^"]+)"',
                                          self.HARNESS.read_text(encoding="utf-8"))}
        self.assertTrue(fixtures, "sem cwd de fixture nao ha o que atribuir")

        def vazou(linha: str) -> bool:
            partes = linha.split(" | ")
            return len(partes) > 2 and partes[2].strip() in fixtures

        # O critério tem de continuar capaz de acusar: um teste de poluição que não reconhece uma
        # linha poluída passa sempre. `/proj` é fixture; um caminho real da máquina não é.
        self.assertTrue(vazou("[2026-01-01 00:00:00] -> PreToolUse | Bash | /proj"))
        self.assertFalse(vazou(f"[2026-01-01 00:00:00] -> PreToolUse | Bash | {ROOT}"))
        result = subprocess.run(
            [sys.executable, str(self.HARNESS)],
            capture_output=True, cwd=str(ROOT), timeout=900,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        tail = result.stdout.decode("utf-8", "replace")[-400:]
        self.assertIn("0 FAIL", tail, tail)
        if not log.is_file():
            return
        with open(log, "rb") as handle:
            handle.seek(offset)
            acrescentado = handle.read().decode("utf-8", "replace")
        # Cobre as linhas de decisão, que foram as ~1000 por rodada do incidente de 27/07. Uma
        # linha sem campo de `cwd` escapa deste critério — a troca é aceitar isso em vez de
        # reprovar por atividade legítima da máquina.
        vazados = [linha for linha in acrescentado.splitlines() if vazou(linha)]
        self.assertEqual(vazados, [], "the harness wrote to the production log")


class StdinEncodingTests(unittest.TestCase):
    """The hook payload is UTF-8; Windows text stdin defaults to cp1252."""

    PAYLOAD = {
        "hook_event_name": "PreToolUse",
        "tool_name": "AskUserQuestion",
        "cwd": "/p",
        "session_id": "enc",
        "tool_input": {"questions": [{
            "question": "Configuração da notificação já está ação?",
            "header": "Acentuação",
            "multiSelect": False,
            "options": [{"label": "Opção não-ASCII ✅", "description": "descrição"}],
        }]},
    }

    def test_accents_survive_the_hook_boundary(self):
        import subprocess
        import tempfile
        # The hardened copy resolves state through CLAUDE_CONFIG_DIR, so the run stays
        # inside a throwaway directory and the log can be inspected.
        hardened = harden_text((ROOT / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="gk-enc-") as temp:
            script = Path(temp) / "gatekeeper.py"
            script.write_bytes(hardened.replace("\r\n", "\n").encode("utf-8"))
            environment = {
                **os.environ,
                "CLAUDE_CONFIG_DIR": temp,
                "GATEKEEPER_REMOTE": "",       # no Telegram round trip in this test
                "GATEKEEPER_LOG_ENABLED": "true",
                "PYTHONPATH": str(ROOT),
            }
            result = subprocess.run(
                [sys.executable, str(script)],
                input=json.dumps(self.PAYLOAD, ensure_ascii=False).encode("utf-8"),
                capture_output=True, env=environment, timeout=120,
            )
            stdout = result.stdout.decode("utf-8", errors="replace")
            self.assertTrue(stdout.strip(), f"no output; stderr={result.stderr[:400]!r}")
            self.assertEqual(
                json.loads(stdout)["hookSpecificOutput"]["permissionDecision"], "allow"
            )
            log = (Path(temp) / "gatekeeper.log").read_text(encoding="utf-8")
        # The header travels from the JSON payload into the log through the decode path.
        self.assertIn("Acentuação", log)
        self.assertNotIn("AcentuaÃ§Ã£o", log)


class ReplaceOnceAfterTests(unittest.TestCase):
    SOURCE = "alpha\n    hit()\nanchor\n    hit()\n"

    def test_replaces_only_after_the_anchor(self):
        result = _replace_once_after(self.SOURCE, "anchor", "    hit()", "    patched()", "test")
        self.assertEqual(result, "alpha\n    hit()\nanchor\n    patched()\n")

    def test_missing_anchor_fails_loudly(self):
        with self.assertRaises(RuntimeError):
            _replace_once_after(self.SOURCE, "absent", "    hit()", "    patched()", "test")

    def test_missing_target_after_anchor_fails_loudly(self):
        with self.assertRaises(RuntimeError):
            _replace_once_after(self.SOURCE, "anchor", "    absent()", "    patched()", "test")


if __name__ == "__main__":
    unittest.main()
