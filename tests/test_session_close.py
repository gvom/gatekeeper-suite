"""Encerrar uma sessão pela Mini App (GATE-20261228-01)."""
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import session_close, session_registry as reg  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from tests.test_session_registry import VERIFIED, _Base, registra  # noqa: E402

FALHOU = (503, {"ok": False, "code": "close_failed"})


def nascimento(pid):
    return str(reg._windows_creation_filetime(pid)) if sys.platform == "win32" else None


class EncerrarTests(_Base):
    def setUp(self):
        super().setUp()
        # Os processos de teste são Python, não o Claude Code.
        for nome, valor in (("_windows_image", "C:\\x\\claude.exe"), ("_posix_process", (0.0, "claude --resume"))):
            troca = mock.patch.object(session_close, nome, return_value=valor)
            troca.start()
            self.addCleanup(troca.stop)

    def _processo(self, codigo="import time; time.sleep(60)"):
        proc = subprocess.Popen([sys.executable, "-c", codigo], stdout=subprocess.PIPE, text=True)
        # No POSIX o filho morto só some da tabela depois do wait.
        threading.Thread(target=proc.wait, daemon=True).start()
        self.addCleanup(proc.stdout.close)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        return proc

    def _terminal(self, sid="term", **kw):
        proc = self._processo(**kw)
        self._registra(sid, proc.pid)
        return proc

    def _registra(self, sid, pid):
        registra(self.tmp, sid, pid=pid, proc_start=nascimento(pid), started=int(time.time() * 1000))

    def _encerra(self, sid):
        return routes_sessions.sessions_close(VERIFIED, {}, sid)

    def test_sessao_de_terminal_encerra_o_processo_e_sai_da_lista(self):
        proc = self._terminal()
        self.assertEqual(self._encerra("term"), (200, {"ok": True}))
        proc.wait(5)
        self.assertEqual(reg.live_sessions(), [])

    def test_mesma_conversa_em_dois_terminais_fecha_nos_dois(self):
        self._terminal()
        self._terminal()
        self.assertEqual(self._encerra("term")[0], 200)
        self.assertEqual(reg.live_sessions(), [])

    def test_filho_da_sessao_continua_vivo(self):
        """A API da Mini App pode ter nascido de um gancho da sessão: encerrar a árvore a derrubaria."""
        proc = self._terminal(codigo=(
            "import subprocess, sys, time\n"
            "f = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "print(f.pid, flush=True); time.sleep(60)"))
        filho = int(proc.stdout.readline())
        self.addCleanup(lambda: reg.pid_alive(filho) and os.kill(filho, 15))
        self.assertEqual(self._encerra("term")[0], 200)
        self.assertTrue(reg.pid_alive(filho))

    def test_outro_programa_no_mesmo_pid_nao_e_encerrado(self):
        proc = self._terminal()
        with mock.patch.object(session_close, "_windows_image", return_value="C:\\x\\notepad.exe"), \
                mock.patch.object(session_close, "_posix_process", return_value=(0.0, "vim claude.txt")):
            self.assertEqual(self._encerra("term"), FALHOU)
        self.assertIsNone(proc.poll())

    def test_nascimento_que_nao_bate_com_o_registro_nao_e_encerrado(self):
        """PID reaproveitado, até por outro Claude Code: nasceu em outra hora."""
        agora = time.time()
        for idade, esperado in ((0, True), (30, True), (3600, False), (-3600, False)):
            sessao = reg.LiveSession("s", 1, "", "", "idle", int(agora * 1000), "cli")
            with self.subTest(idade=idade), mock.patch.object(session_close.sys, "platform", "linux"), \
                    mock.patch.object(session_close, "_posix_process", return_value=(idade, "claude")):
                self.assertEqual(session_close._is_the_session(sessao), esperado)

    @unittest.skipUnless(sys.platform == "win32", "o nascimento exato só existe no Windows")
    def test_windows_exige_o_nascimento_exato(self):
        pid = os.getpid()
        certo = nascimento(pid)
        for valor, esperado in ((certo, True), ("", False), ("lixo", False), (str(int(certo) + 10**9), False)):
            with self.subTest(valor=valor):
                sessao = reg.LiveSession("s", pid, "", "", "idle", 0, "cli", proc_start=valor)
                self.assertEqual(session_close._is_the_session(sessao), esperado)

    def test_programas_aceitos(self):
        for programa, argumentos, esperado in (
                ("/usr/local/bin/claude", "", True), ("C:\\x\\claude.exe", "", True),
                ("node", "/lib/node_modules/@anthropic-ai/claude-code/cli.js", True),
                ("node", "servidor.js", False), ("vim", "claude.txt", False), ("", "", False)):
            with self.subTest(programa=programa, argumentos=argumentos):
                self.assertEqual(session_close._is_claude(programa, argumentos), esperado)

    def test_idade_do_ps(self):
        for texto, segundos in (("00:07", 7), ("02:03", 123), ("01:00:00", 3600), ("2-01:00:00", 176400)):
            self.assertEqual(session_close._age_seconds(texto), segundos)
        with self.assertRaises(session_close.CloseError):
            session_close._age_seconds("")

    def test_processo_que_saiu_sozinho_conta_como_encerrado(self):
        proc = self._terminal()

        def saiu(_pid):
            proc.kill()
            proc.wait(5)
            raise PermissionError  # é o que o Windows devolve para um processo que acabou de sair
        with mock.patch.object(session_close, "_signal", side_effect=saiu):
            self.assertEqual(self._encerra("term")[0], 200)

    def test_segundo_plano_usa_o_claude_stop(self):
        registra(self.tmp, "job", kind="bg", jobId="abc12345")

        def parar(*_a, **_k):
            shutil.rmtree(self.tmp / "sessions")
            return mock.Mock(returncode=0)
        with mock.patch.object(session_close.subprocess, "run", side_effect=parar) as run, \
                mock.patch.object(session_close, "_claude_binary", return_value="claude"), \
                mock.patch.object(session_close, "pid_alive", return_value=False), \
                mock.patch.object(session_close, "_signal") as sinal:
            self.assertEqual(self._encerra("job")[0], 200)
        self.assertEqual(run.call_args[0][0], ["claude", "stop", "abc12345"])
        sinal.assert_not_called()

    def test_falha_nao_vira_sucesso(self):
        registra(self.tmp, "job", kind="bg", jobId="abc12345")
        self._registra("term", os.getpid())
        with mock.patch.object(session_close, "_claude_binary", return_value="claude"), \
                mock.patch.object(session_close.subprocess, "run", return_value=mock.Mock(returncode=1)):
            self.assertEqual(self._encerra("job"), FALHOU)
        with mock.patch.object(session_close, "_signal", side_effect=PermissionError):
            self.assertEqual(self._encerra("term"), FALHOU)
        with mock.patch.object(session_close, "_signal"), mock.patch.object(session_close, "_WAIT_S", 0.2):
            self.assertEqual(self._encerra("term"), FALHOU)

    def test_id_de_trabalho_estranho_nao_vira_opcao_do_comando(self):
        registra(self.tmp, "job", kind="bg", jobId="--help")
        with mock.patch.object(session_close.subprocess, "run") as run:
            self.assertEqual(self._encerra("job"), FALHOU)
        run.assert_not_called()

    def test_sessao_fechada_ou_caminho_devolve_404(self):
        registra(self.tmp, "morta", pid=987_654_321)
        for sid in ("morta", "nada", "..", "a/b"):
            self.assertEqual(self._encerra(sid), (404, {"ok": False, "code": "no_session"}))


if __name__ == "__main__":
    unittest.main()
