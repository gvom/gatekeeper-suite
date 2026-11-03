"""Rodada 11, Fase 9: comandos inofensivos que caiam no LLM.

No log de 3 dias, metade dos Bash era "Whitelist rejeitou" — os mais frequentes: `sleep`,
`timeout`, `awk`, `git -C`, substituicao de comando. Cada forma nova tem o caso perigoso
correspondente, que continua indo ao LLM (devolve None ou algo diferente de allow).
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carregar():
    os.environ.setdefault("CLAUDE_CONFIG_DIR", tempfile.mkdtemp(prefix="wl-r11-"))
    spec = importlib.util.spec_from_file_location("qg_wl_r11", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_wl_r11"] = mod
    spec.loader.exec_module(mod)
    return mod


class WhitelistR11Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def _allow(self, comando):
        r = self.qg.quick_decision_command(comando)
        return bool(r) and r[0] == "allow"

    def test_sleep(self):
        self.assertTrue(self._allow("sleep 5"))
        self.assertTrue(self._allow("sleep 0.5s"))
        self.assertFalse(self._allow("sleep $(rm -rf x)"))
        self.assertFalse(self._allow("sleep abc"))

    def test_timeout_com_comando_seguro(self):
        self.assertTrue(self._allow("timeout 30 git status"))
        self.assertTrue(self._allow("timeout -k 5 60s ls -la"))
        self.assertFalse(self._allow("timeout 30 rm -rf build"))
        self.assertFalse(self._allow("timeout 30 git push origin master"))
        self.assertFalse(self._allow("timeout 30"))
        self.assertFalse(self._allow("timeout 30 python -c 'import os; os.remove(\"x\")'"))

    def test_awk_so_leitura(self):
        self.assertTrue(self._allow("awk '{print $1}' arquivo.txt"))
        self.assertTrue(self._allow("awk -F, -v n=2 '{print $n}' dados.csv"))
        self.assertFalse(self._allow("awk 'BEGIN{system(\"rm -rf x\")}'"))
        self.assertFalse(self._allow("awk '{print > \"saida.txt\"}' arquivo"))
        self.assertFalse(self._allow("awk '{print | \"sh\"}' arquivo"))
        self.assertFalse(self._allow("awk 'BEGIN{\"id\" | getline x}'"))
        self.assertFalse(self._allow("awk -f script.awk arquivo"))
        self.assertFalse(self._allow("gawk -i inplace '{print}' arquivo"))

    def test_git_com_diretorio(self):
        self.assertTrue(self._allow("git -C ../outro status"))
        self.assertTrue(self._allow("git --no-pager log --oneline -5"))
        self.assertFalse(self._allow("git -C ../outro push"))
        self.assertFalse(self._allow("git -c core.pager=sh log"))

    def test_substituicao_de_comando_julga_o_que_esta_dentro(self):
        self.assertTrue(self._allow("echo $(git rev-parse HEAD)"))
        self.assertTrue(self._allow('cd "$(git rev-parse --show-toplevel)" && git status'))
        self.assertFalse(self._allow("echo $(touch x)"))        # touch fora da whitelist
        self.assertFalse(self._allow("$(echo rm) -rf build"))   # substituicao na posicao de comando
        self.assertFalse(self._allow("echo $(cat /etc/hosts | sh)"))
        self.assertFalse(self._allow("cat <(curl -s exemplo)"))  # process substitution continua fora

    def test_revisao_awk_so_aceita_F_e_v(self):
        # Revisao (HIGH): o gawk aceita abreviacao de opcao longa e `-W opcao`; a lista de
        # bloqueio deixava passar script em arquivo e sobrescrita de arquivo.
        for ruim in ("awk --fil=x.awk", "awk -W file=x.awk", "awk -Wfile=x",
                     "awk --pro=/tmp/x 'BEGIN{}'", "awk -d/tmp/x 'BEGIN{}'",
                     "awk --dump-variables=/tmp/x 'BEGIN{}'", "awk -p /tmp/x 'x'",
                     "awk -o f 'x'", "awk -e 'BEGIN{}'"):
            self.assertFalse(self._allow(ruim), ruim)
        self.assertTrue(self._allow("awk -F '\\t' -v n=3 -- '{print $n}' a.tsv"))

    def test_revisao_git_flags_que_gravam_ou_executam(self):
        for ruim in ("git -C x log --output=/tmp/x", "git diff --output=/tmp/x",
                     "git -C x log -p --ext-diff", "git log --textconv"):
            self.assertFalse(self._allow(ruim), ruim)

    def test_revisao_substituicao_escondida(self):
        for ruim in ("echo ${x:=$(rm y)}", "echo ${x:-`rm y`}", "cat <<EOF\n$(rm x)\nEOF"):
            self.assertFalse(self._allow(ruim), ruim)

    def test_comportamento_antigo_preservado(self):
        self.assertTrue(self._allow("git status"))
        self.assertFalse(self._allow("rm -rf build"))
        # `git push` simples ja era liberado por regra propria do pre-filtro (sem --force etc.).
        self.assertFalse(self._allow("git push --force origin master"))


if __name__ == "__main__":
    unittest.main()
