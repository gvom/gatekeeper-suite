"""Botão "+": sessão nova num terminal visível (Rodada 10, Fase 7).

Baseline: rota inexistente. Não havia forma de abrir sessão pela Mini App.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import session_spawn  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)
FAKE_BIN = {"claude": "C:\\bin\\claude.exe", "wt": "C:\\bin\\wt.exe"}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="spawn-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp / "cfg")
        (self.tmp / "cfg").mkdir()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        os.environ["GATEKEEPER_MINIAPP_SPAWN"] = "true"
        os.environ["GATEKEEPER_MINIAPP_SPAWN_DIRS"] = str(self.proj)
        routes_sessions._spawn_recentes.clear()
        self.chamadas = []
        # O caminho do Windows Terminal, em qualquer sistema; os outros estao em test_platforms.py.
        sistema = mock.patch.object(session_spawn, "sys", mock.Mock(platform="win32"))
        sistema.start()
        self.addCleanup(sistema.stop)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp)

    def popen(self, argv, **kw):
        self.chamadas.append((argv, kw))
        return mock.Mock()

    def abre(self, cwd, prompt):
        return session_spawn.spawn(cwd, prompt, popen=self.popen, which=FAKE_BIN.get)


class SpawnTests(_Base):
    def test_argv_em_lista_com_pedido_depois_de_traco_duplo(self):
        self.abre(str(self.proj), "-x faça X")
        argv, kw = self.chamadas[0]
        self.assertEqual(argv[0], FAKE_BIN["wt"])
        self.assertEqual(argv[-3:], [FAKE_BIN["claude"], "--", "-x faça X"])
        self.assertEqual(kw["cwd"], str(self.proj.resolve()))
        self.assertNotIn("shell", kw)

    def test_ponto_e_virgula_nao_vira_subcomando_do_wt(self):
        # Revisao (HIGH): `;` separa subcomandos do wt mesmo depois de `--`.
        self.abre(str(self.proj), "x; new-tab -d C:\\ cmd /c calc")
        argv, _kw = self.chamadas[0]
        self.assertEqual(argv[-1], "x\\; new-tab -d C:\\ cmd /c calc")
        self.assertEqual(sum(1 for a in argv if a == "new-tab"), 1)
        with self.assertRaises(session_spawn.SpawnError):
            session_spawn.build_argv("C:\\a;b", "oi", wt="wt", claude=["claude"])

    def _npm(self, alvo: str) -> str:
        """Instalação do npm: `claude.cmd` ao lado de `node_modules`."""
        pacote = self.tmp / "npm" / "node_modules" / "@anthropic-ai" / "claude-code"
        (pacote / Path(alvo).parent).mkdir(parents=True)
        (pacote / alvo).write_text("", encoding="utf-8")
        (pacote / "package.json").write_text(json.dumps({"bin": {"claude": alvo}}), encoding="utf-8")
        atalho = self.tmp / "npm" / "claude.cmd"
        atalho.write_text("", encoding="utf-8")
        return str(atalho)

    def _abre_com(self, claude: str) -> list:
        bins = {**FAKE_BIN, "claude": claude, "node": "C:\\bin\\node.exe"}
        session_spawn.spawn(str(self.proj), 'oi" & calc & "', popen=self.popen, which=bins.get)
        return self.chamadas[0][0]

    def test_atalho_cmd_do_npm_e_trocado_pelo_programa_real(self):
        # Um .cmd passa pelo cmd.exe, que executa o que vier depois de `&` no texto do pedido.
        argv = self._abre_com(self._npm("bin/claude.exe"))
        self.assertTrue(argv[-3].endswith("claude.exe"))
        self.assertFalse([a for a in argv if a.lower().endswith(".cmd")])
        self.assertEqual(argv[-1], 'oi" & calc & "')

    def test_atalho_cmd_com_script_usa_o_node(self):
        argv = self._abre_com(self._npm("cli.js"))
        self.assertEqual(argv[-4], "C:\\bin\\node.exe")
        self.assertTrue(argv[-3].endswith("cli.js"))

    def test_atalho_cmd_desconhecido_nao_abre(self):
        solto = self.tmp / "claude.cmd"
        solto.write_text("", encoding="utf-8")
        with self.assertRaises(session_spawn.SpawnError) as ctx:
            self._abre_com(str(solto))
        self.assertEqual(ctx.exception.code, "no_claude")
        self.assertEqual(self.chamadas, [])

    def test_flag_desligada_403(self):
        os.environ["GATEKEEPER_MINIAPP_SPAWN"] = "false"
        with self.assertRaises(session_spawn.SpawnError) as ctx:
            self.abre(str(self.proj), "oi")
        self.assertEqual((ctx.exception.code, ctx.exception.status), ("spawn_disabled", 403))
        self.assertEqual(self.chamadas, [])

    def test_pasta_fora_da_allowlist(self):
        outra = self.tmp / "outra"
        outra.mkdir()
        for cwd in (str(outra), str(self.proj / ".." / "outra"), "C:\\Windows", 3, None):
            with self.assertRaises(session_spawn.SpawnError) as ctx:
                self.abre(cwd, "oi")
            self.assertEqual(ctx.exception.code, "dir_not_allowed")
        self.assertEqual(self.chamadas, [])

    def test_pasta_de_sessao_vista_e_aceita(self):
        os.environ["GATEKEEPER_MINIAPP_SPAWN_DIRS"] = ""
        vista = self.tmp / "vista"
        vista.mkdir()
        session_spawn.remember_dirs([str(vista)])
        self.abre(str(vista), "oi")
        self.assertEqual(len(self.chamadas), 1)

    def test_ambiente_do_filho_e_allowlist(self):
        fonte = {"PATH": "p", "GATEKEEPER_INSIDE": "1", "GATEKEEPER_REMOTE_TOKEN": "t",
                 "ANTHROPIC_API_KEY": "k", "CLAUDE_CONFIG_DIR": "c", "USERPROFILE": "u"}
        self.assertEqual(session_spawn.child_env(fonte),
                         {"PATH": "p", "CLAUDE_CONFIG_DIR": "c", "USERPROFILE": "u"})

    def test_pedido_invalido(self):
        for prompt in ("", "\x00\x01", "x" * 5000, None, 7):
            with self.assertRaises(session_spawn.SpawnError):
                self.abre(str(self.proj), prompt)

    def test_sem_windows_terminal_fica_indisponivel(self):
        with self.assertRaises(session_spawn.SpawnError) as ctx:
            session_spawn.spawn(str(self.proj), "oi", popen=self.popen,
                                which={"claude": FAKE_BIN["claude"]}.get)
        self.assertEqual(ctx.exception.code, "no_terminal")
        self.assertEqual(self.chamadas, [])


class RouteTests(_Base):
    def test_rota_abre_e_audita_sem_texto(self):
        with mock.patch.object(session_spawn, "spawn", return_value={"cwd": "C:\\p"}) as sp, \
                mock.patch("suite_core.telemetry.record_event") as rec:
            st, corpo = routes_sessions.sessions_new(VERIFIED, {"cwd": "C:\\p", "prompt": "segredo"})
        self.assertEqual((st, corpo), (200, {"ok": True, "cwd": "C:\\p"}))
        sp.assert_called_once()
        self.assertNotIn("segredo", json.dumps(rec.call_args[0][1]))

    def test_quarta_no_minuto_429(self):
        relogio = iter([0.0, 1.0, 2.0, 3.0, 70.0])
        with mock.patch.object(session_spawn, "spawn", return_value={"cwd": "C:\\p"}):
            status = [routes_sessions.sessions_new(VERIFIED, {"cwd": "c", "prompt": "p"},
                                                   clock=lambda: next(relogio))[0]
                      for _ in range(5)]
        self.assertEqual(status, [200, 200, 200, 429, 200])

    def test_erro_de_validacao_vira_status(self):
        os.environ["GATEKEEPER_MINIAPP_SPAWN"] = "false"
        st, corpo = routes_sessions.sessions_new(VERIFIED, {"cwd": str(self.proj), "prompt": "oi"})
        self.assertEqual((st, corpo["code"]), (403, "spawn_disabled"))

    def test_lista_de_pastas(self):
        st, corpo = routes_sessions.sessions_new_dirs(VERIFIED, {})
        self.assertEqual(st, 200)
        self.assertTrue(corpo["enabled"])
        self.assertIn(str(self.proj.resolve()), corpo["dirs"])


if __name__ == "__main__":
    unittest.main()
