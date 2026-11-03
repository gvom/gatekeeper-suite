"""Rodada 11, Fase 10: dashboard da Mini App rapido.

Medido: o dashboard levava 720-770ms por chamada, a cada 5s. 446ms disso era reler o transcript
INTEIRO (52MB) para somar tokens; 230ms era parsear centenas de cards (501 na maquina do dono)
porque o `gc()` do inbox existia e ninguem chamava.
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

from suite_core.miniapp import session_usage as su  # noqa: E402


def _linha(entrada, saida):
    return json.dumps({"type": "assistant", "message": {"usage": {
        "input_tokens": entrada, "output_tokens": saida}}}) + "\n"


class TokensIncrementaisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="su-r11-"))
        self.path = self.tmp / "t.jsonl"
        su.reset_cache()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_segunda_leitura_so_processa_o_trecho_novo(self):
        self.path.write_text(_linha(10, 1) * 3, encoding="utf-8")
        self.assertEqual(su.tokens_for_transcript(self.path).total, 33)
        lidos_antes = su.bytes_read()
        tamanho_antes = self.path.stat().st_size
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(_linha(100, 0))
        self.assertEqual(su.tokens_for_transcript(self.path).total, 133)
        self.assertEqual(su.bytes_read() - lidos_antes, self.path.stat().st_size - tamanho_antes)

    def test_linha_incompleta_espera_a_proxima_leitura(self):
        completa = _linha(5, 5)
        self.path.write_text(completa + completa[:20], encoding="utf-8")
        self.assertEqual(su.tokens_for_transcript(self.path).total, 10)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(completa[20:])
        self.assertEqual(su.tokens_for_transcript(self.path).total, 20)

    def test_arquivo_menor_recomeca_do_zero(self):
        self.path.write_text(_linha(50, 0) * 4, encoding="utf-8")
        self.assertEqual(su.tokens_for_transcript(self.path).total, 200)
        self.path.write_text(_linha(7, 0), encoding="utf-8")
        self.assertEqual(su.tokens_for_transcript(self.path).total, 7)

    def test_sem_mudanca_nao_le_nada(self):
        self.path.write_text(_linha(1, 1), encoding="utf-8")
        su.tokens_for_transcript(self.path)
        lidos = su.bytes_read()
        su.tokens_for_transcript(self.path)
        self.assertEqual(su.bytes_read(), lidos)


class CardsVencidosTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="inbox-r11-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        from suite_core.miniapp import decision_inbox
        decision_inbox.reset_gc_clock()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_listar_abertos_recolhe_os_vencidos_de_tempos_em_tempos(self):
        from suite_core.miniapp import decision_inbox as inbox
        velho = inbox.post_card("question", {}, [["a"]], 60.0, clock=lambda: 1000.0)
        agora = 1000.0 + 3600.0
        aberto = inbox.post_card("question", {}, [["a"]], 600.0, clock=lambda: agora)
        self.assertEqual([c["id"] for c in inbox.list_open(clock=lambda: agora)], [aberto.id])
        self.assertIsNone(inbox.read(velho.id), "vencido + carencia: arquivo removido")
        self.assertIsNotNone(inbox.read(aberto.id))

    def test_gc_nao_roda_a_cada_chamada(self):
        from suite_core.miniapp import decision_inbox as inbox
        agora = 5000.0
        inbox.post_card("question", {}, [["a"]], 99999.0, clock=lambda: agora)  # cria a pasta
        inbox.list_open(clock=lambda: agora)  # roda o gc
        velho = inbox.post_card("question", {}, [["a"]], 1.0, clock=lambda: 1.0)
        inbox.list_open(clock=lambda: agora + 10)  # dentro do intervalo: nao roda
        self.assertIsNotNone(inbox.read(velho.id))
        inbox.list_open(clock=lambda: agora + inbox.GC_INTERVAL_S + 1)
        self.assertIsNone(inbox.read(velho.id))


if __name__ == "__main__":
    unittest.main()
