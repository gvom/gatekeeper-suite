"""Triagem de trabalho assíncrono: quanto tempo uma tarefa pode calar o verificador.

Medido nesta instalação antes de existir triagem: a tarefa `b17xfx2i9` terminou em 30/07 às 12:05
— arquivo de saída intocado desde então, com resultado completo — e o harness continuou
reportando-a como viva em **todo** `Stop` de 30/07 17:15 a 01/08 17:15. Vinte e quatro vereditos
seguidos em `WAITING_TOOL`, que não é conclusão nem é retomável: sem aviso no Telegram e sem
retomada automática, os dois pelo mesmo ID morto.

O que torna isso grave num guardião não é a perda de uma mensagem, é a forma da falha: silêncio
não se parece com defeito. Parece que não havia nada a dizer. Ficou assim por dois dias.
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

from suite_core import async_watch as aw  # noqa: E402

SESSAO = "sessao-de-teste"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="async-watch-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.tasks = self.tmp / "tasks"
        self.tasks.mkdir(parents=True, exist_ok=True)
        self.agora = time.time()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def saida(self, task_id: str, quando: float) -> None:
        arquivo = self.tasks / f"{task_id}.output"
        arquivo.write_text("x", encoding="utf-8")
        os.utime(arquivo, (quando, quando))

    def partition(self, ids, *, quando=None):
        return aw.partition(ids, session_id=SESSAO,
                            now=self.agora if quando is None else quando,
                            tasks_dir=self.tasks)


class TestIdade(Base):
    def test_o_primeiro_avistamento_nunca_e_descartado(self):
        """Uma tarefa recém-vista pode ter acabado de começar. Descartá-la devolveria a execução
        ao dono no meio do trabalho, que é o erro oposto e igualmente ruim."""
        self.saida("t1", self.agora - 10 * 86400)   # saída antiga de propósito
        vivas, obsoletas = self.partition(["t1"])
        self.assertEqual(vivas, ("t1",))
        self.assertEqual(obsoletas, ())

    def test_velha_e_sem_sinal_e_descartada(self):
        self.saida("t1", self.agora)
        self.partition(["t1"])                       # registra o primeiro avistamento
        vivas, obsoletas = self.partition(["t1"], quando=self.agora + 2 * aw.MAX_QUIET_S)
        self.assertEqual(vivas, ())
        self.assertEqual(obsoletas, ("t1",))

    def test_velha_mas_ainda_escrevendo_sobrevive(self):
        """Prova de vida vence idade: um build de três horas que segue imprimindo está vivo."""
        self.saida("t1", self.agora)
        self.partition(["t1"])
        depois = self.agora + 5 * aw.MAX_QUIET_S
        self.saida("t1", depois - 5)                 # escreveu agora mesmo
        vivas, obsoletas = self.partition(["t1"], quando=depois)
        self.assertEqual(vivas, ("t1",))
        self.assertEqual(obsoletas, ())

    def test_o_caso_medido_b17xfx2i9(self):
        """Terminou às 12:05 de um dia e seguia 'viva' dois dias depois."""
        morta = self.agora - 2 * 86400
        self.saida("b17xfx2i9", morta)
        aw.partition(["b17xfx2i9"], session_id=SESSAO, now=morta, tasks_dir=self.tasks)
        vivas, obsoletas = self.partition(["b17xfx2i9"])
        self.assertEqual(vivas, ())
        self.assertEqual(obsoletas, ("b17xfx2i9",))


class TestSemProvaDeVida(Base):
    def test_sem_arquivo_a_idade_decide(self):
        """O layout de diretório do harness não é contrato. Quando a prova não pode ser obtida, o
        teto sozinho decide — porque a alternativa é o silêncio permanente que isto corrige."""
        self.partition(["fantasma"])
        vivas, obsoletas = self.partition(["fantasma"], quando=self.agora + 2 * aw.MAX_QUIET_S)
        self.assertEqual(obsoletas, ("fantasma",))

    def test_pasta_inexistente_nao_levanta(self):
        vivas, _ = aw.partition(["t1"], session_id=SESSAO, now=self.agora,
                                tasks_dir=self.tmp / "nao-existe")
        self.assertEqual(vivas, ("t1",))

    def test_caminho_como_texto_nao_levanta(self):
        """Um hook de encerramento não pode morrer por causa do tipo de um argumento."""
        vivas, _ = aw.partition(["t1"], session_id=SESSAO, now=self.agora,
                                tasks_dir=str(self.tasks))
        self.assertEqual(vivas, ("t1",))


class TestRegistro(Base):
    def test_id_que_sumiu_e_esquecido(self):
        """Sessão longa não pode acumular o histórico inteiro de tarefas no arquivo de estado."""
        self.partition(["a", "b"])
        self.partition(["b"])
        self.assertEqual(set(aw._carregar(SESSAO)), {"b"})

    def test_id_que_volta_e_tarefa_nova(self):
        """Herdar a idade da anterior mataria a nova no nascimento."""
        self.partition(["a"])
        self.partition([])                            # sumiu
        depois = self.agora + 10 * aw.MAX_QUIET_S
        vivas, obsoletas = self.partition(["a"], quando=depois)
        self.assertEqual(vivas, ("a",), "o id que voltou foi tratado como velho")
        self.assertEqual(obsoletas, ())

    def test_lista_vazia_limpa_o_registro(self):
        self.partition(["a"])
        self.partition([])
        self.assertEqual(aw._carregar(SESSAO), {})

    def test_sem_sessao_nao_grava(self):
        vivas, _ = aw.partition(["a"], session_id="", now=self.agora, tasks_dir=self.tasks)
        self.assertEqual(vivas, ("a",))

    def test_estado_corrompido_nao_levanta(self):
        caminho = aw.state_path(SESSAO)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text("{nao e json", encoding="utf-8")
        self.assertEqual(aw._carregar(SESSAO), {})
        vivas, _ = self.partition(["a"])
        self.assertEqual(vivas, ("a",))


class TestTeto(unittest.TestCase):
    def test_ha_um_piso_de_sanidade(self):
        """Um teto minúsculo transformaria toda tarefa longa em morta e devolveria execuções ao
        dono no meio do trabalho."""
        self.assertGreaterEqual(aw._limite(), aw.MIN_QUIET_S)

    def test_o_aviso_nomeia_as_tarefas(self):
        """'algo ficou para trás' não dá para investigar."""
        texto = aw.describe(["b17xfx2i9", "outra"])
        self.assertIn("b17xfx2i9", texto)
        self.assertIn("outra", texto)

    def test_sem_obsoletas_nao_ha_aviso(self):
        self.assertEqual(aw.describe([]), "")


class TestIntegracaoComOVeredito(Base):
    def test_tarefa_morta_nao_impede_mais_a_conclusao(self):
        """O teste que resume o defeito inteiro: com a tarefa morta na lista, `verify` devolvia
        `WAITING_TOOL` — nem conclusão nem retomada."""
        from suite_core import completion_check as cc

        self.saida("morta", self.agora - 2 * 86400)
        payload = {"background_tasks": [{"id": "morta"}], "session_id": SESSAO,
                   "cwd": str(self.tmp)}
        # Primeiro `Stop`: idade desconhecida, então ainda segura — e deve segurar mesmo.
        primeira = cc.collect(payload=payload, manifest=None, now=self.agora)
        self.assertEqual(primeira.background_tasks, ("morta",))
        self.assertEqual(cc.verify(None, primeira).state, cc.WAITING_TOOL)

        # Passado o teto sem nenhum sinal de vida, deixa de calar.
        depois = self.agora + 2 * aw.MAX_QUIET_S
        segunda = cc.collect(payload=payload, manifest=None, now=depois)
        self.assertEqual(segunda.background_tasks, ())
        self.assertEqual(segunda.stale_background_tasks, ("morta",))
        veredito = cc.verify(None, segunda)
        self.assertNotEqual(veredito.state, cc.WAITING_TOOL)
        self.assertTrue(any("morta" in a for a in veredito.warnings),
                        "descartou em silencio: quem le o desfecho nao fica sabendo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
