"""Modo da sessão: um lugar responde para guarda, hook de parada, Mini App e revisão de plano.

Baseline: o hook de parada decidia sem ler a política do projeto, e política ilegível era ignorada.
"""
import hashlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import stop_verifier as sv  # noqa: E402
from plan_review import autonomy  # noqa: E402
from suite_core import policy_consent, project_policy, session_auto, session_mode  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from tests.test_session_auto import _Base, _carrega_gatekeeper  # noqa: E402

MANUAL, AUTO, TOTAL = session_mode.MANUAL, session_mode.AUTONOMOUS, session_mode.TOTAL


class _ComProjeto(_Base):
    def politica(self, texto):
        corpo = texto if isinstance(texto, str) else json.dumps({"gatekeeper": texto})
        (self.proj / ".gatekeeper-suite.json").write_text(corpo, encoding="utf-8")
        self.avaliza()

    def avaliza(self):
        """O dono deu o aval: aqui se testa a precedência. Sem aval: `test_aval_da_politica.py`."""
        politica = project_policy.load_project_policy(str(self.proj))
        if policy_consent.loosens(politica):
            policy_consent.decide(politica, policy_consent.ALLOW)


class PrecedenciaTests(_ComProjeto):
    """Uma tabela, e os quatro que perguntam dão a mesma resposta em cada linha."""

    # política, estado da sessão, piso da sessão, piso padrão, modo, fixado (modo, piso)
    CASOS = (
        (None, None, None, "", MANUAL, (False, False)),
        (None, True, None, "", AUTO, (False, False)),
        (None, True, "open", "", TOTAL, (False, False)),
        (None, True, None, "open", TOTAL, (False, False)),
        (None, True, "balanced", "open", AUTO, (False, False)),
        (None, True, None, "yolo", TOTAL, (False, False)),
        (None, True, None, "strict", AUTO, (False, False)),
        (None, True, None, "lixo", AUTO, (False, False)),
        (None, False, "open", "open", MANUAL, (False, False)),
        ({"autonomous": False}, True, "open", "", MANUAL, (True, False)),
        ({"autonomous": True}, None, None, "", AUTO, (True, False)),
        ({"autonomous": True}, False, "open", "", TOTAL, (True, False)),
        ({"floor": "balanced"}, True, "open", "open", AUTO, (False, True)),
        ({"floor": "strict"}, True, "open", "", AUTO, (False, True)),
        ({"floor": "open"}, None, None, "", MANUAL, (False, True)),
        ({}, True, "open", "", TOTAL, (False, False)),
        # Existe e não diz o que quer: vale o mais restrito.
        ("{", True, "open", "", MANUAL, (True, True)),
        ("", True, "open", "", MANUAL, (True, True)),
        ("[]", True, "open", "", MANUAL, (True, True)),
        ({"autonomous": "false"}, True, "open", "", MANUAL, (True, True)),
        ({"floor": "balancd"}, True, "open", "", MANUAL, (True, True)),
    )

    def test_todos_respondem_igual(self):
        os.environ["GATEKEEPER_PROJECT_CWD"] = str(self.proj)
        gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_modo")
        for n, (politica, ligada, piso, padrao, modo, fixado) in enumerate(self.CASOS):
            with self.subTest(politica=politica, ligada=ligada, piso=piso, padrao=padrao):
                sid = f"s-{n}"
                (self.proj / ".gatekeeper-suite.json").unlink(missing_ok=True)
                if politica is not None:
                    self.politica(politica)
                if ligada is not None:
                    session_auto.set_enabled(sid, ligada, floor=piso)
                os.environ["GATEKEEPER_AUTO_FLOOR"] = padrao
                visto = session_mode.resolve(sid, str(self.proj))
                self.assertEqual((visto.mode, (visto.enabled_pinned, visto.floor_pinned)), (modo, fixado))
                tela = routes_sessions.auto_state(sid, str(self.proj))
                respostas = {
                    "guarda": (gk._is_autonomous(sid), gk._auto_floor(sid)),
                    "Mini App": (tela["enabled"], tela["floor"]),
                    "plano": (autonomy.autonomous_active(sid, cwd=str(self.proj))[0],
                              autonomy.session_floor(sid, cwd=str(self.proj))[0]),
                }
                self.assertEqual(set(respostas.values()), {(visto.enabled, visto.floor)}, respostas)
                self.assertIs(sv._total({"cwd": str(self.proj)}, sid), modo == TOTAL)

    def test_assinatura_adulterada_vale_manual(self):
        session_auto.set_enabled("s-a", True, floor="open")
        dados = session_auto.load()
        dados["s-a"]["sig"] = "0" * 64
        Path(session_auto.store_path()).write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual(session_mode.resolve("s-a", str(self.proj)).mode, MANUAL)

    def test_formato_antigo_traz_modo_e_piso(self):
        (self.tmp / "gatekeeper_session.json").write_text(json.dumps({
            "session_id": "s-a", "auto_floor": "open",
            "autonomous": {"enabled": True, "sig": session_auto.sign("s-a", create=True)}}), encoding="utf-8")
        self.assertEqual(session_mode.resolve("s-a", str(self.proj)).mode, TOTAL)
        self.assertEqual(session_mode.resolve("s-b", str(self.proj)).mode, MANUAL)

    def _todos(self, sid):
        os.environ["GATEKEEPER_PROJECT_CWD"] = str(self.proj)
        gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_modo_todos")
        tela = routes_sessions.auto_state(sid, str(self.proj))
        return {(gk._is_autonomous(sid), gk._auto_floor(sid)), (tela["enabled"], tela["floor"]),
                (autonomy.autonomous_active(sid, cwd=str(self.proj))[0],
                 autonomy.session_floor(sid, cwd=str(self.proj))[0])}

    def _antigo(self, sid, caminho, piso="balanced"):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps({
            "session_id": sid, "ts": 1, "auto_floor": piso,
            "autonomous": {"enabled": True, "sig": session_auto.sign(sid, create=True)}}), encoding="utf-8")

    def test_registro_antigo_so_no_arquivo_da_sessao(self):
        # `gatekeeper_session.json` guarda so a ultima que gravou; o da sessao A ficou no arquivo dela.
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "open"
        self._antigo("s-b", self.tmp / "gatekeeper_session.json")
        nome = hashlib.sha256(b"s-a").hexdigest()[:32] + ".json"
        self._antigo("s-a", self.tmp / "gatekeeper-suite" / "session-actions" / nome)
        self.assertEqual(self._todos("s-a"), {(True, "balanced")})
        session_auto.set_enabled("s-a", True)
        self.assertEqual(self._todos("s-a"), {(True, "balanced")})

    def test_registro_corrompido_nao_religa_pelo_formato_antigo(self):
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "open"
        self._antigo("s-a", self.tmp / "gatekeeper_session.json", piso="open")
        session_auto.set_enabled("s-a", False)
        for estragado in ("{", "", "[]", '{"s-a": "x"}'):
            with self.subTest(estragado=estragado):
                Path(session_auto.store_path()).write_text(estragado, encoding="utf-8")
                self.assertEqual(self._todos("s-a"), {(False, "balanced")})

    def test_politica_com_bom_e_lida(self):
        (self.proj / ".gatekeeper-suite.json").write_text('{"autonomous": true}', encoding="utf-8-sig")
        self.avaliza()
        self.assertEqual(session_mode.resolve("s-a", str(self.proj)).mode, AUTO)

    def test_falha_inesperada_vale_manual(self):
        session_auto.set_enabled("s-a", True, floor="open")
        with mock.patch.object(session_mode, "load_project_policies", side_effect=RuntimeError("x")):
            self.assertEqual(session_mode.resolve("s-a").mode, MANUAL)

    def test_piso_padrao_trocado_no_meio_da_sessao(self):
        from suite_core.env_snapshot import record
        session_auto.set_enabled("s-a", True)
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "open"
        record(["GATEKEEPER_AUTO_FLOOR"])
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": {"GATEKEEPER_AUTO_FLOOR": "balanced"}}), encoding="utf-8")
        self.assertEqual(session_mode.resolve("s-a", str(self.proj)).mode, AUTO)

    def test_guarda_sem_o_pacote_vale_manual(self):
        gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_modo_sem")
        session_auto.set_enabled("s-a", True, floor="open")
        self.assertTrue(gk._is_autonomous("s-a"))
        with mock.patch.dict(sys.modules, {"suite_core.session_mode": None}):
            self.assertEqual((gk._is_autonomous("s-a"), gk._auto_floor("s-a")), (False, "balanced"))

    def test_apelidos_do_piso_iguais_aos_do_guarda(self):
        gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_modo_apelidos")
        self.assertEqual(session_mode._FLOOR_ALIASES, gk._FLOOR_ALIASES)


