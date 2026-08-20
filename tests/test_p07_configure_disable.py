"""P07 — CLI de configuração standalone + interruptor mestre da suite.

Guardas do plano (docs/plans/programa-20260818/P07-config-cli-standalone-avancado.md §5):
  * `configure --set K=V` grava SÓ essa chave (resto do settings intacto);
    `--unset` remove; segredo vai ao cofre, nunca ao settings;
  * `disable` → hook devolve passthrough imediato; `enable` restaura; doctor reflete;
  * `--advanced --list` cobre 100% das chaves do registry;
  * paridade: chaves citadas em .env.example/CONFIGURATION.md existem no registry.
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import suite_cli  # noqa: E402
from suite_core import config_registry as reg  # noqa: E402
from suite_core.kill_switch import suite_disabled  # noqa: E402
from suite_core.paths import settings_path  # noqa: E402
from suite_core.secrets import SecretStore  # noqa: E402


def _ns(**kw):
    base = {"set": None, "unset": None, "list": False, "group": None, "advanced": False}
    base.update(kw)
    return argparse.Namespace(**base)


def _run(func, args):
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        rc = func(args)
    return rc, saida.getvalue()


def _settings_env():
    caminho = settings_path()
    if not caminho.is_file():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return dados.get("env") or {}


class TestConfigureSet(unittest.TestCase):
    def test_set_grava_so_a_chave_pedida(self):
        # Semeia uma chave alheia para provar que a escrita é cirúrgica.
        rc, _ = _run(suite_cli.command_configure,
                     _ns(set=["GATEKEEPER_CACHE_TTL=1234"], advanced=True))
        self.assertEqual(rc, 0)
        rc, _ = _run(suite_cli.command_configure,
                     _ns(set=["GATEKEEPER_REMOTE_TIMEOUT=200"]))
        self.assertEqual(rc, 0)
        env = _settings_env()
        self.assertEqual(env.get("GATEKEEPER_REMOTE_TIMEOUT"), "200")
        self.assertEqual(env.get("GATEKEEPER_CACHE_TTL"), "1234")  # intacta

    def test_unset_remove_e_volta_ao_default(self):
        _run(suite_cli.command_configure, _ns(set=["GATEKEEPER_REMOTE_TIMEOUT=240"]))
        rc, _ = _run(suite_cli.command_configure, _ns(unset=["GATEKEEPER_REMOTE_TIMEOUT"]))
        self.assertEqual(rc, 0)
        self.assertNotIn("GATEKEEPER_REMOTE_TIMEOUT", _settings_env())

    def test_segredo_vai_ao_cofre_nunca_ao_settings(self):
        rc, _ = _run(suite_cli.command_configure,
                     _ns(set=["GATEKEEPER_REMOTE_TOKEN=tok-de-teste-123"]))
        self.assertEqual(rc, 0)
        self.assertNotIn("GATEKEEPER_REMOTE_TOKEN", _settings_env())
        self.assertEqual(SecretStore().read().get("GATEKEEPER_REMOTE_TOKEN"),
                         "tok-de-teste-123")
        rc, _ = _run(suite_cli.command_configure, _ns(unset=["GATEKEEPER_REMOTE_TOKEN"]))
        self.assertEqual(rc, 0)
        self.assertNotIn("GATEKEEPER_REMOTE_TOKEN", SecretStore().read())

    def test_chave_fora_do_basico_exige_advanced(self):
        alvo = next(k for k, s in reg.SETTINGS.items()
                    if not s.remote_editable and s.sensitivity != "sensitive"
                    and s.kind == "bool")
        rc, out = _run(suite_cli.command_configure, _ns(set=[f"{alvo}=true"]))
        self.assertEqual(rc, 1)
        self.assertIn("--advanced", out)
        rc, _ = _run(suite_cli.command_configure, _ns(set=[f"{alvo}=true"], advanced=True))
        self.assertEqual(rc, 0)
        _run(suite_cli.command_configure, _ns(unset=[alvo], advanced=True))

    def test_chave_desconhecida_erra_com_dica(self):
        rc, out = _run(suite_cli.command_configure, _ns(set=["GATEKEEPER_NAO_EXISTE=1"]))
        self.assertEqual(rc, 1)
        self.assertIn("desconhecida", out)


class TestConfigureList(unittest.TestCase):
    def test_advanced_list_cobre_100_por_cento_do_registry(self):
        rc, out = _run(suite_cli.command_configure, _ns(list=True, advanced=True))
        self.assertEqual(rc, 0)
        vistas = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR)_[A-Z0-9_]+)\b", out))
        faltando = set(reg.SETTINGS) - vistas
        self.assertEqual(faltando, set(), f"fora do --advanced --list: {sorted(faltando)}")

    def test_list_basico_e_subconjunto(self):
        _rc, out = _run(suite_cli.command_configure, _ns(list=True))
        vistas = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR)_[A-Z0-9_]+)\b", out))
        nao_editaveis = {k for k, s in reg.SETTINGS.items() if not s.remote_editable}
        self.assertEqual(vistas & nao_editaveis, set())


class TestDisableEnable(unittest.TestCase):
    def tearDown(self):
        _run(suite_cli.command_enable, argparse.Namespace())
        os.environ.pop("GATEKEEPER_SUITE_DISABLED", None)

    def test_disable_grava_e_kill_switch_ve(self):
        rc, _ = _run(suite_cli.command_disable, argparse.Namespace())
        self.assertEqual(rc, 0)
        self.assertTrue(suite_disabled())
        rc, _ = _run(suite_cli.command_enable, argparse.Namespace())
        self.assertEqual(rc, 0)
        self.assertFalse(suite_disabled())

    def test_env_exportada_vence(self):
        os.environ["GATEKEEPER_SUITE_DISABLED"] = "true"
        self.assertTrue(suite_disabled())

    def test_doctor_reflete_desligada(self):
        from suite_core.health import build_health_report
        _run(suite_cli.command_disable, argparse.Namespace())
        report = build_health_report()
        itens = {i.key: i for i in report.items}
        self.assertIn("suite", itens)
        self.assertIn("DISABLED", itens["suite"].summary)

    def test_hook_gatekeeper_em_passthrough(self):
        env = dict(os.environ)
        env["GATEKEEPER_SUITE_DISABLED"] = "true"
        ev = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
              "session_id": "s" * 12, "cwd": str(RAIZ),
              "tool_input": {"command": "rm -rf /"}}
        p = subprocess.run(
            [sys.executable, str(RAIZ / "gatekeeper" / "gatekeeper.py")],
            input=json.dumps(ev), capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout.strip(), "")  # passthrough: sem output = default CC

    def test_todos_entry_points_checam_o_interruptor(self):
        hooks = ["governor_barrier.py", "governor_monitor_start.py",
                 "governor_inflight_end.py", "manifest_bootstrap.py",
                 "plan_gate.py", "plan_mutation_gate.py", "stop_verifier.py"]
        for nome in hooks:
            texto = (RAIZ / nome).read_text(encoding="utf-8")
            self.assertIn("suite_disabled", texto, f"{nome} sem o interruptor mestre")
        gk = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        self.assertIn("_suite_disabled", gk)


class TestParidadeDocs(unittest.TestCase):
    _DINAMICAS = ("GATEKEEPER_PER_BACKEND_TIMEOUT_",)

    def _conhecida(self, chave: str) -> bool:
        if chave in reg.SETTINGS:
            return True
        return any(chave.startswith(p) for p in self._DINAMICAS)

    def test_env_example_so_cita_chaves_do_registry(self):
        texto = (RAIZ / ".env.example").read_text(encoding="utf-8")
        chaves = set(re.findall(r"^#?\s*((?:GATEKEEPER|GOVERNOR)_[A-Z0-9_]+)=",
                                texto, re.M))
        fantasmas = {c for c in chaves if not self._conhecida(c)}
        self.assertEqual(fantasmas, set(), f"fantasmas no .env.example: {sorted(fantasmas)}")

    def test_configuration_md_so_cita_chaves_do_registry(self):
        texto = (RAIZ / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
        chaves = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR)_[A-Z0-9_]+)\b", texto))
        fantasmas = {c for c in chaves if not self._conhecida(c)}
        self.assertEqual(fantasmas, set(),
                         f"fantasmas no CONFIGURATION.md: {sorted(fantasmas)}")

    def test_kill_switch_espelho_do_gatekeeper(self):
        # O gatekeeper carrega copia inline da regra; os dois têm de concordar.
        spec = importlib.util.spec_from_file_location(
            "qg_p07", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        qg = importlib.util.module_from_spec(spec)
        sys.modules["qg_p07"] = qg
        spec.loader.exec_module(qg)
        for valor, esperado in (("true", True), ("1", True), ("on", True),
                                ("false", False), ("", False), ("banana", False)):
            os.environ["GATEKEEPER_SUITE_DISABLED"] = valor
            try:
                self.assertEqual(qg._suite_disabled(), esperado, valor)
                self.assertEqual(suite_disabled(), esperado, valor)
            finally:
                os.environ.pop("GATEKEEPER_SUITE_DISABLED", None)


if __name__ == "__main__":
    unittest.main()
