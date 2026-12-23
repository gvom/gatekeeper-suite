"""O que conta como produção, por comando, PowerShell e ferramenta MCP (GATE-20261223-24).

As amostras de `fixtures/production_samples.json` são só texto passado ao detector: nada é executado.
"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ.parent))

from suite_core import production_guard as pg  # noqa: E402

AMOSTRAS = json.loads((RAIZ / "fixtures" / "production_samples.json").read_text(encoding="utf-8"))
PACOTE = {"scripts": {"test": "vitest run", "build": "tsc", "envia": "scp dist web1:/srv", "deploy:prod": "x",
                      "com-gancho": "echo oi", "postcom-gancho": "scp dist web1:/srv"}}
PACOTE_API = {"scripts": {"sobe": "ssh web1 ls", "build": "tsc"}}
MAKE = ("DEST = web1\n.PHONY: all test envia tudo\nall: test\n\t@echo ok\ntest:\n\t$(MAKE) -v\n\tpytest -q\n"
        "envia: test\n\t-rsync -a dist $(DEST):/srv\ntudo: all envia\n")
SCRIPTS = {"a.sh": "cd x\nssh web1 ls\n", "b.sh": "echo oi\n", "c.py": "import paramiko\n", "d.py": "print(1)\n"}


class DetectorTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="detector-")
        self.addCleanup(pasta.cleanup)
        self.projeto = Path(pasta.name)
        for nome, texto in {**SCRIPTS, "package.json": json.dumps(PACOTE), "Makefile": MAKE,
                            "Outro.mk": "x:\n\tssh web1 ls\n", "sub/Makefile": "test:\n\tpytest\n",
                            "api/package.json": json.dumps(PACOTE_API), "b.ps1": "Get-Date\n"}.items():
            (self.projeto / nome).parent.mkdir(exist_ok=True)
            (self.projeto / nome).write_text(texto, encoding="utf-8")

    def confere(self, detector, grupo):
        for texto in AMOSTRAS[grupo]["conta"]:
            with self.subTest(conta=texto):
                self.assertTrue(detector(texto, str(self.projeto)))
        for texto in AMOSTRAS[grupo]["segue"]:
            with self.subTest(segue=texto):
                self.assertEqual(detector(texto, str(self.projeto)), "")

    def test_bash(self):
        self.confere(pg.production_bash, "bash")

    def test_script_do_projeto_e_lido(self):
        self.confere(pg.production_bash, "scripts")

    def test_powershell(self):
        self.confere(pg.production_powershell, "powershell")

    def test_linha_feita_para_travar_a_leitura_responde_logo(self):
        for programa in ("sed 's/" + "\\" * 80 + "' f", "sed 's/" + "\\a" * 80 + "' f", "sed '" + "/" + "\\" * 80 + "' f",
                         "awk '" + '"|' * 4000 + "'", "sed '" + ";" + " " * 20000 + "' f",
                         "sed '" + "\n \t" * 4000 + "' f", "git -c " + "a." * 4000 + "x status"):
            with self.subTest(inicio=programa[:20]):
                antes = time.perf_counter()
                self.assertTrue(pg.production_bash(programa + "; ssh prod reboot", str(self.projeto)))
                self.assertLess(time.perf_counter() - antes, 3)

    def test_escrita_em_vinculo_de_producao_ve_dentro_do_bloco(self):
        self.assertTrue(pg.writes_powershell("Get-ChildItem | ForEach-Object { Remove-Item $_ }"))
        self.assertEqual(pg.writes_powershell("Get-Service | Where-Object { $_.Status -eq 'Running' }"), "")

    def test_mcp(self):
        self.confere(lambda tool, _pasta: pg.production_mcp(tool), "mcp")


if __name__ == "__main__":
    unittest.main()
