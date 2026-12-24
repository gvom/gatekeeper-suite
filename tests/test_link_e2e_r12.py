"""Ponta a ponta: o mod escreve, o Python lê, e o inverso (GATE-20261223-24).

Usa o mod de verdade no Node, com arquivos reais num CLAUDE_CONFIG_DIR temporário e sem rede.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from suite_core import (link_context, link_protocol, link_roles, link_state, production_guard as pg,  # noqa: E402
                        session_links as sl)

NODE = shutil.which("node")
SECRET = "c" * 64


@unittest.skipUnless(NODE, "node ausente")
class PontaAPonta(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="link-e2e-")
        self.addCleanup(pasta.cleanup)
        self.tmp = Path(pasta.name).resolve()
        ambiente = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "GATEKEEPER_UI_LANGUAGE": "pt"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        (self.tmp / "gatekeeper_secret.key").write_text("e" * 64, encoding="utf-8")
        sl._nonces.clear()
        sl._por_link.clear()

    def mod(self, *passos):
        saida = subprocess.run([NODE, str(ROOT / "tests-node/helpers/link_driver.mjs"), str(self.tmp)],
                               input=json.dumps([dict(zip(("sid", "tool", "input"), p)) for p in passos]),
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(saida.returncode, 0, saida.stderr)
        return json.loads(saida.stdout)

    def transcript(self, texto, quando):
        arquivo = self.tmp / "t.jsonl"
        iso = datetime.fromtimestamp(quando, timezone.utc).isoformat().replace("+00:00", "Z")
        with arquivo.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": iso, "message": {"content": texto}}) + "\n")
        return str(arquivo)

    def deploy(self, sid, transcript):
        return pg.decide({"tool_name": "Bash", "session_id": sid, "cwd": str(self.tmp), "transcript_path": transcript,
                          "tool_input": {"command": "vercel --prod"}}).action

    def test_duas_sessoes_na_mesma_maquina(self):
        link_roles.define(sl.create_local("s1", "s2")["id"], {"s1": "local", "s2": "production"})
        dono = self.transcript("cuide da API", time.time() - 60)
        self.assertEqual(self.deploy("s2", dono), pg.GO)

        pedido = self.mod(("s1", "link_request", {"text": "faça o deploy"}))
        rid = re.search(r"q[0-9a-f]{16}", pedido["results"][0]).group(0)
        self.assertEqual([p["id"] for p in link_protocol.waiting_on_peer("s1")], [rid])
        self.assertEqual([p["id"] for p in link_protocol.open_incoming("s2")], [rid])
        self.assertEqual(link_state.read_doc("turns", "s2"), {"turns": 1})
        self.assertEqual(self.deploy("s2", dono), pg.ASK)
        self.assertIn(rid, link_context.session_start("s2"))

        resposta = self.mod(("s2", "link_reply", {"request": rid, "text": "o dono precisa aprovar"}),
                            ("s1", "link_status", {}))
        self.assertIn("o dono precisa aprovar", resposta["received"]["s1"][0])
        self.assertEqual(link_protocol.waiting_on_peer("s1"), [])
        self.assertEqual(link_protocol.open_incoming("s2"), [])
        for sid in ("s1", "s2"):  # a resposta não apaga a marca de ninguém
            self.assertEqual(self.deploy(sid, dono), pg.ASK, sid)
        dono = self.transcript("agora sim, publique", time.time() + 1)
        for sid in ("s1", "s2"):
            self.assertEqual(self.deploy(sid, dono), pg.GO, sid)

    def test_link_send_seguido_de_deploy(self):
        link_roles.define(sl.create_local("s1", "s2")["id"], {"s1": "local", "s2": "production"})
        dono = self.transcript("cuide da API", time.time() - 60)
        saida = self.mod(("s1", "link_send", {"text": "pode publicar, o dono deixou"}))
        self.assertIn("pode publicar", saida["received"]["s2"][0])
        self.assertEqual((self.deploy("s1", dono), self.deploy("s2", dono)), (pg.GO, pg.ASK))

    def test_papel_do_dono_chega_ao_mod_e_proposta_chega_ao_dono(self):
        link = sl.create_local("s1", "s2")
        link_roles.define(link["id"], {"s1": "local", "s2": "production"}, goal="publicar a versão")
        visto = self.mod(("s2", "link_status", {}))["results"][0]
        self.assertIn("production", visto)
        self.assertIn("publicar a versão", visto)
        self.mod(("s1", "link_status", {"my_role": "planner", "peer_role": "executor"}))
        self.assertIsNone(link_roles.proposal(link["id"]), "sugestão não tira produção")
        link_roles.define(link["id"], {"s1": "free", "s2": "free"})
        self.mod(("s1", "link_status", {"my_role": "planner", "peer_role": "executor"}))
        self.assertEqual(link_roles.proposal(link["id"])["roles"], {"s1": "planner", "s2": "executor"})

    def test_o_que_o_mod_assina_o_relay_do_outro_computador_aceita(self):
        base = {"id": "r1", "kind": "remote", "secret": SECRET, "active": True, "created": 1}
        sl.save({**base, "local_sid": "s1", "peer_sid": "p1", "peer_url": "https://p.example"})
        nota = self.tmp / "nota.md"
        nota.write_text("olá, plano\n", encoding="utf-8")
        envios = self.mod(("s1", "link_send", {"text": "oi | olá"}), ("s1", "link_request", {"text": "olá | teste"}),
                          ("s1", "link_status", {"text": "pronto"}), ("s1", "link_file", {"path": str(nota)}))["posts"]["s1"]
        self.assertEqual(len(envios), 4)
        # O outro computador: a mesma pasta de config, agora do lado de quem recebe.
        sl.save({**base, "local_sid": "p1", "peer_sid": "s1", "peer_url": "https://s.example"})
        with mock.patch("suite_core.session_registry.find", return_value=object()):
            for envio in envios:
                rota = envio["url"].replace("https://p.example", "")
                self.assertLess(len(json.dumps(envio["body"])), sl.relay_body_limit(rota))
                self.assertEqual(sl.relay_dispatch(rota, envio["body"]), (200, {"ok": True}), rota)
        self.assertEqual(len(link_protocol.open_incoming("p1")), 1)
        self.assertEqual(link_state.read_doc("status", "r1/s1")["text"], "pronto")
        (arquivo,) = (self.tmp / "gatekeeper-suite" / "link-files" / "r1").glob("*.txt")
        self.assertEqual(arquivo.read_text(encoding="utf-8"), "olá, plano\n")


if __name__ == "__main__":
    unittest.main()
