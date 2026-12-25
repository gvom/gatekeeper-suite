import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import install
import installer_wizard
from installer_wizard import (
    COMPONENT_GATEKEEPER,
    COMPONENT_GOVERNOR,
    MANAGED_ENV_KEYS,
    CheckResult,
    Prompt,
    VisualPrompt,
    VisualUIUnavailable,
    bootstrap_visual_ui,
    backend_diagnostics,
    build_interactive_plan,
    configure_telegram,
    create_prompt,
    discover_telegram_chat_id,
    existing_settings_env,
    governor_preset,
    is_valid_chat_id,
    recommended_plan,
    telegram_bot_username,
    telegram_diagnostic,
    ollama_diagnostic,
    run_preflight,
)


class _FakePromptObject:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class _FakeInquirer:
    def __init__(self, values):
        self.values = iter(values)
        self.calls = []

    def _prompt(self, kind, **kwargs):
        self.calls.append((kind, kwargs))
        return _FakePromptObject(next(self.values))

    def select(self, **kwargs):
        return self._prompt("select", **kwargs)

    def checkbox(self, **kwargs):
        return self._prompt("checkbox", **kwargs)

    def confirm(self, **kwargs):
        return self._prompt("confirm", **kwargs)

    def text(self, **kwargs):
        return self._prompt("text", **kwargs)

    def secret(self, **kwargs):
        return self._prompt("secret", **kwargs)


class _FakeConsole:
    def __init__(self):
        self.lines = []

    def print(self, value="", **_kwargs):
        self.lines.append(value)

    def status(self, _message, **_kwargs):
        class _Status:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False
        return _Status()


class InstallerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="gatekeeper-installer-")
        self.previous_config = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmpdir

    def tearDown(self):
        if self.previous_config is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.previous_config
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_component_hook_counts(self):
        hooks = os.path.join(self.tmpdir, "hooks")
        # Gatekeeper: PreToolUse Bash / Write|Edit|MultiEdit / AskUserQuestion /
        # ExitPlanMode, Elicitation, PermissionRequest, UserPromptSubmit, e o PostToolUse do
        # fechamento na decisao local (ETAPA-B Fase 5), e o aviso de terminal esperando
        # (Notification, Rodada 7), e a regra de producao em PowerShell e MCP.
        self.assertEqual(len(install._hook_specs(hooks, (COMPONENT_GATEKEEPER,))), 13)
        # Governor: PreToolUse barrier, SessionStart monitor, Stop verifier, UserPromptSubmit (pedido em lista), PostToolUse e
        # PostToolUseFailure inflight, e o bootstrap de manifesto em PostToolUse|ExitPlanMode — que entra aqui, e
        # nao no gatekeeper, porque quem consome o manifesto e o verificador de encerramento.
        self.assertEqual(len(install._hook_specs(hooks, (COMPONENT_GOVERNOR,))), 7)
        self.assertEqual(len(install._hook_specs(hooks)), 20)

    def test_inflight_marker_is_removed_when_the_tool_fails(self):
        # PostToolUse nao dispara em falha; sem PostToolUseFailure o marcador ficava ate o TTL.
        specs = install._hook_specs(os.path.join(self.tmpdir, "hooks"), (COMPONENT_GOVERNOR,))
        eventos = {s[0] for s in specs if "governor_inflight_end.py" in s[2]["hooks"][0]["command"]}
        self.assertEqual(eventos, {"PostToolUse", "PostToolUseFailure"})

    def test_plan_review_owns_exit_plan_mode(self):
        # A revisao de plano tem hook proprio: o classificador geral de ferramentas nao decide
        # plano, e dois hooks no mesmo evento seriam processamento duplicado.
        specs = install._hook_specs(os.path.join(self.tmpdir, "hooks"), (COMPONENT_GATEKEEPER,))
        plano = [s for s in specs if s[2].get("matcher") == "ExitPlanMode"]
        # Tres: o gate que decide (PreToolUse), a espera ao lado do dialogo (PermissionRequest) e o
        # registrador da aprovacao nativa (PostToolUse). Nenhum deles e o classificador geral de ferramentas.
        self.assertEqual({s[0] for s in plano}, {"PreToolUse", "PermissionRequest", "PostToolUse"})
        for evento, identificador, bloco, prepend in plano:
            with self.subTest(evento=evento):
                self.assertIn("plan_gate.py", identificador)
                self.assertIn("plan_gate.py", bloco["hooks"][0]["command"])
                self.assertNotIn("gatekeeper.py", bloco["hooks"][0]["command"])
                if evento == "PreToolUse":
                    self.assertTrue(prepend, "o gate de plano precede os blocos gerais")

    def test_interactive_decisions_are_intercepted(self):
        specs = install._hook_specs(os.path.join(self.tmpdir, "hooks"), (COMPONENT_GATEKEEPER,))
        matchers = [spec[2].get("matcher") for spec in specs if spec[0] == "PreToolUse"]
        self.assertIn("AskUserQuestion", matchers)
        self.assertIn("ExitPlanMode", matchers)
        self.assertIn("Elicitation", [spec[0] for spec in specs])
        # NotebookEdit must be hooked, otherwise its tier/floor classification is dead code.
        self.assertTrue(any("NotebookEdit" in str(matcher) for matcher in matchers))

    def test_terminal_waiting_notification_is_registered(self):
        specs = install._hook_specs(os.path.join(self.tmpdir, "hooks"), (COMPONENT_GATEKEEPER,))
        aviso = [s for s in specs if s[0] == "Notification"]
        self.assertEqual(len(aviso), 1)
        evento, identificador, bloco, _prepend = aviso[0]
        self.assertEqual(identificador, "gatekeeper.py::TerminalWaiting")
        self.assertEqual(bloco["matcher"], "permission_prompt|elicitation_dialog|elicitation_url_dialog")
        self.assertIn("gatekeeper.py", bloco["hooks"][0]["command"])
        self.assertLessEqual(bloco["hooks"][0]["timeout"], 15)

    def test_merge_settings_preserves_user_data_and_reconciles_suite(self):
        settings_path = os.path.join(self.tmpdir, "settings.json")
        original = {
            "env": {
                "USER_SETTING": "keep-me",
                "GATEKEEPER_GEMINI_API_KEY": "stale-secret",
                "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "90",
            },
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash",
                        "hooks": [{"type": "command", "command": "python user_guard.py"}],
                    },
                    {
                        "matcher": "Bash",
                        "hooks": [{"type": "command", "command": "python old/gatekeeper.py"}],
                    },
                ]
            },
            "permissions": {"allow": ["Read"]},
        }
        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump(original, handle)

        added, removed, changed = install.merge_settings(
            os.path.join(self.tmpdir, "hooks"),
            components=(COMPONENT_GOVERNOR,),
            env_updates={"GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "95"},
            replace_managed_env=True,
        )

        self.assertEqual(added, 7)
        self.assertEqual(removed, 1)
        self.assertGreaterEqual(changed, 2)
        with open(settings_path, encoding="utf-8") as handle:
            data = json.load(handle)

        self.assertEqual(data["env"]["USER_SETTING"], "keep-me")
        self.assertEqual(data["env"]["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"], "95")
        self.assertNotIn("GATEKEEPER_GEMINI_API_KEY", data["env"])
        self.assertEqual(data["permissions"], {"allow": ["Read"]})

        commands = json.dumps(data["hooks"])
        self.assertIn("user_guard.py", commands)
        self.assertNotIn("old/gatekeeper.py", commands)
        self.assertIn("governor_barrier.py", commands)
        self.assertNotIn('"gatekeeper.py"', commands)
        self.assertTrue(os.path.exists(settings_path + ".bak"))


    def test_configure_only_requires_existing_runtime(self):
        checks = [CheckResult("Python", True, True, "ok")]
        with mock.patch.object(install, "run_preflight", return_value=checks), \
             mock.patch.object(install, "print_preflight", return_value=True):
            result = install.main([
                "--non-interactive",
                "--configure-only",
                "--components",
                "governor",
            ])
        self.assertEqual(result, 1)


    def test_default_interactive_plan_configures_both_components(self):
        answers = iter(["", "", "", "", "", "", "", "n"])
        prompt = Prompt(
            input_fn=lambda _msg: next(answers),
            secret_fn=lambda _msg: "",
            output_fn=lambda _text: None,
        )
        plan = build_interactive_plan(
            prompt,
            components=(COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR),
        )
        self.assertEqual(plan.env["GATEKEEPER_BACKEND_CHAIN"], "ollama")
        self.assertEqual(plan.env["GATEKEEPER_AUTO_FLOOR"], "balanced")
        self.assertEqual(plan.env["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"], "95")
        self.assertEqual(plan.env["GATEKEEPER_REMOTE"], "")
        self.assertTrue(plan.replace_managed_env)

    def test_existing_settings_env_handles_invalid_files(self):
        settings_path = os.path.join(self.tmpdir, "settings.json")
        with open(settings_path, "w", encoding="utf-8") as handle:
            handle.write("not-json")
        self.assertEqual(existing_settings_env(settings_path), {})

        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump({"env": {"A": 1}}, handle)
        self.assertEqual(existing_settings_env(settings_path), {"A": "1"})

    def test_preflight_reports_missing_claude_without_crashing(self):
        def fake_which(name):
            return None

        results = run_preflight(
            self.tmpdir,
            components=(COMPONENT_GOVERNOR,),
            which=fake_which,
            version_info=(3, 9, 0),
        )
        by_name = {result.name: result for result in results}
        self.assertTrue(by_name["Python 3.9+"].ok)
        self.assertFalse(by_name["Claude Code CLI"].ok)
        self.assertTrue(by_name["Claude Code CLI"].required)
        self.assertFalse(by_name["Claude OAuth credentials (Governor)"].required)

    def test_governor_presets_are_distinct_and_valid(self):
        recommended = governor_preset("recommended")
        conservative = governor_preset("conservative")
        relaxed = governor_preset("relaxed")
        self.assertEqual(recommended["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"], "95")
        self.assertLess(
            float(conservative["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"]),
            float(recommended["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"]),
        )
        self.assertGreater(
            float(relaxed["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"]),
            float(recommended["GOVERNOR_MAXIMUM_USAGE_PERCENTAGE"]),
        )


    def test_presets_set_the_limits_the_governor_really_uses(self):
        from governor.config import load_config
        from governor.decision import PauseDecisionEngine
        limits = {}
        for name in ("conservative", "recommended", "relaxed"):
            env = governor_preset(name)
            self.assertLessEqual(set(env), MANAGED_ENV_KEYS)
            with mock.patch.dict(os.environ, env):
                engine = PauseDecisionEngine(load_config())
            limits[name] = [engine.threshold_for(w) for w in ("five_hour", "seven_day")]
        self.assertEqual(limits, {"conservative": [85.0, 90.0], "recommended": [92.0, 97.0],
                                  "relaxed": [97.0, 98.0]})

    def test_backend_diagnostics_does_not_execute_ollama_cli(self):
        from unittest.mock import patch

        with patch("installer_wizard.subprocess.run", side_effect=AssertionError("must not run")):
            result = backend_diagnostics({
                "GATEKEEPER_BACKEND_CHAIN": "ollama",
                "GATEKEEPER_MODEL": "qwen2.5",
            })
        self.assertEqual(len(result), 1)
        self.assertIn("Ollama", result[0].name)

    def test_ollama_diagnostic_has_actionable_remediation(self):
        result = ollama_diagnostic(
            {"GATEKEEPER_BACKEND_CHAIN": "ollama", "GATEKEEPER_MODEL": "qwen2.5"},
            which=lambda _name: None,
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.ok)
        self.assertIn("ollama pull qwen2.5", result.remediation)
        self.assertIsNone(ollama_diagnostic({"GATEKEEPER_BACKEND_CHAIN": "gemini"}))

    def test_prompt_accepts_portuguese_yes_and_defaults(self):
        answers = iter(["", "sim"])
        output = []
        prompt = Prompt(input_fn=lambda _msg: next(answers), secret_fn=lambda _msg: "", output_fn=output.append)
        self.assertEqual(prompt.choose("Pick", ("A", "B"), default=2), 2)
        self.assertTrue(prompt.confirm("Continue?", default=False))

    def test_telegram_diagnostic_validates_and_sends_test(self):
        class Response:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return json.dumps(self.payload).encode()
        calls = []
        def opener(request, timeout=0):
            calls.append(request.full_url)
            if request.full_url.endswith("/getMe"):
                return Response({"ok": True, "result": {"username": "guardbot"}})
            return Response({"ok": True, "result": {"message_id": 1}})
        result = telegram_diagnostic({
            "GATEKEEPER_REMOTE_TOKEN": "token",
            "GATEKEEPER_REMOTE_CHAT_ID": "123",
        }, send_test=True, opener=opener)
        self.assertTrue(result.ok)
        self.assertEqual(len(calls), 2)

    def test_visual_prompt_selects_backend_chain_in_one_screen(self):
        inquirer = _FakeInquirer([[1, 3]])
        prompt = VisualPrompt(inquirer_api=inquirer, console=_FakeConsole())
        result = prompt.choose_many("Backends", ("Ollama", "Gemini", "OpenRouter"), default=(1,))
        self.assertEqual(result, [1, 3])
        self.assertEqual([kind for kind, _kwargs in inquirer.calls], ["checkbox"])
        self.assertIn("Space toggle", inquirer.calls[0][1]["instruction"])

    def test_create_prompt_bootstraps_visual_ui_when_available_after_install(self):
        availability = iter([False, True])
        visual = object()
        result = create_prompt(
            mode="auto",
            repo_dir=self.tmpdir,
            availability_fn=lambda: next(availability),
            bootstrap_fn=lambda _root: (True, "installed"),
            visual_factory=lambda: visual,
            plain_factory=lambda: object(),
            output_fn=lambda _text: None,
        )
        self.assertIs(result, visual)

    def test_create_prompt_falls_back_to_plain_when_bootstrap_fails(self):
        plain = object()
        messages = []
        result = create_prompt(
            mode="auto",
            repo_dir=self.tmpdir,
            availability_fn=lambda: False,
            bootstrap_fn=lambda _root: (False, "offline"),
            visual_factory=lambda: object(),
            plain_factory=lambda: plain,
            output_fn=messages.append,
        )
        self.assertIs(result, plain)
        self.assertTrue(any("portable text wizard" in message for message in messages))

    def test_forced_visual_mode_reports_missing_dependencies(self):
        with self.assertRaises(VisualUIUnavailable):
            create_prompt(
                mode="visual",
                repo_dir=self.tmpdir,
                bootstrap=False,
                availability_fn=lambda: False,
                output_fn=lambda _text: None,
            )

    def test_bootstrap_visual_ui_uses_dedicated_requirements_file(self):
        requirements = os.path.join(self.tmpdir, "requirements-ui.txt")
        with open(requirements, "w", encoding="utf-8") as handle:
            handle.write("InquirerPy>=0.3.4,<0.4\\nrich>=15,<16\\n")
        calls = []

        def runner(command, **kwargs):
            calls.append((command, kwargs))
            return subprocess.CompletedProcess(command, 0, stdout="installed")

        ok, detail = bootstrap_visual_ui(self.tmpdir, runner=runner, python_executable="python-test")
        self.assertTrue(ok)
        self.assertEqual(detail, "installed")
        self.assertEqual(calls[0][0][:4], ["python-test", "-m", "pip", "install"])
        self.assertEqual(calls[0][0][-1], requirements)



    def test_interactive_plan_autosaves_non_secret_section_progress(self):
        progress = []
        prompt = mock.Mock(spec=Prompt)
        with mock.patch("installer_wizard.configure_gatekeeper", return_value={"GATEKEEPER_AUTO_FLOOR": "strict", "OPENAI_API_KEY": "secret"}), \
             mock.patch("installer_wizard.configure_governor", return_value={"GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "95"}), \
             mock.patch("installer_wizard.configure_telegram", return_value={"GATEKEEPER_REMOTE": ""}):
            plan = build_interactive_plan(
                prompt, components=(COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR),
                progress=lambda step, components, env: progress.append((step, components, dict(env))),
            )
        self.assertEqual(progress[-1][0], "review")
        self.assertEqual(plan.env["OPENAI_API_KEY"], "secret")
        # DraftStore performs the final secret filtering; progress exposes the in-memory plan only.
        from suite_core.drafts import DraftStore, SetupDraft
        draft_path = os.path.join(self.tmpdir, "draft.json")
        DraftStore(Path(draft_path)).save(SetupDraft(step=progress[-1][0], components=progress[-1][1], env=progress[-1][2]))
        disk = json.loads(Path(draft_path).read_text(encoding="utf-8"))
        self.assertNotIn("OPENAI_API_KEY", disk["env"])

    def test_recommended_plan_respects_explicit_components(self):
        plan = recommended_plan("recommended", components=(COMPONENT_GOVERNOR,))
        self.assertEqual(plan.components, (COMPONENT_GOVERNOR,))
        self.assertFalse(plan.install_dependencies)
        self.assertNotIn("GATEKEEPER_BACKEND", plan.env)
        self.assertIn("GOVERNOR_MAXIMUM_USAGE_PERCENTAGE", plan.env)

    def test_recommended_plan_reuses_existing_data_without_reasking(self):
        plan = recommended_plan("recommended", {
            "GATEKEEPER_GEMINI_API_KEY": "secret",
            "GATEKEEPER_GEMINI_MODEL": "gemini-test",
        })
        self.assertEqual(plan.components, (COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR))
        self.assertIn("gemini", plan.env["GATEKEEPER_BACKEND_CHAIN"])
        self.assertEqual(plan.env["GATEKEEPER_GEMINI_API_KEY"], "secret")
        self.assertEqual(plan.env["GOVERNOR_METRICS_FAILOPEN_AFTER_MS"], "1800000")


class _TelegramResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def _message_update(chat_id, update_id=1):
    return {"update_id": update_id, "message": {"chat": {"id": chat_id, "type": "private"}, "text": "/start"}}


class TelegramChatIdTests(unittest.TestCase):
    def test_is_valid_chat_id_accepts_only_integers(self):
        self.assertTrue(is_valid_chat_id("1234567890"))
        self.assertTrue(is_valid_chat_id("-1001234567890"))
        self.assertFalse(is_valid_chat_id("gatekeeper_cc_bot"))
        self.assertFalse(is_valid_chat_id("@gatekeeper_cc_bot"))
        self.assertFalse(is_valid_chat_id("123abc"))
        self.assertFalse(is_valid_chat_id(""))

    def test_bot_username_read_from_get_me(self):
        def opener(request, timeout=0):
            self.assertTrue(request.full_url.endswith("/getMe"))
            return _TelegramResponse({"ok": True, "result": {"username": "guardbot"}})
        self.assertEqual(telegram_bot_username("token", opener=opener), "guardbot")

    def test_discovery_polls_until_the_start_message_arrives(self):
        payloads = [
            {"ok": True, "result": []},
            {"ok": True, "result": []},
            {"ok": True, "result": [_message_update(1234567890)]},
        ]
        urls = []

        def opener(request, timeout=0):
            urls.append(request.full_url)
            return _TelegramResponse(payloads[min(len(urls) - 1, len(payloads) - 1)])

        detected = discover_telegram_chat_id(
            "token", opener=opener, sleep=lambda _seconds: None, clock=lambda: 0.0
        )
        self.assertEqual(detected, "1234567890")
        self.assertEqual(len(urls), 3)
        # Passing an offset would confirm and delete the updates, breaking Gatekeeper's
        # own polling of the same shared queue.
        self.assertFalse(any("offset" in url for url in urls))

    def test_discovery_gives_up_at_the_deadline(self):
        urls = []

        def opener(request, timeout=0):
            urls.append(request.full_url)
            return _TelegramResponse({"ok": True, "result": []})

        ticks = iter([0.0, 10.0, 20.0, 30.0, 40.0])
        detected = discover_telegram_chat_id(
            "token",
            opener=opener,
            deadline_seconds=25.0,
            sleep=lambda _seconds: None,
            clock=lambda: next(ticks),
        )
        self.assertIsNone(detected)
        self.assertLessEqual(len(urls), 3)

    def test_discovery_ignores_non_numeric_shapes(self):
        def opener(request, timeout=0):
            return _TelegramResponse({"ok": True, "result": [{"update_id": 4, "message": {"chat": {}}}]})
        self.assertIsNone(discover_telegram_chat_id(
            "token", opener=opener, deadline_seconds=0.0, sleep=lambda _s: None, clock=lambda: 0.0
        ))


class ConfigureTelegramTests(unittest.TestCase):
    def _prompt(self, answers, output=None):
        return Prompt(
            input_fn=lambda _msg: next(answers),
            secret_fn=lambda _msg: "123:token",
            output_fn=(output.append if output is not None else lambda _text: None),
        )

    def test_rejects_bot_username_and_reprompts(self):
        output = []
        # enable -> skip detection -> username (rejected) -> numeric -> timeout default
        answers = iter(["y", "n", "gatekeeper_cc_bot", "1234567890", ""])
        env = configure_telegram(self._prompt(answers, output))
        self.assertEqual(env["GATEKEEPER_REMOTE_CHAT_ID"], "1234567890")
        self.assertTrue(any("numeric" in line.lower() for line in output))

    def test_saved_username_is_discarded_and_redetected(self):
        output = []
        answers = iter(["y", "y", "", ""])  # enable -> detect -> accept detected -> timeout
        with mock.patch.object(installer_wizard, "telegram_bot_username", return_value="guardbot"), \
                mock.patch.object(installer_wizard, "discover_telegram_chat_id", return_value="1234567890"):
            env = configure_telegram(
                self._prompt(answers, output),
                {"GATEKEEPER_REMOTE_TOKEN": "123:token", "GATEKEEPER_REMOTE_CHAT_ID": "gatekeeper_cc_bot"},
            )
        self.assertEqual(env["GATEKEEPER_REMOTE_CHAT_ID"], "1234567890")
        self.assertTrue(any("t.me/guardbot" in line for line in output))

    def test_detection_is_offered_even_when_a_valid_id_exists(self):
        answers = iter(["y", "y", "", ""])
        with mock.patch.object(installer_wizard, "telegram_bot_username", return_value="guardbot"), \
                mock.patch.object(installer_wizard, "discover_telegram_chat_id", return_value="999") as discover:
            env = configure_telegram(
                self._prompt(answers),
                {"GATEKEEPER_REMOTE_TOKEN": "123:token", "GATEKEEPER_REMOTE_CHAT_ID": "1234567890"},
            )
        discover.assert_called_once()
        self.assertEqual(env["GATEKEEPER_REMOTE_CHAT_ID"], "999")

    def test_declining_telegram_clears_the_channel(self):
        env = configure_telegram(self._prompt(iter(["n"])))
        self.assertEqual(env["GATEKEEPER_REMOTE"], "")
        self.assertEqual(env["GATEKEEPER_REMOTE_CHAT_ID"], "")


class TestDesmarcarOGatekeeperLevaOSegredoJunto(unittest.TestCase):
    """Desmarcar o componente tem de tirar a configuração dele — nas DUAS grafias do prefixo.

    O hook foi renomeado de `qwen_guardian` para `gatekeeper`, e os dois prefixos são espelhados no
    import para não quebrar instalações anteriores. O filtro do instalador conhecia só o canônico:
    num `settings.json` antigo, `QWEN_GUARDIAN_REMOTE_TOKEN` sobrevivia à desmarcação e era
    regravado no arquivo. Quem desmarca está pedindo para tirar o segredo dali.
    """

    def test_o_prefixo_legado_sai_junto_com_o_canonico(self):
        """Contrato novo (2026-08-18): remoção é EXPLÍCITA — valor vazio, não omissão. A
        omissão virava no-op depois que `merge_settings`/`SecretStore.merge` pararam de tratar
        "ausente do plano" como remover (a remoção implícita apagou a cadeia do dono em 04/08)."""
        limpo = install._sem_chaves_do_gatekeeper({
            "GATEKEEPER_REMOTE_TOKEN": "111:CANONICO",
            "QWEN_GUARDIAN_REMOTE_TOKEN": "222:LEGADO",
            "QWEN_GUARDIAN_REMOTE_CHAT_ID": "42",
            "OPENAI_API_KEY": "sk-333",
            "GOVERNOR_MAX_USAGE": "90",
            "PATH": "/usr/bin",
        })
        self.assertEqual(limpo, {
            "GATEKEEPER_REMOTE_TOKEN": "", "QWEN_GUARDIAN_REMOTE_TOKEN": "",
            "QWEN_GUARDIAN_REMOTE_CHAT_ID": "", "OPENAI_API_KEY": "",
            "GOVERNOR_MAX_USAGE": "90", "PATH": "/usr/bin",
        })
        # Nenhum pedaço de segredo sobrou, sob nenhuma chave.
        self.assertNotIn("CANONICO", repr(limpo))
        self.assertNotIn("LEGADO", repr(limpo))

    def test_o_que_nao_e_do_gatekeeper_fica(self):
        """Falso positivo aqui apaga configuração de outro componente sem avisar."""
        mantidos = {"GOVERNOR_STATE_FILE_PATH": "/x", "CLAUDE_CONFIG_DIR": "/y",
                    "GATEKEEPERISH_NAO_E_NOSSO": "z"}
        self.assertEqual(install._sem_chaves_do_gatekeeper(dict(mantidos)), mantidos)


class TestPlanoParcialNaoApagaConfiguracao(unittest.TestCase):
    """A perda de 2026-08-04 (transação 3bf13ea0): um plano com replace que não mencionava a
    cadeia de backends nem as keys apagou ambas — settings e cofre — e o dono só percebeu duas
    semanas depois, pela lentidão. Estas guardas fixam: não mencionado FICA; vazio REMOVE."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="gk-inst-parcial-")
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)

    def test_merge_settings_com_replace_preserva_nao_secreto_ausente_do_plano(self):
        settings_path = os.path.join(self.tmpdir, "settings.json")
        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump({"env": {
                "GATEKEEPER_BACKEND": "gemini",
                "GATEKEEPER_BACKEND_CHAIN": "gemini,cerebras,ollama",
                "GATEKEEPER_GEMINI_API_KEY": "segredo-que-sai",
            }}, handle)
        with mock.patch.object(install, "config_dir", return_value=self.tmpdir):
            install.merge_settings(
                os.path.join(self.tmpdir, "hooks"),
                components=(COMPONENT_GOVERNOR,),
                env_updates={"GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "95"},
                replace_managed_env=True,
            )
        with open(settings_path, encoding="utf-8") as handle:
            env = json.load(handle)["env"]
        self.assertEqual(env.get("GATEKEEPER_BACKEND_CHAIN"), "gemini,cerebras,ollama",
                         "plano parcial apagou a cadeia do dono (regressao de 04/08)")
        self.assertEqual(env.get("GATEKEEPER_BACKEND"), "gemini")
        self.assertNotIn("GATEKEEPER_GEMINI_API_KEY", env,
                         "segredo tem de continuar saindo do settings (hardening)")

    def test_merge_settings_remove_por_valor_vazio(self):
        settings_path = os.path.join(self.tmpdir, "settings.json")
        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump({"env": {"GATEKEEPER_BACKEND_CHAIN": "gemini,ollama"}}, handle)
        with mock.patch.object(install, "config_dir", return_value=self.tmpdir):
            install.merge_settings(
                os.path.join(self.tmpdir, "hooks"),
                env_updates={"GATEKEEPER_BACKEND_CHAIN": ""},
                replace_managed_env=True,
            )
        with open(settings_path, encoding="utf-8") as handle:
            env = json.load(handle)["env"]
        self.assertNotIn("GATEKEEPER_BACKEND_CHAIN", env,
                         "vazio e o pedido explicito de remocao e tem de valer")

    def test_cofre_com_replace_preserva_segredo_nao_mencionado(self):
        from suite_core.secrets import SecretStore
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmpdir}):
            loja = SecretStore()
            loja.write({"GATEKEEPER_GEMINI_API_KEY": "key-do-dono",
                        "GATEKEEPER_REMOTE_TOKEN": "token"})
            loja.merge({"GATEKEEPER_REMOTE_TOKEN": "token-novo"}, replace_managed=True)
            depois = SecretStore().read()
        self.assertEqual(depois.get("GATEKEEPER_GEMINI_API_KEY"), "key-do-dono",
                         "replace zerou o cofre e apagou key nao mencionada (regressao de 04/08)")
        self.assertEqual(depois.get("GATEKEEPER_REMOTE_TOKEN"), "token-novo")

    def test_cofre_remove_por_valor_vazio(self):
        from suite_core.secrets import SecretStore
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmpdir}):
            loja = SecretStore()
            loja.write({"GATEKEEPER_GEMINI_API_KEY": "key"})
            loja.merge({"GATEKEEPER_GEMINI_API_KEY": ""}, replace_managed=True)
            self.assertNotIn("GATEKEEPER_GEMINI_API_KEY", SecretStore().read())


if __name__ == "__main__":
    unittest.main()
