"""GATE-20261222-02: depois de um reboot o pid gravado pode ser de outro programa.

Em 22/12 o pid do broker (5816) virou do `UsageMonitorForClaude.exe`: a suite o dava como vivo e
nunca subia outro broker. Nos pontos que encerram por pid, o alvo seria o programa errado.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governor import monitor as mon  # noqa: E402
from suite_core.locks import pid_reused  # noqa: E402
from suite_core.miniapp import api_process as ap, tunnel as tn  # noqa: E402
from suite_core.miniapp.api_server import PORT_FILE as API_PORT_FILE  # noqa: E402
from suite_core.remote import broker_process as bp  # noqa: E402
from suite_core.remote.broker_client import BrokerUnavailable, _metadata  # noqa: E402


@unittest.skipUnless(os.name == "nt", "instante de criacao do processo so e lido no Windows")
class PidReuseTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="gk-pid-"))

    def _anuncio(self, nome, conteudo, *, antigo=True):
        """Arquivo com o pid deste processo (vivo); `antigo` = gravado antes de ele nascer."""
        caminho = self.base / nome
        caminho.write_text(conteudo if isinstance(conteudo, str) else json.dumps(conteudo), encoding="utf-8")
        if antigo:
            os.utime(caminho, (1_000_000_000, 1_000_000_000))
        return caminho

    def test_arquivo_mais_velho_que_o_processo_e_pid_reaproveitado(self):
        self.assertTrue(pid_reused(os.getpid(), self._anuncio("a", "x")))
        self.assertFalse(pid_reused(os.getpid(), self._anuncio("b", "x", antigo=False)))

    def test_na_duvida_nao_e_reaproveitado(self):
        self.assertFalse(pid_reused(os.getpid(), self.base / "nao-existe"))
        self.assertFalse(pid_reused(999_999_996, self._anuncio("a", "x")))

    def test_broker_sobe_em_vez_de_esperar_o_programa_errado(self):
        self._anuncio(bp.PORT_FILE, {"port": 1, "pid": os.getpid(), "protocol_version": 1})
        subidas = []
        cliente = mock.Mock(health=lambda: bool(subidas))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base)}):
            r = bp.ensure_broker(self.base, client=cliente, starter=lambda: (subidas.append(1), 4321)[1])
        self.assertTrue(r["ok"], r)
        self.assertEqual(subidas, [1])
        self._anuncio(bp.PORT_FILE, {"port": 1, "pid": os.getpid(), "protocol_version": 1})
        with self.assertRaises(BrokerUnavailable):
            _metadata(self.base)

    def test_parar_a_api_nao_mata_o_programa_errado(self):
        self._anuncio(API_PORT_FILE, {"port": 1, "pid": os.getpid(), "protocol_version": 1})
        with mock.patch.object(ap.subprocess, "run") as run:
            self.assertTrue(ap.stop_miniapp(self.base))
        run.assert_not_called()

    def test_tunel_sobe_sem_matar_o_programa_errado(self):
        self._anuncio(tn.TUNNEL_FILE, {"pid": os.getpid(), "url": "https://x.trycloudflare.com", "ts": 1.0})
        with mock.patch.object(tn, "_effective", lambda k, **_: (
                "cloudflared" if k == "GATEKEEPER_MINIAPP_TUNNEL" else "", "default")):
            r = tn.ensure_tunnel(self.base, port=1, starter=lambda: 7777, prober=lambda url: False,
                                 killer=lambda pid: self.fail("mataria outro programa"))
        self.assertEqual(r["code"], "spawned")

    def test_reiniciar_o_governor_nao_mata_o_programa_errado(self):
        outro = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            trava = self._anuncio("monitor.lock", str(outro.pid))
            self.assertFalse(mon.SingleInstanceLock(str(trava)).is_another_instance_running())
            with mock.patch.object(mon, "load_config", return_value=mock.Mock(lock_file_path=str(trava))), \
                 mock.patch.object(mon.subprocess, "run") as run:
                self.assertIsNone(mon.stop_running_monitor(timeout=0.1))
            run.assert_not_called()
        finally:
            outro.kill()
            outro.wait()


if __name__ == "__main__":
    unittest.main()
