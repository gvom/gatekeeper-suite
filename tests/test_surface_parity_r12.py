"""Coesão entre terminal, chat, bot e Mini App (GATE-20261223-03)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "gatekeeper"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import gatekeeper as gk  # noqa: E402
import suite_cli  # noqa: E402
from governor import config_trigger, sessions_ui  # noqa: E402
from suite_core import guard_policy, live_mirror, session_auto, session_registry  # noqa: E402
from suite_core import session_commands as sc  # noqa: E402
import surface_matrix as sm  # noqa: E402
from suite_core.miniapp import session_pause  # noqa: E402

A, B = "aaaaaaaa-0000-4000-8000-000000000001", "bbbbbbbb-0000-4000-8000-000000000002"


class MatrizTests(unittest.TestCase):
    def test_toda_rota_da_mini_app_esta_na_matriz(self):
        fontes = "\n".join(p.read_text("utf-8") for p in (ROOT / "suite_core/miniapp").glob("*.py"))
        nomes = dict(re.findall(r'^(ROUTE_\w+) = ROUTE_PREFIX \+ "([^"]+)"', fontes, re.M))
        usadas = {nomes.get(n, "") or n for n in re.findall(r'add_(?:prefix_)?route\("\w+", (ROUTE_(?!PREFIX)\w+)', fontes)}
        usadas |= set(re.findall(r'add_(?:prefix_)?route\("\w+", ROUTE_PREFIX \+ "([^"]+)"', fontes))
        self.assertGreater(len(usadas), 25)
        self.assertEqual(usadas ^ sm.used("app"), set())

    def test_todo_comando_esta_na_matriz(self):
        verbos = next(a for a in suite_cli.build_parser()._actions if getattr(a, "choices", None) and a.dest == "command")
        self.assertEqual(set(verbos.choices) ^ (sm.used("cli") - {"--help"}), set())
        self.assertEqual({n for n, _d in config_trigger.BOT_COMMANDS} ^ (sm.used("bot") - {"botões do pedido"}), set())
        chat = re.search(r"gk\(\?:\\s\+\(([^)]*)\)", gk._PROMPT_CMD_RE.pattern).group(1)
        self.assertEqual(set(chat.split("|")) - {r"\?", "--help"}, sm.used("chat"))

    def test_superficie_ausente_tem_motivo(self):
        for f in sm.FEATURES:
            if not all(getattr(f, s) for s in sm.SURFACES):
                self.assertTrue(f.why, f.name)


class ComandosTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sup-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        vivas = [SimpleNamespace(session_id=s, cwd=str(self.tmp / n), name=n, status="idle") for s, n in ((A, "api"), (B, "web"))]
        for p in (mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "GATEKEEPER_UI_LANGUAGE": "pt"}),
                  mock.patch.object(gk, "_UI_LANG", None),  # guarda o idioma lido por um teste anterior
                  mock.patch.object(session_registry, "live_sessions", lambda **_k: vivas),
                  mock.patch.object(session_registry, "find", lambda s, **_k: next((v for v in vivas if v.session_id == s), None))):
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "gatekeeper_secret.key").write_text("e" * 64, encoding="utf-8")
        self.enviados = []

    def cli(self, *args):
        fora, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(fora), contextlib.redirect_stderr(erro):
            codigo = suite_cli.main(list(args))
        return codigo, fora.getvalue() + erro.getvalue()

    def test_terminal_pausa_retoma_e_troca_o_modo(self):
        self.assertEqual(self.cli("sessions", "pause", "aaaa")[0], 0)
        self.assertTrue(session_pause.is_paused(A))
        self.assertFalse(session_pause.is_paused(B))
        self.assertIn("paused", self.cli("sessions")[1])
        self.cli("sessions", "resume", "aaaa")
        self.assertFalse(session_pause.is_paused(A))
        self.cli("sessions", "mode", "total", "bbbb")
        self.assertEqual((session_auto.is_enabled(B), session_auto.floor_for(B)), (True, "open"))
        self.cli("sessions", "mode", "manual", "bbbb")
        self.assertFalse(session_auto.is_enabled(B))
        self.cli("sessions", "live", "on", "bbbb")
        self.assertEqual((live_mirror.session_enabled(B), live_mirror.session_enabled(A)), (True, False))

    def test_id_ambiguo_ou_desconhecido_nao_age(self):
        for alvo in ("", "zzzz"):
            codigo, texto = self.cli("sessions", "pause", alvo)
            self.assertEqual(codigo, 1, texto)
        self.assertFalse(session_pause.is_paused(A) or session_pause.is_paused(B))

    def test_terminal_vincula_e_define_papeis(self):
        self.assertEqual(self.cli("link", "add", "aaaa", "bbbb")[0], 0)
        lid = sc.links()[0]["id"]
        codigo, texto = self.cli("link", "roles", lid, "backend", "frontend", "--goal", "tela nova")
        self.assertEqual(codigo, 0, texto)
        self.assertIn("aaaaaaaa (backend) <-> bbbbbbbb (frontend)  goal: tela nova", self.cli("link")[1])
        self.assertEqual(self.cli("link", "roles", lid, "backend", "planner")[0], 1)
        self.assertEqual(self.cli("link", "remove", lid)[0], 0)
        self.assertEqual(sc.links(), [])

    def test_agente_so_consulta_pelo_terminal(self):
        for args, le in ((["sessions", "list"], True), (["sessions"], True), (["link", "list"], True),
                         (["sessions", "resume", "aaaa"], False), (["sessions", "mode", "total"], False),
                         (["link", "roles", "l1", "free", "free"], False), (["link", "accept", "x"], False)):
            self.assertEqual(guard_policy._cli_reads("suite_cli.py", args), le, args)
        for modulo in ("session_commands", "link_roles", "link_state", "sessions_ui", "miniapp.routes_sessions"):
            self.assertTrue(guard_policy._STATE_MODULES.search(f"from suite_core import {modulo}"), modulo)

    # ── bot ──
    def api(self, metodo, corpo, _prazo):
        self.enviados.append((metodo, corpo))
        return {"ok": True}

    def clique(self, dado, quem="7"):
        return sessions_ui.answer_callback({"id": "c", "data": dado, "from": {"id": quem}, "message": {"message_id": 3}},
                                           "7", self.api)

    def test_bot_pausa_troca_modo_e_so_obedece_o_dono(self):
        with mock.patch.object(config_trigger, "_authorized_chat", return_value="7"):
            self.assertTrue(config_trigger._handle({"message": {"text": "/sessions", "from": {"id": 7}}}, self.api))
            self.assertFalse(config_trigger._handle({"message": {"text": "/sessions", "from": {"id": 8}}}, self.api))
        dados = [b["callback_data"] for l in self.enviados[0][1]["reply_markup"]["inline_keyboard"] for b in l]
        self.assertTrue(all(len(d.encode()) <= 64 for d in dados))
        self.assertFalse(self.clique("g:p:" + A, quem="8"))
        self.assertFalse(session_pause.is_paused(A))
        self.clique("g:p:" + A)
        self.assertTrue(session_pause.is_paused(A))
        self.clique("g:m:" + B)
        opcoes = [b["callback_data"] for l in self.enviados[-1][1]["reply_markup"]["inline_keyboard"] for b in l]
        self.assertTrue(all(len(d.encode()) <= 64 for d in opcoes))
        self.clique(opcoes[1])
        self.assertEqual(session_auto.floor_for(B), "balanced")
        self.clique("g:p:sessao-que-fechou")
        self.assertIn("não encontrada", self.enviados[-2][1]["text"])

    def test_live_so_nesta_sessao(self):
        live_mirror.set_session(B, True)
        r = gk._handle_prompt_command({"prompt": "gk live on --aqui", "session_id": A})
        self.assertIn("só nesta sessão", r)
        self.assertEqual((live_mirror.session_enabled(A), live_mirror.session_enabled(B), live_mirror.default_enabled()),
                         (True, True, False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
