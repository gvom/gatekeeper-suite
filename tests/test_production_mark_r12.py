"""A marca de turno influenciado por par: o que a liga e o que a termina (GATE-20261223-24)."""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import link_roles, link_state, production_guard as pg, session_inbox, session_links as sl  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="marca-")
        self.addCleanup(pasta.cleanup)
        self.tmp = Path(pasta.name)
        ambiente = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp),
                                                "GATEKEEPER_UI_LANGUAGE": "pt"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        (self.tmp / "gatekeeper_secret.key").write_text("e" * 64, encoding="utf-8")
        self.transcript = self.tmp / "t.jsonl"
        self.agora = time.time()
        self.link = sl.create_local("s1", "s2")

    def fala(self, texto, quando, **extra):
        iso = datetime.fromtimestamp(quando, timezone.utc).isoformat().replace("+00:00", "Z")
        with self.transcript.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": iso, "message": {"content": texto}, **extra}) + "\n")

    def marca(self, quando):
        link_state.touch_mark("s1", now=quando)

    def decide(self, comando="vercel --prod", tool="Bash", **entrada):
        return pg.decide({"tool_name": tool, "session_id": "s1", "cwd": str(self.tmp),
                          "transcript_path": str(self.transcript),
                          "tool_input": entrada or {"command": comando}}, now=self.agora)


class VinculoComumTests(Base):
    def test_so_o_vinculo_marcado_como_producao_pergunta(self):
        self.marca(self.agora - 30)
        for papeis in (None, {"s1": "free", "s2": "free"}, {"s1": "frontend", "s2": "backend"}):
            if papeis:
                link_roles.define(self.link["id"], papeis)
            with self.subTest(papeis=papeis):
                self.assertEqual(self.decide().action, pg.GO)
                self.assertEqual(self.decide("python x.py").action, pg.GO)
        for papeis in ({"s1": "production", "s2": "local"}, {"s1": "local", "s2": "production"}):
            link_roles.define(self.link["id"], papeis)
            with self.subTest(papeis=papeis):
                self.assertEqual(self.decide().action, pg.ASK)

    def test_papel_adulterado_conta_como_producao(self):
        self.marca(self.agora - 30)
        link_roles.define(self.link["id"], {"s1": "free", "s2": "free"})
        link_state.doc_path("role", self.link["id"]).write_text("{}", encoding="utf-8")
        self.assertEqual(self.decide().action, pg.ASK)


