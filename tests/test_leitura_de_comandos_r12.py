"""O que um comando de shell prova (GATE-20261223-14)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core.run_evidence import scan  # noqa: E402
from suite_core.work_checks import read_shell  # noqa: E402


class ComandosTests(unittest.TestCase):
    def test_verificacao_de_verdade(self):
        for c in ("pytest -q", "rtk pytest", "cd x && python -m pytest -q tests", "npm test", "npm t", "npm run lint",
                  "npx vitest run", "python manage.py test", "php artisan test", "./run_tests.sh", "mvn -q verify",
                  "./gradlew :app:test", "cargo test", "go test ./...", "node --test tests/*.mjs", "uv run pytest",
                  "timeout 60 pytest -q", "make check", "dotnet test", "python tests/test_a.py", "CI=1 yarn test"):
            self.assertTrue(read_shell(c).checks, c)

    def test_so_citar_nao_verifica(self):
        for c in ("cat pytest.ini", "grep -n eslint package.json", "pip install ruff", "echo pytest", "pytest --version",
                  "pytest --collect-only", "ls tests/test_a.py", 'git commit -m "pytest passa"', "npm install jest",
                  "python suite_cli.py manifest phase f1 done --evidence tests/test_a.py"):
            self.assertFalse(read_shell(c).checks, c)

    def test_saida_com_falha_nao_verifica_mesmo_com_codigo_zero(self):
        self.assertFalse(read_shell("pytest -q | tail -3", "3 failed, 10 passed in 2s").checks)
        self.assertFalse(read_shell("mvn test || true", "[INFO] BUILD FAILURE").checks)
        self.assertTrue(read_shell("pytest -q | tail -3", "10 passed in 2s").checks)
        self.assertTrue(read_shell("pytest -q", "0 failed, 10 passed, 0 errors").checks)
        self.assertTrue(read_shell("bash tudo.sh; tail -1 log", "2911 passed").checks, "roteiro proprio com resumo")

    def test_edicao_pelo_shell(self):
        for c in ("sed -i 's/a/b/' src/a.py", "cat > src/a.py <<'X'\nprint(1)\nX", "cp b.py src/a.py", "echo 1 | tee src/a.py"):
            self.assertEqual(read_shell(c).code_edits, ("src/a.py",), c)
        for c in ("cat > /tmp/a.py <<'X'\n1\nX", "sed -n 1p src/a.py", "cat src/a.py > saida.txt"):
            self.assertEqual(read_shell(c).code_edits, (), c)

    def test_olhar_nao_e_progresso(self):
        for c in ("ls -la", "git status", "git log --oneline | head", "cat a | grep b", "pytest -q 2>/dev/null; true"):
            self.assertEqual(read_shell(c).changes, c.startswith("pytest"), c)

    def test_segundo_plano_so_conta_quando_termina_bem(self):
        def linha(tipo, **extra):
            return json.dumps({"timestamp": "2026-12-23T10:00:00Z", "type": tipo, **extra})
        uso = linha("assistant", message={"content": [{"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {
            "command": "pytest -q", "run_in_background": True}}]})
        res = linha("user", message={"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "rodando"}]})

        def aviso(fim):
            return linha("queue-operation", content="<task-notification><tool-use-id>toolu_1</tool-use-id>\n<status>completed"
                                                    f"</status>\n<summary>{fim}</summary>")
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "s.jsonl"
            for linhas, esperado in (((uso, res), False), ((uso, res, aviso("completed (exit code 0)")), True),
                                     ((uso, res, aviso("failed with exit code 1")), False)):
                t.write_text("\n".join(linhas), encoding="utf-8")
                self.assertEqual(scan(str(t), 1.0).last_check > 0, esperado, linhas[-1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
