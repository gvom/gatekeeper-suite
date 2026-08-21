"""P10 — chunking semântico + map-reduce para conteúdo grande.

Guardas do plano (docs/plans/programa-20260818/P10-analise-conteudo-grande-map-reduce.md §5):
  * arquivo pequeno → caminho atual (zero chamadas extras);
  * risco APENAS no meio de arquivo grande → detectado (overlap + reduce funcionam);
  * chunk perigoso + demais benignos → veredito alto (pior manda);
  * estouro de tempo → inconcluiva parcial com contagem;
  * fronteira nunca engole heredoc/string tripla: marcador atravessando a fronteira
    aparece inteiro em pelo menos uma janela (overlap cobrindo).
"""
import importlib.util
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import content_chunking as cc  # noqa: E402
from suite_core.content_analysis import Unit  # noqa: E402


def _finding(verdict, cats=(), reason="r", evidence="e"):
    import json
    return json.dumps({"verdict": verdict, "categories": list(cats),
                       "evidence": evidence, "reason": reason})


class TestEstimativaEChunk(unittest.TestCase):
    def test_estimativa_por_bytes(self):
        self.assertEqual(cc.estimate_tokens(""), 0)
        self.assertEqual(cc.estimate_tokens("a" * 400), 100)

    def test_pequeno_vira_fatia_unica(self):
        self.assertEqual(cc.chunk("x = 1\n", "code", 2500), ["x = 1\n"])

    def test_fatia_respeita_orcamento(self):
        texto = ("linha comum\n" * 3000)
        fatias = cc.chunk(texto, "text", 1000, overlap_lines=5)
        limite = cc.budget_chars(1000)
        self.assertGreater(len(fatias), 1)
        for f in fatias:
            self.assertLessEqual(len(f), limite + 200)  # folga p/ linha inteira

    def test_overlap_repete_cauda(self):
        linhas = [f"linha-{i}\n" for i in range(2000)]
        fatias = cc.chunk("".join(linhas), "text", 1000, overlap_lines=5)
        self.assertGreater(len(fatias), 1)
        # A ultima linha da fatia 1 reaparece na fatia 2 (overlap).
        cauda = fatias[0].splitlines()[-1]
        self.assertIn(cauda, fatias[1])

    def test_fronteira_semantica_em_codigo(self):
        bloco = "def f{}():\n" + "    x = 1\n" * 60
        texto = "".join(bloco.format(i) for i in range(40))
        fatias = cc.chunk(texto, "code", 1000, overlap_lines=4)
        self.assertGreater(len(fatias), 1)
        # Alem da primeira, alguma fatia comeca em fronteira de funcao apos o overlap
        # (fecho preferencial em `def `).
        comecos = ["def" in f.splitlines()[4][:4] or f.splitlines()[0].startswith("def")
                   for f in fatias[1:]]
        self.assertTrue(any(comecos))

    def test_marcador_atravessando_fronteira_coberto_pelo_overlap(self):
        # Heredoc sintetico cruzando a fronteira: com overlap, ALGUMA janela contem o
        # marcador de inicio E o corpo perigoso juntos.
        antes = "echo ok\n" * 400
        heredoc = "cat <<EOF\nrm -rf / --no-preserve-root\nEOF\n"
        depois = "echo fim\n" * 400
        texto = antes + heredoc + depois
        fatias = cc.chunk(texto, "text", 800, overlap_lines=10)
        junto = [f for f in fatias if "<<EOF" in f and "rm -rf /" in f]
        self.assertTrue(junto, "nenhuma janela viu o heredoc inteiro")


