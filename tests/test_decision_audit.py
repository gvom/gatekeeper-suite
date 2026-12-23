"""P05 — Log diário de decisões de permissão + GC de `pending` órfão da store.

Guardas do plano (docs/plans/programa-20260818/P05-log-diario-permissoes-gc-store.md §5):
  * decisão → 1 linha JSONL com `source` correto vindo do call site (teste por fonte);
  * PreToolUse+PermissionRequest do mesmo call → mesma chave de correlação;
  * retenção: arquivo de 8 dias some na próxima escrita;
  * gravação sempre-on; `decisions` com TRACE off → aviso; TRACE on → lê;
  * redact() ANTES do truncamento: segredo na cauda (>500) não vaza metade;
  * `decisions --date '../../X'` → rejeitado;
  * GC: `pending` órfão velho → `expired` (fila do sweep); recente/expired intactos;
  * allow por fast-path → `tier: null` (sem recomputar AST);
  * cache/pré-filtro → linha sem `chain`, com `source` que explica o caminho.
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


def _carrega_guardiao():
    spec = importlib.util.spec_from_file_location(
        "qg_audit", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_audit"] = mod
    spec.loader.exec_module(mod)
    return mod


class BaseAuditoria(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega_guardiao()

    def setUp(self):
        self.qg = type(self).qg
        self.qg._AUDIT_SOURCE = None
        self.qg._AUDIT_READ_FAIL = None
        self.qg._GATEKEEPER_LAST_CHAIN = None
        os.makedirs(self.qg.DECISIONS_DIR, exist_ok=True)
        for nome in os.listdir(self.qg.DECISIONS_DIR):
            os.remove(os.path.join(self.qg.DECISIONS_DIR, nome))

    def evento_bash(self, comando, hook="PreToolUse"):
        return {"hook_event_name": hook, "tool_name": "Bash", "session_id": "sessao01",
                "cwd": str(RAIZ), "tool_input": {"command": comando}}

    def ultima_linha(self):
        path = self.qg._decisions_path(time.strftime("%Y-%m-%d"))
        with open(path, encoding="utf-8") as f:
            linhas = f.read().splitlines()
        return json.loads(linhas[-1])


class TestFontesPorCallSite(BaseAuditoria):
    """Cada caminho de decisão grava a fonte EXPLÍCITA — nada derivado do motivo."""

    def test_prefiltro(self):
        salvo = (self.qg.HAS_BASHLEX, self.qg.quick_decision_command)
        try:
            self.qg.HAS_BASHLEX = True
            self.qg.quick_decision_command = lambda c, cwd="": ("allow", "whitelist")
            dec = self.qg.make_decision(self.evento_bash("git status"))
            self.assertEqual(dec[0], "allow")
            self.assertEqual(self.qg._AUDIT_SOURCE, "prefiltro")
        finally:
            self.qg.HAS_BASHLEX, self.qg.quick_decision_command = salvo

    def _evento_edit(self):
        return {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": "s",
                "cwd": str(RAIZ), "tool_input": {"file_path": str(RAIZ / "x.txt"),
                                                 "old_string": "a", "new_string": "b"}}

    def test_edicao_segura(self):
        salvo = self.qg._classify_edit
        try:
            self.qg._classify_edit = lambda ti, cwd: "safe"
            dec = self.qg.make_decision(self._evento_edit())
            self.assertEqual(dec[0], "allow")
            self.assertEqual(self.qg._AUDIT_SOURCE, "edicao-segura")
        finally:
            self.qg._classify_edit = salvo

    def test_edicao_projeto(self):
        salvo = (self.qg._classify_edit, self.qg.SMART_REVIEW_ENABLED)
        try:
            self.qg._classify_edit = lambda ti, cwd: "project"
            self.qg.SMART_REVIEW_ENABLED = False
            dec = self.qg.make_decision(self._evento_edit())
            self.assertEqual(dec[0], "allow")
            self.assertEqual(self.qg._AUDIT_SOURCE, "edicao-projeto")
        finally:
            self.qg._classify_edit, self.qg.SMART_REVIEW_ENABLED = salvo

    def test_fail_open(self):
        salvo = (self.qg._failopen_allows, self.qg._risk_tier)
        try:
            self.qg._failopen_allows = lambda t: True
            self.qg._risk_tier = lambda e: "low"
            dec, motivo = self.qg._infra_fallback(self.evento_bash("ls"), "ask", "teste")
            self.assertEqual(dec, "allow")
            self.assertEqual(self.qg._AUDIT_SOURCE, "fail-open")
        finally:
            self.qg._failopen_allows, self.qg._risk_tier = salvo

    def test_exaustao(self):
        salvo = (self.qg._failopen_allows, self.qg._risk_tier,
                 self.qg._headless_last_resort)
        try:
            self.qg._failopen_allows = lambda t: False
            self.qg._risk_tier = lambda e: "high"
            self.qg._headless_last_resort = lambda p, s, t, d: (None, "headless off")
            dec, motivo = self.qg._infra_fallback(self.evento_bash("x"), "ask", "teste")
            self.assertEqual(dec, "ask")
            self.assertEqual(self.qg._AUDIT_SOURCE, "exaustao")
        finally:
            (self.qg._failopen_allows, self.qg._risk_tier,
             self.qg._headless_last_resort) = salvo


class TestEscritaDiaria(BaseAuditoria):
    def test_linha_com_fonte_e_tier_null_no_fast_path(self):
        ev = self.evento_bash("git status")
        self.qg._audit_decision(ev, "PreToolUse", "allow", "whitelist",
                                self.qg.make_cache_key(ev), source="prefiltro",
                                tier=None, cached=False)
        linha = self.ultima_linha()
        self.assertEqual(linha["decision"], "allow")
        self.assertEqual(linha["source"], "prefiltro")
        self.assertIsNone(linha["tier"])       # sem recomputar AST
        self.assertIsNone(linha["chain"])      # pré-filtro: sem cadeia
        self.assertEqual(linha["tool"], "Bash")

    def test_correlacao_pretooluse_permissionrequest(self):
        ev1 = self.evento_bash("curl http://x", hook="PreToolUse")
        ev2 = self.evento_bash("curl http://x", hook="PermissionRequest")
        k1, k2 = self.qg.make_cache_key(ev1), self.qg.make_cache_key(ev2)
        self.assertEqual(k1, k2)  # chave normalizada existente, sem ID novo
        self.qg._audit_decision(ev1, "PreToolUse", "ask", "m", k1,
                                source="backend:ollama", tier="medium", cached=False)
        self.qg._audit_decision(ev2, "PermissionRequest", "allow", "m", k2,
                                source="remoto", tier="medium", cached=False)
        path = self.qg._decisions_path(time.strftime("%Y-%m-%d"))
        linhas = [json.loads(l) for l in open(path, encoding="utf-8").read().splitlines()]
        self.assertEqual(linhas[0]["key"], linhas[1]["key"])

    def test_redact_antes_de_truncar(self):
        segredo = "SEGREDOCAUDA1234567890"
        comando = ("echo " + "a" * 480 + " password=" + segredo)
        ev = self.evento_bash(comando)
        self.qg._audit_decision(ev, "PreToolUse", "allow", "motivo " + comando,
                                "k" * 20, source="prefiltro", tier=None, cached=False)
        linha = self.ultima_linha()
        self.assertNotIn(segredo, linha["cmd"])
        self.assertNotIn(segredo[:8], linha["cmd"])   # nem metade do segredo
        self.assertNotIn(segredo, linha["reason"])
        self.assertLessEqual(len(linha["cmd"]), 500)
        self.assertLessEqual(len(linha["reason"]), 800)

    def test_retencao_apaga_arquivo_de_8_dias(self):
        dia_velho = time.strftime(
            "%Y-%m-%d", time.localtime(time.time() - 8 * 86400))
        velho = self.qg._decisions_path(dia_velho)
        with open(velho, "w", encoding="utf-8") as f:
            f.write("{}\n")
        ev = self.evento_bash("ls")
        self.qg._audit_decision(ev, "PreToolUse", "allow", "m", "k",
                                source="cache", tier=None, cached=True)
        self.assertFalse(os.path.exists(velho))
        self.assertTrue(os.path.exists(
            self.qg._decisions_path(time.strftime("%Y-%m-%d"))))

    def test_chain_bruta_com_redact_defensivo(self):
        trilha = self.qg._ChainTrail([("gemini", "sem credencial")])
        trilha.failed("cerebras", "quota password=SUPERSEGREDO1234", 402, 1.5)
        self.qg._GATEKEEPER_LAST_CHAIN = trilha
        ev = self.evento_bash("ls")
        self.qg._audit_decision(ev, "PreToolUse", "allow", "m", "k",
                                source="backend:ollama", tier=None, cached=False)
        linha = self.ultima_linha()
        self.assertIsNotNone(linha["chain"])
        self.assertEqual(len(linha["chain"]["entries"]), 1)
        self.assertEqual(len(linha["chain"]["dropped"]), 1)
        self.assertNotIn("SUPERSEGREDO1234", json.dumps(linha["chain"]))


class TestGCStore(BaseAuditoria):
    """`pending` órfão vira `expired` pela via existente; nada some incondicional."""

    def _store(self, entradas):
        return {"asks": entradas, "active": {}}

    def test_pending_orfao_expira_e_recentes_ficam(self):
        agora = time.time()
        limite = 2 * self.qg.REMOTE_TIMEOUT
        store = self._store({
            "velho_mid": {"state": "pending", "ts": agora - limite - 60,
                          "message_id": 11},
            "velho_sem_mid": {"state": "pending", "ts": agora - limite - 60},
            "recente": {"state": "pending", "ts": agora - 10, "message_id": 12},
            "aguarda_sweep": {"state": "expired", "ts": agora - 3600,
                              "message_id": 13},
        })
        self.qg._remote_ask_prune(store, agora)
        asks = store["asks"]
        self.assertEqual(asks["velho_mid"]["state"], self.qg.ASK_EXPIRED)
        self.assertEqual(asks["velho_sem_mid"]["state"], self.qg.ASK_UNRECOVERABLE)
        self.assertEqual(asks["recente"]["state"], "pending")
        self.assertEqual(asks["aguarda_sweep"]["state"], self.qg.ASK_EXPIRED)

    def test_expirado_do_gc_entra_na_fila_do_sweep(self):
        agora = time.time()
        entry = {"state": "pending", "ts": agora - 2 * self.qg.REMOTE_TIMEOUT - 60,
                 "message_id": 42}
        store = self._store({"n1": entry})
        self.qg._remote_ask_prune(store, agora)
        # Critério do sweep (:_remote_ask_sweep): expired + message_id presente.
        self.assertEqual(entry["state"], self.qg.ASK_EXPIRED)
        self.assertTrue(entry.get("message_id"))

    def test_nada_some_sem_ciclo(self):
        agora = time.time()
        store = self._store({
            "orfao": {"state": "pending", "ts": agora - 999999, "message_id": 5},
        })
        self.qg._remote_ask_prune(store, agora)
        # Mesmo MUITO velho, com message_id ele permanece (expired) até o sweep
        # confirmar a limpeza — nunca removido direto.
        self.assertIn("orfao", store["asks"])
        self.assertEqual(store["asks"]["orfao"]["state"], self.qg.ASK_EXPIRED)


class TestCLIDecisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import suite_cli
        cls.cli = suite_cli

    def _args(self, date=None, tail=50):
        import argparse
        return argparse.Namespace(date=date, tail=tail)

    def test_trace_off_avisa_como_ligar(self):
        os.environ.pop("GATEKEEPER_TRACE", None)
        rc = self.cli.command_decisions(self._args())
        self.assertEqual(rc, 1)

    def test_date_traversal_rejeitada(self):
        os.environ["GATEKEEPER_TRACE"] = "true"
        try:
            rc = self.cli.command_decisions(self._args(date="../../X"))
            self.assertEqual(rc, 2)
            rc = self.cli.command_decisions(self._args(date="2026-08-18\n"))
            self.assertEqual(rc, 2)
        finally:
            os.environ.pop("GATEKEEPER_TRACE", None)

    def test_trace_on_le_arquivo_do_dia(self):
        from suite_core.paths import config_base_dir
        os.environ["GATEKEEPER_TRACE"] = "1"
        try:
            dia = time.strftime("%Y-%m-%d")
            pasta = config_base_dir() / "gatekeeper-suite" / "decisions"
            pasta.mkdir(parents=True, exist_ok=True)
            alvo = pasta / f"DECISIONS-{dia}.jsonl"
            alvo.write_text('{"decision": "allow"}\n', encoding="utf-8")
            rc = self.cli.command_decisions(self._args())
            self.assertEqual(rc, 0)
        finally:
            os.environ.pop("GATEKEEPER_TRACE", None)


if __name__ == "__main__":
    unittest.main()
