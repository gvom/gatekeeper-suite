"""Subcategorias do menu: navegação em níveis e ajuda por configuração.

O problema era de navegação, não de falta de recurso: 115 chaves em 7 categorias, e as quatro
maiores com 34, 33, 28 e 10. Com `PAGE_SIZE = 8`, "Modelos" eram **cinco páginas** de botões sem
agrupamento — dava para paginar e não dava para encontrar, e relacionar qual botão edita qual chave
piorava a cada página.

Três garantias com teste, e as três já falharam em rascunho meu:

  * **nenhuma chave se perde.** A soma dos grupos tem de bater com o total da categoria. Chave sem
    regra cai em `outros`, que é visível — a diferença entre "não classifiquei" e "sumiu";
  * **o `callback_data` não cresce com a profundidade.** O orçamento é de 64 bytes e o próprio
    `config_ui` já usa índices globais por causa dele. O caminho do grupo nunca viaja no callback;
  * **backend novo entra sozinho.** A subcategoria é derivada do prefixo da chave, não listada.
"""
from __future__ import annotations

import sys
import unittest
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import config_groups as cg  # noqa: E402
from suite_core import config_help as chelp  # noqa: E402
from suite_core import config_registry as cr  # noqa: E402


class TestCobertura(unittest.TestCase):
    def test_nenhuma_chave_se_perde(self):
        for categoria in cg.SUBDIVIDED:
            chaves = [s.key for s in cr.by_category(categoria)]
            agrupadas = defaultdict(list)
            for chave in chaves:
                agrupadas[cg.subcategory_for(chave, categoria)].append(chave)
            total = sum(len(v) for v in agrupadas.values())
            self.assertEqual(total, len(chaves), categoria)

    def test_nada_cai_em_outros(self):
        """`outros` é a rede de segurança, não o destino esperado. Se algo cair ali, a regra que
        falta tem de ser escrita — o teste existe para isso aparecer."""
        orfas = [s.key for categoria in cg.SUBDIVIDED
                 for s in cr.by_category(categoria)
                 if cg.subcategory_for(s.key, categoria) == cg.OTHERS]
        self.assertEqual(orfas, [], f"sem regra de subcategoria: {orfas}")

    def test_categoria_pequena_nao_e_subdividida(self):
        # Subdividir 4 chaves em grupos de 2 acrescenta um toque e nao remove informacao da tela.
        # `remoto` saiu desta lista quando o modo remoto e os cinco ajustes do hibrido a levaram
        # de 4 para 10 chaves: dez nao cabe em `PAGE_SIZE = 8`, entao a justificativa acima deixou
        # de valer para ela.
        for categoria in ("notificacoes", "interface"):
            self.assertNotIn(categoria, cg.SUBDIVIDED)
            for s in cr.by_category(categoria):
                self.assertEqual(cg.subcategory_for(s.key, categoria), "")

    def test_todo_grupo_tem_rotulo_util(self):
        for categoria in cg.SUBDIVIDED:
            for s in cr.by_category(categoria):
                caminho = cg.subcategory_for(s.key, categoria)
                rotulo = cg.path_label(caminho)
                self.assertTrue(rotulo.strip(), caminho)
                self.assertNotIn("/", rotulo, caminho)


class TestTamanhoDaTela(unittest.TestCase):
    def test_nenhum_grupo_e_grande_como_a_categoria_era(self):
        """O ganho tem de ser mensurável: o maior grupo é muito menor que a categoria."""
        for categoria in cg.SUBDIVIDED:
            chaves = cr.by_category(categoria)
            tamanhos = defaultdict(int)
            for s in chaves:
                tamanhos[cg.subcategory_for(s.key, categoria)] += 1
            maior = max(tamanhos.values())
            self.assertLessEqual(maior, 12, f"{categoria}: maior grupo com {maior}")
            self.assertLess(maior, len(chaves), categoria)

    def test_o_topo_de_cada_categoria_cabe_numa_tela(self):
        from governor.config_ui import PAGE_SIZE
        for categoria in cg.SUBDIVIDED:
            caminhos = sorted({cg.subcategory_for(s.key, categoria)
                               for s in cr.by_category(categoria)} - {""})
            self.assertLessEqual(len(cg.children(caminhos)), PAGE_SIZE, categoria)


