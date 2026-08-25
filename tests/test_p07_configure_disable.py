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
    base = {"set": None, "unset": None, "list": False, "group": None,
            "advanced": False, "all": False, "find": None}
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
        self.assertIn("unknown key", out)


class TestConfigureList(unittest.TestCase):
    def test_advanced_list_cobre_100_por_cento_do_registry(self):
        rc, out = _run(suite_cli.command_configure, _ns(list=True, advanced=True))
        self.assertEqual(rc, 0)
        vistas = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR|OPENROUTER)_[A-Z0-9_]+)\b", out))
        faltando = set(reg.SETTINGS) - vistas
        self.assertEqual(faltando, set(), f"fora do --advanced --list: {sorted(faltando)}")

    def test_list_default_mostra_so_essenciais(self):
        # Plano 2026-08-20: o default deixou de despejar ~84 linhas.
        _rc, out = _run(suite_cli.command_configure, _ns(list=True))
        vistas = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR|OPENROUTER)_[A-Z0-9_]+)\b", out))
        essenciais = {s.key for s in reg.essentials()}
        self.assertEqual(vistas & set(reg.SETTINGS), essenciais)

    def test_list_all_e_o_comportamento_antigo(self):
        _rc, out = _run(suite_cli.command_configure, _ns(list=True, all=True))
        vistas = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR|OPENROUTER)_[A-Z0-9_]+)\b", out))
        nao_editaveis = {k for k, s in reg.SETTINGS.items() if not s.remote_editable}
        self.assertEqual(vistas & nao_editaveis, set())
        self.assertGreater(len(vistas & set(reg.SETTINGS)), len(reg.essentials()))

    def test_find_busca_por_nome_e_descricao(self):
        rc, out = _run(suite_cli.command_configure, _ns(find="live"))
        self.assertEqual(rc, 0)
        self.assertIn("GATEKEEPER_LIVE", out)
        rc, _out = _run(suite_cli.command_configure, _ns(find="zzz-nao-existe"))
        self.assertEqual(rc, 1)

    def test_curadoria_essencial_valida(self):
        ess = reg.essentials()
        self.assertTrue(8 <= len(ess) <= 16, len(ess))
        # Telegram: recorte editável não pode ser vazio nem conter não-editável.
        tele = reg.essentials(remote_only=True)
        self.assertTrue(tele)
        self.assertTrue(all(s.remote_editable for s in tele))
        # Toda essencial tem help (mesma exigência do inventário inteiro).
        from suite_core.config_help import help_for
        for s in ess:
            self.assertTrue(help_for(s.key), s.key)


class TestConfigurePreset(unittest.TestCase):
    """Fase 2 do plano 2026-08-20: perfil do installer sem o wizard."""

    def _ns(self, **kw):
        base = {"set": None, "unset": None, "list": False, "group": None,
                "advanced": False, "all": False, "find": None,
                "preset": None, "dry_run": False}
        base.update(kw)
        return argparse.Namespace(**base)

    def test_dry_run_mostra_diff_e_nao_grava(self):
        # Garante drift: remove uma chave do perfil para o diff nunca ser vazio
        # (os testes compartilham o CLAUDE_CONFIG_DIR da sessão).
        _run(suite_cli.command_configure,
             _ns(unset=["GATEKEEPER_SMART_REVIEW"], advanced=True))
        antes = dict(_settings_env())
        rc, out = _run(suite_cli.command_configure,
                       self._ns(preset="recommended", dry_run=True))
        self.assertEqual(rc, 0)
        self.assertIn("dry run", out)
        self.assertIn("GATEKEEPER_SMART_REVIEW", out)
        self.assertEqual(_settings_env(), antes)

    def test_aplicacao_grava_e_nao_apaga_o_nao_mencionado(self):
        # Semeia uma chave fora do preset: tem de sobreviver intacta.
        _run(suite_cli.command_configure,
             _ns(set=["GATEKEEPER_CACHE_TTL=4321"], advanced=True))
        rc, out = _run(suite_cli.command_configure, self._ns(preset="recommended"))
        self.assertEqual(rc, 0)
        env = _settings_env()
        self.assertEqual(env.get("GATEKEEPER_CACHE_TTL"), "4321")
        self.assertIn("applied", out)
        # Reaplicar é idempotente: nada a mudar.
        rc, out = _run(suite_cli.command_configure, self._ns(preset="recommended"))
        self.assertEqual(rc, 0)
        self.assertIn("nothing to change", out)
        # Roteamento notification-store: a chave NAO vai ao settings env.
        self.assertNotIn("GATEKEEPER_NOTIFY_PAUSE", env)
        from suite_core.notifications import NotificationPreferenceStore
        self.assertTrue(NotificationPreferenceStore().path.is_file())

    def test_private_forca_cadeia_local(self):
        rc, _out = _run(suite_cli.command_configure, self._ns(preset="private"))
        self.assertEqual(rc, 0)
        self.assertEqual(_settings_env().get("GATEKEEPER_BACKEND_CHAIN"), "ollama")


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


