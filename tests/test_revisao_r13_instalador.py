"""Revisão geral: desinstalação, settings.json e cópia do mod (GATE-20261224-01)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uninstall  # noqa: E402
from suite_core import session_mod, settings_writer  # noqa: E402


class InstaladorTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.cfg = Path(pasta.name)
        (self.cfg / "hooks").mkdir()
        self.script = self.cfg / "hooks" / "gatekeeper.py"
        self.script.write_text("", encoding="utf-8")
        self.settings = self.cfg / "settings.json"
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": pasta.name})
        env.start()
        self.addCleanup(env.stop)

    def test_gancho_do_usuario_no_mesmo_bloco_fica(self):
        hooks = {"PreToolUse": [{"matcher": "*", "hooks": [
            {"command": "python gatekeeper.py"}, {"command": "python meu.py"}]}]}
        self.assertEqual(uninstall._strip_blocks(hooks), 1)
        self.assertEqual(hooks["PreToolUse"][0]["hooks"], [{"command": "python meu.py"}])

    def test_settings_ilegivel_nao_remove_nada(self):
        self.settings.write_text("{quebrado", encoding="utf-8")
        with mock.patch.object(uninstall, "remove_managed_settings") as politica:
            self.assertEqual(uninstall.main([]), 1)
        politica.assert_not_called()
        self.assertTrue(self.script.exists())

    def test_politica_que_nao_sai_interrompe_antes_dos_scripts(self):
        self.settings.write_text("{}", encoding="utf-8")
        with mock.patch.object(uninstall, "remove_managed_settings", side_effect=RuntimeError("sem permissão")):
            self.assertEqual(uninstall.main([]), 1)
        self.assertTrue(self.script.exists())

    def test_escrita_recusa_settings_ilegivel_e_aceita_bom(self):
        self.settings.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(ValueError):
            settings_writer._load_settings_strict(self.settings)
        self.settings.write_text(json.dumps({"hooks": {}}), encoding="utf-8-sig")
        self.assertEqual(settings_writer._load_settings_strict(self.settings), {"hooks": {}})

    def test_copia_do_mod_nao_apaga_a_propria_origem(self):
        origem = self.cfg / "mods"
        origem.mkdir()
        (origem / "a.txt").write_text("x", encoding="utf-8")
        with mock.patch.object(session_mod, "installed_dir", return_value=origem):
            session_mod.copy_mod(self.cfg)
        self.assertTrue((origem / "a.txt").exists())


    def test_instalador_mantem_gancho_do_usuario_no_mesmo_bloco(self):
        import install
        self.settings.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
            {"command": "python gatekeeper.py"}, {"command": "python meu.py"}]}]}}), encoding="utf-8")
        install.strip_suite_hooks()
        blocos = json.loads(self.settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertEqual(blocos, [{"matcher": "*", "hooks": [{"command": "python meu.py"}]}])

    def test_instalador_recusa_settings_ilegivel_e_aceita_bom(self):
        import install
        self.settings.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            install.merge_settings(str(self.cfg / "hooks"))
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "{quebrado")
        self.settings.write_text(json.dumps({"env": {"A": "1"}}), encoding="utf-8-sig")
        self.assertEqual(install._load_settings(str(self.settings)), {"env": {"A": "1"}})

    def test_manifesto_sem_arquivos_novos_conserva_os_anteriores(self):
        from suite_core.manifest import ManifestStore
        loja = ManifestStore()
        antes = loja.create(("gatekeeper",), [self.script])
        self.assertTrue(antes.files)
        self.script.write_text("mudou", encoding="utf-8")
        self.assertEqual(loja.create(("gatekeeper",), []).files, antes.files)

    def test_horario_de_silencio_vale_com_o_arquivo_de_avisos(self):
        from suite_core import config_registry
        from suite_core.notifications import NotificationPreferences, NotificationPreferenceStore
        loja = NotificationPreferenceStore()
        loja.save(NotificationPreferences(pause=False))
        chave = "GATEKEEPER_NOTIFY_QUIET_START"
        self.assertTrue(settings_writer.set_key(chave, "22", require_editable=False).ok)
        self.assertEqual(loja.load().quiet_start, 22)
        self.assertFalse(loja.load().pause)
        self.assertEqual(config_registry.effective(chave), ("22", "notifications.json"))
        self.assertFalse(settings_writer.set_key(chave, "99", require_editable=False).ok)
        self.assertTrue(settings_writer.set_key(chave, "", require_editable=False).ok)
        self.assertIsNone(loja.load().quiet_start)

    def test_migracao_sem_nada_a_fazer_nao_cria_transacao(self):
        from suite_core import migrations, observability
        self.settings.write_text("{}", encoding="utf-8")
        with mock.patch.object(observability, "policy_hooks", return_value={}):
            migrations.migrate_installation()
            pasta = self.cfg / "gatekeeper-suite" / "transactions"
            antes = sorted(pasta.iterdir()) if pasta.exists() else []
            migrations.migrate_installation()
            depois = sorted(pasta.iterdir()) if pasta.exists() else []
        self.assertTrue((self.cfg / "gatekeeper-suite" / "installation.json").exists())
        self.assertEqual(depois, antes)

    def test_componentes_contam_os_ganchos_da_politica(self):
        import suite_cli
        from suite_core import observability
        politica = {"PreToolUse": [{"hooks": [{"command": "python gatekeeper.py"}]}]}
        with mock.patch.object(observability, "policy_hooks", return_value=politica):
            self.assertEqual(suite_cli._enabled_components(), ("gatekeeper",))

    def test_desinstalar_nao_mata_pid_reaproveitado(self):
        (self.cfg / "governor").mkdir()
        (self.cfg / "governor" / "monitor.lock").write_text("4242", encoding="utf-8")
        with mock.patch.object(uninstall, "pid_alive", return_value=True), \
             mock.patch.object(uninstall, "pid_reused", return_value=True), \
             mock.patch.object(uninstall.os, "kill") as kill:
            uninstall._stop_monitor(self.cfg)
        kill.assert_not_called()

    def test_configuracao_de_novo_parte_do_que_ja_existe(self):
        import installer_wizard as wizard
        prompt = mock.Mock()
        prompt.confirm.return_value = False
        wizard.configure_telegram(prompt, {"GATEKEEPER_REMOTE": "telegram"})
        self.assertTrue(prompt.confirm.call_args.kwargs["default"])
        prompt.choose_many.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            wizard.configure_gatekeeper(prompt, {"GATEKEEPER_BACKEND_CHAIN": "gemini,ollama"})
        self.assertEqual(prompt.choose_many.call_args.kwargs["default"], (2, 1))


if __name__ == "__main__":
    unittest.main()
