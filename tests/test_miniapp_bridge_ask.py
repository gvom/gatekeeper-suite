"""`RemoteInteractionBridge.ask`: linhas extras aditivas; default byte-identico."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governor.remote import RemoteInteractionBridge  # noqa: E402


class TransporteFalso:
    """Responde o callback `execute` no primeiro getUpdates com offset."""

    def __init__(self, chat="42"):
        self.chat = chat
        self.chamadas = []

    def __call__(self, method, params, timeout):
        self.chamadas.append((method, params))
        if method == "getUpdates":
            if "offset" not in params:
                return {"ok": True, "result": []}
            nonce = self._nonce()
            return {"ok": True, "result": [{"update_id": 1, "callback_query": {
                "id": "cq", "from": {"id": int(self.chat)}, "data": f"execute:{nonce}",
                "message": {"message_id": 7}}}]}
        if method == "sendMessage":
            return {"ok": True, "result": {"message_id": 7}}
        return {"ok": True}

    def _nonce(self):
        for m, p in self.chamadas:
            if m == "sendMessage":
                return p["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":", 1)[1]
        return ""

    def teclado(self):
        for m, p in self.chamadas:
            if m == "sendMessage":
                return p["reply_markup"]["inline_keyboard"]
        return None


def _ponte(transporte):
    return RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="42", timeout=5)


class ExtraRowsTests(unittest.TestCase):
    def test_default_sem_linha_extra(self):
        t = TransporteFalso()
        self.assertEqual(_ponte(t).ask("p", [("Executar", "execute"), ("Modificar", "modify")]), "execute")
        self.assertEqual(len(t.teclado()), 2)
        self.assertEqual([r[0]["callback_data"].split(":")[0] for r in t.teclado()], ["execute", "modify"])

    def test_extra_rows_entram_depois_das_opcoes(self):
        t = TransporteFalso()
        linha = [{"text": "Ler", "web_app": {"url": "https://x.y/#screen=plan"}}]
        self.assertEqual(_ponte(t).ask("p", [("Executar", "execute")], extra_rows=[linha]), "execute")
        self.assertEqual(len(t.teclado()), 2)
        self.assertEqual(t.teclado()[1], linha)

    def test_extra_rows_none_e_ignorado(self):
        t = TransporteFalso()
        _ponte(t).ask("p", [("Executar", "execute")], extra_rows=[None, []])
        self.assertEqual(len(t.teclado()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
