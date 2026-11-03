"""Rodada 11, Fase 8: o gatekeeper paga ~1s por processo de hook.

Medido: compilar os 506KB do gatekeeper.py como `__main__` custa 430-730ms por execucao (script
nao reusa .pyc), `import bashlex` 200-500ms e `import httpx` ~300ms, mesmo em eventos que nao
usam nenhum dos dois (PostToolUse, UserPromptSubmit, Read).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _rodar(codigo: str, env_extra=None) -> str:
    env = dict(os.environ)
    env["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="gk-start-")
    env.update(env_extra or {})
    saida = subprocess.run([sys.executable, "-c", codigo], cwd=str(RAIZ / "gatekeeper"),
                           capture_output=True, text=True, env=env, timeout=120)
    return saida.stdout.strip() + saida.stderr.strip()[-400:]


class ImportTardioTests(unittest.TestCase):
    def test_importar_o_modulo_nao_carrega_bashlex_nem_httpx(self):
        saida = _rodar("import sys, gatekeeper; "
                       "print(json.dumps(['bashlex' in sys.modules, 'httpx' in sys.modules]))"
                       .replace("json.dumps", "__import__('json').dumps"))
        self.assertEqual(saida.splitlines()[-1], "[false, false]", saida)

    def test_bashlex_carrega_quando_o_prefiltro_precisa(self):
        saida = _rodar("import sys, gatekeeper; gatekeeper._bash_ast_ok('ls -la') "
                       "if hasattr(gatekeeper, '_bash_ast_ok') else gatekeeper.bashlex.parse('ls'); "
                       "print('bashlex' in sys.modules)")
        self.assertTrue(saida.splitlines()[-1] in ("True",), saida)

    def test_httpx_disponivel_sem_importar(self):
        saida = _rodar("import sys, gatekeeper; print(gatekeeper.HAS_HTTPX, 'httpx' in sys.modules, "
                       "gatekeeper.httpx.TimeoutException.__name__, 'httpx' in sys.modules)")
        self.assertEqual(saida.splitlines()[-1], "True False TimeoutException True", saida)


def _hook(script: str, evento: dict, env_extra=None):
    env = dict(os.environ)
    env["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="gk-hook-")
    for k in ("GATEKEEPER_REMOTE", "GATEKEEPER_LIVE", "GATEKEEPER_INSIDE"):
        env.pop(k, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(RAIZ / "gatekeeper" / script)],
                          input=json.dumps(evento).encode("utf-8"), capture_output=True,
                          env=env, timeout=120)


class LancadorTests(unittest.TestCase):
    def test_regex_do_comando_gk_e_a_mesma_do_gatekeeper(self):
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        lanc = (RAIZ / "gatekeeper" / "run_gatekeeper.py").read_text(encoding="utf-8")
        padrao = "r'^\\s*/?gk(?:\\s+(auto|status|floor|help|\\?|--help|live)(?:\\s+\\S+)*)?\\s*$'"
        self.assertIn(padrao, fonte)
        self.assertIn(padrao, lanc)

    def test_atalhos(self):
        sys.path.insert(0, str(RAIZ / "gatekeeper"))
        import run_gatekeeper as rg
        self.assertTrue(rg.fast_exit({"hook_event_name": "UserPromptSubmit", "prompt": "faz o deploy"}))
        self.assertFalse(rg.fast_exit({"hook_event_name": "UserPromptSubmit", "prompt": "gk status"}))
        self.assertFalse(rg.fast_exit({"hook_event_name": "PreToolUse", "tool_name": "Bash"}))
        # Revisao: mesmas chaves que `_handle_prompt_command` aceita.
        self.assertFalse(rg.fast_exit({"hook_event_name": "UserPromptSubmit", "user_prompt": "gk auto on"}))
        self.assertFalse(rg.fast_exit({"hook_event_name": "UserPromptSubmit", "prompt_text": "gk live on"}))

    def test_post_tool_use_com_live_da_sessao_nao_pula(self):
        sys.path.insert(0, str(RAIZ / "gatekeeper"))
        import run_gatekeeper as rg
        from unittest import mock
        with mock.patch("suite_core.live_mirror.session_enabled", return_value=True):
            self.assertFalse(rg.fast_exit({"hook_event_name": "PostToolUse", "session_id": "s"}))
        with mock.patch("suite_core.live_mirror.session_enabled", return_value=False), \
             mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE": ""}):
            self.assertTrue(rg.fast_exit({"hook_event_name": "PostToolUse", "session_id": "s"}))

    def test_comando_gk_passa_pelo_lancador_como_antes(self):
        evento = {"hook_event_name": "UserPromptSubmit", "prompt": "gk help", "session_id": "s1"}
        direto, lancado = _hook("gatekeeper.py", evento), _hook("run_gatekeeper.py", evento)
        self.assertEqual((lancado.returncode, lancado.stdout), (direto.returncode, direto.stdout))
        self.assertEqual(lancado.returncode, 2)

    def test_pre_tool_use_produz_a_mesma_decisao(self):
        evento = {"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": "s1",
                  "cwd": str(RAIZ), "tool_input": {"file_path": str(RAIZ / "README.md")}}
        direto, lancado = _hook("gatekeeper.py", evento), _hook("run_gatekeeper.py", evento)
        self.assertEqual(lancado.returncode, direto.returncode)
        self.assertEqual(json.loads(lancado.stdout or b"{}").get("hookSpecificOutput", {}).get(
            "permissionDecision"), json.loads(direto.stdout or b"{}").get(
            "hookSpecificOutput", {}).get("permissionDecision"))

    def test_instalador_aponta_os_hooks_para_o_lancador(self):
        fonte = (RAIZ / "install.py").read_text(encoding="utf-8")
        self.assertNotIn('_cmd(hooks_dir, "gatekeeper.py")', fonte)
        self.assertIn('GATEKEEPER_LAUNCHER = "run_gatekeeper.py"', fonte)
        self.assertIn('"async": True', fonte)


class AvisoDeConfigTests(unittest.TestCase):
    def test_mesmo_aviso_sai_uma_vez_por_dia_entre_processos(self):
        import importlib.util
        from unittest import mock
        pasta = tempfile.mkdtemp(prefix="gk-cfgwarn-")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": pasta}):
            linhas = []
            for i in range(2):  # dois "processos": modulo recarregado do zero
                spec = importlib.util.spec_from_file_location(
                    f"qg_cfg_{i}", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
                qg = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(qg)
                with mock.patch.object(qg, "_validate_config", return_value=["modelo :free"]), \
                     mock.patch.object(qg, "log", side_effect=linhas.append):
                    qg._validate_config_once()
        self.assertEqual(linhas, ["[CONFIG] modelo :free"])


class EndurecidoTests(unittest.TestCase):
    def test_copia_endurecida_tambem_e_tardia_e_nunca_chama_pip(self):
        sys.path.insert(0, str(RAIZ / "scripts"))
        from harden_gatekeeper import harden_text
        texto = harden_text((RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8"))
        self.assertNotIn('"pip", "install"', texto)
        self.assertIn('_LazyModule("httpx")', texto)
        pasta = Path(tempfile.mkdtemp(prefix="gk-hard-"))
        (pasta / "gk_hardened.py").write_text(texto, encoding="utf-8")
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(pasta), PYTHONPATH=str(RAIZ))
        saida = subprocess.run(
            [sys.executable, "-c", "import sys, gk_hardened as g; print(g.HAS_HTTPX, 'httpx' in sys.modules)"],
            cwd=str(pasta), capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "True False", saida.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