class AvisoDePoliticaIlegivelTests(_ComProjeto):
    def inicio(self):
        with mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"}):
            import governor_monitor_start as inicio
            return inicio._policy_warning(str(self.proj))

    def test_avisa_so_quando_ilegivel(self):
        self.assertEqual(self.inicio(), "")
        self.politica({"autonomous": True})
        self.assertEqual(self.inicio(), "")
        self.politica("{")
        self.assertIn("ficam em Manual", self.inicio())

    def test_o_aviso_sai_no_inicio_da_sessao(self):
        import governor_monitor_start as inicio
        self.politica("{")
        entrada = mock.Mock(buffer=io.BytesIO(json.dumps({"session_id": "s-a", "cwd": str(self.proj)}).encode()))
        with mock.patch("governor.monitor.spawn_detached"), mock.patch.object(inicio.sys, "stdin", entrada), \
                mock.patch("suite_core.hook_input.unattended", return_value=False), \
                mock.patch("builtins.print") as impresso:
            inicio.main()
        saida = json.loads(impresso.call_args[0][0])
        self.assertIn("Manual", saida["systemMessage"])
        self.assertTrue(saida["hookSpecificOutput"]["additionalContext"])

    def test_o_pedido_do_guarda_explica_em_vez_de_sugerir_o_autonomo(self):
        os.environ["GATEKEEPER_PROJECT_CWD"] = str(self.proj)
        gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_modo_dica")
        self.assertIn("gk auto on", gk._autonomous_hint())
        self.politica("{")
        self.assertNotIn("gk auto on", gk._autonomous_hint())
        self.assertIn(".gatekeeper-suite.json", gk._autonomous_hint())

    def test_policy_show_diz_que_esta_ilegivel(self):
        import suite_cli
        self.politica("{")
        with mock.patch.object(suite_cli, "_print_json") as impresso:
            suite_cli.command_policy(mock.Mock(directory=str(self.proj), policy_command="show"))
        self.assertTrue(impresso.call_args[0][0]["unreadable"])


class HookDeParadaTests(_ComProjeto):
    def para(self):
        return sv.run({"session_id": "s-a", "cwd": str(self.proj), "last_assistant_message": "Qual banco uso?"},
                      notifier=lambda *_a, **_k: True, publisher=lambda _m: True)

    def test_projeto_que_fixa_autonomo_manda_seguir(self):
        self.politica({"autonomous": True})
        self.assertEqual((self.para().response or {}).get("decision"), "block")

    def test_projeto_que_fixa_manual_pergunta_ao_dono(self):
        session_auto.set_enabled("s-a", True, floor="open")
        self.politica({"autonomous": False})
        self.assertIsNone(self.para().response)


if __name__ == "__main__":
    unittest.main()
