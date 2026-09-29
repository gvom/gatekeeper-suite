"""Instalação da revisão de planos: modos, política e a honestidade do nível de imposição.

O teste que mais importa é `test_a_writable_policy_is_advisory_not_enforced`. Política num lugar que
o próprio agente consegue reescrever **não** é imposição, e reportá-la como `ENFORCED` seria prometer
proteção inexistente — o oposto do que §20 pede.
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

import install  # noqa: E402
from installer_wizard import COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402
from suite_core import managed_settings as ms  # noqa: E402


class PolicyPathTests(unittest.TestCase):
    def test_the_platform_root_matches_what_the_binary_reads(self):
        # Extraidos do build 2.1.220, nao inventados.
        esperado = {"windows": r"C:\Program Files\ClaudeCode",
                    "macos": "/Library/Application Support/ClaudeCode",
                    "linux": "/etc/claude-code"}[ms.platform_key()]
        self.assertEqual(str(ms.policy_root()), esperado)

    def test_the_fragment_lives_in_managed_settings_d(self):
        caminho = ms.fragment_path(override="/tmp/politica")
        self.assertEqual(caminho.parent.name, "managed-settings.d")
        self.assertEqual(caminho.name, ms.FRAGMENT_NAME)

    def test_the_fragment_name_is_prefixed_for_a_predictable_order(self):
        self.assertTrue(ms.FRAGMENT_NAME[0].isdigit())


class FragmentTests(unittest.TestCase):
    def _specs(self):
        return install._hook_specs("/hooks", (COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR))

    def test_the_fragment_carries_every_hook_event(self):
        fragmento = ms.build_fragment(self._specs())
        eventos = {evento for evento, _i, _b, _p in self._specs()}
        self.assertEqual(set(fragmento["hooks"]), eventos)

    def test_the_fragment_includes_the_plan_gate(self):
        texto = json.dumps(ms.build_fragment(self._specs()))
        self.assertIn("plan_gate.py", texto)
        self.assertIn("plan_mutation_gate.py", texto)

    def test_the_fragment_never_sets_allow_managed_hooks_only(self):
        # Ligar isso derrubaria todo hook de settings.json, inclusive os de terceiros — e a
        # medicao mostrou que nao e necessario: managed roda sempre.
        fragmento = ms.build_fragment(self._specs())
        self.assertNotIn("allowManagedHooksOnly", json.dumps(fragmento))
        self.assertEqual(set(fragmento), {"hooks"})

    def test_the_fragment_is_json_serialisable_and_independent(self):
        specs = self._specs()
        fragmento = ms.build_fragment(specs)
        # Mutar o fragmento nao pode alterar as especificacoes originais.
        list(fragmento["hooks"].values())[0][0]["matcher"] = "MUTADO"
        self.assertNotEqual(specs[0][2].get("matcher"), "MUTADO")


class PolicyLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pol-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _specs(self):
        return install._hook_specs("/hooks", (COMPONENT_GATEKEEPER,))

    def test_installing_writes_the_fragment(self):
        alvo = ms.install_fragment(self._specs(), override=str(self.tmp))
        self.assertTrue(alvo.is_file())
        dados = json.loads(alvo.read_text(encoding="utf-8"))
        self.assertIn("PreToolUse", dados["hooks"])

    def test_installing_twice_is_idempotent(self):
        ms.install_fragment(self._specs(), override=str(self.tmp))
        primeiro = ms.fragment_path(override=str(self.tmp)).read_text(encoding="utf-8")
        ms.install_fragment(self._specs(), override=str(self.tmp))
        self.assertEqual(ms.fragment_path(override=str(self.tmp)).read_text(encoding="utf-8"),
                         primeiro)

    def test_removing_only_touches_our_fragment(self):
        # §19: preservar configuracao de outros produtos.
        ms.install_fragment(self._specs(), override=str(self.tmp))
        pasta = ms.fragment_path(override=str(self.tmp)).parent
        alheio = pasta / "10-outro-produto.json"
        alheio.write_text('{"hooks": {}}', encoding="utf-8")
        principal = Path(self.tmp) / "managed-settings.json"
        principal.write_text('{"env": {"OUTRO": "1"}}', encoding="utf-8")

        self.assertTrue(ms.remove_fragment(override=str(self.tmp)))
        self.assertFalse(ms.fragment_path(override=str(self.tmp)).exists())
        self.assertTrue(alheio.is_file(), "fragmento de terceiro foi apagado")
        self.assertTrue(principal.is_file(), "managed-settings.json de terceiro foi apagado")

    def test_removing_when_absent_reports_nothing_to_do(self):
        self.assertFalse(ms.remove_fragment(override=str(self.tmp)))

    def test_the_shared_directory_survives_when_others_remain(self):
        ms.install_fragment(self._specs(), override=str(self.tmp))
        pasta = ms.fragment_path(override=str(self.tmp)).parent
        (pasta / "99-outro.json").write_text("{}", encoding="utf-8")
        ms.remove_fragment(override=str(self.tmp))
        self.assertTrue(pasta.is_dir())

    def test_an_unwritable_root_raises_instead_of_pretending(self):
        if os.name == "nt":
            self.skipTest("permissao POSIX nao se aplica")
        pasta = self.tmp / "sem-permissao"
        pasta.mkdir()
        os.chmod(pasta, 0o500)
        try:
            with self.assertRaises(ms.ManagedSettingsError):
                ms.install_fragment(self._specs(), override=str(pasta))
        finally:
            os.chmod(pasta, 0o700)


class EnforcementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="enf-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_writable_policy_is_advisory_not_enforced(self):
        # O teste central: politica que o agente reescreve nao e imposicao.
        ms.install_fragment(install._hook_specs("/hooks", (COMPONENT_GATEKEEPER,)),
                            override=str(self.tmp))
        estado = ms.inspect(override=str(self.tmp))
        self.assertTrue(estado.installed)
        self.assertTrue(estado.writable_by_user)
        self.assertEqual(estado.enforcement(feature_enabled=True), ms.ADVISORY)

    def test_an_absent_policy_is_advisory(self):
        estado = ms.inspect(override=str(self.tmp))
        self.assertFalse(estado.installed)
        self.assertEqual(estado.enforcement(feature_enabled=True), ms.ADVISORY)

    def test_a_disabled_feature_reports_disabled(self):
        estado = ms.inspect(override=str(self.tmp))
        self.assertEqual(estado.enforcement(feature_enabled=False), ms.DISABLED)

    def test_a_corrupt_fragment_reports_broken(self):
        alvo = ms.fragment_path(override=str(self.tmp))
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text("{ truncado", encoding="utf-8")
        estado = ms.inspect(override=str(self.tmp))
        self.assertTrue(estado.error)
        self.assertEqual(estado.enforcement(feature_enabled=True), ms.BROKEN)

    def test_a_fragment_without_hooks_reports_broken(self):
        alvo = ms.fragment_path(override=str(self.tmp))
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text('{"env": {}}', encoding="utf-8")
        self.assertEqual(ms.inspect(override=str(self.tmp)).enforcement(feature_enabled=True),
                         ms.BROKEN)

    def test_a_read_only_policy_would_be_enforced(self):
        # Simula o caso real: diretorio do sistema, usuario sem escrita.
        if os.name == "nt":
            self.skipTest("permissao POSIX nao se aplica")
        ms.install_fragment(install._hook_specs("/hooks", (COMPONENT_GATEKEEPER,)),
                            override=str(self.tmp))
        fragmento = ms.fragment_path(override=str(self.tmp))
        pasta = fragmento.parent
        # O DIRETORIO somente-leitura nao basta, e essa era a falha deste teste: com a pasta em
        # 0o555 ainda se abre o arquivo existente para escrita e se trunca no lugar — o que a pasta
        # barra e criar, apagar e renomear. `_user_can_write` consulta o ARQUIVO justamente por
        # isso, e "consertar" o codigo para olhar a pasta faria `ENFORCED` prometer uma protecao
        # que nao existe. O caso real que se quer simular — diretorio do sistema, usuario sem
        # escrita — tem o arquivo tambem fora do alcance.
        #
        # Descoberto rodando a suite em Linux: o teste e `skipTest` no Windows, entao nunca havia
        # executado, e a expectativa errada passou despercebida desde que foi escrita.
        os.chmod(fragmento, 0o444)
        os.chmod(pasta, 0o555)
        try:
            estado = ms.inspect(override=str(self.tmp))
            self.assertFalse(estado.writable_by_user)
            self.assertEqual(estado.enforcement(feature_enabled=True), ms.ENFORCED)
        finally:
            os.chmod(pasta, 0o755)
            os.chmod(fragmento, 0o644)

    def test_a_writable_fragment_is_only_advisory(self):
        """Pasta somente-leitura com arquivo gravavel continua `ADVISORY`.

        E o contraponto do teste acima: se este passasse a dizer `ENFORCED`, o relatorio de saude
        anunciaria imposicao mecanica onde o proprio agente ainda consegue reescrever a politica —
        o pior defeito possivel num check de seguranca.
        """
        if os.name == "nt":
            self.skipTest("permissao POSIX nao se aplica")
        ms.install_fragment(install._hook_specs("/hooks", (COMPONENT_GATEKEEPER,)),
                            override=str(self.tmp))
        pasta = ms.fragment_path(override=str(self.tmp)).parent
        os.chmod(pasta, 0o555)
        try:
            estado = ms.inspect(override=str(self.tmp))
            self.assertTrue(estado.writable_by_user)
            self.assertEqual(estado.enforcement(feature_enabled=True), ms.ADVISORY)
        finally:
            os.chmod(pasta, 0o755)


class ConfigPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cfg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_disabling_is_persisted_explicitly(self):
        # §18: "Nao usar ausencia da chave como desligamento".
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, enabled=False))
        dados = json.loads(cfgmod.config_path().read_text(encoding="utf-8"))
        self.assertIs(dados["planReview"]["enabled"], False)

    def test_the_written_config_round_trips(self):
        original = cfgmod.PlanReviewConfig(present=True, enabled=True, on_undecided="deny",
                                           decision_timeout_s=120.0, panel_enabled=True,
                                           max_cost_usd=2.5,
                                           mutable_mcp_tools=("mcp__x__write",))
        cfgmod.write_config(original)
        lido = cfgmod.load_config()
        for campo in ("enabled", "on_undecided", "decision_timeout_s", "panel_enabled",
                      "max_cost_usd", "mutable_mcp_tools"):
            self.assertEqual(getattr(lido, campo), getattr(original, campo), campo)

    def test_the_default_is_off(self):
        # §9 do rollout: liberar com feature flag desligada.
        self.assertFalse(cfgmod.PlanReviewConfig().enabled)
        self.assertFalse(cfgmod.PlanReviewConfig().panel_enabled)

    def test_the_config_file_is_not_world_readable(self):
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, enabled=True))
        if os.name == "nt":
            self.skipTest("modo POSIX nao se aplica")
        self.assertEqual(os.stat(cfgmod.config_path()).st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()


class MigrationTests(unittest.TestCase):
    """Modo hardened MOVE os hooks, não copia. Copiar faria cada hook rodar duas vezes."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mig-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        install.merge_settings(os.path.join(str(self.tmp), "hooks"),
                              components=(COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR),
                              prompt=install.Prompt(output_fn=lambda _t: None))

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _settings(self):
        return json.loads((self.tmp / "settings.json").read_text(encoding="utf-8"))

    def _blocos(self, dados):
        suite, terceiros = 0, 0
        for _ev, bl in (dados.get("hooks") or {}).items():
            for b in bl:
                if install._is_managed_block(b):
                    suite += 1
                else:
                    terceiros += 1
        return suite, terceiros

    def test_stripping_removes_every_suite_block(self):
        antes, _ = self._blocos(self._settings())
        self.assertGreater(antes, 0)
        removidos = install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None))
        self.assertEqual(removidos, antes)
        depois, _ = self._blocos(self._settings())
        self.assertEqual(depois, 0, "hook da suite em settings.json + politica = execucao dupla")

    def test_stripping_never_touches_third_party_blocks(self):
        dados = self._settings()
        dados.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "meu_hook.sh"}]})
        (self.tmp / "settings.json").write_text(json.dumps(dados), encoding="utf-8")

        install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None))
        _suite, terceiros = self._blocos(self._settings())
        self.assertEqual(terceiros, 1)
        self.assertIn("meu_hook.sh", json.dumps(self._settings()))

    def test_stripping_keeps_hooks_the_managed_policy_does_not_have(self):
        # Rodada 7: a politica gravada numa versao anterior nao tinha o Notification. Tirar ele do
        # escopo do usuario o deixava sem registro em lugar nenhum (medido: 16 hooks "movidos",
        # fragmento de 15/08 sem Notification).
        cobertos = {(ev, str(b.get("matcher", "")))
                    for ev, blocos in self._settings()["hooks"].items() for b in blocos
                    if ev != "Notification"}
        install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None), covered=cobertos)
        restantes = self._settings()["hooks"]
        self.assertTrue(any(install._is_managed_block(b) for b in restantes.get("Notification", [])))
        self.assertFalse(any(install._is_managed_block(b) for b in restantes.get("PreToolUse", [])))

    def test_stripping_twice_is_idempotent(self):
        install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None))
        self.assertEqual(
            install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None)), 0)

    def test_stripping_preserves_everything_else(self):
        dados = self._settings()
        dados["model"] = "opus"
        dados["permissions"] = {"allow": ["Read"]}
        (self.tmp / "settings.json").write_text(json.dumps(dados), encoding="utf-8")
        install.strip_suite_hooks(prompt=install.Prompt(output_fn=lambda _t: None))
        novo = self._settings()
        self.assertEqual(novo["model"], "opus")
        self.assertEqual(novo["permissions"], {"allow": ["Read"]})

    def test_standard_mode_does_not_strip(self):
        # Sem politica gravada, tirar os hooks daqui deixaria a suite sem hook nenhum.
        resultado = install.apply_plan_review(
            (COMPONENT_GATEKEEPER,), enabled=None, security_mode="standard",
            prompt=install.Prompt(output_fn=lambda _t: None))
        self.assertIsNone(resultado["policy"])
        suite, _ = self._blocos(self._settings())
        self.assertGreater(suite, 0)

    def test_hardened_migrates_after_writing_the_policy(self):
        politica = self.tmp / "policy"
        resultado = install.apply_plan_review(
            (COMPONENT_GATEKEEPER,), enabled=True, security_mode="hardened",
            prompt=install.Prompt(output_fn=lambda _t: None),
            policy_override=str(politica))
        self.assertIsNotNone(resultado["policy"])
        self.assertGreater(resultado["migrated"], 0)
        suite, _ = self._blocos(self._settings())
        self.assertEqual(suite, 0)
        self.assertTrue(ms.fragment_path(override=str(politica)).is_file())

    def test_a_failed_policy_write_keeps_the_hooks_in_place(self):
        # Se o fragmento nao pode ser escrito, remover os hooks deixaria a suite desarmada.
        if os.name == "nt":
            self.skipTest("permissao POSIX nao se aplica")
        politica = self.tmp / "sem-permissao"
        politica.mkdir()
        os.chmod(politica, 0o500)
        try:
            resultado = install.apply_plan_review(
                (COMPONENT_GATEKEEPER,), enabled=True, security_mode="hardened",
                prompt=install.Prompt(output_fn=lambda _t: None),
                policy_override=str(politica))
            self.assertIsNone(resultado["policy"])
            suite, _ = self._blocos(self._settings())
            self.assertGreater(suite, 0, "hooks removidos sem politica = suite desarmada")
        finally:
            os.chmod(politica, 0o700)
