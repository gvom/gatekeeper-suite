"""Três modos: Manual, Autônomo e Autônomo total (GATE-20261104-03).

Baseline: quatro posições (autônomo desligado + pisos strict, balanced e open). O strict só negava
mais, sem LLM, e a interface tinha dois controles (liga/desliga e select de piso) para uma escolha
só. Agora há dois pisos; `strict` gravado ou pedido vale como `balanced` em todo leitor.
"""
import json
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from suite_core import policy, project_policy, session_auto  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from tests.test_session_auto import (  # noqa: E402
    VERIFIED, _Base, _carrega_gatekeeper, registra_viva)


class LegacyStrictTests(_Base):
    def test_politica_de_projeto_com_strict_le_balanced(self):
        (self.proj / ".gatekeeper-suite.json").write_text(
            json.dumps({"gatekeeper": {"floor": "strict"}}), encoding="utf-8")
        self.assertEqual(project_policy.project_floor(str(self.proj)), "balanced")

    def test_gravar_politica_com_strict_grava_balanced(self):
        caminho = project_policy.write_project_policy(
            str(self.proj), floor="strict", autonomous=None, profile=None)
        gravado = json.loads(caminho.read_text(encoding="utf-8"))
        self.assertEqual(gravado["gatekeeper"]["floor"], "balanced")

    def test_explicacao_sem_classificador_trata_strict_como_balanced(self):
        # sudo para no strict antigo; no balanced vai ao resolvedor.
        sudo = policy._static_fallback("sudo rm -rf build", "strict", [])
        self.assertEqual(sudo.deterministic_stop,
                         policy._static_fallback("sudo rm -rf build", "balanced", []).deterministic_stop)
        self.assertFalse(policy._static_fallback("cat .env", "strict", []).deterministic_stop)

    def test_rota_aceita_strict_e_grava_balanced(self):
        registra_viva(self.tmp, "s-a", str(self.proj))
        st, corpo = routes_sessions.sessions_auto_set(VERIFIED, {"enabled": True, "floor": "strict"}, "s-a")
        self.assertEqual(st, 200)
        self.assertEqual(corpo["auto"]["floor"], "balanced")
        self.assertEqual(session_auto.floor_for("s-a"), "balanced")

    def test_rota_com_env_strict_mostra_balanced(self):
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "strict"
        registra_viva(self.tmp, "s-a", str(self.proj))
        _st, corpo = routes_sessions.sessions_auto_get(VERIFIED, {}, "s-a")
        self.assertEqual(corpo["auto"]["floor"], "balanced")

    def test_rota_recusa_piso_desconhecido_ou_nao_texto(self):
        registra_viva(self.tmp, "s-a", str(self.proj))
        for ruim in ("lax", 3, ["open"]):
            with self.subTest(ruim=ruim):
                st, corpo = routes_sessions.sessions_auto_set(VERIFIED, {"floor": ruim}, "s-a")
                self.assertEqual((st, corpo["code"]), (400, "bad_floor"))


class GuardModesTests(_Base):
    def _gk(self):
        return _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_tres_modos")

    def test_nome_do_modo(self):
        gk = self._gk()
        self.assertEqual(gk._mode_label("s-a"), gk._t("mode_manual"))
        gk._apply_autonomous("s-a", "on", "balanced")
        self.assertEqual(gk._mode_label("s-a"), gk._t("mode_auto"))
        gk._apply_autonomous("s-a", "on", "open")
        self.assertEqual(gk._mode_label("s-a"), gk._t("mode_total"))
        self.assertEqual(gk._mode_label(floor="strict"), gk._t("mode_auto"))

    def test_status_mostra_o_modo(self):
        gk = self._gk()
        gk._apply_autonomous("s-a", "on", "open")
        self.assertIn(gk._t("mode_total"), gk._apply_autonomous("s-a", "status"))
        gk._apply_autonomous("s-a", "off")
        self.assertIn(gk._t("mode_manual"), gk._apply_autonomous("s-a", "status"))

    def test_env_strict_gera_aviso_de_config(self):
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "strict"
        gk = self._gk()
        avisos = gk._validate_config()
        self.assertTrue(any("strict" in a and "balanced" in a for a in avisos), avisos)
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "open"
        self.assertFalse(any("GATEKEEPER_AUTO_FLOOR" in a for a in gk._validate_config()))

    def test_aviso_de_config_sai_uma_vez_por_dia(self):
        os.environ["GATEKEEPER_AUTO_FLOOR"] = "strict"
        gk = self._gk()
        linhas = []
        gk.log = linhas.append
        gk._CONFIG_VALIDATED = False
        gk._validate_config_once()
        gk._CONFIG_VALIDATED = False   # processo novo do hook
        gk._validate_config_once()
        self.assertEqual(sum("GATEKEEPER_AUTO_FLOOR" in l for l in linhas), 1, linhas)

    def test_teclado_leva_direto_a_cada_modo(self):
        gk = self._gk()

        def codigos():
            kb = gk._permission_keyboard("n0", "s-a")["inline_keyboard"]
            return [b["callback_data"].split(":", 1)[0] for b in kb[1]]

        self.assertEqual(codigos(), ["A", "O"])
        gk._apply_remote_state_code("O", "s-a")
        self.assertEqual((gk._is_autonomous("s-a"), gk._auto_floor("s-a")), (True, "open"))
        self.assertEqual(codigos(), ["A", "C"])
        gk._apply_remote_state_code("A", "s-a")
        self.assertEqual(gk._auto_floor("s-a"), "balanced")
        self.assertEqual(codigos(), ["O", "C"])
        gk._apply_remote_state_code("C", "s-a")
        self.assertFalse(gk._is_autonomous("s-a"))


if __name__ == "__main__":
    unittest.main()
