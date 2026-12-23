"""Aviso "terminal esperando voce" so quando sobra pergunta para o dono (GATE-20261223-11)."""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "gatekeeper")):
    if p not in sys.path:
        sys.path.insert(0, p)

import gatekeeper as gk  # noqa: E402
from suite_core import permission_watch as watch  # noqa: E402

AVISO = {"hook_event_name": "Notification", "session_id": "s1", "cwd": "/x/projeto",
         "notification_type": "permission_prompt", "message": "Claude needs your permission to use Bash"}
PEDIDO = {"hook_event_name": "PermissionRequest", "session_id": "s1", "cwd": str(ROOT), "tool_name": "Bash",
          "tool_input": {"command": "ls"}}


class AvisoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="aviso-r12-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.enviados = []
        for alvo, valor in (("REMOTE_ENABLED", True), ("REMOTE_TOKEN", "t"), ("REMOTE_CHAT_ID", "1"),
                            ("TERMINAL_WAIT_FILE", os.path.join(self.tmp, "tw.json")),
                            ("_session_has_pending_remote", lambda _s: False),
                            ("_t", lambda k, **f: gk._FALLBACK_PT[k].format(**f)),
                            ("_tg_api", lambda _m, p, *_a, **_k: self.enviados.append(p["text"]) or {"ok": True})):
            p = mock.patch.object(gk, alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp})
        env.start()
        self.addCleanup(env.stop)

    def avisa(self, **kw):
        gk._notify_terminal_waiting({**AVISO, **kw})
        return len(self.enviados)

    def test_hook_decidindo_ou_que_acabou_de_decidir_cala(self):
        call = watch.begin("s1", "Bash")
        self.assertEqual(self.avisa(), 0)
        self.assertFalse(watch.finish(call, True), "resolvido sozinho: nada a dizer")
        self.assertEqual(self.avisa(), 0)

    def test_aviso_calado_sai_quando_sobra_pergunta(self):
        call = watch.begin("s1", "Bash")
        self.avisa()
        self.assertTrue(watch.finish(call, False))
        self.assertEqual(self.avisa(), 1)

    def test_sem_registro_hook_morto_ou_decisao_antiga_avisa(self):
        self.assertEqual(self.avisa(), 1)
        call = watch.begin("s2", "Bash")
        with mock.patch.object(watch, "pid_alive", return_value=False):
            self.assertEqual(self.avisa(session_id="s2"), 2)
        watch.finish(call, True)
        with mock.patch.object(watch.time, "time", return_value=__import__("time").time() + 60):
            self.assertFalse(watch.should_silence("s2"))

    def test_uma_sessao_nao_cala_a_outra(self):
        watch.begin("s1", "Bash")
        self.assertEqual(self.avisa(session_id="s2"), 1)

    def test_pergunta_que_sobrou_vence_outra_resolvida(self):
        a, b = watch.begin("s1", "Bash"), watch.begin("s1", "Edit")
        watch.finish(a, True)
        watch.finish(b, False)
        self.assertEqual(self.avisa(), 1)

    def test_texto_sem_o_ingles_do_claude_code(self):
        self.avisa()
        self.avisa(message="Claude needs your permission", session_id="s3")
        self.assertIn("liberar ou negar Bash", self.enviados[0])
        self.assertNotIn("Claude needs", " ".join(self.enviados))

    def _hook(self, evento, decisao):
        entrada = mock.Mock(buffer=io.BytesIO(json.dumps(evento).encode("utf-8")))
        saida = io.StringIO()

        def decide(_ev):
            self.avisa(session_id=evento["session_id"])  # o aviso do Claude Code chega com o hook ainda pensando
            return decisao, "x"
        with mock.patch.object(sys, "stdin", entrada), mock.patch.object(sys, "argv", ["gatekeeper.py"]), \
                mock.patch.object(gk, "make_decision", decide), mock.patch.object(gk, "cache_get", return_value=None), \
                mock.patch.object(gk, "_is_autonomous", return_value=False), \
                mock.patch.object(gk, "remote_ask", return_value=None, create=True), redirect_stdout(saida):
            with self.assertRaises(SystemExit):
                gk.main()
        return saida.getvalue()

    def test_fluxo_inteiro(self):
        self._hook(PEDIDO, "deny")
        self.assertEqual(self.enviados, [], "negado pelo hook: o dono nao tem o que responder")
        self._hook({**PEDIDO, "session_id": "s9"}, "ask")
        self.assertEqual(len([t for t in self.enviados if "o terminal espera" in t]), 1, self.enviados)

    def test_plano_parado_continua_avisando(self):
        gk._open_permission_call({**PEDIDO, "tool_name": "ExitPlanMode"})
        self.assertIsNone(gk._PERMISSION_CALL["call"])
        self.assertEqual(self.avisa(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
