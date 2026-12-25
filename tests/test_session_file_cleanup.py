"""Falha ao trocar o arquivo de sessão não deixa `.tmp` para trás (auditoria 2026-12-25, A2)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _pasta in (ROOT, ROOT / "gatekeeper"):
    if str(_pasta) not in sys.path:
        sys.path.insert(0, str(_pasta))

import gatekeeper as qg  # noqa: E402


class ArquivoDeSessao(unittest.TestCase):
    def test_falha_na_troca_nao_deixa_tmp(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = str(Path(pasta) / "sessao.json")
            with mock.patch.object(qg, "SESSION_FILE", alvo), \
                 mock.patch.object(qg.os, "replace", side_effect=PermissionError("em uso")), \
                 mock.patch.object(qg.time, "sleep"):
                with self.assertRaises(OSError):
                    qg._write_session_file({"session_id": "s"})
            self.assertEqual([p for p in Path(pasta).rglob("*") if p.is_file()], [])


if __name__ == "__main__":
    unittest.main()
