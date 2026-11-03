"""P11 — modo live: espelho do terminal no Telegram, 1 mensagem por sessão.

Cobre a lista do plano §6: criação silenciosa (disable_notification=True SÓ no
sendMessage do live), edição sem o parâmetro, recriação silenciosa, não-regressão dos
sendMessage alheios, multi-sessão, hash, throttle, live desligado, falha de broker sem
atrasar a ferramenta, renderização (texto do assistant, tool colapsado, sem resultado,
redact, orçamento).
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

from suite_core import live_mirror as lm  # noqa: E402


def _transcript(tmpdir, linhas):
    path = os.path.join(tmpdir, "t.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for l in linhas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    return path


def _assistant(*blocos):
    return {"type": "assistant", "message": {"content": list(blocos)}}


class ApiFake:
    def __init__(self, respostas=None):
        self.chamadas = []
        self.respostas = list(respostas or [])
        self.proximo_mid = 100

    def __call__(self, metodo, params, timeout):
        self.chamadas.append((metodo, dict(params), timeout))
        if self.respostas:
            return self.respostas.pop(0)
        if metodo == "sendMessage":
            self.proximo_mid += 1
            return {"ok": True, "result": {"message_id": self.proximo_mid}}
        return {"ok": True}


class TestRenderActivity(unittest.TestCase):
    """Rodada 11: o live da Mini App ficava parado durante ferramentas longas e subagentes."""

    def _linhas(self):
        return [
            _assistant({"type": "tool_use", "name": "Bash", "input": {"command": "pytest -q"}}),
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "content": "\n  42 passed in 3s\nmais"}]}},
        ]

    def test_resultado_so_com_activity(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = _transcript(d, self._linhas())
            self.assertNotIn("42 passed", lm.render(path))  # chat do Telegram: igual a antes
            self.assertIn("  ⎿ 42 passed in 3s", lm.render(path, activity=True))

    def test_subagente_ativo_aparece(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = _transcript(d, self._linhas())
            pasta = os.path.join(d, "t", "subagents")
            os.makedirs(pasta)
            _transcript(pasta, [_assistant({"type": "tool_use", "name": "Grep",
                                            "input": {"pattern": "def render"}})])
            texto = lm.render(path, activity=True)
            self.assertIn("↳ subagente ● Grep(def render)", texto)
            self.assertNotIn("subagente", lm.render(path))


class TestRender(unittest.TestCase):
    def test_texto_e_tool_colapsado_sem_resultado(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = _transcript(d, [
                {"type": "user", "message": {"content": "faz ai"}},
                _assistant({"type": "text", "text": "Atualizando o i18n agora."},
                           {"type": "tool_use", "name": "Update",
                            "input": {"file_path": "suite_core\\i18n.py"}}),
                {"type": "tool_result", "content": "SEGREDO-DO-RESULTADO"},
                _assistant({"type": "text", "text": "Pronto, rótulos trocados."}),
            ])
            texto = lm.render(path)
        self.assertIn("Atualizando o i18n agora.", texto)
        self.assertIn("● Update(suite_core\\i18n.py)", texto)
        self.assertIn("Pronto, rótulos trocados.", texto)
        self.assertNotIn("SEGREDO-DO-RESULTADO", texto)
        self.assertNotIn("faz ai", texto)

    def test_redact_e_orcamento(self):
        import tempfile
        segredo = "SEGREDOLIVE1234567"
        with tempfile.TemporaryDirectory() as d:
            path = _transcript(d, [
                _assistant({"type": "text", "text": "A" * 5000 +
                            f" password={segredo} FIM-DA-CAUDA"}),
            ])
            texto = lm.render(
                path, budget=200,
                redact=lambda t: t.replace(segredo, "[REDACTED]"))
        self.assertLessEqual(len(texto), 200)
        self.assertNotIn(segredo, texto)
        self.assertIn("FIM-DA-CAUDA", texto)

    def test_transcript_invalido_devolve_vazio(self):
        self.assertEqual(lm.render(r"C:\nao\existe.jsonl"), "")
        self.assertEqual(lm.render("arquivo.txt"), "")


class BasePush(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.mkdtemp(prefix="live-")
        self._salvo = lm.live_dir
        lm.live_dir = lambda: self._tmp

    def tearDown(self):
        lm.live_dir = self._salvo


class TestPush(BasePush):
    def test_criacao_silenciosa_depois_edicao_sem_o_parametro(self):
        api = ApiFake()
        r1 = lm.push("sid-a", "🖥 x|sid-a · 10:00", "primeiro", api, "123",
                     throttle_s=0.0)
        self.assertEqual(r1, "sent")
        metodo, params, _t = api.chamadas[0]
        self.assertEqual(metodo, "sendMessage")
        self.assertIs(params.get("disable_notification"), True)

        r2 = lm.push("sid-a", "🖥 x|sid-a · 10:00", "segundo", api, "123",
                     throttle_s=0.0)
        self.assertEqual(r2, "edited")
        metodo, params, _t = api.chamadas[1]
        self.assertEqual(metodo, "editMessageText")
        self.assertNotIn("disable_notification", params)
        self.assertEqual(params.get("message_id"), 101)

    def test_recriacao_silenciosa_quando_mensagem_sumiu(self):
        api = ApiFake()
        lm.push("sid-a", "c", "um", api, "123", throttle_s=0.0)
        api.respostas = [
            {"ok": False, "description": "Bad Request: message to edit not found"},
        ]
        r = lm.push("sid-a", "c", "dois", api, "123", throttle_s=0.0)
        self.assertEqual(r, "resent")
        metodo, params, _t = api.chamadas[-1]
        self.assertEqual(metodo, "sendMessage")
        self.assertIs(params.get("disable_notification"), True)

    def test_not_modified_conta_como_sucesso(self):
        api = ApiFake()
        lm.push("sid-a", "c", "um", api, "123", throttle_s=0.0)
        api.respostas = [
            {"ok": False, "description": "Bad Request: message is not modified"},
        ]
        r = lm.push("sid-a", "c", "dois", api, "123", throttle_s=0.0)
        self.assertEqual(r, "edited")

    def test_multi_sessao_cada_uma_na_propria_mensagem(self):
        api = ApiFake()
        lm.push("sid-a", "ca", "texto a", api, "123", throttle_s=0.0)
        lm.push("sid-b", "cb", "texto b", api, "123", throttle_s=0.0)
        lm.push("sid-a", "ca", "texto a2", api, "123", throttle_s=0.0)
        lm.push("sid-b", "cb", "texto b2", api, "123", throttle_s=0.0)
        edits = [(m, p) for m, p, _t in api.chamadas if m == "editMessageText"]
        self.assertEqual(len(edits), 2)
        mids = {p["message_id"] for _m, p in edits}
        self.assertEqual(len(mids), 2)  # dois message_ids distintos
        # A edicao com "texto a2" foi na mensagem criada para sid-a (101), nunca na de b.
        for _m, p in edits:
            if "texto a2" in p["text"]:
                self.assertEqual(p["message_id"], 101)
            if "texto b2" in p["text"]:
                self.assertEqual(p["message_id"], 102)

    def test_hash_texto_identico_nao_edita(self):
        api = ApiFake()
        lm.push("sid-a", "c", "mesmo", api, "123", throttle_s=0.0)
        r = lm.push("sid-a", "c", "mesmo", api, "123", throttle_s=0.0)
        self.assertEqual(r, "skipped-same")
        self.assertEqual(len(api.chamadas), 1)

    def test_throttle_3_pushes_em_1s_geram_1_chamada_pos_criacao(self):
        api = ApiFake()
        relogio = {"t": 1000.0}
        lm.push("sid-a", "c", "v0", api, "123", throttle_s=3.0,
                clock=lambda: relogio["t"])
        for i in range(3):
            relogio["t"] += 0.3
            lm.push("sid-a", "c", f"v{i + 1}", api, "123", throttle_s=3.0,
                    clock=lambda: relogio["t"])
        self.assertEqual(len(api.chamadas), 1)  # so a criacao; edits todos throttled
        relogio["t"] += 3.1
        r = lm.push("sid-a", "c", "final", api, "123", throttle_s=3.0,
                    clock=lambda: relogio["t"])
        self.assertEqual(r, "edited")
        self.assertEqual(len(api.chamadas), 2)

    def test_falha_de_transporte_vira_classe_nunca_excecao(self):
        def api_explode(m, p, t):
            raise OSError("broker fora")
        r = lm.push("sid-a", "c", "x", api_explode, "123", throttle_s=0.0)
        self.assertTrue(r.startswith("error:"))


class TestGanchoGatekeeper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "qg_p11", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        cls.qg = importlib.util.module_from_spec(spec)
        sys.modules["qg_p11"] = cls.qg
        spec.loader.exec_module(cls.qg)

    def setUp(self):
        self.qg = type(self).qg
        # Default do produto virou en (2026-08-20); os asserts sao literais pt.
        self._lang_anterior = os.environ.get("GATEKEEPER_UI_LANGUAGE")
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        self.qg._UI_LANG = None
        self.addCleanup(lambda: (os.environ.update(
            {"GATEKEEPER_UI_LANGUAGE": self._lang_anterior})
            if self._lang_anterior else
            os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)))
        self.addCleanup(lambda: setattr(self.qg, "_UI_LANG", None))
        self.salvo = (self.qg.LIVE_ENV, self.qg.REMOTE_ENABLED, self.qg.REMOTE_TOKEN,
                      self.qg.REMOTE_CHAT_ID, self.qg._tg_api)
        self.chamadas = []
        self.qg._tg_api = lambda m, p, t, **kw: self.chamadas.append(m) or {"ok": True}

    def tearDown(self):
        (self.qg.LIVE_ENV, self.qg.REMOTE_ENABLED, self.qg.REMOTE_TOKEN,
         self.qg.REMOTE_CHAT_ID, self.qg._tg_api) = self.salvo

    def test_live_desligado_zero_chamadas(self):
        self.qg.LIVE_ENV = "false"
        self.qg.REMOTE_ENABLED = True
        self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID = "mock", "123"
        self.qg._live_push({"session_id": "s", "transcript_path": "x.jsonl"})
        self.assertEqual(self.chamadas, [])

    def test_falha_nao_atrasa_a_ferramenta(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = _transcript(d, [_assistant({"type": "text", "text": "oi"})])
            self.qg.LIVE_ENV = "true"
            self.qg.REMOTE_ENABLED = True
            self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID = "mock", "123"

            def api_lenta_explode(m, p, t, **kw):
                raise OSError("transporte caiu")
            self.qg._tg_api = api_lenta_explode
            t0 = time.perf_counter()
            self.qg._live_push({"session_id": "s2", "transcript_path": path,
                                "cwd": str(RAIZ)})
            dur = time.perf_counter() - t0
        self.assertLess(dur, 2.0)  # nunca atrasa: sem retry, falha engolida

    def test_espelho_de_padroes_de_redacao_nao_derivou(self):
        # Painel P11, ressalva 1: o stop_verifier redige com a COPIA em
        # suite_core.secret_patterns; este teste compara pattern-a-pattern com a
        # fonte no gatekeeper (mesmo contrato do espelho _FALLBACK_PT do i18n).
        from suite_core import secret_patterns as sp
        fonte = self.qg.SECRET_REDACTION_PATTERNS
        self.assertEqual(len(sp.SECRET_REDACTION_PATTERNS), len(fonte))
        for (pe, re_), (pf, rf) in zip(sp.SECRET_REDACTION_PATTERNS, fonte):
            self.assertEqual(pe.pattern, pf.pattern)
            self.assertEqual(pe.flags, pf.flags)
            self.assertEqual(re_, rf)

    def test_throttle_env_malformada_nao_derruba_o_import(self):
        # Painel P11, ressalva 5: valor NAO-numerico (sem segredo nenhum aqui) na env
        # de throttle nao pode derrubar o import do guardiao inteiro.
        import importlib.util as ilu
        import os as _os
        _os.environ["GATEKEEPER_LIVE_THROTTLE"] = "abc"
        try:
            spec = ilu.spec_from_file_location(
                "qg_p11_env", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
            mod = ilu.module_from_spec(spec)
            spec.loader.exec_module(mod)  # nao pode levantar
            self.assertEqual(mod.LIVE_THROTTLE_S, 3.0)
        finally:
            _os.environ.pop("GATEKEEPER_LIVE_THROTTLE", None)

    def test_gk_live_on_pelo_comando_de_chat_completo(self):
        # Rodada 4, Fase 4: `_PROMPT_CMD_RE` nao reconhecia `live` -- `/gk live on` digitado no
        # chat nunca chegava a `_handle_prompt_command`'s dispatch (que ja tratava o verbo como
        # existente), porque o regex de entrada devolvia None antes. Bug real, nao cosmetico.
        self.qg.LIVE_ENV = ""
        resposta = self.qg._handle_prompt_command({"prompt": "/gk live on", "session_id": "s"})
        self.assertIsNotNone(resposta, "/gk live on precisa ser reconhecido como comando")
        self.assertIn("ligado", resposta)
        self.assertTrue(self.qg._live_enabled())

    def test_gk_live_off_pelo_comando_de_chat_completo(self):
        self.qg.LIVE_ENV = ""
        self.qg._apply_live("on")
        resposta = self.qg._handle_prompt_command({"prompt": "gk live off", "session_id": "s"})
        self.assertIsNotNone(resposta)
        self.assertIn("desligado", resposta)

    def test_gk_live_on_off_status(self):
        self.qg.LIVE_ENV = ""
        r = self.qg._apply_live("on")
        self.assertIn("ligado", r)
        self.assertTrue(self.qg._live_enabled())
        r = self.qg._apply_live("status")
        self.assertIn("ativo", r)
        r = self.qg._apply_live("off")
        self.assertIn("desligado", r)
        self.assertFalse(self.qg._live_enabled())


if __name__ == "__main__":
    unittest.main()
