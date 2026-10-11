"""Live por sessão (Rodada 10, Fase 5).

Baseline: o live só existia no chat, com um flag global em `live/enabled.json`. Esse arquivo era
apagado pelo `_prune_states` depois de 24h. A Mini App não tinha tela de live.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import live_mirror  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)


def registra_viva(base: Path, sid: str) -> None:
    pasta = base / "sessions"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{sid}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": sid, "cwd": "C:\\p", "kind": "interactive",
        "entrypoint": "cli", "status": "busy", "startedAt": 1, "name": "nome-" + sid}),
        encoding="utf-8")


def transcript(base: Path, sid: str, texto: str) -> None:
    pasta = base / "projects" / "proj"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{sid}.jsonl").write_text(json.dumps({
        "type": "assistant", "message": {"content": [
            {"type": "text", "text": texto},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}) + "\n",
        encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="live-sess-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        os.environ.pop("GATEKEEPER_LIVE", None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp, ignore_errors=True)


class FlagTests(_Base):
    def test_override_de_uma_sessao_nao_afeta_outra(self):
        live_mirror.set_default(False)
        live_mirror.set_session("a", True)
        self.assertTrue(live_mirror.session_enabled("a"))
        self.assertFalse(live_mirror.session_enabled("b"))

    def test_default_vale_para_sessao_aberta_depois(self):
        # Preserva o "gk live on" de hoje: liga inclusive o que abrir depois.
        live_mirror.set_default(True)
        self.assertTrue(live_mirror.session_enabled("aberta-depois"))

    def test_default_limpa_as_escolhas_por_sessao(self):
        live_mirror.set_session("a", True)
        live_mirror.set_default(False)
        self.assertFalse(live_mirror.session_enabled("a"))

    def test_override_vence_env(self):
        os.environ["GATEKEEPER_LIVE"] = "false"
        live_mirror.set_session("a", True)
        self.assertTrue(live_mirror.session_enabled("a"))
        self.assertFalse(live_mirror.session_enabled("b"))

    def test_flag_sobrevive_ao_prune(self):
        # Baseline: enabled.json ficava dentro de live/ e o prune o apagava (>24h).
        live_mirror.set_session("a", True)
        os.makedirs(live_mirror.live_dir(), exist_ok=True)
        antigo = time.time() - 3 * 24 * 3600
        os.utime(live_mirror.flags_path(), (antigo, antigo))
        live_mirror._prune_states(time.time())
        self.assertTrue(live_mirror.session_enabled("a"))

    def test_formato_antigo_vira_default(self):
        os.makedirs(live_mirror.live_dir(), exist_ok=True)
        with open(os.path.join(live_mirror.live_dir(), "enabled.json"), "w", encoding="utf-8") as f:
            json.dump({"enabled": True}, f)
        self.assertTrue(live_mirror.session_enabled("qualquer"))


class RouteTests(_Base):
    def test_live_da_sessao_pedida_so(self):
        registra_viva(self.tmp, "a")
        registra_viva(self.tmp, "b")
        transcript(self.tmp, "a", "texto da A")
        transcript(self.tmp, "b", "texto da B")
        live_mirror.set_session("a", True)
        st, corpo = routes_sessions.live_get(VERIFIED, {}, "a")
        self.assertEqual(st, 200, corpo)
        self.assertIn("texto da A", corpo["text"])
        self.assertNotIn("texto da B", corpo["text"])
        self.assertIn("● Bash(ls)", corpo["text"])
        self.assertEqual(corpo["name"], "nome-a")

    def test_live_desligado_409(self):
        registra_viva(self.tmp, "a")
        live_mirror.set_default(False)
        self.assertEqual(routes_sessions.live_get(VERIFIED, {}, "a")[0], 409)

    def test_texto_sai_redigido(self):
        registra_viva(self.tmp, "a")
        transcript(self.tmp, "a", "token sk-ant-api03-" + "x" * 40)
        live_mirror.set_session("a", True)
        _st, corpo = routes_sessions.live_get(VERIFIED, {}, "a")
        self.assertNotIn("x" * 40, corpo["text"])

    def test_toggle(self):
        registra_viva(self.tmp, "a")
        st, corpo = routes_sessions.live_toggle(VERIFIED, {"enabled": True}, "a")
        self.assertEqual((st, corpo["live"]), (200, True))
        self.assertEqual(routes_sessions.live_toggle(VERIFIED, {"enabled": "x"}, "a")[0], 400)
        self.assertEqual(routes_sessions.live_toggle(VERIFIED, {"enabled": True}, "morta")[0], 404)


if __name__ == "__main__":
    unittest.main()