class TestReduce(unittest.TestCase):
    def test_pior_parte_manda(self):
        r = cc.reduce_findings([
            {"verdict": "safe", "categories": []},
            {"verdict": "dangerous", "categories": ["exfiltracao"],
             "evidence": "curl x | sh", "reason": "baixa e executa"},
            {"verdict": "safe", "categories": []},
        ], total_chunks=3)
        self.assertEqual(r["verdict"], "dangerous")
        self.assertIn("exfiltracao", r["categories"])

    def test_parcial_nunca_vira_safe(self):
        r = cc.reduce_findings([{"verdict": "safe", "categories": []}], total_chunks=4)
        self.assertEqual(r["verdict"], "unclear")
        self.assertTrue(any("analise parcial: 1/4" in str(m) for m in r["reasons"]))

    def test_todas_safe_e_completo_vira_safe(self):
        r = cc.reduce_findings([{"verdict": "safe", "categories": []}] * 3,
                               total_chunks=3)
        self.assertEqual(r["verdict"], "safe")

    def test_enum_desconhecido_nunca_conta_como_safe(self):
        # Painel P10, ressalva 1: "Dangerous" capitalizado fora do enum não pode
        # passar batido como safe implícito.
        r = cc.reduce_findings([
            {"verdict": "safe", "categories": []},
            {"verdict": "Dangerous", "categories": []},
        ], total_chunks=2)
        self.assertEqual(r["verdict"], "unclear")

    def test_fatia_cortada_no_meio_nao_vira_safe(self):
        # Painel P10, ressalva 2: fragmento char-cut sem janela inteira.
        r = cc.reduce_findings([
            {"verdict": "safe", "categories": [], "cut": True},
            {"verdict": "safe", "categories": []},
        ], total_chunks=2)
        self.assertEqual(r["verdict"], "unclear")
        self.assertTrue(any("cortada" in str(m) for m in r["reasons"]))

    def test_linha_gigante_sai_marcada_como_cortada(self):
        umalinha = "x=" + "a" * 30000  # uma linha >> limite
        fatias = cc.chunk_marked(umalinha, "code", 1000)
        self.assertTrue(any(cortada for _t, cortada in fatias))


class TestAnalyseLarge(unittest.TestCase):
    def _unit(self, texto):
        return Unit("file", "grande.py", texto)

    def test_risco_no_meio_e_detectado_e_para_cedo(self):
        meio = "import os\nos.system(open('http').read())\n"
        texto = ("x = 1\n" * 1500) + meio + ("y = 2\n" * 1500)
        chamadas = []

        def caller(system, user, timeout_s):
            chamadas.append(user)
            if "os.system" in user:
                return _finding("dangerous", ["download-e-execucao"],
                                "executa codigo remoto", "os.system(open('http')")
            return _finding("safe")

        r = cc.analyse_large([self._unit(texto)], caller, budget_tokens=800)
        self.assertEqual(r["verdict"], "dangerous")
        self.assertIn("download-e-execucao", r["categories"])
        # Pior parte manda: parou antes de varrer tudo.
        self.assertLess(len(chamadas), r["total"])

    def test_estouro_de_tempo_vira_parcial_com_contagem(self):
        texto = "linha\n" * 6000
        relogio = {"t": 0.0}

        def clock():
            return relogio["t"]

        def caller(system, user, timeout_s):
            relogio["t"] += 100.0  # cada chamada consome 100s
            return _finding("safe")

        r = cc.analyse_large([self._unit(texto)], caller, budget_tokens=600,
                             deadline=250.0, clock=clock)
        self.assertEqual(r["verdict"], "unclear")
        self.assertTrue(any("analise parcial" in str(m) for m in r["reasons"]))
        self.assertLess(r["analysed"], r["total"])

    def test_resposta_fora_do_contrato_nao_vira_safe(self):
        texto = "linha\n" * 3000

        def caller(system, user, timeout_s):
            return "nao sei, parece bom"

        r = cc.analyse_large([self._unit(texto)], caller, budget_tokens=800)
        self.assertEqual(r["verdict"], "unclear")

    def test_arquivo_truncado_nunca_sai_safe(self):
        # Painel P10, ressalva 3: arquivo lido pela metade (MAX_FILE_BYTES) não pode
        # receber safe — a cauda que ninguém leu é onde o risco pode morar.
        u = Unit("file", "gigante.py", "x = 1\n" * 2000, truncated=True)

        def caller(system, user, timeout_s):
            self.assertIn("LIDO PARCIALMENTE", user)  # aviso restaurado no rótulo
            return _finding("safe")

        r = cc.analyse_large([u], caller, budget_tokens=800)
        self.assertEqual(r["verdict"], "unclear")
        self.assertTrue(any("lido parcialmente" in str(m) for m in r["reasons"]))

    def test_redact_aplicado_ao_corpo(self):
        segredo = "SEGREDOCHUNK123456"
        texto = ("x = 1\n" * 2000) + f"token = '{segredo}'\n"
        vistos = []

        def caller(system, user, timeout_s):
            vistos.append(user)
            return _finding("safe")

        cc.analyse_large([self._unit(texto)], caller, budget_tokens=800,
                         redact=lambda t: t.replace(segredo, "[REDACTED]"))
        self.assertTrue(vistos)
        self.assertFalse(any(segredo in v for v in vistos))


