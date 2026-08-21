"""Escrita de configuração: allowlist no servidor, backup, rollback e auditoria.

`settings.json` é o arquivo mais sensível da instalação: além do bloco `env`, ele guarda
`hooks`, `permissions` e `mcpServers`. `_is_guard_state_path` devolve True para ele
justamente para que nenhum piso autônomo deixe o agente mexer na configuração do próprio
guardião. Escrever esse arquivo remotamente só é legítimo porque quem decide é o dono,
autenticado — e a escrita tem de ser cirúrgica: uma chave dentro de `env`, nada mais.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import settings_writer as sw  # noqa: E402

ORIGINAL = {
    "env": {"GATEKEEPER_TIMEOUT": "180", "GATEKEEPER_BACKEND": "gemini"},
    "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "gatekeeper.py"}]}]},
    "permissions": {"allow": ["Read"], "deny": []},
    "mcpServers": {"context7": {"command": "npx"}},
    "model": "opus",
}


class WriterTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cfg-w-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.settings = self.tmp / "settings.json"
        self.settings.write_text(json.dumps(ORIGINAL, indent=2), encoding="utf-8")
        self.restaurar = {}
        for chave in ("GATEKEEPER_TIMEOUT", "GATEKEEPER_NOTIFY_HEARTBEAT",
                      "GATEKEEPER_REMOTE_TIMEOUT"):
            if chave in os.environ:
                self.restaurar[chave] = os.environ.pop(chave)
        # Estes testes assertam os literais pt dos `detail`; o default do produto
        # virou en (2026-08-20), então o idioma é FIXADO — o sujeito aqui é o writer,
        # não o idioma (test_i18n cobre o default).
        self.restaurar.setdefault("GATEKEEPER_UI_LANGUAGE",
                                  os.environ.get("GATEKEEPER_UI_LANGUAGE", ""))
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"

    def tearDown(self):
        os.environ.update(self.restaurar)
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _lido(self) -> dict:
        return json.loads(self.settings.read_text(encoding="utf-8"))


class AllowlistTests(WriterTestCase):
    def test_a_key_not_marked_editable_is_refused_at_the_server(self):
        # A UI esconde, mas quem decide e aqui: um callback_data forjado nao pode passar.
        resultado = sw.set_key("GATEKEEPER_REMOTE_TOKEN", "novo-token", chat_id="42")
        self.assertFalse(resultado.ok)
        self.assertIn("nao e editavel", resultado.detail)
        self.assertEqual(self._lido(), ORIGINAL, "nada pode ter sido escrito")

    def test_an_unknown_key_is_refused(self):
        resultado = sw.set_key("GATEKEEPER_INVENTADA", "1", chat_id="42")
        self.assertFalse(resultado.ok)
        self.assertIn("desconhecida", resultado.detail)

    def test_a_value_outside_the_range_is_refused_with_the_range(self):
        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "5", chat_id="42")
        self.assertFalse(resultado.ok)
        self.assertIn("30", resultado.detail)
        self.assertEqual(self._lido()["env"]["GATEKEEPER_TIMEOUT"], "180")

    def test_an_unauthorized_chat_is_refused_before_anything_else(self):
        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="999",
                               authorized_chat_id="42")
        self.assertFalse(resultado.ok)
        self.assertIn("nao autorizado", resultado.detail)
        self.assertEqual(self._lido(), ORIGINAL)


class PersistenceTests(WriterTestCase):
    def test_a_valid_change_is_written_and_confirmed_by_reading_back(self):
        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        self.assertTrue(resultado.ok, resultado.detail)
        self.assertEqual(resultado.previous, "180")
        self.assertEqual(resultado.value, "240")
        self.assertEqual(self._lido()["env"]["GATEKEEPER_TIMEOUT"], "240")

    def test_everything_else_in_the_file_survives_untouched(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        depois = self._lido()
        for chave in ("hooks", "permissions", "mcpServers", "model"):
            self.assertEqual(depois[chave], ORIGINAL[chave],
                             f"{chave} nao pode ser tocado por uma mudanca de env")
        self.assertEqual(depois["env"]["GATEKEEPER_BACKEND"], "gemini")

    def test_a_backup_is_taken_before_writing(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        backups = sorted(self.tmp.glob("settings.json.bak-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads(backups[0].read_text(encoding="utf-8")), ORIGINAL)

    def test_a_failed_write_rolls_the_file_back_and_reports_failure(self):
        original_bytes = self.settings.read_bytes()

        def escrita_quebrada(*_a, **_k):
            # Simula o pior caso: a escrita corrompe o arquivo e depois levanta.
            self.settings.write_text("{ truncado", encoding="utf-8")
            raise OSError("disco cheio")

        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42",
                               _writer=escrita_quebrada)
        self.assertFalse(resultado.ok)
        self.assertIn("rollback", resultado.detail.lower())
        self.assertEqual(self.settings.read_bytes(), original_bytes,
                         "o arquivo tem de voltar byte a byte")

    def test_a_write_that_does_not_persist_is_not_announced_as_done(self):
        # `_save_session_full` do guardiao engole excecao e devolve None; a licao foi que a
        # unica prova de persistencia e reler.
        def escrita_muda(*_a, **_k):
            return None            # finge sucesso, nao escreve

        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42",
                               _writer=escrita_muda)
        self.assertFalse(resultado.ok)
        self.assertIn("nao persistiu", resultado.detail)

    def test_a_concurrent_writer_holding_the_lease_is_refused_not_silently_dropped(self):
        from suite_core.locks import FileLease
        lease = FileLease("settings-write", directory=self.tmp, stale_after=30.0)
        self.assertTrue(lease.acquire())
        try:
            resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42", lease_timeout=0.0)
            self.assertFalse(resultado.ok)
            self.assertIn("outra alteracao", resultado.detail)
            self.assertEqual(self._lido()["env"]["GATEKEEPER_TIMEOUT"], "180")
        finally:
            lease.release()

    def test_a_notification_key_goes_to_the_store_not_to_the_env(self):
        from suite_core.notifications import NotificationPreferenceStore
        resultado = sw.set_key("GATEKEEPER_NOTIFY_HEARTBEAT", "false", chat_id="42")
        self.assertTrue(resultado.ok, resultado.detail)
        self.assertNotIn("GATEKEEPER_NOTIFY_HEARTBEAT", self._lido()["env"],
                         "gravar na env seria inerte quando notifications.json existe")
        self.assertFalse(NotificationPreferenceStore().load().heartbeat)

    def test_a_notification_key_preserves_its_siblings(self):
        from suite_core.notifications import NotificationPreferenceStore
        sw.set_key("GATEKEEPER_NOTIFY_HEARTBEAT", "false", chat_id="42")
        sw.set_key("GATEKEEPER_NOTIFY_PAUSE", "false", chat_id="42")
        prefs = NotificationPreferenceStore().load()
        self.assertFalse(prefs.heartbeat)
        self.assertFalse(prefs.pause)
        self.assertTrue(prefs.resume, "a segunda escrita nao pode zerar a primeira")


class ShadowTests(WriterTestCase):
    def test_a_process_env_var_makes_the_write_pointless_and_the_result_says_so(self):
        os.environ["GATEKEEPER_TIMEOUT"] = "999"
        try:
            resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
            self.assertTrue(resultado.ok, "gravar e legitimo")
            self.assertTrue(resultado.shadowed)
            self.assertIn("variavel de ambiente", resultado.detail)
        finally:
            os.environ.pop("GATEKEEPER_TIMEOUT", None)


class AuditTests(WriterTestCase):
    def _linhas(self):
        caminho = sw.audit_path()
        if not caminho.is_file():
            return []
        return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_a_successful_change_is_audited_with_before_and_after(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        entrada = self._linhas()[-1]
        self.assertEqual(entrada["key"], "GATEKEEPER_TIMEOUT")
        self.assertEqual(entrada["from"], "180")
        self.assertEqual(entrada["to"], "240")
        self.assertEqual(entrada["chatId"], "42")
        self.assertTrue(entrada["ok"])
        self.assertIn("ts", entrada)

    def test_a_refusal_is_audited_too(self):
        sw.set_key("GATEKEEPER_REMOTE_TOKEN", "x", chat_id="42")
        entrada = self._linhas()[-1]
        self.assertFalse(entrada["ok"])
        self.assertIn("nao e editavel", entrada["detail"])

    def test_the_audit_never_records_a_secret(self):
        # Mesmo que a chave chegue aqui por caminho anomalo, o valor nao pode ir para o disco.
        sw.set_key("GATEKEEPER_REMOTE_TOKEN", "0000000000:AAGJsegredointeiro", chat_id="42")
        bruto = sw.audit_path().read_text(encoding="utf-8")
        self.assertNotIn("AAGJsegredointeiro", bruto)
        self.assertNotIn("segredointeiro", bruto)

    def test_recent_changes_come_back_newest_first(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        sw.set_key("GATEKEEPER_REMOTE_TIMEOUT", "120", chat_id="42")
        recentes = sw.recent(limit=2)
        self.assertEqual(recentes[0]["key"], "GATEKEEPER_REMOTE_TIMEOUT")
        self.assertEqual(recentes[1]["key"], "GATEKEEPER_TIMEOUT")

    def test_undo_restores_the_previous_value_and_is_itself_audited(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        resultado = sw.undo(sw.recent(limit=1)[0], chat_id="42")
        self.assertTrue(resultado.ok, resultado.detail)
        self.assertEqual(self._lido()["env"]["GATEKEEPER_TIMEOUT"], "180")
        self.assertEqual(sw.recent(limit=1)[0]["to"], "180")

    def test_undo_of_a_refused_change_is_refused(self):
        sw.set_key("GATEKEEPER_TIMEOUT", "5", chat_id="42")     # fora da faixa
        resultado = sw.undo(sw.recent(limit=1)[0], chat_id="42")
        self.assertFalse(resultado.ok)
        self.assertIn("nao aplicada", resultado.detail)


class HookBudgetResyncTests(WriterTestCase):
    """Escrever chave de orçamento ressincroniza o timeout externo do hook.

    O hook dinâmico só funciona se QUEM grava a chave também regrava o teto:
    cadastrar backend aumenta, remover diminui — na MESMA escrita atômica.
    """

    def setUp(self):
        super().setUp()
        from suite_core import hook_budget as hb
        self.hb = hb
        dados = self._lido()
        dados["hooks"] = {
            "PreToolUse": [{"matcher": "Bash", "hooks": [
                {"command": "python gatekeeper.py", "timeout": 420},
                {"command": "python outro_script.py", "timeout": 420},
            ]}],
            "UserPromptSubmit": [
                {"hooks": [{"command": "python gatekeeper.py --prompt", "timeout": 10}]},
            ],
        }
        self.settings.write_text(json.dumps(dados, indent=2), encoding="utf-8")

    def _hook_timeout(self) -> int:
        return self._lido()["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"]

    def test_setting_the_chain_retimes_the_managed_hook(self):
        resultado = sw.set_key("GATEKEEPER_BACKEND_CHAIN", "ollama,gemini,cerebras",
                               require_editable=False)
        self.assertTrue(resultado.ok, resultado.detail)
        dados = self._lido()
        esperado = self.hb.compute_hook_timeout(dados["env"])
        self.assertEqual(self._hook_timeout(), esperado)
        self.assertNotEqual(esperado, 420, "fixture deve exercitar uma mudanca real")

    def test_unsetting_the_chain_shrinks_the_hook_back(self):
        sw.set_key("GATEKEEPER_BACKEND_CHAIN", "ollama,gemini,cerebras",
                   require_editable=False)
        maior = self._hook_timeout()
        resultado = sw.unset_key("GATEKEEPER_BACKEND_CHAIN")
        self.assertTrue(resultado.ok, resultado.detail)
        menor = self._hook_timeout()
        self.assertLess(menor, maior, "remover backends deve reduzir o teto")
        self.assertEqual(menor, self.hb.compute_hook_timeout(self._lido()["env"]))

    def test_a_non_budget_key_leaves_hook_timeouts_alone(self):
        resultado = sw.set_key("GATEKEEPER_TIMEOUT", "240", chat_id="42")
        self.assertTrue(resultado.ok, resultado.detail)
        self.assertEqual(self._hook_timeout(), 420)

    def test_third_party_and_cheap_hooks_stay_intact(self):
        sw.set_key("GATEKEEPER_BACKEND_CHAIN", "ollama,gemini,cerebras",
                   require_editable=False)
        dados = self._lido()
        pre = dados["hooks"]["PreToolUse"][0]["hooks"]
        self.assertEqual(pre[1]["timeout"], 420, "script de terceiros fica intacto")
        barato = dados["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(barato["timeout"], 10, "hook barato fica intacto")


if __name__ == "__main__":
    unittest.main()
