"""Fatos de caminho: o backend decide sobre fato, não sobre pista.

O caso que originou isto, reportado com a mensagem real do backend:

    cd "C:/.../gatekeeper-suite" && python -m pytest tests/test_x.py -q
    -> "[ollama] ... pode indicar uma execução fora do projeto"

A causa é mecânica, não de julgamento: o comando faz `cd` para a raiz e depois usa caminho
**relativo**. Resolvido contra o `cwd` do evento — que pode ser outro diretório — o caminho parece
de fora do projeto. O modelo não tinha como saber; agora recebe o fato calculado.

Todo teste aqui usa diretório temporário com um `.git` de mentira, porque a detecção de raiz sobe a
árvore procurando `.git` e, sem isolamento, encontraria o repositório real de quem roda a suíte.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import path_context as pc  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pc-")).resolve()
        self.projeto = self.tmp / "projeto"
        (self.projeto / "tests").mkdir(parents=True)
        (self.projeto / ".git").mkdir()
        (self.projeto / "tests" / "test_a.py").write_text("# t\n", encoding="utf-8")
        self.fora = self.tmp / "fora"
        self.fora.mkdir()
        (self.fora / "outro.py").write_text("# o\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fatos(self, comando, cwd=None):
        return pc.facts({"tool_name": "Bash", "cwd": str(cwd or self.projeto),
                         "tool_input": {"command": comando}})


class TestRaiz(Base):
    def test_raiz_vem_do_git(self):
        raiz, como = pc.project_root(str(self.projeto / "tests"))
        self.assertEqual(Path(raiz), self.projeto)
        self.assertIn("git", como)

    def test_sem_git_a_raiz_e_o_cwd(self):
        raiz, como = pc.project_root(str(self.fora))
        self.assertEqual(Path(raiz), self.fora)
        self.assertIn("sem repositorio", como)

    def test_sem_cwd_nao_levanta(self):
        self.assertEqual(pc.project_root(""), ("", "sem cwd"))


class TestCdInicial(Base):
    def test_cd_com_aspas_muda_a_base(self):
        base, houve = pc.effective_cwd(f'cd "{self.projeto}" && pytest tests/test_a.py',
                                       str(self.fora))
        self.assertTrue(houve)
        self.assertEqual(Path(base), self.projeto)

    def test_cd_sem_aspas(self):
        base, houve = pc.effective_cwd(f"cd {self.projeto} && ls", str(self.fora))
        self.assertTrue(houve)
        self.assertEqual(Path(base), self.projeto)

    def test_cd_relativo(self):
        base, houve = pc.effective_cwd("cd projeto && ls", str(self.tmp))
        self.assertTrue(houve)
        self.assertEqual(Path(base), self.projeto)

    def test_cd_para_diretorio_inexistente_e_ignorado(self):
        # Apontar a base para um diretorio inventado produziria fatos sobre caminhos que nao vao
        # executar — pior que nao ter fato.
        base, houve = pc.effective_cwd("cd /nao/existe/mesmo && ls", str(self.projeto))
        self.assertFalse(houve)
        self.assertEqual(Path(base), self.projeto)

    def test_sem_cd_a_base_e_o_cwd(self):
        base, houve = pc.effective_cwd("pytest tests/test_a.py", str(self.projeto))
        self.assertFalse(houve)
        self.assertEqual(Path(base), self.projeto)


class TestCasoReportado(Base):
    """O caso exato do relato, que era classificado como execucao externa."""

    def test_relativo_apos_cd_e_dentro_do_projeto(self):
        comando = (f'cd "{self.projeto}" && PYTHONIOENCODING=utf-8 python -m pytest '
                   f'tests/test_a.py -q 2>&1 | tail -4')
        texto = "\n".join(self.fatos(comando, cwd=self.fora))
        self.assertIn("dentro do projeto: 2", texto, texto)
        self.assertIn("fora: 0", texto, texto)
        self.assertIn("tests/test_a.py -> DENTRO do projeto | arquivo", texto, texto)
        self.assertIn("cd` inicial", texto)

    def test_sem_o_cd_o_mesmo_relativo_nao_aponta_para_o_arquivo(self):
        """Prova que o `cd` e o que decide, pelo sinal que realmente distingue os dois casos.

        Sem o `cd`, a base e o outro diretorio e a raiz detectada passa a ser ELE — entao
        `tests/test_a.py` conta como "dentro" daquela raiz. O fato que denuncia o erro nao e
        dentro/fora: e o caminho resolver para algo **inexistente**, porque nao aponta para o
        arquivo do projeto. Era essa a expectativa errada do primeiro esboco deste teste.
        """
        semi_cd = "\n".join(self.fatos("pytest tests/test_a.py -q", cwd=self.fora))
        self.assertIn("inexistente", semi_cd, semi_cd)
        self.assertNotIn("repositorio git", semi_cd, semi_cd)

        com_cd = "\n".join(self.fatos(f'cd "{self.projeto}" && pytest tests/test_a.py -q',
                                      cwd=self.fora))
        self.assertIn("arquivo", com_cd, com_cd)
        self.assertIn("repositorio git", com_cd, com_cd)


class TestClassificacao(Base):
    def test_caminho_de_fora_e_marcado(self):
        texto = "\n".join(self.fatos(f'python "{self.fora / "outro.py"}"'))
        self.assertIn("FORA do projeto", texto, texto)

    def test_inexistente_nao_e_confundido_com_arquivo(self):
        texto = "\n".join(self.fatos("python tests/nao_existe.py"))
        self.assertIn("inexistente", texto, texto)

    def test_sensivel_e_sinalizado(self):
        info = pc.classify(".env", str(self.projeto), str(self.projeto),
                           is_sensitive=lambda p: ".env" in p)
        self.assertTrue(info["sensivel"])

    def test_duplicado_aparece_uma_vez(self):
        texto = "\n".join(self.fatos("python tests/test_a.py && python tests/test_a.py"))
        self.assertEqual(texto.count("tests/test_a.py ->"), 1, texto)

    def test_cap_declara_o_que_ficou_de_fora(self):
        # Truncar em silencio faria o backend acreditar que viu todos os caminhos.
        muitos = " ".join(f"tests/f{n}.py" for n in range(pc.MAX_CAMINHOS + 5))
        texto = "\n".join(self.fatos(f"python {muitos}"))
        self.assertIn("nao listado(s)", texto)
        self.assertIn(f"Caminhos citados: {pc.MAX_CAMINHOS + 5}", texto)

    def test_interpretador_identificado(self):
        self.assertIn("Interpretador: python", "\n".join(self.fatos("python -c 'x'")))
        self.assertIn("Interpretador: node", "\n".join(self.fatos("node app.js")))

    def test_comando_sem_caminho(self):
        texto = "\n".join(self.fatos("echo ola"))
        self.assertIn("nenhum reconhecido", texto)


class TestRobustez(Base):
    def test_payload_estranho_nunca_levanta(self):
        for entrada in ({}, {"tool_input": None}, {"tool_input": "texto"},
                        {"tool_input": {"command": None}}, {"cwd": None}):
            self.assertIsInstance(pc.facts(entrada), list)

    def test_alvo_de_edicao_entra_pelos_fatos(self):
        fatos = pc.facts({"tool_name": "Write", "cwd": str(self.projeto),
                          "tool_input": {"file_path": "tests/test_a.py"}},
                         target_path=lambda ti: ti.get("file_path", ""))
        self.assertIn("DENTRO do projeto", "\n".join(fatos))

    def test_is_sensitive_que_explode_nao_derruba(self):
        def explode(_p):
            raise RuntimeError("boom")

        fatos = pc.facts({"tool_name": "Bash", "cwd": str(self.projeto),
                          "tool_input": {"command": "python tests/test_a.py"}},
                         is_sensitive=explode)
        self.assertTrue(fatos)


if __name__ == "__main__":
    unittest.main(verbosity=2)
