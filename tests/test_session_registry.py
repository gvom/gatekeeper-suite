"""Sessões abertas agora (Rodada 10, Fase 3).

Baseline: a home listava manifestos com fase aberta. Sessão com terminal fechado continuava na
tela, e sessão sem plano aprovado nunca aparecia.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import session_registry as reg  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)


def registra(base: Path, sid: str, *, pid=None, status="idle", entrypoint="cli",
             kind="interactive", cwd="C:\\proj", proc_start=None, started=1000, **extra):
    pasta = base / "sessions"
    pasta.mkdir(parents=True, exist_ok=True)
    pid = os.getpid() if pid is None else pid
    dados = {"pid": pid, "sessionId": sid, "cwd": cwd, "startedAt": started, "kind": kind,
             "entrypoint": entrypoint, "name": "n-" + sid, "status": status, **extra}
    if proc_start is not None:
        dados["procStart"] = proc_start
    (pasta / f"{pid}-{sid}.json").write_text(json.dumps(dados), encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sess-reg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        reg._agents_cache.update(at=0.0, items=None)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)


class RegistryTests(_Base):
    def test_pid_vivo_aparece_e_morto_some(self):
        registra(self.tmp, "viva")
        registra(self.tmp, "morta", pid=987_654_321)
        ids = [s.session_id for s in reg.live_sessions()]
        self.assertEqual(ids, ["viva"])

    def test_pid_reaproveitado_por_outro_processo_nao_ressuscita(self):
        if sys.platform != "win32":
            self.skipTest("procStart é FILETIME do Windows")
        registra(self.tmp, "reusada", proc_start="1")
        self.assertEqual(reg.live_sessions(), [])

    def test_sessoes_de_sdk_ficam_de_fora(self):
        registra(self.tmp, "sdk", entrypoint="sdk-cli")
        registra(self.tmp, "sdk-bg", entrypoint="sdk-cli", kind="bg")
        registra(self.tmp, "term")
        self.assertEqual([s.session_id for s in reg.live_sessions()], ["term"])

    def test_segundo_plano_aparece_no_lugar_do_terminal_que_o_estacionou(self):
        registra(self.tmp, "origem", parkedJobId="j1")
        registra(self.tmp, "job", kind="bg", status="busy", jobId="j1")
        self.assertEqual([(s.session_id, s.status) for s in reg.live_sessions()], [("job", "busy")])
        self.assertIsNotNone(reg.find("job"))

    def test_terminal_so_volta_quando_e_usado_de_novo(self):
        """Medido no 2.1.356: com o trabalho encerrado, `claude agents` tambem nao lista esse terminal."""
        registra(self.tmp, "job", kind="bg", jobId="j1", pid=987_654_321)
        registra(self.tmp, "origem", status="idle", parkedJobId="j1")
        self.assertEqual(reg.live_sessions(), [])
        for uso in ({"status": "busy"}, {"status": "waiting"}, {"status": "idle", "promptedAt": 1}):
            with self.subTest(uso=uso):
                registra(self.tmp, "origem", parkedJobId="j1", **uso)
                self.assertEqual([s.session_id for s in reg.live_sessions()], ["origem"])

    def test_pasta_oculta_por_config(self):
        registra(self.tmp, "obs", cwd="C:\\Users\\x\\.claude-mem\\observer-sessions")
        registra(self.tmp, "real")
        self.assertEqual([s.session_id for s in reg.live_sessions()], ["real"])

    def test_sem_diretorio_cai_no_claude_agents(self):
        saida = mock.Mock(stdout=json.dumps([
            {"pid": 5, "sessionId": "via-cli", "kind": "interactive", "status": "busy", "cwd": "c"},
            {"pid": 6, "sessionId": "bg", "kind": "background", "status": "idle", "cwd": "c"},
            {"sessionId": "sem-processo", "kind": "background", "state": "blocked"}]))
        with mock.patch.object(reg, "_claude_binary", return_value="claude"):
            sessoes = reg.live_sessions(run=lambda *a, **k: saida)
        self.assertEqual([(s.session_id, s.status) for s in sessoes], [("via-cli", "busy"), ("bg", "idle")])

    def test_find_recusa_id_com_caminho(self):
        registra(self.tmp, "ok")
        self.assertIsNotNone(reg.find("ok"))
        for ruim in ("..", ".", "a/b", "a\\b", ""):
            self.assertIsNone(reg.find(ruim))


class DashboardVivoTests(_Base):
    def _manifesto(self, sid, lifecycle=None):
        from suite_core.run_manifest import ManifestStore, manifest_path
        ManifestStore().open_run(session_id=sid, goal="g-" + sid, plan_path="p",
                                 phases=[{"id": "f1", "title": "Fase 1"}],
                                 planned_tests=(), acceptance=())
        if lifecycle:
            caminho = manifest_path(sid)
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            dados["lifecycle"] = lifecycle
            caminho.write_text(json.dumps(dados), encoding="utf-8")

    def test_manifesto_aberto_sem_processo_nao_aparece(self):
        # Baseline: aparecia (era a "sessão antiga" que o dono via na home).
        self._manifesto("morta")
        _s, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(corpo["sessions"], [])

    def test_sessao_viva_sem_manifesto_aparece(self):
        # Baseline: não aparecia (só sessões com plano aprovado entravam).
        registra(self.tmp, "nova", status="busy")
        _s, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual([s["sessionId"] for s in corpo["sessions"]], ["nova"])
        self.assertEqual(corpo["sessions"][0]["activity"], "busy")
        self.assertEqual(corpo["sessions"][0]["goal"], "")

    def test_manifesto_anexa_objetivo_e_fase(self):
        registra(self.tmp, "com-plano")
        self._manifesto("com-plano")
        _s, corpo = routes.dashboard(VERIFIED, {})
        sessao = corpo["sessions"][0]
        self.assertEqual(sessao["goal"], "g-com-plano")
        self.assertIn("f1", sessao["currentPhase"])
        self.assertEqual(sessao["activity"], "idle")

    def test_pedido_aberto_vira_aguardando(self):
        from suite_core.miniapp import decision_inbox
        registra(self.tmp, "esperando", status="busy")
        decision_inbox.post_card("permission", {"text": "x"}, [], 600, session_id="esperando")
        _s, corpo = routes.dashboard(VERIFIED, {})
        self.assertEqual(corpo["sessions"][0]["activity"], "waiting")
        self.assertEqual(corpo["sessions"][0]["pending"], 1)

    def test_rota_sessions_usa_o_registro(self):
        self._manifesto("so-manifesto")
        registra(self.tmp, "viva")
        _s, corpo = routes.sessions(VERIFIED, {})
        self.assertEqual([s["sessionId"] for s in corpo["sessions"]], ["viva"])

    def test_pausar_sessao_viva_sem_manifesto(self):
        registra(self.tmp, "viva")
        status, _ = routes.sessions_pause(VERIFIED, {}, "viva")
        self.assertEqual(status, 200)
        status, _ = routes.sessions_pause(VERIFIED, {}, "inexistente")
        self.assertEqual(status, 404)


class ManifestoTests(_Base):
    def test_open_runs_ignora_fechado_com_fase_pendente(self):
        from suite_core.run_manifest import ManifestStore, manifest_path
        loja = ManifestStore()
        loja.open_run(session_id="fechado", goal="g", plan_path="p",
                      phases=[{"id": "f1", "title": "F"}], planned_tests=(), acceptance=())
        caminho = manifest_path("fechado")
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        dados["lifecycle"] = "COMPLETED"
        caminho.write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual([m.session_id for m in loja.open_runs()], [])

    def test_expire_sem_mudanca_nao_regrava(self):
        # Baseline: regravava `updatedAt` a cada hora, e a sessão morta parecia fresca.
        from suite_core.run_manifest import ManifestStore, manifest_path
        loja = ManifestStore()
        loja.open_run(session_id="quieto", goal="g", plan_path="p",
                      phases=[{"id": "f1", "title": "F"}], planned_tests=(), acceptance=())
        caminho = manifest_path("quieto")
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        dados["updatedAt"] = "2020-01-01T00:00:00+0000"
        caminho.write_text(json.dumps(dados), encoding="utf-8")
        loja.expire_interactions("quieto")
        self.assertEqual(json.loads(caminho.read_text(encoding="utf-8"))["updatedAt"],
                         "2020-01-01T00:00:00+0000")


if __name__ == "__main__":
    unittest.main()