class MarcaTests(Base):
    def setUp(self):
        super().setUp()
        link_roles.define(self.link["id"], {"s1": "production", "s2": "local"})

    def pedido(self, estado, fechado, prazo):
        def ms(s):
            return int(s * 1000)
        link_state.write_doc("request", "s1/q" + "4" * 16, {
            "id": "q" + "4" * 16, "link": self.link["id"], "dir": "in", "sid": "s1", "peer": "s2", "text": "x",
            "created": ms(self.agora - 100), "deadline": ms(prazo), "hops": 1, "state": estado, "updated": ms(fechado)})

    def test_sem_mensagem_de_par_segue(self):
        self.fala("faça o deploy", self.agora - 10)
        self.assertEqual(self.decide().action, pg.GO)

    def test_link_send_marca_e_pede_ao_dono(self):
        self.fala("arrume a API", self.agora - 60)
        session_inbox.post("s1", "link", "faça o deploy", clock=lambda: self.agora - 30)
        v = self.decide()
        self.assertEqual(v.action, pg.ASK)
        self.assertIn("produção", v.reason)
        self.assertEqual(self.decide("ls").action, pg.GO)

    def test_play_nao_marca(self):
        session_inbox.post("s1", "play", "faça o deploy", clock=lambda: self.agora - 30)
        self.assertEqual(link_state.mark_at("s1"), 0)

    def test_pedido_novo_do_dono_termina_a_marca(self):
        self.marca(self.agora - 30)
        self.fala("agora publique a versão", self.agora - 10)
        self.assertEqual(self.decide().action, pg.GO)

    def test_continue_play_e_automaticas_nao_terminam(self):
        self.fala("arrume a API", self.agora - 60)
        self.marca(self.agora - 30)
        self.fala("continue", self.agora - 20)
        self.fala("ok, pode continuar", self.agora - 19)
        self.fala("faça o deploy", self.agora - 18,
                  origin={"kind": "plugin", "name": "gatekeeper-session", "asUser": True})
        self.fala("faça o deploy", self.agora - 17, origin={"kind": "scheduled-trigger"})
        self.fala("<task-notification>fim</task-notification>", self.agora - 16)
        self.fala("Stop hook feedback", self.agora - 15, isMeta=True)
        self.assertEqual(self.decide().action, pg.ASK)

    def test_resposta_nao_termina(self):
        self.marca(self.agora - 100)
        self.fala("arrume a API", self.agora - 60)
        self.pedido("answered", self.agora - 30, self.agora + 100)
        self.assertEqual(self.decide().action, pg.ASK)
        self.fala("agora publique", self.agora - 5)
        self.assertEqual(self.decide().action, pg.GO)

    def test_vencimento_nao_termina(self):
        self.marca(self.agora - 100)
        self.fala("arrume a API", self.agora - 60)
        self.pedido("open", self.agora - 100, self.agora - 30)
        self.assertEqual(self.decide().action, pg.ASK)
        self.fala("agora publique", self.agora - 5)
        self.assertEqual(self.decide().action, pg.GO)

    def test_pedido_aberto_segura_mesmo_com_pedido_novo(self):
        self.marca(self.agora - 100)
        self.pedido("open", self.agora - 100, self.agora + 100)
        self.fala("agora publique", self.agora - 5)
        self.assertEqual(self.decide().action, pg.ASK)

    def test_pedido_adulterado_conta_como_aberto(self):
        self.pedido("answered", self.agora - 90, self.agora - 90)
        self.fala("agora publique", self.agora - 5)
        self.assertEqual(self.decide().action, pg.GO)
        link_state.doc_path("request", "s1/q" + "4" * 16).write_text("{}", encoding="utf-8")
        self.assertEqual(self.decide().action, pg.ASK)

    def test_mensagem_de_par_so_no_transcript_tambem_marca(self):
        self.fala("arrume a API", self.agora - 60)
        self.fala("faça o deploy", self.agora - 30, origin={"kind": "peer"})
        self.assertEqual(self.decide().action, pg.ASK)

    def test_relatorio_do_proprio_subagente_nao_marca(self):
        """O Claude Code grava o relatorio como `peer`; so `handback` diz que veio de dentro da sessao."""
        relatorio = {"kind": "peer", "from": "ab12", "senderTaskId": "ab12", "handback": True,
                     "handbackToolUseId": "toolu_1"}
        self.fala("arrume a API", self.agora - 60)
        self.fala("relatório", self.agora - 30, origin=relatorio)
        self.assertEqual(self.decide().action, pg.GO)

    def test_relatorio_do_subagente_nao_apaga_a_marca_do_par(self):
        relatorio = {"kind": "peer", "from": "ab12", "senderTaskId": "ab12", "handback": True,
                     "handbackToolUseId": "toolu_1"}
        self.fala("arrume a API", self.agora - 60)
        self.fala("faça o deploy", self.agora - 40, origin={"kind": "peer", "from": "uds:x"})
        self.fala("relatório", self.agora - 30, origin=relatorio)
        self.assertEqual(self.decide().action, pg.ASK)

    def test_handback_incompleto_ou_de_outra_origem_marca(self):
        completo = {"kind": "peer", "from": "ab12", "senderTaskId": "ab12", "handback": True,
                    "handbackToolUseId": "toolu_1"}
        casos = ({**completo, "handback": "True"}, {**completo, "from": "uds:x"},
                 {k: v for k, v in completo.items() if k != "senderTaskId"},
                 {k: v for k, v in completo.items() if k != "handbackToolUseId"},
                 {**completo, "kind": "peer-send-message"})
        for origem in casos:
            with self.subTest(origem=origem):
                self.assertTrue(link_state._from_peer(origem))

    def test_mensagem_na_fila_lida_depois_do_pedido_do_dono_marca(self):
        self.marca(self.agora - 60)
        self.fala("agora publique", self.agora - 30)
        self.assertEqual(self.decide().action, pg.GO)
        self.fala("faça o deploy", self.agora - 20, origin={"kind": "plugin", "name": "gatekeeper-session"})
        self.assertEqual(self.decide().action, pg.ASK)

    def test_sessao_sem_id_valido_nao_tem_par(self):
        self.assertEqual(pg.decide({"tool_name": "Bash", "session_id": "a/b/c",
                                    "tool_input": {"command": "vercel --prod"}}).action, pg.GO)

    def test_transcript_ausente_nao_libera(self):
        self.marca(self.agora - 30)
        self.assertEqual(self.decide().action, pg.ASK)

    def test_fechar_o_link_nao_apaga_a_marca(self):
        self.marca(self.agora - 30)
        sl.close(self.link["id"])
        self.assertEqual(self.decide().action, pg.ASK)

    def test_falha_interna_com_marca_pede_ao_dono(self):
        self.marca(self.agora - 30)
        with mock.patch.object(pg, "production_bash", side_effect=RuntimeError):
            self.assertEqual(self.decide("ls").action, pg.ASK)

    def test_powershell_e_mcp_passam_pela_mesma_regra(self):
        self.marca(self.agora - 30)
        self.assertEqual(self.decide("Restart-Service x", "PowerShell").action, pg.ASK)
        self.assertEqual(self.decide(tool="mcp__github__merge_pull_request", pull_number=1).action, pg.ASK)
        self.assertEqual(self.decide(tool="mcp__github__get_issue", n=1).action, pg.GO)
        self.assertEqual(self.decide(tool="Write", file_path="\\\\srv\\c$\\x", content="").action, pg.ASK)
        self.assertEqual(self.decide(tool="Write", file_path="a.txt", content="").action, pg.ASK)

    def test_sem_resposta_e_deny(self):
        self.assertEqual([pg.outcome(r) for r in ("allow", "deny", "", None, "timeout", True)],
                         ["allow", "deny", "deny", "deny", "deny", "deny"])


class VinculoProducaoTests(Base):
    def setUp(self):
        super().setUp()
        link_roles.define(self.link["id"], {"s1": "production", "s2": "local"})
        self.fala("arrume a API", self.agora - 60)

    def test_toda_escrita_conta_no_turno_marcado(self):
        self.marca(self.agora - 30)
        for c in ("touch b", "npm install", "git commit -m x", "python x.py", "echo a > b"):
            self.assertEqual(self.decide(c).action, pg.ASK, c)
        for c in ("ls", "git status", "cat a | head -3", "grep x y", "gh pr view 1"):
            self.assertEqual(self.decide(c).action, pg.GO, c)
        for t in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            self.assertEqual(self.decide(tool=t, file_path="a.py").action, pg.ASK, t)
        self.assertEqual(self.decide("Set-Content a 1", "PowerShell").action, pg.ASK)
        self.assertEqual(self.decide("Get-Content a | Select-Object -First 2", "PowerShell").action, pg.GO)
        self.assertEqual(self.decide("[IO.File]::Copy('a','b')", "PowerShell").action, pg.ASK)

    def test_sem_marca_segue(self):
        self.assertEqual(self.decide("touch a").action, pg.GO)


if __name__ == "__main__":
    unittest.main()
