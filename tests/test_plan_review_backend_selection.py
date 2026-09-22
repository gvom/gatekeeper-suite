"""Seleção de backends da revisão de planos.

Pedido: poder escolher quais backends a revisão usa e, quando nenhum dos disponíveis for escolhido,
revisar apenas pelo headless do Claude Code.

A armadilha que estes testes existem para prender é a modelagem: **chave ausente e lista vazia não
são a mesma coisa**. Ausente significa "nunca escolhi" e tem de continuar usando a cadeia inteira,
como sempre fez; vazia significa "escolhi nenhum". Colapsar os dois em `()` faria toda instalação
existente perder os backends no primeiro upgrade — regressão silenciosa e difícil de perceber,
porque a revisão continuaria funcionando, só que mais pobre.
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

from plan_review import backends as pb  # noqa: E402
from plan_review import config as pc  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="prb-"))
        self.arquivo = self.tmp / "plan_review.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def escrever(self, bloco: dict):
        base = {"enabled": True, "onUndecided": "defer", "decisionTimeoutSeconds": 60,
                "panelEnabled": False, "maxCostUsd": 2.5, "mutableMcpTools": []}
        base.update(bloco)
        self.arquivo.write_text(json.dumps({"planReview": base}), encoding="utf-8")
        return pc.load_config(self.arquivo)


class TestConfiguracao(Base):
    def test_chave_ausente_e_none(self):
        # Compatibilidade: arquivo escrito antes desta funcionalidade.
        self.assertIsNone(self.escrever({}).backends)

    def test_lista_vazia_e_escolha_de_nenhum(self):
        self.assertEqual(self.escrever({"backends": []}).backends, ())

    def test_lista_vira_tupla_normalizada(self):
        c = self.escrever({"backends": ["Ollama", " gemini "]})
        self.assertEqual(c.backends, ("ollama", "gemini"))

    def test_entrada_invalida_recusada(self):
        for valor in ("ollama", [1, 2], {"a": 1}):
            with self.assertRaises(pc.ConfigError):
                self.escrever({"backends": valor})

    def test_none_nao_grava_a_chave(self):
        # Gravar `[]` para quem nunca escolheu transformaria "nao configurei" em "nao quero nenhum".
        pc.write_config(pc.PlanReviewConfig(present=True, enabled=True), self.arquivo)
        dados = json.loads(self.arquivo.read_text(encoding="utf-8"))["planReview"]
        self.assertNotIn("backends", dados)

    def test_vazio_grava_lista_vazia(self):
        pc.write_config(pc.PlanReviewConfig(present=True, enabled=True, backends=()), self.arquivo)
        dados = json.loads(self.arquivo.read_text(encoding="utf-8"))["planReview"]
        self.assertEqual(dados["backends"], [])

    def test_ida_e_volta_preserva(self):
        for escolha in (None, (), ("ollama",), ("ollama", "gemini")):
            pc.write_config(pc.PlanReviewConfig(present=True, enabled=True, backends=escolha),
                            self.arquivo)
            self.assertEqual(pc.load_config(self.arquivo).backends, escolha)


class TestSelecaoDeBackends(unittest.TestCase):
    """`active_backends` com um módulo de guardião dublê."""

    def setUp(self):
        self.original = pb._load_gatekeeper
        self.abertos = set()

        class Falso:
            @staticmethod
            def _build_backend_chain():
                return ["ollama", "cerebras", "gemini"]

            @staticmethod
            def _backend_circuit_is_open(b):
                return b in self.abertos

        pb._load_gatekeeper = lambda: Falso
        # Rodada 6: `build_callers(backends=[...])` consulta config_registry.disabled_backends()
        # de verdade -- isola CLAUDE_CONFIG_DIR pra estes testes nao dependerem de nada gravado
        # na maquina real que os roda.
        self.tmp = Path(tempfile.mkdtemp(prefix="prb-disabled-"))
        self.anterior_config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        pb._load_gatekeeper = self.original
        if self.anterior_config_dir is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior_config_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_none_usa_a_cadeia_inteira(self):
        self.assertEqual(pb.active_backends(None), ["ollama", "cerebras", "gemini"])

    def test_vazio_devolve_nenhum(self):
        self.assertEqual(pb.active_backends(()), [])

    def test_selecao_e_interseccao(self):
        self.assertEqual(pb.active_backends(["gemini", "ollama"]), ["ollama", "gemini"])

    def test_ordem_e_da_cadeia_nao_da_selecao(self):
        # A ordem reflete custo e latencia, e e decisao do guardiao. Deixar a selecao reordenar
        # transformaria "quais" em "em que ordem", que ninguem pediu.
        self.assertEqual(pb.active_backends(["gemini", "cerebras"]), ["cerebras", "gemini"])

    def test_circuito_aberto_sai_mesmo_selecionado(self):
        self.abertos.add("cerebras")
        self.assertEqual(pb.active_backends(["cerebras", "gemini"]), ["gemini"])

    def test_todos_os_selecionados_indisponiveis_e_nenhum(self):
        # "nenhum entre os disponiveis": cai para o headless, igual a selecao vazia.
        self.abertos.update({"cerebras", "gemini"})
        self.assertEqual(pb.active_backends(["cerebras", "gemini"]), [])

    def test_nome_desconhecido_e_ignorado(self):
        self.assertEqual(pb.active_backends(["nao-existe", "ollama"]), ["ollama"])

    def test_maiusculas_e_espacos_toleram(self):
        self.assertEqual(pb.active_backends([" OLLAMA "]), ["ollama"])

    def test_build_callers_respeita_a_selecao(self):
        self.assertEqual(len(pb.build_callers(selected=())), 0)
        self.assertEqual(len(pb.build_callers(selected=["ollama"])), 1)
        self.assertEqual(len(pb.build_callers(selected=None)), 3)

    def test_build_callers_explicito_ainda_manda(self):
        # `backends=` explicito e usado por teste e nao pode ser filtrado pela selecao.
        self.assertEqual(len(pb.build_callers(backends=["x", "y"], selected=())), 2)

    def test_build_callers_explicito_respeita_desativados(self):
        # `backends=` explicito e o UNICO caminho que bypassa active_backends() (e o filtro que
        # ela herda de graca de _build_backend_chain(), ja coberto por tests/test_backend_disabled.py) --
        # por isso precisa do proprio filtro contra GATEKEEPER_BACKEND_DISABLED.
        (self.tmp / "settings.json").write_text(
            '{"env": {"GATEKEEPER_BACKEND_DISABLED": "ollama"}}', encoding="utf-8")
        nomes = [c.backend_name for c in pb.build_callers(backends=["ollama", "gemini"])]
        self.assertEqual(nomes, ["gemini"])

    def test_build_callers_explicito_sem_nada_desativado_intacto(self):
        nomes = [c.backend_name for c in pb.build_callers(backends=["ollama", "gemini"])]
        self.assertEqual(nomes, ["ollama", "gemini"])


class TestInstalador(unittest.TestCase):
    def setUp(self):
        import install
        self.install = install

    def test_flag_ausente_mantem_o_atual(self):
        self.assertEqual(self.install._parse_review_backends(None, ("ollama",)), ("ollama",))
        self.assertIsNone(self.install._parse_review_backends(None, None))

    def test_string_vazia_e_escolha_de_nenhum(self):
        self.assertEqual(self.install._parse_review_backends("", ("ollama",)), ())

    def test_csv_normalizado(self):
        self.assertEqual(self.install._parse_review_backends(" Ollama , gemini ", None),
                         ("ollama", "gemini"))

    def test_a_flag_tem_consumidor(self):
        """`--plan-review` e `--security-mode` eram parseados e nunca lidos: `apply_plan_review`
        nao tinha chamador nenhum. Flag aceita que nao faz nada e pior que flag ausente, porque
        quem a passou acredita ter ligado a funcionalidade."""
        fonte = (RAIZ / "install.py").read_text(encoding="utf-8")
        self.assertIn("apply_plan_review(", fonte.split("def apply_plan_review", 1)[1],
                      "apply_plan_review continua sem chamador")

    def test_grava_os_tres_estados(self):
        anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        tmp = tempfile.mkdtemp(prefix="prb-inst-")
        os.environ["CLAUDE_CONFIG_DIR"] = tmp
        try:
            for csv, esperado in ((None, None), ("", ()), ("ollama", ("ollama",))):
                self.install.apply_plan_review(("gatekeeper",), enabled=True,
                                               security_mode="standard", backends=csv)
                self.assertEqual(pc.load_config().backends, esperado)
        finally:
            if anterior is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = anterior
            shutil.rmtree(tmp, ignore_errors=True)


class TestPainelUsaASelecao(unittest.TestCase):
    def test_run_panel_repassa_a_configuracao(self):
        fonte = (RAIZ / "plan_review" / "manual.py").read_text(encoding="utf-8")
        self.assertIn('build_callers(selected=getattr(config, "backends", None))', fonte)

    def test_headless_continua_anexado(self):
        """É o que faz a seleção vazia continuar revisando: sem backend nenhum o painel ainda
        funciona, só que apenas pelo headless — que é exatamente o pedido."""
        fonte = (RAIZ / "plan_review" / "manual.py").read_text(encoding="utf-8")
        self.assertIn("append_headless=True", fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
