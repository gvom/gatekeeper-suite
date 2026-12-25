"""Revisão geral: ciclo e prazo da decisão do plano (GATE-20261224-01)."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import plan_gate  # noqa: E402
from plan_review import protocol, state_machine as sm, store as st, telegram  # noqa: E402


class PlanoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r13-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp})
        p.start()
        self.addCleanup(p.stop)
        self.loja = st.PlanReviewStore()
        self.addCleanup(self.loja.close)

    def pede(self, texto, canal=None):
        pedido = protocol.build_request({
            "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s", "prompt_id": "p",
            "cwd": "/x", "permission_mode": "plan", "transcript_path": "",
            "tool_input": {"plan": texto, "planFilePath": "/p.md"}})
        return plan_gate.resolve(pedido, store=self.loja, channel=canal)

    def captura(self):
        ciclo, rev, _ = self.loja.capture(session_id="s", prompt_id="p", cwd="/x", plan="# A")
        return ciclo.cycle_id, rev.revision_hash

    def test_voltar_a_um_plano_ja_aprovado_pergunta_de_novo(self):
        ciclo, rev = self.captura()
        self.loja.set_state(ciclo, sm.WAITING_USER)
        self.loja.record_approval(ciclo, rev, kind="USER_EXECUTE", actor="1")
        self.pede("# B")
        self.assertEqual(self.pede("# A").kind, protocol.DEFER)

    def test_falha_do_painel_nao_impede_o_dono_de_decidir(self):
        ciclo, _rev = self.captura()
        self.loja.set_state(ciclo, sm.REVIEWING)
        self.loja.set_state(ciclo, sm.BLOCKED_INFRA)
        canal = mock.Mock()
        canal.available.return_value = True
        canal.ask_decision.return_value = telegram.Answer(kind=telegram.EXECUTE)
        self.assertEqual(self.pede("# A", canal).kind, protocol.ALLOW)

    def canal(self, gasto, orcamento):
        agora = [1000.0]
        ponte = mock.Mock(_last_inbox_answer=None)

        def pergunta(*_a, **_k):
            agora[0] += gasto
            return telegram.MODIFY
        ponte.ask.side_effect = pergunta
        canal = telegram.PlanDecisionChannel(ponte, timeout_s=300, clock=lambda: agora[0], budget_s=orcamento)
        canal.ask_text = mock.Mock(return_value="mude")
        return canal

    def test_a_espera_inteira_cabe_no_teto_do_gancho(self):
        canal = self.canal(290, 390)
        self.assertEqual(canal.ask_decision("?").feedback, "mude")
        self.assertAlmostEqual(canal.ask_text.call_args.kwargs["timeout_s"], 100, delta=1)
        self.assertAlmostEqual(canal.remaining(), 100, delta=1)

    def test_sem_tempo_nao_espera_o_texto(self):
        canal = self.canal(388, 390)
        self.assertEqual(canal.ask_decision("?").kind, telegram.MODIFY)
        canal.ask_text.assert_not_called()

    def test_ao_lado_do_dialogo_nao_ha_teto(self):
        canal = self.canal(290, None)
        canal.ask_decision("?")
        self.assertEqual(canal.ask_text.call_args.kwargs["timeout_s"], 300)
        self.assertIsNone(canal.remaining())


if __name__ == "__main__":
    unittest.main()
