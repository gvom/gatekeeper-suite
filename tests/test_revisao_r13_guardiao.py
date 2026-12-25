"""Revisão geral: pedido remoto, resolvedor, respostas guardadas e piso (GATE-20261224-01)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "gatekeeper"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import gatekeeper as gk  # noqa: E402

EVENTO = {"tool_name": "Bash", "session_id": "s1", "cwd": str(ROOT),
          "tool_input": {"command": "ls", "timeout": 5000, "description": "lista"}}
PERGUNTA = [{"question": "Qual?", "header": "h", "options": [{"label": "a"}]}]


class GuardiaoTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="guardiao-")
        self.addCleanup(pasta.cleanup)
        self.tmp = Path(pasta.name)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": pasta.name})
        env.start()
        self.addCleanup(env.stop)

    def troca(self, **valores):
        for nome, valor in valores.items():
            p = mock.patch.object(gk, nome, valor)
            p.start()
            self.addCleanup(p.stop)

    def test_pedido_que_nao_foi_registrado_nao_e_enviado(self):
        metodos = []

        def api(metodo, *_a, **_k):
            metodos.append(metodo)
            return {"ok": True, "result": []}
        self.troca(REMOTE_TOKEN="fake", REMOTE_CHAT_ID="1", REMOTE_TIMEOUT=5, _tg_api=api,
                   REMOTE_ASK_FILE=str(self.tmp / "asks.json"), _remote_ask_open=lambda *a, **k: False)
        decisao, _ = gk._remote_ask_legacy(EVENTO, "Bash", EVENTO["tool_input"], "high", "motivo", "k")
        self.assertEqual(decisao, "ask")
        self.assertNotIn("sendMessage", metodos)

    def test_pedido_guarda_a_sessao(self):
        arquivo = self.tmp / "asks.json"
        self.troca(REMOTE_ASK_FILE=str(arquivo))
        self.assertTrue(gk._remote_ask_open("k", "n1", "texto", "s1"))
        self.assertEqual(json.loads(arquivo.read_text(encoding="utf-8"))["asks"]["n1"]["session_id"], "s1")

    def test_reescrita_mantem_os_outros_campos(self):
        veredito = {"verdict": "rewrite", "tool": "same", "command": "ls -la", "reason": "r", "alternative": ""}
        self.troca(_resolver_llm_call=lambda *a, **k: veredito, _auto_floor=lambda *a, **k: "balanced",
                   _floor_hard_stop=lambda *a, **k: "", _risk_tier=lambda *a, **k: "high")
        decisao, _, entrada = gk._autonomous_resolve(EVENTO, "ask", "motivo")
        self.assertEqual(decisao, "allow")
        self.assertEqual(entrada, {"command": "ls -la", "timeout": 5000, "description": "lista"})

    def test_texto_invalido_nao_derruba_a_chave(self):
        self.assertEqual(len(gk.make_cache_key({**EVENTO, "tool_input": {"command": "echo \ud800"}})), 64)

    def test_respostas_de_duas_sessoes_ficam(self):
        self.troca(QUESTION_ANSWERS_FILE=str(self.tmp / "respostas.json"))
        for sessao in ("s1", "s2"):
            gk._question_record(sessao, PERGUNTA, gk.QUESTION_OUTCOME_ANSWERED, updated_input={"de": sessao})
        gk._question_mark_used("s1", PERGUNTA)
        self.assertTrue(gk._question_lookup("s1", PERGUNTA)["used_by_pr"])
        self.assertEqual(gk._question_lookup("s2", PERGUNTA)["updated_input"], {"de": "s2"})

    def test_piso_que_nao_gravou_nao_diz_ok(self):
        self.troca(SESSION_FILE=str(self.tmp / "sessao.json"), _session_auto_write=lambda *a, **k: False,
                   _save_session_full=lambda *a, **k: None)
        with mock.patch.dict(os.environ, {"GATEKEEPER_AUTO_FLOOR": "balanced"}):
            self.assertNotIn("[OK]", gk._apply_floor("s1", "open"))

    def test_prompt_do_revisor_tem_arquivo_proprio_e_some(self):
        vistos = []

        def run(cmd, **_k):
            caminho = cmd[cmd.index("--system-prompt-file") + 1]
            vistos.append((caminho, os.path.exists(caminho)))
            return mock.Mock(returncode=0, stdout='{"result": "x"}', stderr="")
        self.troca(_governor_paused=lambda: False, _resolve_claude_cli=lambda: "claude")
        with mock.patch("subprocess.run", side_effect=run):
            for _ in range(2):
                gk._claude_headless_raw("u", "s", 5, raw_text=True)
        self.assertNotEqual(vistos[0][0], vistos[1][0])
        self.assertTrue(all(existia for _, existia in vistos))
        self.assertFalse(any(os.path.exists(c) for c, _ in vistos))


    def test_heredoc_sem_aspas_so_vale_sem_expansao(self):
        from suite_core import content_analysis as ca
        def cobre(corpo):
            comando = f"python - <<PY\n{corpo}\nPY\n"
            return ca.covers_command(comando, ca.extract_units(comando))
        self.assertTrue(cobre("x = 1"))
        self.assertFalse(cobre("x = '$(whoami)'"))
        self.assertFalse(cobre("x = `id`"))


if __name__ == "__main__":
    unittest.main()
