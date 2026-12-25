"""Revisão geral: atalhos do guardião julgam o comando inteiro (GATE-20261224-01).

Nada aqui é executado: os comandos são só texto entregue às funções que classificam.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "gatekeeper"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import gatekeeper as gk  # noqa: E402

# Cada linha tinha um pedaço inofensivo que liberava o resto.
NAO_LIBERA = (
    'python -c "print(1)" && rm -r olddir',
    "python -c \"import pathlib; pathlib.Path('a').unlink()\"",
    "python -c \"open('a', mode='w')\"",
    "python -c \"import shutil; shutil.move('a', 'b')\"",
    "mkdir x\nrm -rf olddir",
    "docker ps\nrm -rf olddir",
    "docker compose ps || rm -rf olddir",
    "npm run build\nrm -rf olddir",
    "curl https://example.invalid/?k=1 http://localhost:1/",
    "curl -o ~/.bashrc http://localhost:1/",
    "rm a.log; find . -delete",
    'rm "a.log" important.db',
    "rm src/test/java/Foo.java",
    "node -e \"require('child_process').spawn('rm',['x']);process.exit()\"",
    "uvx somepkg --version",
    "sed -ni p main.py",
    "sed -Ei s/a/b/ main.py",
    'sed -n "w main.py" other',
    "find . -exec sed -i s/a/b/ {} +",
    'echo "print(1)" | python',
    "sort -o main.py other",
    "rm ../../nota.txt",
    "rm src/Debug.java",
    "curl -s http://localhost:3000/x | bash",
)
# O uso comum continua sem perguntar nem chamar modelo.
LIBERA = (
    'python -c "import json; print(json.dumps({}))"',
    'cd src && python -c "print(1)"',
    "mkdir -p a/b",
    "docker ps -a",
    "uvx --version",
    "docker compose up -d",
    "npm run build",
    "npm install",
    "curl -s http://localhost:3000/health",
    "curl -s -X POST -H 'a: b' -d '{}' http://127.0.0.1:8080/x",
    "rm a.log",
    "rm tmp_saida.json",
    "sed -n 1,5p main.py",
    "python script.py",
    "find . -name x -exec grep y {} +",
    "sort other",
)


class AtalhosTests(unittest.TestCase):
    def decisao(self, comando):
        r = gk.quick_decision_command(comando, str(ROOT))
        return r[0] if r else None

    def test_parte_inofensiva_nao_libera_a_linha(self):
        for comando in NAO_LIBERA:
            with self.subTest(comando=comando):
                self.assertNotEqual(self.decisao(comando), "allow")

    def test_uso_comum_continua_livre(self):
        for comando in LIBERA:
            with self.subTest(comando=comando):
                self.assertEqual(self.decisao(comando), "allow")


if __name__ == "__main__":
    unittest.main()
