"""Aviso de versão nova: detectar e avisar, nunca aplicar sozinho.

O que existia era só verificação **manual** (`gatekeeper-suite update`) contra o registro do **npm**,
e a aplicação recusava em instalação de repositório — que é o caso desta máquina (`origin: python`).
Nada verificava periodicamente e nada avisava.

A escolha de não aplicar sozinho é deliberada e está no código: auto-atualizar um guardião de
segurança faria código novo passar a decidir sobre os comandos do dono sem ele ter olhado, e numa
instalação de repositório ainda arriscaria trabalho local não commitado.

Duas disciplinas com teste:

  * o `doctor` lê **apenas o cache**. Diagnóstico que depende de rede fica lento e mente quando a
    máquina está offline;
  * o aviso é **um por versão**, não um por ciclo do daemon. Repetir a cada 30 segundos treinaria
    você a ignorá-lo.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import update as up  # noqa: E402


def fake(latest, *, erro=""):
    def checker(current, timeout=8.0):
        return up.UpdateInfo(current, latest, up.is_newer(latest or "", current), "npm", erro)
    return checker


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="upd-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPeriodicidade(Base):
    def test_sem_cache_esta_na_hora(self):
        self.assertTrue(up.due())

    def test_logo_apos_verificar_nao_esta(self):
        up.refresh("2.0.0", checker=fake("2.0.0"))
        self.assertFalse(up.due())

    def test_depois_do_intervalo_volta_a_estar(self):
        up.refresh("2.0.0", checker=fake("2.0.0"), now=time.time() - up.CHECK_INTERVAL_S - 10)
        self.assertTrue(up.due())

    def test_cache_corrompido_nao_levanta(self):
        up.cache_path().parent.mkdir(parents=True, exist_ok=True)
        up.cache_path().write_text("{nao e json", encoding="utf-8")
        self.assertEqual(up.read_cache(), {})
        self.assertTrue(up.due())


class TestAviso(Base):
    def test_avisa_uma_vez_por_versao(self):
        up.refresh("2.0.0", checker=fake("2.1.0"))
        self.assertEqual(up.should_notify(), "2.1.0")
        up.mark_notified("2.1.0")
        self.assertIsNone(up.should_notify())

    def test_versao_mais_nova_volta_a_avisar(self):
        up.refresh("2.0.0", checker=fake("2.1.0"))
        up.mark_notified("2.1.0")
        up.refresh("2.0.0", checker=fake("2.2.0"))
        self.assertEqual(up.should_notify(), "2.2.0")

    def test_sem_atualizacao_nao_avisa(self):
        up.refresh("2.0.0", checker=fake("2.0.0"))
        self.assertIsNone(up.should_notify())

    def test_erro_de_rede_nao_avisa(self):
        up.refresh("2.0.0", checker=fake(None, erro="offline"))
        self.assertIsNone(up.should_notify())
        self.assertIn("offline", up.read_cache().get("error", ""))

    def test_marcacao_sobrevive_a_nova_verificacao(self):
        up.refresh("2.0.0", checker=fake("2.1.0"))
        up.mark_notified("2.1.0")
        up.refresh("2.0.0", checker=fake("2.1.0"))
        self.assertIsNone(up.should_notify(), "avisou de novo a mesma versao")


class TestSaude(Base):
    def item(self):
        from suite_core.health import build_health_report
        return build_health_report().item("update_available")

    def test_sem_verificacao_e_degradado(self):
        self.assertEqual(self.item().severity, "DEGRADED")
        self.assertIn("no update check", self.item().summary)

    def test_atualizado_e_ok(self):
        up.refresh("2.0.0", checker=fake("2.0.0"))
        item = self.item()
        self.assertEqual(item.severity, "OK")
        self.assertIn("up to date", item.summary)

    def test_versao_nova_aparece(self):
        up.refresh("2.0.0", checker=fake("2.1.0"))
        item = self.item()
        self.assertEqual(item.severity, "DEGRADED")
        self.assertIn("2.1.0", item.summary)
        self.assertIn("manual", item.remediation or "")

    def test_verificacao_vencida_e_declarada(self):
        up.refresh("2.0.0", checker=fake("2.0.0"),
                   now=time.time() - up.CACHE_MAX_AGE_S - 10)
        self.assertIn("day(s) ago", self.item().summary)

    def test_pacote_nao_publicado_e_disabled_nao_degradado(self):
        """Instalação de repositório: o 404 do npm é eterno — DEGRAD que nunca fecha treina a
        ignorar avisos. `not_published` vira DISABLED (que o relatório conta como ok)."""
        up.refresh("2.0.0", checker=fake(None, erro="not_published: package not on npm (repository install)"))
        item = self.item()
        self.assertEqual(item.severity, "DISABLED")
        self.assertIn("does not apply", item.summary)
        self.assertIn("install.py", item.remediation or "")

    def test_404_do_registro_vira_not_published(self):
        """O contrato do prefixo: o classificador ramifica nele, não na frase."""
        import io
        import urllib.error

        def opener_404(request, timeout=0):
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b""))

        info = up.check_npm_latest("2.0.0", opener=opener_404)
        self.assertTrue(str(info.error or "").startswith("not_published"), info.error)
        # Outros HTTP seguem como falha generica (transitoria).
        def opener_500(request, timeout=0):
            raise urllib.error.HTTPError(request.full_url, 500, "boom", {}, io.BytesIO(b""))
        info500 = up.check_npm_latest("2.0.0", opener=opener_500)
        self.assertFalse(str(info500.error or "").startswith("not_published"))

    def test_doctor_nao_toca_a_rede(self):
        """Diagnóstico que depende de rede fica lento e mente quando a máquina está offline."""
        import suite_core.update as modulo
        original = modulo.check_npm_latest

        def explode(*_a, **_k):
            raise AssertionError("o doctor consultou a rede")

        modulo.check_npm_latest = explode
        try:
            self.assertIsNotNone(self.item())
        finally:
            modulo.check_npm_latest = original


class TestDaemon(unittest.TestCase):
    def test_o_daemon_verifica_e_avisa(self):
        fonte = (RAIZ / "governor" / "monitor.py").read_text(encoding="utf-8")
        self.assertIn("_check_for_updates", fonte)
        self.assertIn("should_notify", fonte)
        self.assertIn("mark_notified", fonte)

    def test_o_daemon_nunca_aplica(self):
        """A aplicação continua sendo um comando do dono. Auto-atualizar um guardião de segurança
        faria código novo decidir sobre os comandos dele sem revisão.

        A verificação é **estrutural**, não textual. A primeira versão deste teste procurava a
        substring `--apply` e falhava por causa da própria mensagem, que ensina o comando ao dono —
        o oposto de executá-lo. O que importa é se a função **cria processo**.
        """
        import ast

        arvore = ast.parse((RAIZ / "governor" / "monitor.py").read_text(encoding="utf-8"))
        alvo = next((n for n in ast.walk(arvore)
                     if isinstance(n, ast.FunctionDef) and n.name == "_check_for_updates"), None)
        self.assertIsNotNone(alvo, "_check_for_updates sumiu")
        proibidos = {"run", "Popen", "call", "check_call", "check_output", "system",
                     "execv", "spawn_detached"}
        for no in ast.walk(alvo):
            if isinstance(no, ast.Call):
                nome = getattr(no.func, "attr", None) or getattr(no.func, "id", None)
                self.assertNotIn(nome, proibidos, f"o daemon cria processo: {nome}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
