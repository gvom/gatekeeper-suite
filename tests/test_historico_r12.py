"""Histórico e retomada de sessões (GATE-20261223-21)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import manifest_bootstrap, session_history as hist, session_outcome as so  # noqa: E402
from suite_core import session_registry, session_spawn  # noqa: E402
from suite_core.miniapp import routes_sessions as rs  # noqa: E402

QUEM = SimpleNamespace(user_id=1)


def sid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hist-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = self.tmp / "meu projeto"
        self.proj.mkdir()
        self.vivas = []
        self.abertos = []
        real = session_spawn.terminal_argv  # os casos conferem a linha do Windows em qualquer sistema
        for p in (mock.patch.object(session_spawn, "terminal_argv", lambda *a, **k: real(*a, platform="win32", **k)),
                  mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "CLAUDE_CODE_ENTRYPOINT": "cli"}),
                  mock.patch.object(session_registry, "live_sessions",
                                    lambda **_k: [SimpleNamespace(session_id=s, cwd="") for s in self.vivas]),
                  mock.patch.object(session_spawn, "enabled", lambda: True),
                  mock.patch.object(session_spawn, "_abrir", lambda _p, argv, cwd: self.abertos.append((argv, cwd))),
                  mock.patch.object(shutil, "which", lambda nome: f"C:/{nome}.exe")):
            p.start()
            self.addCleanup(p.stop)
        rs._spawn_recentes.clear()
        rs._reabertas.clear()

    def pedido(self, n=1, texto="Corrigir o login", cwd=None):
        pasta = self.tmp / "projects" / hist._project_folder(str(self.proj))
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / f"{sid(n)}.jsonl"
        arquivo.touch()
        manifest_bootstrap.on_prompt({"session_id": sid(n), "cwd": str(cwd or self.proj), "prompt": texto,
                                      "transcript_path": str(arquivo)})
        return arquivo

    def itens(self, filtro="all"):
        return rs.sessions_history(QUEM, {}, f"{filtro}-0")[1]["items"]

    def reabre(self, n=1, corpo=None, em=1000.0):
        return rs.sessions_reopen(QUEM, corpo or {}, sid(n), clock=lambda: em)


class RevisaoTests(Base):
    def test_sessao_vista_so_depois_de_um_cd_volta_para_a_pasta_onde_nasceu(self):
        sub = self.proj / "sub"
        sub.mkdir()
        self.pedido(1, cwd=sub)
        self.assertFalse(self.itens()[0]["canReopen"])
        self.assertEqual(self.reabre()[1]["code"], "no_folder")
        pasta = self.tmp / "projects" / hist._project_folder(str(self.proj))
        (pasta / f"{sid(2)}.jsonl").write_text(json.dumps({"type": "user", "cwd": str(self.proj)}) + "\n", "utf-8")
        self.pedido(2, cwd=sub)
        item = next(i for i in self.itens() if i["sessionId"] == sid(2))
        self.assertEqual((item["cwd"], item["canReopen"]), (str(self.proj), True))

    def test_dois_toques_juntos_abrem_uma_janela(self):
        self.pedido()
        lento = lambda _p, argv, cwd: (time.sleep(0.1), self.abertos.append((argv, cwd)))  # noqa: E731
        with mock.patch.object(session_spawn, "_abrir", lento), ThreadPoolExecutor(2) as pool:
            r = sorted(s for s, _c in pool.map(lambda _i: self.reabre(), range(2)))
        self.assertEqual((r, len(self.abertos)), ([200, 409], 1))

    def test_pendencia_nao_leva_senha_para_o_disco_nem_para_o_celular(self):
        self.pedido()
        so.record(sid(1), so.INCOMPLETE, pending=["trocar a senha para password=Hunter2Secreta99"])
        self.assertNotIn("Hunter2Secreta99", so.outcome_path(sid(1)).read_text("utf-8"))
        self.assertNotIn("Hunter2Secreta99", json.dumps(self.itens()))


class HistoricoTests(Base):
    def test_estados_e_filtros(self):
        for n in range(1, 5):
            self.pedido(n)
        self.vivas.append(sid(1))
        so.record(sid(2), so.COMPLETED)
        so.record(sid(3), so.INCOMPLETE, pending=["Fase 2"])
        self.assertEqual({i["sessionId"]: (i["state"], i["canReopen"]) for i in self.itens()}, {
            sid(1): ("open", False), sid(2): ("completed", False), sid(3): ("incomplete", True),
            sid(4): ("interrupted", True)})
        self.assertEqual({i["sessionId"] for i in self.itens("unfinished")}, {sid(3), sid(4)})
        self.assertEqual([i["sessionId"] for i in self.itens("completed")], [sid(2)])

    def test_titulo_curto_sem_segredo_e_sem_o_pedido(self):
        segredo = "sk_" + "a1B2" * 8
        self.pedido(texto=f"\nUse {segredo} no deploy {'x' * 200}\nsegunda linha")
        self.pedido(texto="outro pedido")
        gravado = "".join(a.read_text("utf-8") for a in (self.tmp / "gatekeeper-suite" / "session-history").iterdir())
        self.assertNotIn(segredo, gravado)
        self.assertNotIn("segunda linha", gravado)
        titulo = self.itens()[0]["title"]
        self.assertTrue(titulo.startswith("Use ") and len(titulo) <= hist.TITLE_MAX, titulo)

    def test_paginas(self):
        for n in range(hist.PAGE + 3):
            self.pedido(n)
        _s, p1 = rs.sessions_history(QUEM, {}, "all-0")
        _s, p2 = rs.sessions_history(QUEM, {}, f"all-{p1['next']}")
        self.assertEqual((len(p1["items"]), len(p2["items"]), p2["next"]), (hist.PAGE, 3, None))
        for ruim in ("x-0", "all--1", "all-a", ".."):
            self.assertEqual(rs.sessions_history(QUEM, {}, ruim)[0], 400)

    def test_some_em_30_dias(self):
        self.pedido()
        self.assertEqual(hist.prune(), 0)
        self.assertEqual(hist.prune(now=time.time() + hist.KEEP_S + 60), 1)

    def test_sessao_de_sdk_e_pasta_oculta_ficam_fora(self):
        self.pedido(1, cwd="C:/Users/x/.claude-mem/observer")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            self.pedido(2)
        self.assertEqual(self.itens(), [])

    def test_cd_no_meio_da_sessao_nao_troca_a_pasta(self):
        self.pedido()
        self.pedido(cwd=self.tmp)
        self.assertEqual(self.itens()[0]["cwd"], str(self.proj))


class RetomadaTests(Base):
    def test_reabre_na_pasta_do_historico(self):
        self.pedido()
        self.assertEqual(self.reabre(corpo={"cwd": "C:/Windows", "prompt": "--dangerously; x"})[0], 200)
        argv, cwd = self.abertos[0]
        self.assertEqual(Path(cwd), self.proj.resolve())
        self.assertEqual(argv[-5:], ["C:/claude.exe", "--resume", sid(1), "--", "--dangerously\\; x"])
        self.assertEqual(self.reabre(em=1010.0)[1]["code"], "session_open", "toque duplo")

    def test_recusas(self):
        for n in (1, 2, 3):
            transcript = self.pedido(n)
        self.vivas.append(sid(1))
        so.record(sid(2), so.COMPLETED)
        transcript.unlink()
        self.assertEqual([self.reabre(n)[1]["code"] for n in (1, 2, 3, 9)],
                         ["session_open", "already_completed", "no_transcript", "unknown_session"])
        self.assertEqual(rs.sessions_reopen(QUEM, {}, "..")[0], 404)
        self.pedido(4)
        shutil.rmtree(self.proj)
        self.assertEqual(self.reabre(4)[1]["code"], "no_folder")
        with mock.patch.object(session_spawn, "enabled", lambda: False):
            self.assertEqual(self.reabre(4)[0], 403)
        self.assertEqual(self.abertos, [])

    def test_limite_por_minuto(self):
        for n in range(1, 5):
            self.pedido(n)
        self.assertEqual([self.reabre(n)[0] for n in range(1, 5)], [200, 200, 200, 429])


if __name__ == "__main__":
    unittest.main(verbosity=2)
