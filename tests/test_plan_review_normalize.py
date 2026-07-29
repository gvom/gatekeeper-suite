"""Normalização e hash do plano: a aprovação vale para um texto, não para uma intenção.

A direção do erro aqui não é simétrica. Normalizar de menos gera atrito — o mesmo plano salvo
com CRLF pediria revisão de novo. Normalizar de mais é **falha de segurança**: um plano
materialmente editado guardaria o hash aprovado e a autorização antiga o liberaria.

Por isso a normalização é conservadora de propósito: fim de linha, espaço no fim da linha, linhas
vazias no fim do arquivo e NFC. Nada além disso. Qualquer coisa que mude o que o plano *diz* muda
o hash.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import normalize as nz  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa.\n"


class StabilityTests(unittest.TestCase):
    """O que NÃO deve mudar o hash."""

    def test_the_same_text_hashes_the_same(self):
        self.assertEqual(nz.revision_hash(PLANO), nz.revision_hash(PLANO))

    def test_line_endings_do_not_matter(self):
        self.assertEqual(nz.revision_hash(PLANO),
                         nz.revision_hash(PLANO.replace("\n", "\r\n")))

    def test_a_lone_carriage_return_is_also_a_line_ending(self):
        self.assertEqual(nz.revision_hash(PLANO), nz.revision_hash(PLANO.replace("\n", "\r")))

    def test_trailing_spaces_on_a_line_do_not_matter(self):
        sujo = PLANO.replace("## Etapa 1", "## Etapa 1   \t")
        self.assertEqual(nz.revision_hash(PLANO), nz.revision_hash(sujo))

    def test_blank_lines_at_the_end_do_not_matter(self):
        self.assertEqual(nz.revision_hash(PLANO), nz.revision_hash(PLANO + "\n\n\n"))

    def test_a_missing_final_newline_does_not_matter(self):
        self.assertEqual(nz.revision_hash(PLANO), nz.revision_hash(PLANO.rstrip("\n")))

    def test_equivalent_unicode_forms_do_not_matter(self):
        # "ç" composto vs decomposto: o mesmo texto para quem le.
        composto = "Configuração"
        decomposto = "Configuração"
        self.assertNotEqual(composto, decomposto)
        self.assertEqual(nz.revision_hash(composto), nz.revision_hash(decomposto))


class SensitivityTests(unittest.TestCase):
    """O que DEVE mudar o hash. Errar aqui é uma aprovação velha autorizando plano novo."""

    def test_adding_a_sentence_changes_the_hash(self):
        self.assertNotEqual(nz.revision_hash(PLANO),
                            nz.revision_hash(PLANO + "Fazer outra coisa tambem.\n"))

    def test_removing_a_step_changes_the_hash(self):
        self.assertNotEqual(nz.revision_hash(PLANO),
                            nz.revision_hash(PLANO.replace("Fazer a coisa.\n", "")))

    def test_changing_a_single_character_changes_the_hash(self):
        self.assertNotEqual(nz.revision_hash(PLANO),
                            nz.revision_hash(PLANO.replace("Fazer", "Fazor")))

    def test_case_is_semantic_and_changes_the_hash(self):
        self.assertNotEqual(nz.revision_hash(PLANO), nz.revision_hash(PLANO.lower()))

    def test_a_blank_line_in_the_middle_changes_the_hash(self):
        # Estrutura e semantica num plano: colapsar linha vazia interna apagaria separacao de
        # secao, e duas secoes fundidas nao sao o mesmo plano.
        alterado = PLANO.replace("## Etapa 1\nFazer", "## Etapa 1\n\nFazer")
        self.assertNotEqual(nz.revision_hash(PLANO), nz.revision_hash(alterado))

    def test_indentation_at_the_start_of_a_line_changes_the_hash(self):
        alterado = PLANO.replace("Fazer a coisa.", "    Fazer a coisa.")
        self.assertNotEqual(nz.revision_hash(PLANO), nz.revision_hash(alterado))

    def test_a_nonbreaking_space_is_not_a_space(self):
        # NFC nao converte NBSP em espaco, e o corte conservador e deliberado: se eu tratasse os
        # dois como iguais, teria de justificar por que, e nao consigo.
        self.assertNotEqual(nz.revision_hash("a b"), nz.revision_hash("a b"))

    def test_reordering_steps_changes_the_hash(self):
        trocado = "# Plano\n\n## Etapa 1\n## Etapa 2\n"
        outro = "# Plano\n\n## Etapa 2\n## Etapa 1\n"
        self.assertNotEqual(nz.revision_hash(trocado), nz.revision_hash(outro))


class ShapeTests(unittest.TestCase):
    def test_the_hash_is_a_full_sha256_hex(self):
        valor = nz.revision_hash(PLANO)
        self.assertEqual(len(valor), 64)
        self.assertEqual(valor, valor.lower())
        int(valor, 16)      # levanta se não for hexadecimal

    def test_an_empty_plan_still_hashes(self):
        # Plano vazio e um caso real: o binario tem um ramo `empty-plan`. Ele nao pode explodir,
        # e tambem nao pode colidir com plano de verdade.
        self.assertEqual(len(nz.revision_hash("")), 64)
        self.assertNotEqual(nz.revision_hash(""), nz.revision_hash(PLANO))

    def test_none_is_treated_as_empty_instead_of_raising(self):
        self.assertEqual(nz.revision_hash(None), nz.revision_hash(""))

    def test_normalize_is_idempotent(self):
        uma = nz.normalize_plan(PLANO.replace("\n", "\r\n") + "  \n\n")
        self.assertEqual(uma, nz.normalize_plan(uma))

    def test_the_cycle_id_binds_session_and_prompt(self):
        a = nz.cycle_id("sessao-1", "prompt-1")
        self.assertEqual(a, nz.cycle_id("sessao-1", "prompt-1"))
        self.assertNotEqual(a, nz.cycle_id("sessao-1", "prompt-2"))
        self.assertNotEqual(a, nz.cycle_id("sessao-2", "prompt-1"))
        self.assertEqual(len(a), 64)

    def test_the_cycle_id_cannot_be_confused_by_concatenation(self):
        # Sem separador, ("ab","c") e ("a","bc") dariam o mesmo ciclo — sessoes diferentes
        # compartilhando estado de revisao.
        self.assertNotEqual(nz.cycle_id("ab", "c"), nz.cycle_id("a", "bc"))

    def test_a_missing_prompt_id_is_refused_instead_of_silently_shared(self):
        # Sem `prompt_id` todo plano da sessao cairia no mesmo ciclo, e uma aprovacao valeria
        # para o pedido seguinte.
        with self.assertRaises(ValueError):
            nz.cycle_id("sessao-1", "")
        with self.assertRaises(ValueError):
            nz.cycle_id("", "prompt-1")


if __name__ == "__main__":
    unittest.main()