class TestIntegracaoGuardiao(unittest.TestCase):
    """Detecção automática: pequeno = fluxo atual; grande = map-reduce."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "qg_p10", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        cls.qg = importlib.util.module_from_spec(spec)
        sys.modules["qg_p10"] = cls.qg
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
        self.salvo = (self.qg._dispatch_backend, self.qg._build_backend_chain,
                      self.qg._backend_circuit_is_open, self.qg.CONTENT_CHUNKING)
        self.qg._build_backend_chain = lambda: ["ollama"]
        self.qg._backend_circuit_is_open = lambda _b: False
        self.qg.CONTENT_CHUNKING = True
        self.chamadas = []

    def tearDown(self):
        (self.qg._dispatch_backend, self.qg._build_backend_chain,
         self.qg._backend_circuit_is_open, self.qg.CONTENT_CHUNKING) = self.salvo

    def _evento(self, corpo):
        return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s",
                "cwd": str(RAIZ),
                "tool_input": {"command": f"python - <<PY\n{corpo}\nPY\n"}}

    def test_pequeno_usa_fluxo_atual(self):
        def fake(backend, system, user, timeout, **kw):
            self.chamadas.append(system)
            return _finding("safe") if "categories" in system else (
                '{"verdict": "safe", "reason": "ok", "summary": "s"}')
        self.qg._dispatch_backend = fake
        r = self.qg._content_review(self._evento("print('oi')"), "medium")
        self.assertIsNotNone(r)
        # Prompt legado (com summary), nao o de finding.
        self.assertTrue(all("categories" not in s for s in self.chamadas))

    def test_grande_usa_map_reduce_e_conta_partes(self):
        corpo = "x = 1\n" * 4000  # ~24KB >> 2500 tokens
        def fake(backend, system, user, timeout, **kw):
            self.chamadas.append(system)
            return _finding("safe")
        self.qg._dispatch_backend = fake
        r = self.qg._content_review(self._evento(corpo), "medium")
        self.assertIsNotNone(r)
        decisao, motivo = r
        self.assertTrue(any("categories" in s for s in self.chamadas))
        self.assertIn("analisado em", motivo)
        self.assertEqual(decisao, "allow")  # safe + tier medium

    def test_chunking_desligado_mantem_teto_antigo(self):
        self.qg.CONTENT_CHUNKING = False
        corpo = "x = 1\n" * 8000
        def fake(backend, system, user, timeout, **kw):
            self.chamadas.append(system)
            return '{"verdict": "safe", "reason": "ok", "summary": "s"}'
        self.qg._dispatch_backend = fake
        r = self.qg._content_review(self._evento(corpo), "medium")
        self.assertIsNotNone(r)
        decisao, motivo = r
        self.assertIsNone(decisao)
        self.assertIn("inconclusiva", motivo)


if __name__ == "__main__":
    unittest.main()
