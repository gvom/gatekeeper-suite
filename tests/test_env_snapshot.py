"""Configuração gravada vale de imediato, sem reiniciar a sessão.

O sintoma: você altera uma chave pelo `/config` ou pelo CLI, o arquivo é gravado, e nada muda.

A causa é uma precedência **deliberada**: variável do processo vence `settings.json`, documentada
como *"Exportada no shell: vence o arquivo, e gravar a config nao teria efeito"*. A regra está certa
— quem exporta no shell quer sobrepor o arquivo. O que faltava era distinguir a **origem**: numa
sessão do Claude Code o `os.environ` do hook veio do próprio `settings.json`, exportado no início.
Esse valor não é override de ninguém, é o arquivo chegando por outra rota.

Os dois lados são igualmente importantes aqui, e cada um tem teste:

  * o valor que veio do arquivo **cede** ao arquivo atual — é a correção;
  * o export de shell **continua vencendo** — é a regressão que não pode acontecer.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import config_registry as reg  # noqa: E402
from suite_core import env_snapshot as snap  # noqa: E402

CHAVE = "GATEKEEPER_TIMEOUT"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="snap-"))
        self.anterior_cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        self.anterior_val = os.environ.get(CHAVE)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        for nome, valor in (("CLAUDE_CONFIG_DIR", self.anterior_cfg), (CHAVE, self.anterior_val)):
            if valor is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = valor
        shutil.rmtree(self.tmp, ignore_errors=True)

    def arquivo(self, valor):
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": {CHAVE: valor}}), encoding="utf-8")


class TestRetrato(Base):
    def test_sem_retrato_nada_muda(self):
        """Compatibilidade: sem o retrato, a precedência é exatamente a de antes."""
        self.arquivo("240")
        os.environ[CHAVE] = "999"
        self.assertEqual(reg.effective(CHAVE), ("999", "process-env"))
        self.assertTrue(reg.shadowed_by_process_env(CHAVE))

    def test_valor_do_arquivo_cede_ao_arquivo_atual(self):
        self.arquivo("240")
        os.environ[CHAVE] = "240"          # como o Claude Code exporta no inicio
        snap.record([CHAVE])               # SessionStart
        self.arquivo("300")                # gravado pelo /config depois
        self.assertEqual(reg.effective(CHAVE), ("300", "settings.json:env"))

    def test_valor_do_arquivo_nao_e_reportado_como_sombreado(self):
        # Avisar ali diria "gravar aqui nao teria efeito" justamente onde a gravacao passa a valer.
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        self.arquivo("300")
        self.assertFalse(reg.shadowed_by_process_env(CHAVE))

    def test_export_de_shell_continua_vencendo(self):
        """A regressão que não pode acontecer: quem exportou no shell quis sobrepor o arquivo."""
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        os.environ[CHAVE] = "999"          # export humano, valor que o arquivo nunca entregou
        self.arquivo("300")
        self.assertEqual(reg.effective(CHAVE), ("999", "process-env"))
        self.assertTrue(reg.shadowed_by_process_env(CHAVE))

    def test_varias_sessoes_acumulam_valores(self):
        # Guardar um valor so faria a sessao mais antiga virar "export de shell" quando a nova
        # comecasse.
        for valor in ("100", "200", "300"):
            os.environ[CHAVE] = valor
            snap.record([CHAVE])
        for valor in ("100", "200", "300"):
            self.assertTrue(snap.came_from_file(CHAVE, valor), valor)
        self.assertFalse(snap.came_from_file(CHAVE, "999"))

    def test_teto_de_valores_por_chave(self):
        for n in range(snap.MAX_VALUES_PER_KEY + 5):
            os.environ[CHAVE] = str(n)
            snap.record([CHAVE])
        self.assertLessEqual(len(snap.read().get(CHAVE, [])), snap.MAX_VALUES_PER_KEY)

    def test_registro_repetido_nao_cresce(self):
        os.environ[CHAVE] = "240"
        self.assertEqual(snap.record([CHAVE]), 1)
        self.assertEqual(snap.record([CHAVE]), 0)

    def test_valor_repetido_renova_o_carimbo(self):
        # Configuracao parada ha mais de uma semana nao pode invalidar o retrato no meio da sessao.
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        caminho = snap.snapshot_path()
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        antigo = dados["at"] - snap.MAX_AGE_S + 60
        caminho.write_text(json.dumps({**dados, "at": antigo}), encoding="utf-8")
        snap.record([CHAVE])
        self.assertGreater(json.loads(caminho.read_text(encoding="utf-8"))["at"], antigo + 3600)

    def test_chave_ausente_no_ambiente_e_ignorada(self):
        os.environ.pop(CHAVE, None)
        self.assertEqual(snap.record([CHAVE]), 0)

    def test_retrato_velho_e_descartado(self):
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        caminho = snap.snapshot_path()
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        dados["at"] = 0.0                  # muito antigo
        caminho.write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual(snap.read(), {})

    def test_arquivo_corrompido_nao_levanta(self):
        snap.snapshot_path().parent.mkdir(parents=True, exist_ok=True)
        snap.snapshot_path().write_text("{isto nao e json", encoding="utf-8")
        self.assertEqual(snap.read(), {})
        self.assertFalse(snap.came_from_file(CHAVE, "x"))

    def test_clear_devolve_a_precedencia_antiga(self):
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        self.arquivo("300")
        self.assertEqual(reg.effective(CHAVE)[0], "300")
        snap.clear()
        # Sem retrato, o ambiente (240) volta a vencer o arquivo (300) — que e exatamente a
        # precedencia de antes. A primeira versao deste teste esperava `settings.json:env`, e
        # estava errada: os dois valores diferem, entao o ramo de override e o que responde.
        self.assertEqual(reg.effective(CHAVE), ("240", "process-env"))


class TestReconciliacao(Base):
    def test_ambiente_passa_a_refletir_o_arquivo(self):
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        self.arquivo("300")
        alteradas = snap.reconcile()
        self.assertIn(CHAVE, alteradas)
        self.assertEqual(os.environ[CHAVE], "300")

    def test_export_de_shell_nao_e_sobrescrito(self):
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        os.environ[CHAVE] = "999"
        self.arquivo("300")
        self.assertEqual(snap.reconcile(), [])
        self.assertEqual(os.environ[CHAVE], "999")

    def test_sem_retrato_nao_mexe_em_nada(self):
        self.arquivo("300")
        os.environ[CHAVE] = "240"
        self.assertEqual(snap.reconcile(), [])
        self.assertEqual(os.environ[CHAVE], "240")

    def test_valores_iguais_nao_contam_como_alteracao(self):
        self.arquivo("240")
        os.environ[CHAVE] = "240"
        snap.record([CHAVE])
        self.assertEqual(snap.reconcile(), [])


class TestGuardiao(Base):
    """As constantes do guardião passam a refletir o arquivo no processo seguinte."""

    def carregar(self, nome):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            nome, str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome] = modulo
        spec.loader.exec_module(modulo)
        return modulo

    def test_constante_reflete_o_arquivo_na_proxima_invocacao(self):
        chave = "GATEKEEPER_CACHE_TTL"
        anterior = os.environ.get(chave)
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": {chave: "3600"}}), encoding="utf-8")
        os.environ[chave] = "3600"
        snap.record([chave])
        try:
            self.assertEqual(self.carregar("qg_snap_a").CACHE_TTL, 3600)
            (self.tmp / "settings.json").write_text(
                json.dumps({"env": {chave: "60"}}), encoding="utf-8")
            modulo = self.carregar("qg_snap_b")
            self.assertEqual(modulo.CACHE_TTL, 60)
            self.assertIn(chave, modulo._ENV_RECONCILED)
        finally:
            if anterior is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = anterior

    def test_export_de_shell_sobrevive_no_guardiao(self):
        chave = "GATEKEEPER_CACHE_TTL"
        anterior = os.environ.get(chave)
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": {chave: "60"}}), encoding="utf-8")
        os.environ[chave] = "7"
        try:
            self.assertEqual(self.carregar("qg_snap_c").CACHE_TTL, 7)
        finally:
            if anterior is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = anterior


class TestSessionStartGravaORetrato(unittest.TestCase):
    def test_o_hook_registra_o_ambiente(self):
        fonte = (RAIZ / "governor_monitor_start.py").read_text(encoding="utf-8")
        self.assertIn("from suite_core.env_snapshot import record", fonte)
        self.assertIn("record(SETTINGS.keys())", fonte)

    def test_daemon_reinicia_em_chave_que_exige(self):
        """O daemon é longevo e não releria o arquivo sozinho — sem reiniciar, a chave ficaria
        gravada e sem efeito até a próxima sessão."""
        fonte = (RAIZ / "governor" / "config_ui.py").read_text(encoding="utf-8")
        trecho = fonte.split("def _apply", 1)[1][:900]
        self.assertIn("needs_restart", trecho)
        self.assertIn("_restart", trecho)


if __name__ == "__main__":
    unittest.main(verbosity=2)
