"""Token vencido: relê a credencial e nunca atualiza o Claude Code sozinho (auditoria, A8)."""
import io
import subprocess
import unittest
import urllib.error
from unittest import mock

from governor import metrics
from governor.config import load_config

USO = {"five_hour": {"utilization": 10, "resets_at": "2030-01-01T00:00:00Z"}}


class TokenVencido(unittest.TestCase):
    def _busca(self, tokens, respostas):
        classe = next(c for c in vars(metrics).values() if isinstance(c, type) and "_request" in vars(c))
        provedor = classe(load_config())
        with mock.patch.object(metrics, "read_access_token", side_effect=tokens), \
             mock.patch.object(provedor, "_request", side_effect=respostas) as pedido, \
             mock.patch.object(subprocess, "run", side_effect=AssertionError("nao pode executar nada")):
            return provedor.fetch_usage(force=True), pedido

    def _401(self):
        return urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO())

    def test_credencial_renovada_por_outra_sessao(self):
        uso, pedido = self._busca(["velho", "novo"], [self._401(), USO])
        self.assertEqual(uso.max_utilization(), 10)
        self.assertEqual(pedido.call_args.args, ("novo",))

    def test_mesma_credencial_nao_insiste(self):
        with self.assertRaisesRegex(metrics.MetricsUnavailable, "expired"):
            self._busca(["velho", "velho"], [self._401()])


if __name__ == "__main__":
    unittest.main()
