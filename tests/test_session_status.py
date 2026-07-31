"""Comando `/status`: o que a sessão está fazendo agora.

O que estes testes prendem é a **honestidade** do relatório, não só o seu conteúdo.

A contagem de subagentes vem de heurística que nunca foi confirmada nesta máquina — a sonda de
`isSidechain` não fechou, e `completion_check` já carrega essa ressalva em
`subagent_detection_reliable`. Um número apresentado como fato é pior que nenhum número: quem lê
decide em cima dele. Então o rótulo "indicativo" tem de viajar junto, e há teste para isso.

Mesma coisa para o estado: `running` exige **sinal ativo**, nunca ausência de problema. Pausa e
espera vencem "rodando" porque descrevem por que não anda.
"""
from __future__ import annotations

import html
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import session_status as ss  # noqa: E402


def esc(v):
    return html.escape(str(v), quote=False)


class TestEstado(unittest.TestCase):
    """Precedência de estado, montando o retrato à mão."""

    def st(self, **kw):
        return ss.SessionStatus(**kw)

    def test_pausa_vence_ferramenta_em_voo(self):
        # Pausado com chamada em voo ainda é pausado: a chamada está presa, não andando.
        estado = ss.collect.__wrapped__ if hasattr(ss.collect, "__wrapped__") else None
        self.assertIsNone(estado)  # sanidade: `collect` não é decorado
        s = self.st(state=ss.PAUSED, inflight_tools=1, governor_paused=True)
        self.assertIn("Pausado", ss.render(s, escape=esc))

    def test_titulos_dos_seis_estados(self):
        for chave in (ss.RUNNING, ss.IDLE, ss.WAITING_USER, ss.PAUSED, ss.STALE, ss.UNKNOWN):
            texto = ss.render(self.st(state=chave), escape=esc)
            self.assertTrue(texto.startswith("<b>"), chave)
            self.assertNotIn("None", texto.splitlines()[0])

    def test_ingles_traduz_o_titulo(self):
        self.assertIn("Running", ss.render(self.st(state=ss.RUNNING), lang="en", escape=esc))
        self.assertIn("Executando", ss.render(self.st(state=ss.RUNNING), lang="pt", escape=esc))

    def test_idioma_desconhecido_cai_no_padrao(self):
        self.assertIn("Executando", ss.render(self.st(state=ss.RUNNING), lang="xx", escape=esc))


class TestHonestidade(unittest.TestCase):
    def test_subagente_heuristico_e_rotulado(self):
        texto = ss.render(ss.SessionStatus(state=ss.RUNNING, subagents=3,
                                           subagents_reliable=False), escape=esc)
        self.assertIn("3", texto)
        self.assertIn("indicativo", texto)

    def test_subagente_confirmado_nao_leva_rotulo(self):
        texto = ss.render(ss.SessionStatus(state=ss.RUNNING, subagents=2,
                                           subagents_reliable=True), escape=esc)
        self.assertNotIn("indicativo", texto)

    def test_ressalva_de_deteccao_aparece_nas_notas(self):
        s = ss.SessionStatus(state=ss.RUNNING, subagents=1, subagents_reliable=False,
                             notes=("contagem de subagentes e indicativa: teste",))
        self.assertIn("⚠️", ss.render(s, escape=esc))

    def test_zero_subagente_diz_nenhum(self):
        self.assertIn("nenhum", ss.render(ss.SessionStatus(state=ss.IDLE), escape=esc))

    def test_atividade_e_chamada_de_atividade_nao_de_pensamento(self):
        # Nao ha acesso a raciocinio; apresentar a ultima mensagem como pensamento corrente seria
        # vender inferencia por leitura.
        s = ss.SessionStatus(state=ss.RUNNING, last_activity="rodando pytest",
                             last_activity_age_s=12.0)
        texto = ss.render(s, escape=esc)
        self.assertIn("Ultima atividade", texto)
        self.assertNotIn("pensando", texto.lower())
        self.assertNotIn("pensamento", texto.lower())

    def test_falha_de_leitura_e_declarada(self):
        s = ss.SessionStatus(state=ss.UNKNOWN, failures=("estado do governor indisponivel",))
        self.assertIn("Nao foi possivel ler", ss.render(s, escape=esc))


