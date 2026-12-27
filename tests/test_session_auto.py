"""Autônomo e piso por sessão (Rodada 10, Fase 4).

Baseline: estado num arquivo único com um `session_id`. Ligar o autônomo na sessão B apagava o
da sessão A, e a Mini App não tinha como mostrar nem mudar o estado de cada sessão.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from suite_core import session_auto, session_mode  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)


def _carrega_gatekeeper(caminho: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def registra_viva(base: Path, sid: str, cwd: str) -> None:
    pasta = base / "sessions"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{sid}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": sid, "cwd": cwd, "kind": "interactive",
        "entrypoint": "cli", "status": "idle", "startedAt": 1}), encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sess-auto-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        os.environ.pop("GATEKEEPER_AUTO_FLOOR", None)
        os.environ.pop("GATEKEEPER_PROJECT_CWD", None)
        self.proj = self.tmp / "proj"
        self.proj.mkdir()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp, ignore_errors=True)


class StoreTests(_Base):
    def test_duas_sessoes_nao_se_sobrescrevem(self):
        session_auto.set_enabled("s-a", True, floor="open")
        session_auto.set_enabled("s-b", False)
        session_auto.set_floor("s-b", "balanced")
        self.assertTrue(session_auto.is_enabled("s-a"))
        self.assertFalse(session_auto.is_enabled("s-b"))
        self.assertEqual(session_auto.floor_for("s-a"), "open")
        self.assertEqual(session_auto.floor_for("s-b"), "balanced")

    def test_sem_registro_devolve_none(self):
        self.assertIsNone(session_auto.is_enabled("nunca"))

    def test_assinatura_adulterada_conta_como_desligado(self):
        session_auto.set_enabled("s-a", True)
        dados = json.loads(Path(session_auto.store_path()).read_text(encoding="utf-8"))
        dados["s-a"]["sig"] = "0" * 64
        Path(session_auto.store_path()).write_text(json.dumps(dados), encoding="utf-8")
        self.assertIs(session_auto.is_enabled("s-a"), False)

    def test_assinatura_copiada_de_outra_sessao_nao_vale(self):
        session_auto.set_enabled("s-a", True)
        dados = json.loads(Path(session_auto.store_path()).read_text(encoding="utf-8"))
        dados["s-b"] = dict(dados["s-a"])
        Path(session_auto.store_path()).write_text(json.dumps(dados), encoding="utf-8")
        self.assertIs(session_auto.is_enabled("s-b"), False)

    def test_sem_prazo_ligado_ha_muito_tempo_continua_ligado(self):
        # Rodada 11: autônomo é liga/desliga. O prazo de 5h vencia em silêncio e o dono
        # reativava várias vezes por dia.
        session_auto.set_enabled("s-a", True)
        self.assertIs(session_auto.is_enabled("s-a"), True)
        self.assertTrue(session_mode.resolve("s-a").enabled)

    def test_legado_sem_prazo(self):
        import time as _t
        Path(self.tmp / "gatekeeper_session.json").write_text(json.dumps({
            "session_id": "legada", "ts": _t.time(),
            "autonomous": {"enabled": True, "sig": session_auto.sign("legada", create=True), "ts": 1.0}}),
            encoding="utf-8")
        self.assertTrue(session_mode.resolve("legada").enabled)

    def test_session_id_com_caminho_recusado(self):
        for ruim in ("..", ".", "a/b", "a\\b", ""):
            with self.assertRaises(ValueError):
                session_auto.set_floor(ruim, "open")


class GatekeeperTests(_Base):
    """O hook lê o estado por sessão, e o arquivo endurecido continua honrando o projeto."""

    def _gk(self, endurecido=False):
        fonte = RAIZ / "gatekeeper" / "gatekeeper.py"
        if endurecido:
            sys.path.insert(0, str(RAIZ / "scripts"))
            from harden_gatekeeper import harden_text
            destino = self.tmp / "gk_hardened.py"
            destino.write_text(harden_text(fonte.read_text(encoding="utf-8")), encoding="utf-8")
            fonte = destino
        return _carrega_gatekeeper(fonte, "gk_r10_" + ("h" if endurecido else "s"))

    def test_hook_le_estado_por_sessao(self):
        gk = self._gk()
        gk._apply_autonomous("s-a", "on", "open")
        gk._apply_autonomous("s-b", "on", "balanced")
        gk._apply_autonomous("s-b", "off")
        self.assertTrue(gk._is_autonomous("s-a"))
        self.assertFalse(gk._is_autonomous("s-b"))
        self.assertEqual(gk._auto_floor("s-a"), "open")
        self.assertEqual(gk._auto_floor("s-b"), "balanced")

    def test_formato_antigo_continua_valendo_sem_registro(self):
        gk = self._gk()
        Path(gk.SESSION_FILE).write_text(json.dumps({
            "session_id": "legada", "ts": 9e12, "auto_floor": "balanced",
            "autonomous": {"enabled": True, "sig": gk._autonomous_sig("legada"),
                           "ts": __import__("time").time()}}), encoding="utf-8")
        self.assertTrue(gk._is_autonomous("legada"))
        self.assertEqual(gk._auto_floor("legada"), "balanced")

    def test_trocar_piso_nao_desliga_autonomo_legado(self):
        # Revisao (MEDIUM): registro so com piso fazia is_enabled devolver False.
        gk = self._gk()
        import time as _t
        Path(gk.SESSION_FILE).write_text(json.dumps({
            "session_id": "legada", "ts": _t.time(),
            "autonomous": {"enabled": True, "sig": gk._autonomous_sig("legada"), "ts": _t.time()}}),
            encoding="utf-8")
        session_auto.set_floor("legada", "open")
        self.assertTrue(gk._is_autonomous("legada"))
        self.assertEqual(gk._auto_floor("legada"), "open")
        self.assertTrue(session_mode.resolve("legada").enabled)

    def test_shift_floor_por_sessao(self):
        gk = self._gk()
        gk._apply_floor("s-a", "balanced")
        gk._apply_floor("s-b", "balanced")
        subiu, piso, _msg = gk._shift_floor("s-a", +1)
        self.assertTrue(subiu)
        self.assertEqual(piso, "open")
        self.assertEqual(gk._auto_floor("s-b"), "balanced")

    def test_strict_legado_vale_balanced(self):
        # GATE-20261104-03: o piso strict saiu; o que foi gravado ou pedido como strict vale
        # como balanced, sem quebrar.
        gk = self._gk()
        gk._apply_floor("s-a", "strict")
        self.assertEqual(gk._auto_floor("s-a"), "balanced")
        self.assertEqual(session_auto.floor_for("s-a"), "balanced")
        session_auto.update("s-b", lambda r: {**r, "floor": "strict"})
        self.assertEqual(session_auto.floor_for("s-b"), "balanced")
        self.assertEqual(session_auto.set_floor("s-c", "strict")["floor"], "balanced")

    def test_arquivo_legado_de_outra_sessao_nao_leva_o_autonomo(self):
        # Rodada 11: _save_session_full trocava o session_id e mantinha o bloco autonomous da
        # outra sessao (assinatura invalida em loop no log).
        gk = self._gk()
        import time as _t
        alheio = {"session_id": "outra", "ts": _t.time(), "auto_floor": "open",
                  "autonomous": {"enabled": True, "sig": gk._autonomous_sig("outra"), "ts": _t.time()}}
        gk._save_session_full("minha", [], alheio)
        gravado = json.loads(Path(gk.SESSION_FILE).read_text(encoding="utf-8"))
        self.assertEqual(gravado["session_id"], "minha")
        self.assertNotIn("autonomous", gravado)
        self.assertNotIn("auto_floor", gravado)

    def test_cabecalho_do_pedido_sem_prazo(self):
        gk = self._gk()
        gk._apply_autonomous("s-a", "on", "balanced")
        cabecalho = gk._ask_session_line({"session_id": "s-a", "cwd": str(self.proj)})
        self.assertIn(gk._t("mode_auto"), cabecalho)
        self.assertNotIn(gk._t("mode_total"), cabecalho)
        self.assertNotIn("expira", cabecalho)
        gk._apply_autonomous("s-a", "on", "open")
        self.assertIn(gk._t("mode_total"),
                      gk._ask_session_line({"session_id": "s-a", "cwd": str(self.proj)}))

    def test_mostra_ha_quanto_tempo_esta_ligado(self):
        # Rodada 11 (decisao do dono): sem prazo, o cabecalho e o `gk status` dizem desde quando.
        gk = self._gk()
        gk._apply_autonomous("s-a", "on", "open")
        ts = session_auto.state_for("s-a")["ts"]
        self.assertIn("3h12", gk._auto_since("s-a", now=ts + 3 * 3600 + 12 * 60 + 5))
        self.assertIn("7min", gk._auto_since("s-a", now=ts + 7 * 60))
        linha = gk._ask_session_line({"session_id": "s-a", "cwd": str(self.proj)})
        self.assertTrue("ligado há" in linha or "on for" in linha, linha)
        self.assertEqual(gk._auto_since("nunca"), "")

    def test_gk_status_mostra_ha_quanto_tempo_esta_ligado(self):
        # 22/12: `gk auto status` mostrava, `gk status` nao.
        gk = self._gk()
        def painel():
            return gk._status_report({"session_id": "s-a"}, usage={"error": "x"})
        self.assertNotIn(" · ", painel(), "em Manual nao ha tempo a mostrar")
        gk._apply_autonomous("s-a", "on", "balanced")
        ts = session_auto.state_for("s-a")["ts"]
        session_auto.update("s-a", lambda r: {**r, "ts": ts - 7 * 3600 - 19 * 60})
        self.assertIn("7h19", painel())
        gk._apply_autonomous("s-a", "off")
        self.assertNotIn("7h19", painel())

    def test_endurecido_mantem_politica_de_projeto_acima_da_sessao(self):
        (self.proj / ".gatekeeper-suite.json").write_text(
            json.dumps({"gatekeeper": {"floor": "balanced", "autonomous": False}}), encoding="utf-8")
        os.environ["GATEKEEPER_PROJECT_CWD"] = str(self.proj)
        gk = self._gk(endurecido=True)
        session_auto.set_enabled("s-a", True, floor="open")
        self.assertFalse(gk._is_autonomous("s-a"))
        self.assertEqual(gk._auto_floor("s-a"), "balanced")


class RouteTests(_Base):
    def test_get_e_post_por_sessao(self):
        registra_viva(self.tmp, "s-a", str(self.proj))
        registra_viva(self.tmp, "s-b", str(self.proj))
        st, corpo = routes_sessions.sessions_auto_set(VERIFIED, {"enabled": True, "floor": "open"}, "s-a")
        self.assertEqual(st, 200, corpo)
        self.assertEqual(corpo["auto"], {"enabled": True, "enabledPinned": False, "floor": "open",
                                         "floorPinned": False, "legacy": False, "policy": None})
        _st, outra = routes_sessions.sessions_auto_get(VERIFIED, {}, "s-b")
        self.assertFalse(outra["auto"]["enabled"])

    def test_sessao_fechada_404(self):
        st, _ = routes_sessions.sessions_auto_set(VERIFIED, {"enabled": True}, "fechada")
        self.assertEqual(st, 404)
        for ruim in ("..", "."):
            self.assertEqual(routes_sessions.sessions_auto_get(VERIFIED, {}, ruim)[0], 404)

    def test_piso_fixado_pelo_projeto_nao_muda(self):
        (self.proj / ".gatekeeper-suite.json").write_text(
            json.dumps({"gatekeeper": {"floor": "strict"}}), encoding="utf-8")
        registra_viva(self.tmp, "s-a", str(self.proj))
        st, corpo = routes_sessions.sessions_auto_set(VERIFIED, {"floor": "open"}, "s-a")
        self.assertEqual((st, corpo["code"]), (409, "floor_pinned"))
        # A politica antiga com strict aparece como balanced fixado.
        self.assertEqual(corpo["auto"]["floor"], "balanced")
        self.assertIsNone(session_auto.floor_for("s-a"))

    def test_corpo_invalido(self):
        registra_viva(self.tmp, "s-a", str(self.proj))
        for corpo in ({}, {"enabled": "sim"}, {"floor": "lax"}):
            self.assertEqual(routes_sessions.sessions_auto_set(VERIFIED, corpo, "s-a")[0], 400)


if __name__ == "__main__":
    unittest.main()
