"""Play: prompt do dono para uma sessão ociosa (Rodada 10, Fase 6).

Baseline: não existia indicador de executando/parado nem forma de mandar o próximo prompt pela
Mini App. A rota `sessions-prompt` não existia.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from suite_core import session_inbox  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)
CHAVE = "f" * 64


def registra_viva(base: Path, sid: str, status: str = "idle") -> None:
    pasta = base / "sessions"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{sid}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": sid, "cwd": "C:\\p", "kind": "interactive",
        "entrypoint": "cli", "status": status, "startedAt": 1}), encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="play-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        (self.tmp / "gatekeeper_secret.key").write_text(CHAVE, encoding="utf-8")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def entradas(self, sid):
        pasta = session_inbox.inbox_dir(sid)
        return [json.loads(p.read_text(encoding="utf-8")) for p in pasta.glob("*.json")] if pasta.exists() else []


class RotaTests(_Base):
    def test_sessao_ociosa_recebe_entrada_assinada(self):
        registra_viva(self.tmp, "s1", "idle")
        st, corpo = routes_sessions.sessions_prompt(VERIFIED, {"text": "continue"}, "s1")
        self.assertEqual((st, corpo["ok"], corpo["queued"]), (200, True, True))
        [entrada] = self.entradas("s1")
        self.assertEqual((entrada["kind"], entrada["text"], entrada["sid"]), ("play", "continue", "s1"))
        self.assertEqual(entrada["mac"], session_inbox.sign(CHAVE, entrada))

    def test_sessao_trabalhando_recebe_e_fechada_404(self):
        registra_viva(self.tmp, "ocupada", "busy")
        self.assertEqual(routes_sessions.sessions_prompt(VERIFIED, {"text": "x"}, "ocupada")[0], 200)
        self.assertEqual(routes_sessions.sessions_prompt(VERIFIED, {"text": "x"}, "fechada")[0], 404)
        self.assertEqual([e["text"] for e in self.entradas("ocupada")], ["x"])

    def test_texto_invalido(self):
        registra_viva(self.tmp, "s1")
        for corpo in ({}, {"text": ""}, {"text": "\x00\x01"}, {"text": "x" * 5000}, {"text": 3}):
            self.assertEqual(routes_sessions.sessions_prompt(VERIFIED, corpo, "s1")[0], 400, corpo)

    def test_controles_removidos(self):
        registra_viva(self.tmp, "s1")
        routes_sessions.sessions_prompt(VERIFIED, {"text": "con\x1btinue\nagora"}, "s1")
        self.assertEqual(self.entradas("s1")[0]["text"], "continue\nagora")

    def test_sem_chave_nao_grava(self):
        (self.tmp / "gatekeeper_secret.key").unlink()
        registra_viva(self.tmp, "s1")
        st, corpo = routes_sessions.sessions_prompt(VERIFIED, {"text": "continue"}, "s1")
        self.assertEqual((st, corpo["code"]), (503, "no_key"))

    def test_auditoria_sem_o_texto(self):
        registra_viva(self.tmp, "s1")
        with mock.patch("suite_core.telemetry.record_event") as rec:
            routes_sessions.sessions_prompt(VERIFIED, {"text": "segredo do dono"}, "s1")
        dados = rec.call_args[0][1]
        self.assertNotIn("segredo do dono", json.dumps(dados))
        self.assertEqual(dados["origin"], "miniapp-dono")


@unittest.skipUnless(shutil.which("node"), "node ausente")
class ContratoComOModTests(_Base):
    """O que o Python assina, o mod aceita; e os dois acham o mesmo diretório."""

    def _node(self, script: str) -> str:
        mod = (RAIZ / "mods" / "gatekeeper-session" / "hooks" / "register.mjs").as_uri()
        codigo = f"import * as m from '{mod}';\n{script}"
        saida = subprocess.run(["node", "--input-type=module", "-e", codigo], capture_output=True,
                               text=True, timeout=60, env=dict(os.environ))
        self.assertEqual(saida.returncode, 0, saida.stderr)
        return saida.stdout.strip()

    def test_mod_aceita_entrada_assinada_pelo_python(self):
        session_inbox.post("s1", "play", "continue", clock=lambda: 1_000_000.0)
        [entrada] = self.entradas("s1")
        bruto = json.dumps(json.dumps(entrada))
        saida = self._node(
            f"const r = await m.verifyEntry({bruto}, {{keyText: '{CHAVE}', sessionId: 's1', "
            f"now: {entrada['ts']}, consumed: {{}}}}); console.log(r ? r.text : 'NULL')")
        self.assertEqual(saida, "continue")

    def test_mesmo_diretorio_de_inbox(self):
        saida = self._node(
            "console.log(m.inboxDir(m.configDir(process.env), 's1'))")
        esperado = session_inbox.inbox_dir("s1")
        self.assertEqual(Path(saida).resolve(), esperado.resolve())


if __name__ == "__main__":
    unittest.main()
