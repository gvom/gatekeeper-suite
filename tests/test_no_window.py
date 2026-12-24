"""Serviços de fundo e chamadas curtas não abrem janela no Windows (dono, 2026-11-04)."""
import os
import subprocess
import unittest
from unittest import mock

from suite_core import no_window

DETACHED_PROCESS = 0x00000008


@unittest.skipUnless(os.name == "nt", "flags de janela so existem no Windows")
class NoWindowTests(unittest.TestCase):
    def test_service_sem_detached_e_com_console_oculto(self):
        kw = no_window.service_kwargs()
        self.assertFalse(kw["creationflags"] & DETACHED_PROCESS, "DETACHED anula o sem-janela")
        self.assertTrue(kw["creationflags"] & no_window.CREATE_NO_WINDOW)
        self.assertTrue(kw["creationflags"] & no_window.CREATE_NEW_PROCESS_GROUP)
        self.assertEqual(kw["startupinfo"].wShowWindow, 0)

    def test_run_kwargs_sem_janela(self):
        self.assertTrue(no_window.run_kwargs()["creationflags"] & no_window.CREATE_NO_WINDOW)

    def _flags_do_popen(self, iniciar):
        with mock.patch("subprocess.Popen") as popen:
            popen.return_value.pid = 4242
            iniciar()
        return popen.call_args.kwargs["creationflags"]

    def test_servicos_sobem_sem_detached(self):
        from suite_core.miniapp import api_process, tunnel
        from suite_core.remote import broker_process
        import tempfile
        from pathlib import Path
        base = Path(tempfile.mkdtemp())
        inicios = {
            "miniapp": lambda: api_process.start_miniapp(base),
            "tunnel": lambda: tunnel.start_cloudflared(8765, base),
            "broker": lambda: broker_process.start_broker(base),
        }
        for nome, iniciar in inicios.items():
            with self.subTest(nome):
                flags = self._flags_do_popen(iniciar)
                self.assertFalse(flags & DETACHED_PROCESS, nome)
                self.assertTrue(flags & no_window.CREATE_NO_WINDOW, nome)

    def test_claude_agents_sem_janela(self):
        from suite_core import session_registry
        visto = {}

        def run(argv, **kw):
            visto.update(kw)
            return subprocess.CompletedProcess(argv, 0, "[]", "")

        session_registry._agents_cache["items"] = None
        with mock.patch.object(session_registry, "_claude_binary", return_value="claude"):
            session_registry._from_agents_cli(run=run)
        self.assertTrue(visto["creationflags"] & no_window.CREATE_NO_WINDOW)

    def test_revisor_headless_sem_janela(self):
        from plan_review import reviewers
        with mock.patch("subprocess.run") as run:
            run.return_value.stdout, run.return_value.returncode = b"", 0
            reviewers._run_subprocess(["claude", "-p"], b"", 1.0)
        self.assertTrue(run.call_args.kwargs["creationflags"] & no_window.CREATE_NO_WINDOW)


if __name__ == "__main__":
    unittest.main()