class TestFormatacao(unittest.TestCase):
    def test_html_e_escapado(self):
        s = ss.SessionStatus(state=ss.RUNNING, goal="corrigir <script> & cia")
        texto = ss.render(s, escape=esc)
        self.assertIn("&lt;script&gt;", texto)
        self.assertIn("&amp;", texto)

    def test_atividade_vai_em_citacao_expansivel(self):
        # Comando longo truncado impede a decisao; `blockquote expandable` mostra tudo sem poluir.
        s = ss.SessionStatus(state=ss.RUNNING, last_activity="x" * 200, last_activity_age_s=1.0)
        self.assertIn("<blockquote expandable>", ss.render(s, escape=esc))

    def test_idade_legivel(self):
        self.assertEqual(ss._idade(30), "30s")
        self.assertEqual(ss._idade(120), "2min")
        self.assertEqual(ss._idade(7200), "2.0h")
        self.assertEqual(ss._idade(None), "?")

    def test_interacao_pendente_aparece(self):
        s = ss.SessionStatus(state=ss.WAITING_USER, pending_interaction="perm-abc")
        self.assertIn("perm-abc", ss.render(s, escape=esc))

    def test_fases_abertas_limitadas(self):
        s = ss.SessionStatus(state=ss.RUNNING,
                             open_phases=tuple(f"f{n}" for n in range(10)))
        texto = ss.render(s, escape=esc)
        self.assertIn("f0", texto)
        self.assertNotIn("f9", texto)

    def test_to_dict_serializa(self):
        d = ss.SessionStatus(state=ss.RUNNING, subagents=2).to_dict()
        self.assertEqual(d["state"], "running")
        self.assertEqual(d["subagents"], 2)
        self.assertIn("subagentsReliable", d)


class TestColeta(unittest.TestCase):
    """`collect` nunca levanta, mesmo com tudo indisponível."""

    def test_payload_vazio(self):
        s = ss.collect({})
        self.assertIn(s.state, (ss.RUNNING, ss.IDLE, ss.WAITING_USER, ss.PAUSED, ss.STALE,
                                ss.UNKNOWN))

    def test_payload_none(self):
        self.assertIsInstance(ss.collect(None), ss.SessionStatus)

    def test_sem_sessao_declara_escopo_global(self):
        import os
        anterior = os.environ.pop("CLAUDE_SESSION_ID", None)
        try:
            s = ss.collect({})
            self.assertTrue(any("global" in n for n in s.notes), s.notes)
        finally:
            if anterior is not None:
                os.environ["CLAUDE_SESSION_ID"] = anterior

    def test_transcript_inexistente_nao_levanta(self):
        s = ss.collect({"session_id": "x", "transcript_path": "/nao/existe.jsonl"})
        self.assertEqual(s.last_activity, "")


class TestComandoNoTelegram(unittest.TestCase):
    def setUp(self):
        import governor.config_trigger as ct
        self.ct = ct

    def test_status_esta_no_menu_do_bot(self):
        nomes = [n for n, _ in self.ct.BOT_COMMANDS]
        self.assertIn("status", nomes)
        self.assertIn("config", nomes, "o comando existente nao pode ter sido perdido")

    def test_menu_tem_descricao_nos_dois_idiomas(self):
        for nome, descricoes in self.ct.BOT_COMMANDS:
            self.assertIn("pt", descricoes, nome)
            self.assertIn("en", descricoes, nome)

    def test_reconhecimento_estrito(self):
        self.assertTrue(self.ct._is_status_command("/status"))
        self.assertTrue(self.ct._is_status_command("  /status  "))
        self.assertTrue(self.ct._is_status_command("/status@meubot"))
        # Um bot que responde a qualquer coisa e um bot conversavel, e nao e isso que este e.
        for texto in ("status", "/statusx", "/config", "/sta", "", None, "diga /status"):
            self.assertFalse(self.ct._is_status_command(texto), repr(texto))

    def test_config_continua_reconhecido(self):
        self.assertEqual(self.ct._parse_command("/config"), "")
        self.assertEqual(self.ct._parse_command("/config telegram"), "telegram")
        self.assertIsNone(self.ct._parse_command("/status"))

    def test_envio_usa_html_e_nao_levanta(self):
        chamadas = []

        def transporte(metodo, payload, timeout):
            chamadas.append((metodo, payload))
            return {"ok": True}

        self.ct._send_status("123", transporte)
        self.assertEqual(len(chamadas), 1)
        metodo, payload = chamadas[0]
        self.assertEqual(metodo, "sendMessage")
        self.assertEqual(payload["parse_mode"], "HTML")
        self.assertEqual(payload["chat_id"], "123")
        self.assertTrue(payload["text"])

    def test_transporte_que_explode_nao_derruba_o_daemon(self):
        def transporte(_m, _p, _t):
            raise RuntimeError("rede fora")

        self.ct._send_status("123", transporte)  # não deve levantar

    def test_escapador_protege_a_mensagem(self):
        self.assertEqual(self.ct._html_escape("<b>&"), "&lt;b&gt;&amp;")


if __name__ == "__main__":
    unittest.main(verbosity=2)
