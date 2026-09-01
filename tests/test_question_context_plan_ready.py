"""P09 — contexto do terminal no AskUserQuestion remoto + aviso "plano pronto".

Guardas do plano (docs/plans/programa-20260818/P09-contexto-no-ask-e-aviso-plano-pronto.md §5):
  t11: pergunta com texto precedente → mensagem contém o trecho (fake transcript);
       transcript ilegível → pergunta vai mesmo assim; contexto passa por redact()
       (segredo no texto não vaza); orçamento respeitado.
  t12: ExitPlanMode interceptado → 1 notificação-rótulo (dedup por sessão+plano);
       preferência desligada → nada.
"""
import importlib.util
import json
import os
import sys
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location(
        "qg_p09", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_p09"] = mod
    spec.loader.exec_module(mod)
    return mod


class BaseP09(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.qg = type(self).qg

    def transcript(self, tmpdir, linhas):
        path = os.path.join(tmpdir, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for l in linhas:
                f.write(json.dumps(l, ensure_ascii=False) + "\n")
        return path


class TestContextoTranscript(BaseP09):
    def _linhas(self, texto):
        return [
            {"type": "user", "message": {"content": "pergunta do dono"}},
            {"type": "assistant",
             "message": {"content": [{"type": "text", "text": texto}]}},
            {"type": "assistant",
             "message": {"content": [{"type": "tool_use", "name": "AskUserQuestion"}]}},
        ]

    def test_extrai_texto_precedente_pulando_turno_so_tool_use(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = self.transcript(d, self._linhas("Fase 1 — painel aprovou 3-0. Aplico?"))
            ctx = self.qg._question_transcript_context({"transcript_path": path})
        self.assertIn("painel aprovou 3-0", ctx)

    def test_redact_no_contexto(self):
        import tempfile
        segredo = "SEGREDOTX12345678"
        with tempfile.TemporaryDirectory() as d:
            path = self.transcript(d, self._linhas(f"relatorio password={segredo} fim"))
            ctx = self.qg._question_transcript_context({"transcript_path": path})
        self.assertNotIn(segredo, ctx)
        self.assertIn("fim", ctx)

    def test_orcamento_respeitado_pela_cauda(self):
        import tempfile
        salvo = self.qg.QUESTION_CONTEXT_CHARS
        try:
            self.qg.QUESTION_CONTEXT_CHARS = 40
            with tempfile.TemporaryDirectory() as d:
                path = self.transcript(d, self._linhas("A" * 200 + " FINAL-DO-TEXTO"))
                ctx = self.qg._question_transcript_context({"transcript_path": path})
            self.assertLessEqual(len(ctx), 40)
            self.assertIn("FINAL-DO-TEXTO", ctx)  # cauda, nao cabeca
        finally:
            self.qg.QUESTION_CONTEXT_CHARS = salvo

    def test_transcript_ilegivel_devolve_vazio(self):
        ctx = self.qg._question_transcript_context(
            {"transcript_path": r"C:\nao\existe\transcript.jsonl"})
        self.assertEqual(ctx, "")

    def test_desligado_por_orcamento_zero(self):
        salvo = self.qg.QUESTION_CONTEXT_CHARS
        try:
            self.qg.QUESTION_CONTEXT_CHARS = 0
            ctx = self.qg._question_transcript_context({"transcript_path": "x"})
            self.assertEqual(ctx, "")
        finally:
            self.qg.QUESTION_CONTEXT_CHARS = salvo


class TestMensagemComContexto(BaseP09):
    def _q(self):
        return {"header": "Aplicar", "question": "Aplico no repositório?",
                "options": [{"label": "Sim", "description": "aplica"},
                            {"label": "Não", "description": "aborta"}]}

    def test_contexto_acima_da_pergunta_em_blockquote(self):
        q = self._q()
        texto = self.qg._question_message(q, 0, 1, q["options"], None, "CTX-MARCA")
        self.assertIn("CTX-MARCA", texto)
        self.assertIn("<blockquote expandable>🧾", texto)
        self.assertLess(texto.index("CTX-MARCA"), texto.index("Aplico"))
        self.assertIn("Aplico no repositório?", texto)

    def test_sem_contexto_mensagem_igual_de_antes(self):
        q = self._q()
        com = self.qg._question_message(q, 0, 1, q["options"], None, "")
        self.assertNotIn("🧾", com)
        self.assertIn("Aplico no repositório?", com)

    def test_teto_corta_contexto_nunca_a_pergunta(self):
        q = self._q()
        gigante = "X" * (self.qg.QUESTION_TEXT_MAX * 2)
        texto = self.qg._question_message(q, 0, 1, q["options"], None, gigante)
        self.assertLessEqual(len(texto), self.qg.QUESTION_TEXT_MAX + 1)
        self.assertIn("Aplico no repositório?", texto)
        self.assertIn("1. <b>Sim</b>", texto)


class TestEnvioComContexto(BaseP09):
    def test_sendmessage_carrega_o_contexto(self):
        qg = self.qg
        salvo = (qg.REMOTE_TOKEN, qg.REMOTE_CHAT_ID, qg._tg_api)
        enviados = []

        def _tg(m, p, t, **_kw):
            if m == "sendMessage":
                enviados.append(p)
                return {"ok": True, "result": {"message_id": 9}}
            if m == "getUpdates":
                return {"ok": True, "result": []}
            return {"ok": True}

        qg.REMOTE_TOKEN, qg.REMOTE_CHAT_ID, qg._tg_api = "mock", "123", _tg
        try:
            q = {"header": "H", "question": "Q?",
                 "options": [{"label": "A"}, {"label": "B"}]}
            res = qg._question_ask_remote([q], time.time() + 0.6, "CTX-NO-FIO")
            self.assertIsNone(res)  # prazo curto sem resposta → terminal
            self.assertTrue(enviados)
            self.assertIn("CTX-NO-FIO", enviados[0].get("text", ""))
        finally:
            qg.REMOTE_TOKEN, qg.REMOTE_CHAT_ID, qg._tg_api = salvo


class TestPlanoPronto(BaseP09):
    def setUp(self):
        super().setUp()
        qg = self.qg
        # Default do produto virou en (2026-08-20); estes testes assertam
        # literais pt — idioma FIXADO, com cache do modulo resetado.
        import os as _os
        self._lang_anterior = _os.environ.get("GATEKEEPER_UI_LANGUAGE")
        _os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        self.qg._UI_LANG = None
        self.addCleanup(lambda: (_os.environ.update(
            {"GATEKEEPER_UI_LANGUAGE": self._lang_anterior})
            if self._lang_anterior else
            _os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)))
        self.addCleanup(lambda: setattr(self.qg, "_UI_LANG", None))
        self.salvo = (qg.REMOTE_ENABLED, qg.REMOTE_TOKEN, qg.REMOTE_CHAT_ID,
                      qg.NOTIFY_PLAN_READY, qg.PLAN_NOTIFY_FILE, qg._tg_api)
        self.enviados = []

        def _tg(m, p, t, **_kw):
            if m == "sendMessage":
                self.enviados.append(p)
                return {"ok": True, "result": {"message_id": 3}}
            return {"ok": True}

        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="p09-plan-")
        qg.REMOTE_ENABLED, qg.REMOTE_TOKEN, qg.REMOTE_CHAT_ID = True, "mock", "123"
        qg.NOTIFY_PLAN_READY = True
        qg.PLAN_NOTIFY_FILE = os.path.join(self.tmp, "plan_notify.json")
        qg._tg_api = _tg

    def tearDown(self):
        (self.qg.REMOTE_ENABLED, self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID,
         self.qg.NOTIFY_PLAN_READY, self.qg.PLAN_NOTIFY_FILE, self.qg._tg_api) = self.salvo

    def _ev(self, plan="# Plano X", sid="a" * 36):
        return {"hook_event_name": "PreToolUse", "session_id": sid,
                "cwd": str(RAIZ), "tool_name": "ExitPlanMode",
                "tool_input": {"plan": plan}}

    def test_um_rotulo_por_sessao_plano(self):
        self.qg._notify_plan_ready(self._ev())
        self.qg._notify_plan_ready(self._ev())          # 2a passagem (PermissionRequest)
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("plano pronto", self.enviados[0]["text"])

    def test_snapshot_sem_miniapp_nao_tem_reply_markup(self):
        self.qg._notify_plan_ready(self._ev())
        self.assertEqual(set(self.enviados[0]), {"chat_id", "text"})

    def test_com_miniapp_ganha_uma_linha_web_app(self):
        linha = [{"text": "📱 Abrir na Mini App", "web_app": {"url": "https://a/#screen=plan&card=&api="}}]
        original = self.qg._miniapp_row
        self.qg._miniapp_row = lambda screen, **kw: linha if screen == "plan" else None
        try:
            self.qg._notify_plan_ready(self._ev())
        finally:
            self.qg._miniapp_row = original
        self.assertEqual(self.enviados[0]["reply_markup"], {"inline_keyboard": [linha]})
        self.assertIn("plano pronto", self.enviados[0]["text"])

    def test_plano_diferente_avisa_de_novo(self):
        self.qg._notify_plan_ready(self._ev(plan="# A"))
        self.qg._notify_plan_ready(self._ev(plan="# B"))
        self.assertEqual(len(self.enviados), 2)

    def test_preferencia_desligada_nada(self):
        self.qg.NOTIFY_PLAN_READY = False
        self.qg._notify_plan_ready(self._ev())
        self.assertEqual(self.enviados, [])

    def test_remoto_desligado_nada(self):
        self.qg.REMOTE_ENABLED = False
        self.qg._notify_plan_ready(self._ev())
        self.assertEqual(self.enviados, [])

    def test_falha_de_envio_nao_queima_o_dedup(self):
        def _tg_falha(m, p, t, **_kw):
            return {"ok": False, "description": "boom"}
        self.qg._tg_api = _tg_falha
        self.qg._notify_plan_ready(self._ev())
        self.assertFalse(os.path.exists(self.qg.PLAN_NOTIFY_FILE))


if __name__ == "__main__":
    unittest.main()
