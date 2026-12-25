"""Travas entre processos, historico por sessao, chave do cache, limpeza diaria e headless isolado."""
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from governor.config import load_config
from governor.state_store import GlobalPauseStateStore
from plan_review import reviewers
from suite_core import housekeeping, locks, telemetry
from suite_core.paths import suite_dir

RAIZ = Path(__file__).resolve().parent.parent


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def guardiao(self):
        spec = importlib.util.spec_from_file_location("qg_locks", RAIZ / "gatekeeper" / "gatekeeper.py")
        qg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(qg)
        qg.log = lambda *_a: None
        return qg


class TakeOverTests(_Base):
    def _velha(self):
        trava = self.dir / "x.lock"
        trava.write_text(json.dumps({"pid": 0, "createdAt": 0}), encoding="utf-8")
        return trava

    def test_quem_chega_depois_nao_apaga_a_trava_nova(self):
        trava = self._velha()
        atrasado = locks.FileLease("x", directory=self.dir)
        self.assertTrue(atrasado._stale())
        primeiro = locks.FileLease("x", directory=self.dir)
        self.assertTrue(primeiro.acquire())
        # O atrasado decidiu com base na trava velha; a segunda conferencia ve a nova.
        self.assertFalse(locks.take_over(trava, atrasado._stale))
        self.assertTrue(trava.exists())
        self.assertFalse(atrasado.acquire())
        primeiro.release()

    def test_tomada_em_curso_bloqueia_e_a_abandonada_e_limpa(self):
        trava = self._velha()
        guarda = Path(f"{trava}.steal")
        guarda.write_text("", encoding="utf-8")
        self.assertFalse(locks.take_over(trava, lambda: True))
        self.assertTrue(guarda.exists())
        os.utime(guarda, (1, 1))
        self.assertFalse(locks.take_over(trava, lambda: True))
        self.assertTrue(locks.take_over(trava, lambda: True))
        self.assertEqual(list(self.dir.glob("x.lock*")), [])


class StateStoreTests(_Base):
    def test_gravar_solta_a_trava_e_funciona_com_ela_presa(self):
        loja = GlobalPauseStateStore(load_config())
        loja.mark_running()
        self.assertFalse(loja._lease.path.exists())
        outro = locks.FileLease(loja._lease.path.stem, directory=loja._lease.path.parent)
        self.assertTrue(outro.acquire())
        inicio = time.time()
        loja.record_windows({"five_hour": {}})
        self.assertLess(time.time() - inicio, 5)
        self.assertEqual(loja.read().windows, {"five_hour": {}})
        self.assertTrue(outro.path.exists())
        outro.release()


class SessionHistoryTests(_Base):
    def test_uma_sessao_nao_ve_nem_apaga_o_historico_da_outra(self):
        qg = self.guardiao()
        for sid in ("a", "b"):
            qg._save_session_full(sid, [f"acao de {sid}"], qg._load_session(sid))
        self.assertEqual(qg._load_session("a")["history"], ["acao de a"])
        self.assertEqual(qg._load_session("b")["history"], ["acao de b"])
        self.assertEqual(qg._load_session("nova")["history"], [])

    def test_arquivo_reescrito_ou_configuracao_nova_muda_a_chave_do_cache(self):
        qg = self.guardiao()
        script = self.dir / "x.py"
        script.write_text("print(1)", encoding="utf-8")
        ev = {"tool_name": "Bash", "tool_input": {"command": "python x.py"}, "cwd": str(self.dir),
              "session_id": "s"}
        chave = lambda: qg._decision_cache_key(ev, "k")  # noqa: E731
        antes = chave()
        self.assertEqual(antes, chave())
        script.write_text("import shutil", encoding="utf-8")
        depois = chave()
        self.assertNotEqual(antes, depois)
        with mock.patch.dict(os.environ, {"GATEKEEPER_FAILOPEN_MAX_RISK": "off"}):
            self.assertNotEqual(depois, chave())

    def test_cache_grava_com_a_trava(self):
        qg = self.guardiao()
        qg.cache_set("a", "allow", "x")
        qg.cache_set("b", "allow", "y")
        self.assertEqual(qg.cache_get("a")[0], "allow")
        self.assertEqual(list(self.dir.glob("**/gatekeeper-cache.lock")), [])

    def test_retry_after_chega_a_quem_decide_a_espera(self):
        qg = self.guardiao()
        with self.assertRaises(qg.BackendFailure) as ctx:
            qg._http_raise_for_status(429, "slow down", "42")
        self.assertEqual(ctx.exception.retry_after, 42)
        self.assertEqual(qg._classify_exception(qg._HttpRetryError(503, "", "7")), (qg.FAIL_TEMPORARY, 7))


class HousekeepingTests(_Base):
    def _arquivo(self, caminho, texto="{}", dias=40):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")
        momento = time.time() - dias * 86400
        os.utime(caminho, (momento, momento))
        return caminho

    def test_so_remove_o_que_reconhece(self):
        saem = [self._arquivo(self.dir / "gatekeeper_session.json.123.tmp"),
                self._arquivo(self.dir / "tmpabcdefgh.tmp", '{"k": {"decision": "allow"}}'),
                self._arquivo(suite_dir() / "session-actions" / "velha.json")]
        ficam = [self._arquivo(self.dir / "tmpabcdefg1.tmp", "de outro programa"),
                 self._arquivo(self.dir / "tmpvazio_00.tmp", ""),
                 self._arquivo(self.dir / "gatekeeper_session.json.9.tmp", dias=0),
                 self._arquivo(self.dir / "settings.json"),
                 self._arquivo(suite_dir() / "session-actions" / "nova.json", dias=1)]
        self.assertTrue(housekeeping.due(time.time()))
        self.assertEqual(housekeeping.run()["leftovers"], 3)
        self.assertFalse(any(p.exists() for p in saem))
        self.assertTrue(all(p.exists() for p in ficam))
        self.assertFalse(housekeeping.due(time.time()))
        self.assertTrue(housekeeping.due(time.time() + housekeeping.INTERVAL_S))


class HeadlessTests(_Base):
    def test_revisao_de_plano_roda_isolada(self):
        cmd = reviewers.headless_command("", {}, deadline_s=1, max_cost_usd=1)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "project,local")

    def test_custo_e_tokens_registrados(self):
        reviewers._parse_headless(json.dumps({
            "type": "result", "result": "{}", "total_cost_usd": 0.02,
            "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 3}}))
        self.assertEqual(telemetry.summarize()["headless"], {"calls": 1, "costUsd": 0.02, "tokens": 18})


if __name__ == "__main__":
    unittest.main()
