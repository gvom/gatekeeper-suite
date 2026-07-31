"""Comando completo no Telegram, dentro de citação expansível.

O comando chegava cortado em **400 caracteres**. O limite do Telegram é 4096, então o corte era
nosso — e sem o texto inteiro não há decisão possível: aprovar um `python - <<'PY'` cujo corpo você
não viu é aprovar no escuro.

O risco que estes testes cercam é o do remédio, não o da doença. `parse_mode=HTML` numa mensagem que
antes ia como texto puro significa que **HTML inválido faz o Telegram recusar a mensagem inteira**.
Um pedido de permissão que não chega volta para o terminal — fail-safe, mas perde o canal remoto
justamente quando ele importa. Daí três garantias com teste:

  * tudo que vem de fora é escapado;
  * o envio tenta HTML e, se for recusado, reenvia o formato antigo em texto puro;
  * truncamento, quando inevitável, é **declarado** com quantos caracteres ficaram de fora.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import telegram_format as tf  # noqa: E402

CABECALHO = ["🛡 Guardian pede confirmacao", "Ferramenta: Bash", "Risco: high"]


class TestEscape(unittest.TestCase):
    def test_caracteres_de_html(self):
        self.assertEqual(tf.escape("<b>&</b>"), "&lt;b&gt;&amp;&lt;/b&gt;")

    def test_aspas_nao_sao_escapadas(self):
        # `"` e legal fora de atributo, e escapa-lo poluiria todo comando com aspas.
        self.assertEqual(tf.escape('a "b"'), 'a "b"')

    def test_citacao_escapa_o_conteudo(self):
        bloco = tf.quoted_block('if x < 1 && y: print("&")')
        self.assertIn("&lt;", bloco)
        self.assertIn("&amp;&amp;", bloco)
        self.assertNotIn("<1", bloco)

    def test_citacao_expansivel_por_padrao(self):
        self.assertIn("<blockquote expandable>", tf.quoted_block("x"))
        self.assertIn("<blockquote>", tf.quoted_block("x", expandable=False))


class TestMontagem(unittest.TestCase):
    def test_comando_curto_cabe_na_primeira(self):
        primeira, resto = tf.build_messages(CABECALHO, "pytest -q")
        self.assertEqual(resto, [])
        self.assertIn("pytest -q", primeira)
        self.assertIn("<blockquote expandable>", primeira)

    def test_cabecalho_preservado(self):
        primeira, _ = tf.build_messages(CABECALHO, "x")
        for linha in CABECALHO:
            self.assertIn(linha, primeira)

    def test_corpo_vazio_devolve_so_o_cabecalho(self):
        primeira, resto = tf.build_messages(CABECALHO, "   ")
        self.assertEqual(resto, [])
        self.assertNotIn("blockquote", primeira)

    def test_comando_de_3000_caracteres_nao_e_cortado_em_400(self):
        # O tamanho exato do defeito relatado.
        cmd = "\n".join(f"linha {n}" for n in range(300))
        self.assertGreater(len(cmd), 400)
        primeira, resto = tf.build_messages(CABECALHO, cmd)
        junto = primeira + "".join(resto)
        self.assertIn("linha 0", junto)
        self.assertIn("linha 299", junto)

    def test_toda_mensagem_respeita_o_limite(self):
        primeira, resto = tf.build_messages(CABECALHO, "y" * 60000)
        for mensagem in [primeira] + resto:
            self.assertLessEqual(len(mensagem), tf.TELEGRAM_LIMIT, len(mensagem))

    def test_omissao_e_declarada_com_o_tamanho(self):
        # Cortar em silencio faria voce decidir sobre um trecho acreditando ter visto o todo.
        _primeira, resto = tf.build_messages(CABECALHO, "z" * 200000)
        self.assertTrue(resto)
        ultima = resto[-1]
        self.assertIn("omitido", ultima)
        self.assertRegex(ultima, r"\d+ caractere")

    def test_continuacao_numerada(self):
        _p, resto = tf.build_messages(CABECALHO, "w" * 12000)
        self.assertIn("continuacao 1", resto[0])

    def test_teto_de_continuacoes(self):
        _p, resto = tf.build_messages(CABECALHO, "q" * 500000)
        # Teto mais a mensagem de omissao.
        self.assertLessEqual(len(resto), tf.MAX_CONTINUATIONS + 1)

    def test_quebra_preferindo_fim_de_linha(self):
        cmd = "\n".join("a" * 60 for _ in range(200))
        primeira, _resto = tf.build_messages(CABECALHO, cmd)
        corpo = primeira.split("<blockquote expandable>", 1)[1].split("</blockquote>")[0]
        self.assertFalse(corpo.endswith("a" * 60 + "a"), "cortou no meio de uma linha")

    def test_conteudo_hostil_nao_injeta_tag(self):
        primeira, _ = tf.build_messages(CABECALHO, "</blockquote><b>oi</b>")
        self.assertNotIn("<b>oi</b>", primeira)
        self.assertIn("&lt;b&gt;", primeira)


class TestFallbackSimples(unittest.TestCase):
    def test_reproduz_o_formato_antigo(self):
        texto = tf.plain_fallback(CABECALHO, "pytest -q")
        self.assertIn("Ferramenta: Bash", texto)
        self.assertIn("pytest -q", texto)
        self.assertNotIn("blockquote", texto)

    def test_corte_do_fallback_e_declarado(self):
        texto = tf.plain_fallback(CABECALHO, "k" * 900, limit=400)
        self.assertIn("+500 caracteres", texto)


class TestEnvio(unittest.TestCase):
    def transporte(self, respostas):
        chamadas = []
        fila = list(respostas)

        def enviar(metodo, payload, timeout):
            chamadas.append((metodo, payload))
            return fila.pop(0) if fila else {"ok": True}

        enviar.chamadas = chamadas
        return enviar

    def test_html_com_teclado_na_primeira(self):
        enviar = self.transporte([{"ok": True, "result": {"message_id": 1}}])
        resposta = tf.send_with_html(enviar, "123", "primeira", [],
                                    reply_markup={"inline_keyboard": []})
        self.assertTrue(resposta["ok"])
        _m, payload = enviar.chamadas[0]
        self.assertEqual(payload["parse_mode"], "HTML")
        self.assertIn("reply_markup", payload)

    def test_continuacoes_vao_sem_teclado(self):
        enviar = self.transporte([{"ok": True}, {"ok": True}])
        tf.send_with_html(enviar, "123", "p", ["c1"], reply_markup={"inline_keyboard": []})
        self.assertEqual(len(enviar.chamadas), 2)
        self.assertNotIn("reply_markup", enviar.chamadas[1][1])

    def test_html_recusado_reenvia_texto_puro(self):
        """É a garantia central: o pior caso volta ao comportamento de antes, nunca a nenhum pedido."""
        enviar = self.transporte([{"ok": False, "description": "can't parse entities"},
                                  {"ok": True, "result": {"message_id": 9}}])
        resposta = tf.send_with_html(enviar, "123", "<b>quebrado", [], plain="texto puro")
        self.assertTrue(resposta["ok"])
        self.assertEqual(len(enviar.chamadas), 2)
        self.assertNotIn("parse_mode", enviar.chamadas[1][1])
        self.assertEqual(enviar.chamadas[1][1]["text"], "texto puro")

    def test_teclado_sobrevive_ao_fallback(self):
        enviar = self.transporte([{"ok": False}, {"ok": True}])
        tf.send_with_html(enviar, "123", "p", [], reply_markup={"inline_keyboard": []},
                          plain="puro")
        self.assertIn("reply_markup", enviar.chamadas[1][1])

    def test_transporte_que_explode_nao_levanta(self):
        def explode(*_a, **_k):
            raise RuntimeError("rede fora")

        resposta = tf.send_with_html(explode, "123", "p", [], plain="puro")
        self.assertFalse(resposta["ok"])

    def test_continuacao_que_falha_nao_invalida_o_pedido(self):
        # O essencial ja chegou; abortar por causa de uma mensagem a menos daria nenhuma decisao.
        estado = {"n": 0}

        def enviar(metodo, payload, timeout):
            estado["n"] += 1
            if estado["n"] == 1:
                return {"ok": True, "result": {"message_id": 1}}
            raise RuntimeError("caiu na continuacao")

        resposta = tf.send_with_html(enviar, "123", "p", ["c1", "c2"], plain="puro")
        self.assertTrue(resposta["ok"])


class TestIntegracaoNoGuardiao(unittest.TestCase):
    def test_o_corte_de_400_saiu_do_guardiao(self):
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        self.assertNotIn('tool_input.get("command", ""))[:400]', fonte,
                         "o corte de 400 caracteres voltou")
        self.assertIn("from suite_core.telegram_format import build_messages", fonte)

    def test_escape_local_nao_depende_de_import(self):
        """Mesmo motivo do `_FALLBACK_PT`: escape que falha por import ausente produz HTML invalido,
        e o Telegram recusa a mensagem inteira."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "qg_tf", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
        modulo = importlib.util.module_from_spec(spec)
        sys.modules["qg_tf"] = modulo
        spec.loader.exec_module(modulo)
        self.assertEqual(modulo._tg_escape("<a & b>"), "&lt;a &amp; b&gt;")


if __name__ == "__main__":
    unittest.main(verbosity=2)
