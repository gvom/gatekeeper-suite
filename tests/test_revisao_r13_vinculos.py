"""Revisão geral: espelho, detector de produção, broker e análise de conteúdo (GATE-20261224-01)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import content_analysis as ca, live_mirror, production_detect  # noqa: E402
from suite_core.remote import broker_client  # noqa: E402
from suite_core.remote.broker_protocol import CursorGap  # noqa: E402


class RevisaoTests(unittest.TestCase):
    def test_espelho_redige_antes_de_cortar(self):
        chave = "CHAVE" + "x" * 40
        def redigir(texto):
            return texto.replace(chave, "[oculto]")
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "t.jsonl"
            entradas = [
                {"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": "Bash", "input": {"command": "echo " + "a" * 30 + chave}}]}},
                {"type": "user", "message": {"content": [
                    {"type": "tool_result", "content": "b" * 100 + chave}]}}]
            arquivo.write_text("\n".join(json.dumps(e) for e in entradas), encoding="utf-8")
            texto = live_mirror.render(str(arquivo), redact=redigir, activity=True)
        self.assertNotIn("CHAVE", texto)
        self.assertIn("●", texto)

    def test_powershell_com_atribuicao_ou_metodo_conta_como_escrita(self):
        for comando in ("$null = Set-Content a b", "$x = Remove-Item a", "Get-ChildItem | ForEach-Object Delete",
                        "Get-ChildItem | ForEach-Object -MemberName Delete"):
            with self.subTest(comando=comando):
                self.assertTrue(production_detect.writes_powershell(comando))
        for comando in ("$x = Get-ChildItem a", "$n = 5", "Get-ChildItem | Where-Object { $_.Length -gt 1 }"):
            with self.subTest(comando=comando):
                self.assertEqual(production_detect.writes_powershell(comando), "")

    def test_cliente_do_broker_retoma_depois_da_lacuna(self):
        cliente = broker_client.BrokerClient(base_dir=Path("."))
        pedidos = []

        def post(_rota, corpo, *, timeout):
            pedidos.append(corpo["offset"])
            if corpo["offset"] < 50:
                raise CursorGap("perdeu", resume_from=50)
            return {"ok": True}
        with mock.patch.object(cliente, "_post", side_effect=post):
            self.assertEqual(cliente.updates_read("c", offset=10), {"ok": True})
        self.assertEqual(pedidos, [10, 50])

    def test_analise_de_conteudo_so_fala_pela_linha_que_viu_inteira(self):
        def cobre(comando):
            return ca.covers_command(comando, ca.extract_units(comando))
        self.assertTrue(cobre('python -c "print(1)"'))
        self.assertTrue(cobre('cd src && python -c "print(1)" | head -5'))
        self.assertTrue(cobre("python - <<'EOF'\nprint(1)\nEOF"))
        self.assertFalse(cobre('python -c "print(1)" && npm publish'))
        self.assertFalse(cobre('python -c "print(1)"; python outro.py'))
        self.assertFalse(cobre('python -c "print(1)" > saida.txt'))
        self.assertFalse(cobre("cat <<'E'\noi\nE\ncat f.txt | python"))
        self.assertFalse(cobre("; ".join(f'python -c "print({i})"' for i in range(6))))


if __name__ == "__main__":
    unittest.main()
