"""No Windows, os ganchos rodam no Git Bash: sem ele o Claude Code recusa a ferramenta (GATE-20261223-05)."""
import unittest
from unittest import mock

from suite_core import health


class GitBashTests(unittest.TestCase):
    def itens(self, *, windows=True, env=None, existe=(), git=None):
        with mock.patch.object(health.os.path, "isfile", side_effect=lambda p: str(p).replace("\\", "/") in existe), \
                mock.patch.object(health.shutil, "which", side_effect=lambda n: git if n == "git" else None):
            return health._git_bash_items(env or {}, windows=windows)

    def test_fora_do_windows_nao_aparece(self):
        self.assertEqual(self.itens(windows=False), [])

    def test_ausente_e_erro_com_remedio(self):
        item, = self.itens()
        self.assertEqual(item.status, "error")
        self.assertIn("CLAUDE_CODE_GIT_BASH_PATH", item.remediation)

    def test_encontra_pela_variavel_e_pelo_git(self):
        self.assertEqual(self.itens(env={"CLAUDE_CODE_GIT_BASH_PATH": "D:/b/bash.exe"}, existe=("D:/b/bash.exe",))[0].status, "ok")
        self.assertEqual(self.itens(git="C:/Git/cmd/git.exe", existe=("C:/Git/bin/bash.exe",))[0].status, "ok")

    def test_variavel_apontando_para_nada_e_erro(self):
        self.assertEqual(self.itens(env={"CLAUDE_CODE_GIT_BASH_PATH": "D:/x.exe"}, git="C:/Git/cmd/git.exe",
                                    existe=("C:/Git/bin/bash.exe",))[0].status, "error")


if __name__ == "__main__":
    unittest.main()
