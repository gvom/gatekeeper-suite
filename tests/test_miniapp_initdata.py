"""HMAC do initData (Bot API 'Validating data received via the Mini App')."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import initdata as idm  # noqa: E402

TOKEN = "123456789:AAExampleTokenForTests_abcdefghijklmnop"
NOW = 1_800_000_000.0


def _campos(**extra):
    base = {"query_id": "AAH1", "user": json.dumps({"id": 987654321, "first_name": "G"}),
            "auth_date": str(int(NOW) - 10)}
    base.update(extra)
    return base


class SignAndVerifyTests(unittest.TestCase):
    def test_roundtrip_valido(self):
        raw = idm.sign_init_data(_campos(start_param="abc"), bot_token=TOKEN)
        v = idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(v.user_id, 987654321)
        self.assertEqual(v.start_param, "abc")
        self.assertEqual(v.query_id, "AAH1")

    def test_hash_e_conferido_antes_de_qualquer_parse(self):
        raw = idm.sign_init_data(_campos(user="{nao e json"), bot_token=TOKEN)
        # hash valido para esse payload; parse do user falha DEPOIS do hmac -> no_user
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_user")

    def test_token_errado_e_bad_hash(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN + "x", now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "bad_hash")

    def test_campo_alterado_e_bad_hash(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        adulterado = raw.replace("987654321", "111")
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(adulterado, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "bad_hash")

    def test_sem_hash(self):
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data("user=%7B%7D&auth_date=1", bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_hash")

    def test_auth_date_velho_e_stale(self):
        raw = idm.sign_init_data(_campos(auth_date=str(int(NOW) - 7200)), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "stale")

    def test_auth_date_no_futuro_e_future(self):
        raw = idm.sign_init_data(_campos(auth_date=str(int(NOW) + 600)), bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "future")

    def test_sem_user_e_no_user(self):
        campos = _campos(); del campos["user"]
        raw = idm.sign_init_data(campos, bot_token=TOKEN)
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "no_user")

    def test_chave_duplicada(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN) + "&auth_date=1"
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertIn(cm.exception.code, ("dup_key", "bad_hash"))

    def test_muito_grande(self):
        with self.assertRaises(idm.InitDataInvalid) as cm:
            idm.verify_init_data("a=" + "x" * 9000, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(cm.exception.code, "too_large")

    def test_signature_entra_no_data_check_string(self):
        # Doc oficial: 'todos os campos exceto hash'. `signature` (Ed25519) fica.
        raw = idm.sign_init_data(_campos(signature="ZZZ"), bot_token=TOKEN)
        v = idm.verify_init_data(raw, bot_token=TOKEN, now=NOW, max_age_s=3600)
        self.assertEqual(v.user_id, 987654321)

    def test_mensagem_da_excecao_nao_carrega_o_payload(self):
        raw = idm.sign_init_data(_campos(), bot_token=TOKEN)
        try:
            idm.verify_init_data(raw, bot_token="outro", now=NOW, max_age_s=3600)
        except idm.InitDataInvalid as erro:
            self.assertNotIn("987654321", str(erro))
            self.assertNotIn("hash=", str(erro))


if __name__ == "__main__":
    unittest.main(verbosity=2)
