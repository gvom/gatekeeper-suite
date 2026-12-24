"""Duas sessoes editando o mesmo arquivo: um aviso por arquivo e par (GATE-20261223-17)."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from suite_core import file_collision as fc


def _edit(sid, arquivo, evento="PostToolUse", ferramenta="Edit"):
    return {"hook_event_name": evento, "session_id": sid, "tool_name": ferramenta,
            "tool_input": {"file_path": str(arquivo)}, "cwd": str(Path(arquivo).parent)}


class CollisionTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="colisao-"))
        self.arquivo = self.base / "app.py"
        self.enviados = []
        self.vivas = ["s1", "s2", "s3"]
        for alvo in (mock.patch.object(fc, "suite_dir", return_value=self.base / "suite"),
                     mock.patch.dict("os.environ", {"GATEKEEPER_UI_LANGUAGE": "pt"})):
            alvo.start()
            self.addCleanup(alvo.stop)

    def nota(self, evento, agora=1000.0):
        return fc.note(evento, now=agora, notifier=lambda t, **k: self.enviados.append(t),
                       live=lambda: [SimpleNamespace(session_id=s, name=f"nome-{s}") for s in self.vivas])

    def test_outra_sessao_no_mesmo_arquivo_avisa_nos_dois_lugares(self):
        self.assertEqual(self.nota(_edit("s1", self.arquivo)), "")
        aviso = self.nota(_edit("s2", self.arquivo), 1100.0)
        self.assertIn("app.py", aviso)
        self.assertIn("nome-s1", aviso)
        self.assertEqual(len(self.enviados), 1)

    def test_um_aviso_por_arquivo_e_par(self):
        self.nota(_edit("s1", self.arquivo))
        self.nota(_edit("s2", self.arquivo))
        self.assertEqual(self.nota(_edit("s1", self.arquivo)), "")
        self.assertEqual(self.nota(_edit("s2", self.arquivo)), "")
        self.assertNotEqual(self.nota(_edit("s3", self.arquivo)), "")
        self.assertEqual(len(self.enviados), 2)

    def test_mesma_sessao_outra_pasta_e_leitura_nao_avisam(self):
        self.nota(_edit("s1", self.arquivo))
        self.assertEqual(self.nota(_edit("s1", self.arquivo)), "")
        self.assertEqual(self.nota(_edit("s2", self.base / ".worktrees" / "x" / "app.py")), "")
        self.assertEqual(self.nota(_edit("s2", self.arquivo, ferramenta="Read")), "")
        self.assertEqual(self.nota(_edit("s2", self.arquivo, evento="PostToolUseFailure")), "")

    def test_edicao_antiga_ou_sessao_fechada_nao_conta(self):
        self.nota(_edit("s1", self.arquivo))
        self.assertEqual(self.nota(_edit("s2", self.arquivo), 1000.0 + fc.WINDOW_S + 1), "")
        self.nota(_edit("s3", self.base / "b.py"))
        self.vivas = ["s2"]
        self.assertEqual(self.nota(_edit("s2", self.base / "b.py")), "")

    def test_caminho_relativo_e_o_mesmo_arquivo(self):
        self.nota(_edit("s1", self.arquivo))
        evento = _edit("s2", self.arquivo)
        evento["tool_input"]["file_path"] = "app.py"
        self.assertNotEqual(self.nota(evento), "")

    def test_nomes_hostis_viram_uma_linha_curta(self):
        hostil = "a\n\x1b[31m\u202e" + "z" * 200
        self.assertEqual(len(fc.plain(hostil)), 60)
        self.assertNotRegex(fc.plain(hostil), r"[\x00-\x1f\u202e]")

    def test_recentes_para_a_faixa(self):
        self.nota(_edit("s1", self.arquivo))
        self.nota(_edit("s2", self.arquivo), 1100.0)
        self.assertEqual(fc.recent(1200.0), [("s1", "s2", "app.py")])
        self.assertEqual(fc.recent(1100.0 + fc.WINDOW_S + 1), [])

    def test_gancho_nao_escreve_nada_na_saida(self):
        import io
        import governor_inflight_end as gancho
        saida = io.StringIO()
        with mock.patch("suite_core.file_collision.note", return_value="aviso") as nota, \
                mock.patch("governor.inflight.InflightTracker"), mock.patch("sys.stdout", saida), \
                mock.patch("suite_core.hook_input.read_stdin", return_value='{"session_id": "s1"}'):
            gancho.main()
        nota.assert_called_once()
        self.assertEqual(saida.getvalue(), "")

    def test_estado_estragado_nao_derruba(self):
        (self.base / "suite").mkdir()
        (self.base / "suite" / fc.STATE_FILE).write_text('{"files": 3, "warned": []}', encoding="utf-8")
        self.assertEqual(self.nota(_edit("s1", self.arquivo)), "")


if __name__ == "__main__":
    unittest.main()