class TestDeprecacoes(unittest.TestCase):
    """Fase 3 do plano 2026-08-20: CHAIN canônica; deprecadas fora da vitrine."""

    _LEGADAS = ("GATEKEEPER_BACKEND", "GATEKEEPER_FALLBACK_ENABLED",
                "GATEKEEPER_FALLBACK_BACKEND")

    def test_marcadas_e_ainda_gravaveis(self):
        for k in self._LEGADAS:
            self.assertEqual(reg.SETTINGS[k].deprecated, "GATEKEEPER_BACKEND_CHAIN", k)
        # Alias vivo: gravar continua funcionando (nada foi removido).
        rc, _ = _run(suite_cli.command_configure,
                     _ns(set=["GATEKEEPER_BACKEND=ollama"]))
        self.assertEqual(rc, 0)
        _run(suite_cli.command_configure, _ns(unset=["GATEKEEPER_BACKEND"]))

    def test_fora_do_list_e_all_presente_no_advanced_com_tag(self):
        _rc, out = _run(suite_cli.command_configure, _ns(list=True, all=True))
        for k in self._LEGADAS:
            self.assertNotIn(k + " ", out, k)
        _rc, out = _run(suite_cli.command_configure, _ns(list=True, advanced=True))
        self.assertIn("GATEKEEPER_BACKEND", out)
        self.assertIn("[DEPRECATED -> GATEKEEPER_BACKEND_CHAIN]", out)

    def test_leitura_antiga_segue_derivando_a_cadeia(self):
        import importlib.util
        import os as _os
        env_salvo = {k: _os.environ.pop(k, None)
                     for k in ("GATEKEEPER_BACKEND", "GATEKEEPER_BACKEND_CHAIN",
                               "GATEKEEPER_FALLBACK_ENABLED",
                               "GATEKEEPER_FALLBACK_BACKEND")}
        _os.environ["GATEKEEPER_BACKEND"] = "gemini"
        _os.environ["GATEKEEPER_GEMINI_API_KEY"] = "k-de-teste"
        try:
            spec = importlib.util.spec_from_file_location(
                "qg_depr", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
            gk = importlib.util.module_from_spec(spec)
            sys.modules["qg_depr"] = gk
            spec.loader.exec_module(gk)
            self.assertEqual(gk._build_backend_chain(), ["gemini"])
        finally:
            _os.environ.pop("GATEKEEPER_GEMINI_API_KEY", None)
            for k, v in env_salvo.items():
                if v is None:
                    _os.environ.pop(k, None)
                else:
                    _os.environ[k] = v

    def test_doctor_avisa_chave_deprecada_gravada(self):
        from suite_core.health import build_health_report
        _run(suite_cli.command_configure, _ns(set=["GATEKEEPER_BACKEND=ollama"]))
        try:
            itens = {i.key: i for i in build_health_report().items}
            self.assertIn("deprecated_keys", itens)
            self.assertIn("GATEKEEPER_BACKEND", itens["deprecated_keys"].summary)
        finally:
            _run(suite_cli.command_configure, _ns(unset=["GATEKEEPER_BACKEND"]))

    def test_vazio_remove_da_chain_vence_a_migracao(self):
        # Ressalva do painel: remoção intencional (contrato "vazio REMOVE") não pode
        # ser recriada pela migração na mesma passada.
        import importlib.util
        spec = importlib.util.spec_from_file_location("inst_v", str(RAIZ / "install.py"))
        inst = importlib.util.module_from_spec(spec)
        sys.modules["inst_v"] = inst
        spec.loader.exec_module(inst)
        import json as _json
        import tempfile
        base_sessao = os.environ.get("CLAUDE_CONFIG_DIR")
        with tempfile.TemporaryDirectory() as d:
            os.environ["CLAUDE_CONFIG_DIR"] = d
            self.addCleanup(lambda: os.environ.update(
                {"CLAUDE_CONFIG_DIR": base_sessao} if base_sessao else {}))
            caminho = os.path.join(d, "settings.json")
            with open(caminho, "w", encoding="utf-8") as f:
                _json.dump({"env": {"GATEKEEPER_BACKEND": "gemini",
                                    "GATEKEEPER_BACKEND_CHAIN": "gemini"}}, f)
            hooks = os.path.join(d, "hooks")
            os.makedirs(hooks, exist_ok=True)
            inst.merge_settings(hooks, components=(),
                                env_updates={"GATEKEEPER_BACKEND_CHAIN": ""})
            dados = _json.load(open(caminho, encoding="utf-8"))
            self.assertNotIn("GATEKEEPER_BACKEND_CHAIN", dados["env"])

    def test_migracao_do_install_compoe_a_chain(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("inst_p", str(RAIZ / "install.py"))
        inst = importlib.util.module_from_spec(spec)
        sys.modules["inst_p"] = inst
        spec.loader.exec_module(inst)
        import json as _json
        import tempfile
        base_sessao = os.environ.get("CLAUDE_CONFIG_DIR")
        with tempfile.TemporaryDirectory() as d:
            os.environ["CLAUDE_CONFIG_DIR"] = d
            self.addCleanup(lambda: os.environ.update(
                {"CLAUDE_CONFIG_DIR": base_sessao} if base_sessao else {}))
            caminho = os.path.join(d, "settings.json")
            with open(caminho, "w", encoding="utf-8") as f:
                _json.dump({"env": {"GATEKEEPER_BACKEND": "gemini",
                                    "GATEKEEPER_FALLBACK_ENABLED": "true",
                                    "GATEKEEPER_FALLBACK_BACKEND": "ollama"}}, f)
            hooks = os.path.join(d, "hooks")
            os.makedirs(hooks, exist_ok=True)
            inst.merge_settings(hooks, components=())
            dados = _json.load(open(caminho, encoding="utf-8"))
            self.assertEqual(dados["env"].get("GATEKEEPER_BACKEND_CHAIN"),
                             "gemini,ollama")
            # Nada removido: as antigas ficam (2 versões de aviso).
            self.assertEqual(dados["env"].get("GATEKEEPER_BACKEND"), "gemini")


class TestDescricoesEn(unittest.TestCase):
    """Fase 4 do plano 2026-08-20: descrições e help em {pt,en}, pt canônico."""

    def test_descricao_en_para_toda_chave(self):
        from suite_core.config_registry_en import DESCRIPTIONS_EN
        self.assertEqual(set(DESCRIPTIONS_EN), set(reg.SETTINGS))
        vazias = [k for k, v in DESCRIPTIONS_EN.items() if not str(v).strip()]
        self.assertEqual(vazias, [])

    def test_help_en_espelha_o_pt_e_e_mais_longo_que_a_descricao(self):
        from suite_core import config_help as ch
        from suite_core.config_help_en import HELP_EN
        from suite_core.config_registry_en import DESCRIPTIONS_EN
        self.assertEqual(set(HELP_EN), set(ch.HELP))
        for k, texto in HELP_EN.items():
            self.assertGreater(len(texto), len(DESCRIPTIONS_EN[k]), k)

    def test_describe_resolve_por_idioma_e_cai_no_pt(self):
        pt = reg.describe("GATEKEEPER_MODEL", "pt")
        en = reg.describe("GATEKEEPER_MODEL", "en")
        self.assertEqual(pt, reg.SETTINGS["GATEKEEPER_MODEL"].description)
        self.assertNotEqual(en, pt)
        self.assertIn("Ollama", en)
        self.assertEqual(reg.describe("NAO_EXISTE", "en"), "")

    def test_help_for_com_lang_en(self):
        from suite_core.config_help import help_for
        en = help_for("GATEKEEPER_REMOTE_TIMEOUT", lang="en")
        pt = help_for("GATEKEEPER_REMOTE_TIMEOUT", lang="pt")
        self.assertEqual(en, help_for("GATEKEEPER_REMOTE_TIMEOUT"))  # default en
        self.assertNotEqual(en, pt)
        self.assertIn("terminal", en)

    def test_search_casa_descricao_en(self):
        chaves = {s.key for s in reg.search("mirror")}  # so existe no texto en do live
        self.assertIn("GATEKEEPER_LIVE", chaves)


class TestParidadeDocs(unittest.TestCase):
    _DINAMICAS = ("GATEKEEPER_PER_BACKEND_TIMEOUT_",)

    def _conhecida(self, chave: str) -> bool:
        if chave in reg.SETTINGS:
            return True
        return any(chave.startswith(p) for p in self._DINAMICAS)

    def test_env_example_so_cita_chaves_do_registry(self):
        texto = (RAIZ / ".env.example").read_text(encoding="utf-8")
        chaves = set(re.findall(r"^#?\s*((?:GATEKEEPER|GOVERNOR|OPENROUTER)_[A-Z0-9_]+)=",
                                texto, re.M))
        fantasmas = {c for c in chaves if not self._conhecida(c)}
        self.assertEqual(fantasmas, set(), f"fantasmas no .env.example: {sorted(fantasmas)}")

    def test_configuration_md_so_cita_chaves_do_registry(self):
        texto = (RAIZ / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
        chaves = set(re.findall(r"\b((?:GATEKEEPER|GOVERNOR|OPENROUTER)_[A-Z0-9_]+)\b", texto))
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
