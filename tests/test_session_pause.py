"""Trava de pausa por sessao (Rodada 5, Fase 1): um JSON por sessao, aditiva a pausa global."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import session_pause as sp  # noqa: E402


class SessionPauseTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="session-pause-"))

    def test_sessao_nunca_pausada_por_padrao(self):
        self.assertFalse(sp.is_paused("s1", base_dir=self.base))

    def test_pause_marca_e_is_paused_confirma(self):
        sp.pause("s1", reason="dono pausou pela Mini App", base_dir=self.base)
        self.assertTrue(sp.is_paused("s1", base_dir=self.base))

    def test_resume_desfaz_a_pausa(self):
        sp.pause("s1", base_dir=self.base)
        sp.resume("s1", base_dir=self.base)
        self.assertFalse(sp.is_paused("s1", base_dir=self.base))

    def test_pausar_uma_sessao_nao_afeta_outra(self):
        sp.pause("s1", base_dir=self.base)
        self.assertFalse(sp.is_paused("s2", base_dir=self.base))

    def test_sem_session_id_nunca_pausa(self):
        self.assertFalse(sp.is_paused(None, base_dir=self.base))
        self.assertFalse(sp.is_paused("", base_dir=self.base))

    def test_id_fora_do_formato_e_ignorado_sem_estourar(self):
        # Mesma defesa que decision_inbox.py aplica a ids de card -- nao tenta ler/escrever
        # fora do diretorio esperado.
        self.assertFalse(sp.is_paused("../../etc/passwd", base_dir=self.base))
        self.assertIsNone(sp.pause("../../etc/passwd", base_dir=self.base))

    def test_registro_grava_motivo_e_data(self):
        registro = sp.pause("s1", reason="teste", base_dir=self.base)
        self.assertEqual(registro["sessionId"], "s1")
        self.assertTrue(registro["paused"])
        self.assertEqual(registro["reason"], "teste")
        self.assertTrue(registro["updatedAt"])

    def test_resume_limpa_o_motivo(self):
        sp.pause("s1", reason="teste", base_dir=self.base)
        registro = sp.resume("s1", base_dir=self.base)
        self.assertFalse(registro["paused"])
        self.assertEqual(registro["reason"], "")


if __name__ == "__main__":
    unittest.main()