class TestAninhamento(unittest.TestCase):
    def test_provedores_sao_um_nivel_abaixo(self):
        caminhos = sorted({cg.subcategory_for(s.key, "backends")
                           for s in cr.by_category("backends")})
        topo = cg.children(caminhos)
        self.assertIn("provedor", topo)
        filhos = cg.children(caminhos, "provedor")
        self.assertGreater(len(filhos), 5)
        self.assertTrue(all(f.startswith("provedor/") for f in filhos))

    def test_folha_nao_tem_filhos(self):
        caminhos = sorted({cg.subcategory_for(s.key, "backends")
                           for s in cr.by_category("backends")})
        self.assertTrue(cg.is_leaf(caminhos, "provedor/ollama"))
        self.assertFalse(cg.is_leaf(caminhos, "provedor"))

    def test_backend_futuro_entra_sozinho(self):
        # E o ponto de derivar em vez de listar: nenhuma alteracao no modulo de grupos.
        self.assertEqual(cg.subcategory_for("GATEKEEPER_NOVOPROVEDOR_URL", "backends"),
                         "provedor/novoprovedor")
        self.assertEqual(cg.subcategory_for("GATEKEEPER_NOVOPROVEDOR_MODEL", "backends"),
                         "provedor/novoprovedor")

    def test_instancia_numerada_agrupa_separado(self):
        # Multiplas instancias do mesmo provedor nao existem hoje; o agrupamento ja as separaria.
        self.assertEqual(cg.subcategory_for("GATEKEEPER_OLLAMA_2_URL", "backends"),
                         "provedor/ollama_2")

    def test_chave_de_cadeia_nao_vira_provedor(self):
        for chave in ("GATEKEEPER_BACKEND", "GATEKEEPER_BACKEND_CHAIN",
                      "GATEKEEPER_PER_BACKEND_TIMEOUT"):
            self.assertEqual(cg.subcategory_for(chave, "backends"), "cadeia", chave)

    def test_modelo_do_ollama_cai_no_ollama(self):
        # `GATEKEEPER_MODEL` nao traz o provedor no nome; o alias existe so para isso.
        self.assertEqual(cg.subcategory_for("GATEKEEPER_MODEL", "backends"), "provedor/ollama")


class TestCallbackData(unittest.TestCase):
    def test_indice_de_grupo_cabe_no_orcamento(self):
        """64 bytes é o limite do `callback_data`. O caminho nunca viaja — só o índice."""
        from governor.config_ui import _GROUPS, group_index
        nonce = "a" * 8
        for categoria, caminho in _GROUPS:
            dado = f"c:{nonce}:grp:{group_index(categoria, caminho)}"
            self.assertLessEqual(len(dado.encode("utf-8")), 64, (caminho, dado))

    def test_caminho_nao_aparece_no_callback(self):
        from governor.config_ui import _GROUPS, group_index
        indice = group_index("backends", "provedor/openrouter")
        self.assertGreaterEqual(indice, 0)
        self.assertNotIn("provedor", f"grp:{indice}")

    def test_indice_e_reversivel(self):
        from governor.config_ui import _GROUPS, group_at, group_index
        for categoria, caminho in _GROUPS:
            self.assertEqual(group_at(group_index(categoria, caminho)), (categoria, caminho))

    def test_indice_invalido_devolve_none(self):
        from governor.config_ui import group_at
        for valor in (-1, 99999, "x", None):
            self.assertIsNone(group_at(valor))


class TestAjuda(unittest.TestCase):
    def test_todas_as_chaves_tem_ajuda(self):
        cobertura = chelp.coverage([s.key for s in cr._INVENTORY])
        self.assertEqual(cobertura["missing"], [],
                         f"sem texto de ajuda: {cobertura['missing']}")

    def test_catalogo_nao_tem_chave_fantasma(self):
        # Ajuda para chave que nao existe e texto que ninguem le, e sinal de renomeacao perdida.
        sobrando = sorted(set(chelp.HELP) - {s.key for s in cr._INVENTORY})
        self.assertEqual(sobrando, [], f"ajuda de chave inexistente: {sobrando}")

    def test_ajuda_diz_mais_que_a_descricao(self):
        """A `description` diz o que a chave é; a ajuda tem de dizer o que MUDA."""
        for s in cr._INVENTORY:
            ajuda = chelp.help_for(s.key)
            self.assertGreater(len(ajuda), len(s.description), s.key)

    def test_fallback_quando_nao_ha_ajuda(self):
        self.assertEqual(chelp.help_for("CHAVE_INEXISTENTE", fallback="padrao"), "padrao")
        self.assertEqual(chelp.help_for("CHAVE_INEXISTENTE"), "")

    def test_ajuda_aparece_na_tela_de_detalhe(self):
        import os
        import tempfile
        anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="cfg-help-")
        # Default do produto virou en (2026-08-20); o assert e sobre o texto pt.
        lang_anterior = os.environ.get("GATEKEEPER_UI_LANGUAGE")
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        try:
            from governor.config_ui import ConfigSession, index_of
            sessao = ConfigSession(chat_id="1",
                                   transport=lambda *a, **k: {"ok": True,
                                                              "result": {"message_id": 1}})
            sessao._dispatch("key", [str(index_of("GATEKEEPER_PER_BACKEND_TIMEOUT"))])
            texto, _teclado = sessao._render()
            self.assertIn("<blockquote expandable>", texto)
            self.assertIn("Baixar faz backend lento ser pulado", texto)
        finally:
            if lang_anterior is None:
                os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)
            else:
                os.environ["GATEKEEPER_UI_LANGUAGE"] = lang_anterior
            if anterior is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = anterior


if __name__ == "__main__":
    unittest.main(verbosity=2)
