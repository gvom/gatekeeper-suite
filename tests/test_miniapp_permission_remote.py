"""Permissao remota + Mini App (6d): teclado aditivo, card, decisao do card passa pelo CAS."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location("qg_miniapp_perm", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_miniapp_perm"] = mod
    spec.loader.exec_module(mod)
    return mod


class NonceLengthTests(unittest.TestCase):
    """Rodada 4, Fase 3: nonce de permissao (`_remote_ask_legacy`) era `token_hex(4)` -- mais
    curto que o resto do sistema ja usa em pontos equivalentes (`token_hex(8)`, dentro do teto
    documentado em `suite_core/remote/consumer.py::ID_MAX`). Checagem estatica (nao ha teste
    que chame `_remote_ask_legacy` de ponta a ponta -- rede real demais pra mockar so por isso),
    escopada ao corpo da funcao pra nao se confundir com o rotulo de fallback de
    `_remote_ask_hybrid` (proposito diferente, token_hex(4) la fica de fora desta fase)."""

    @classmethod
    def setUpClass(cls):
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        inicio = fonte.index("def _remote_ask_legacy(")
        fim = fonte.index("\ndef _note_interaction_outcome(", inicio)
        cls.corpo_legacy = fonte[inicio:fim]

    def test_nonce_de_permissao_usa_token_hex_8(self):
        self.assertIn("nonce = secrets.token_hex(8)", self.corpo_legacy)
        self.assertNotIn("nonce = secrets.token_hex(4)", self.corpo_legacy)


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def test_sem_card_teclado_identico(self):
        kb = self.qg._permission_keyboard("abcd1234")
        callbacks = [b["callback_data"] for b in kb["inline_keyboard"][0]]
        self.assertEqual(callbacks, ["a:abcd1234", "d:abcd1234", "l:abcd1234"])
        self.assertTrue(all("web_app" not in b for r in kb["inline_keyboard"] for b in r))

    def test_com_card_ultima_linha_e_web_app(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row",
                        return_value=[{"text": "📱", "web_app": {"url": "https://x/#screen=permission&card=C"}}]):
            kb = self.qg._permission_keyboard("abcd1234", card_id="C" * 20)
        self.assertIn("web_app", kb["inline_keyboard"][-1][0])
        callbacks = [b["callback_data"] for b in kb["inline_keyboard"][0]]
        self.assertEqual(callbacks, ["a:abcd1234", "d:abcd1234", "l:abcd1234"])


class CardHelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="perm-mini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flag_chat_nao_posta_card(self):
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            resultado = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        self.assertEqual(resultado, "")

    def test_flag_miniapp_posta_card_com_opcoes_adl(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n0nce", "texto redigido", "Bash", "high", "motivo")
        self.assertTrue(cid)
        card = inbox.read(cid)
        self.assertEqual(card["options"], ["a", "d", "l"])
        self.assertEqual(card["payload"]["nonce"], "n0nce")
        self.assertEqual(card["payload"]["tool"], "Bash")

    def test_payload_inclui_estado_autonomo_atual(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
             mock.patch.object(self.qg, "_is_autonomous", return_value=True), \
             mock.patch.object(self.qg, "_auto_floor", return_value="balanced"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r", session_id="sid1")
        card = inbox.read(cid)
        self.assertEqual(card["payload"]["auto"], True)
        self.assertEqual(card["payload"]["floor"], "balanced")

    def test_payload_sem_session_id_usa_estado_padrao(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        card = inbox.read(cid)
        self.assertEqual(card["payload"]["auto"], False)

    def test_take_devolve_so_codigos_validos(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        inbox.answer(cid, {"decision": "X"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid), ("", ""))
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid2 = self.qg._miniapp_permission_card("n2", "t", "Bash", "high", "r")
        inbox.answer(cid2, {"decision": "d"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid2), ("d", ""))
        self.assertEqual(self.qg._miniapp_take_permission(""), ("", ""))

    def test_take_devolve_feedback_opcional_junto_do_codigo(self):
        # Fase 12 do redesign de UX (Rodada 2): anotacao de texto livre junto da decisao -- nunca
        # decide nada, so acompanha.
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        inbox.answer(cid, {"decision": "a", "feedback": "contexto extra"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid), ("a", "contexto extra"))


class ApplyRemoteStateCodeTests(unittest.TestCase):
    """Helper compartilhado entre o callback do chat e o canal de estado da Mini App. Desde
    GATE-20261104-03: A = Autonomo (balanced), O = Autonomo total (open), C = Manual; U/B de
    mensagens antigas viram O/A."""

    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def _modo(self, code, *, gravado, pinned=False, apply_ret="ligado"):
        """Aplica `code` com o estado relido apos a gravacao = (`ligado`, `gravado`)."""
        with mock.patch.object(self.qg, "_apply_autonomous", return_value=apply_ret) as m, \
                mock.patch.object(self.qg, "_floor_pinned_by_project", return_value=pinned), \
                mock.patch.object(self.qg, "_is_autonomous", return_value=True), \
                mock.patch.object(self.qg, "_auto_floor", return_value=gravado):
            ack = self.qg._apply_remote_state_code(code, "sid12345")
        return ack, m

    def test_codigo_a_liga_o_autonomo_sem_prazo(self):
        ack, m = self._modo("A", gravado="balanced")
        m.assert_called_once_with("sid12345", "on", "balanced")
        self.assertIn("sid12345", ack)
        self.assertIn(self.qg._t("mode_auto"), ack)
        self.assertNotIn(self.qg._t("mode_total"), ack)
        self.assertNotIn("expira", ack)

    def test_codigo_o_liga_o_autonomo_total(self):
        ack, m = self._modo("O", gravado="open")
        m.assert_called_once_with("sid12345", "on", "open")
        self.assertIn(self.qg._t("mode_total"), ack)

    def test_botoes_antigos_u_e_b_levam_ao_total_e_ao_autonomo(self):
        _ack, m = self._modo("U", gravado="open")
        m.assert_called_once_with("sid12345", "on", "open")
        _ack, m = self._modo("B", gravado="balanced")
        m.assert_called_once_with("sid12345", "on", "balanced")

    def test_modo_que_nao_gravou_nunca_vira_sucesso(self):
        ack, _m = self._modo("O", gravado="balanced")
        self.assertNotIn(self.qg._t("mode_total"), ack)
        self.assertIn("balanced", ack)

    def test_piso_fixado_pelo_projeto_nao_troca_de_piso(self):
        ack, m = self._modo("O", gravado="balanced", pinned=True)
        m.assert_not_called()
        self.assertIn("balanced", ack)
        # Ligar no piso do proprio projeto continua possivel.
        _ack, m = self._modo("A", gravado="balanced", pinned=True)
        m.assert_called_once_with("sid12345", "on", None)

    def test_codigo_a_com_erro_da_apply_autonomous_reporta_falha(self):
        with mock.patch.object(self.qg, "_apply_autonomous", return_value="[ERRO] falhou"):
            ack = self.qg._apply_remote_state_code("A", "sid1")
        self.assertIn("falhou", ack)

    def test_codigo_c_desliga_autonomo(self):
        with mock.patch.object(self.qg, "_apply_autonomous", return_value="desligado"), \
             mock.patch.object(self.qg, "_is_autonomous", return_value=False):
            ack = self.qg._apply_remote_state_code("C", "sid1")
        self.assertTrue(ack)

    def test_codigo_c_ainda_ligado_apos_falha_de_gravacao(self):
        with mock.patch.object(self.qg, "_apply_autonomous", return_value="tentou desligar"), \
             mock.patch.object(self.qg, "_is_autonomous", return_value=True):
            ack = self.qg._apply_remote_state_code("C", "sid1")
        self.assertTrue(ack)

    def test_codigo_o_com_excecao_nao_propaga(self):
        with mock.patch.object(self.qg, "_apply_autonomous", side_effect=RuntimeError("boom")), \
             mock.patch.object(self.qg, "_floor_pinned_by_project", return_value=False):
            ack = self.qg._apply_remote_state_code("O", "sid1")
        self.assertIn("RuntimeError", ack)


class MiniappStateChannelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="perm-mini-state-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_take_state_action_devolve_acao_valida_uma_vez(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        inbox.post_state_action(cid, "U")
        self.assertEqual(self.qg._miniapp_take_state_action(cid), "U")
        self.assertEqual(self.qg._miniapp_take_state_action(cid), "")

    def test_take_state_action_sem_card_e_vazio(self):
        self.assertEqual(self.qg._miniapp_take_state_action(""), "")

    def test_reflect_state_atualiza_payload_do_card_aberto(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        with mock.patch.object(self.qg, "_is_autonomous", return_value=True), \
             mock.patch.object(self.qg, "_auto_floor", return_value="open"):
            self.qg._miniapp_reflect_state(cid, "sid1")
        card = inbox.read(cid)
        self.assertEqual(card["payload"]["auto"], True)
        self.assertEqual(card["payload"]["floor"], "open")

    def test_reflect_state_sem_card_nao_explode(self):
        self.qg._miniapp_reflect_state("", "sid1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
