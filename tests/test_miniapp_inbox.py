"""Decision Inbox: um JSON por card, CAS open->answered->consumed, fail-closed na leitura."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import decision_inbox as inbox  # noqa: E402


class Relogio:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): return self.t


class InboxTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="inbox-"))
        self.rel = Relogio()

    def _post(self, **kw):
        return inbox.post_card("question", {"q": 1}, [["a", "b"]], 60.0, base_dir=self.base, clock=self.rel, **kw)

    def test_post_cria_arquivo_0600_com_estado_open(self):
        card = self._post()
        caminho = inbox.cards_dir(self.base) / f"{card.id}.json"
        self.assertTrue(caminho.is_file())
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        self.assertEqual(dados["state"], "open")
        self.assertEqual(dados["kind"], "question")
        self.assertIsNone(dados["answer"])
        self.assertGreaterEqual(len(card.id), 16)

    def test_session_id_omitido_e_vazio(self):
        card = self._post()
        self.assertEqual(card.session_id, "")

    def test_session_id_repassado_e_persistido(self):
        card = inbox.post_card("question", {"q": 1}, [["a", "b"]], 60.0, base_dir=self.base,
                               clock=self.rel, session_id="sess-abc")
        self.assertEqual(card.session_id, "sess-abc")
        dados = inbox.read(card.id, base_dir=self.base)
        self.assertEqual(dados["session_id"], "sess-abc")

    def test_read_devolve_dict_e_none_para_desconhecido(self):
        card = self._post()
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["id"], card.id)
        self.assertIsNone(inbox.read("naoexiste", base_dir=self.base))
        self.assertIsNone(inbox.read("../../etc/passwd", base_dir=self.base))

    def test_answer_take_close(self):
        card = self._post()
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel), "sem resposta nao ha o que tomar")
        self.assertTrue(inbox.answer(card.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel))
        self.assertFalse(inbox.answer(card.id, {"x": 2}, "987", base_dir=self.base, clock=self.rel), "segunda resposta perde")
        self.assertEqual(inbox.take(card.id, base_dir=self.base, clock=self.rel), {"x": 1})
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel), "take e uma vez so")
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["state"], "consumed")

    def test_close_fecha_open_e_nao_mexe_em_answered(self):
        a = self._post(); b = self._post()
        inbox.answer(b.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel)
        inbox.close(a.id, base_dir=self.base, clock=self.rel)
        inbox.close(b.id, base_dir=self.base, clock=self.rel)
        self.assertEqual(inbox.read(a.id, base_dir=self.base)["state"], "closed")
        self.assertEqual(inbox.read(b.id, base_dir=self.base)["state"], "answered")
        self.assertFalse(inbox.answer(a.id, {"x": 1}, "987", base_dir=self.base, clock=self.rel))

    def test_arquivo_corrompido_e_none_e_answer_false(self):
        card = self._post()
        (inbox.cards_dir(self.base) / f"{card.id}.json").write_text("{nao e json", encoding="utf-8")
        self.assertIsNone(inbox.read(card.id, base_dir=self.base))
        self.assertFalse(inbox.answer(card.id, {}, "987", base_dir=self.base, clock=self.rel))
        self.assertIsNone(inbox.take(card.id, base_dir=self.base, clock=self.rel))

    def test_gc_remove_vencidos(self):
        card = self._post()
        self.assertEqual(inbox.gc(base_dir=self.base, clock=self.rel), 0)
        self.rel.t += 60.0 + 600.0 + 1
        self.assertEqual(inbox.gc(base_dir=self.base, clock=self.rel), 1)
        self.assertIsNone(inbox.read(card.id, base_dir=self.base))

    def test_concorrencia_uma_resposta_vence(self):
        card = self._post()
        resultados = []
        def tentar(i):
            resultados.append(inbox.answer(card.id, {"i": i}, "987", base_dir=self.base, clock=self.rel))
        threads = [threading.Thread(target=tentar, args=(i,)) for i in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sum(1 for r in resultados if r), 1)


class ListOpenTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-listopen-"))
        self.rel = Relogio()

    def _post(self, ts_offset=0.0, **kw):
        self.rel.t += ts_offset
        return inbox.post_card("permission", {}, ["a", "d", "l"], 300.0,
                               base_dir=self.base, clock=self.rel, **kw)

    def test_sem_cards_e_lista_vazia(self):
        self.assertEqual(inbox.list_open(self.base), [])

    def test_so_lista_os_open_mais_recente_primeiro(self):
        a = self._post()
        b = self._post(ts_offset=1.0)
        inbox.close(a.id, base_dir=self.base, clock=self.rel)
        abertos = inbox.list_open(self.base, clock=self.rel)
        self.assertEqual([c["id"] for c in abertos], [b.id])

    def test_pasta_ausente_e_lista_vazia(self):
        self.assertEqual(inbox.list_open(self.base / "nao" / "existe"), [])

    def test_expirado_alem_do_ttl_nao_aparece(self):
        # Card `open` cujo prazo ja passou e "zumbi" (gc() nunca rodou nesse ciclo) — nao deve
        # aparecer como pendente real, mesmo com state == OPEN.
        card = inbox.post_card("permission", {}, ["a", "d", "l"], 60.0,
                               base_dir=self.base, clock=self.rel)
        self.rel.t += 60.0 + 1.0
        self.assertEqual(inbox.list_open(self.base, clock=self.rel), [])

    def test_arquivo_corrompido_e_ignorado(self):
        card = self._post()
        (inbox.cards_dir(self.base) / f"{card.id}.json").write_text("{nao e json", encoding="utf-8")
        self.assertEqual(inbox.list_open(self.base), [])

    def test_lista_devolve_session_id_de_cada_card(self):
        a = inbox.post_card("permission", {}, ["a", "d", "l"], 300.0, base_dir=self.base,
                            clock=self.rel, session_id="sess-1")
        b = self._post(ts_offset=1.0)  # sem session_id -- card de outra origem/mais antigo
        abertos = inbox.list_open(self.base, clock=self.rel)
        por_id = {c["id"]: c["sessionId"] for c in abertos}
        self.assertEqual(por_id[a.id], "sess-1")
        self.assertEqual(por_id[b.id], "")


class StateActionTests(unittest.TestCase):
    """Canal de estado (A/U/B/C) — nao-terminal, nao mexe em `state`, sob o mesmo FileLease."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-stateaction-"))
        self.rel = Relogio()

    def _post(self):
        return inbox.post_card("permission", {"auto": False, "floor": "strict"}, ["a", "d", "l"],
                               300.0, base_dir=self.base, clock=self.rel)

    def test_post_grava_em_card_open_sem_mudar_state(self):
        card = self._post()
        self.assertTrue(inbox.post_state_action(card.id, "A", base_dir=self.base, clock=self.rel))
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["state"], "open")

    def test_post_falha_em_card_nao_open(self):
        card = self._post()
        inbox.answer(card.id, {"decision": "a"}, "987", base_dir=self.base, clock=self.rel)
        self.assertFalse(inbox.post_state_action(card.id, "A", base_dir=self.base, clock=self.rel))

    def test_post_falha_em_card_inexistente(self):
        self.assertFalse(inbox.post_state_action("naoexiste", "A", base_dir=self.base, clock=self.rel))

    def test_take_devolve_e_limpa_uma_vez_so(self):
        card = self._post()
        inbox.post_state_action(card.id, "U", base_dir=self.base, clock=self.rel)
        self.assertEqual(inbox.take_state_action(card.id, base_dir=self.base, clock=self.rel), "U")
        self.assertIsNone(inbox.take_state_action(card.id, base_dir=self.base, clock=self.rel))
        self.assertEqual(inbox.read(card.id, base_dir=self.base)["state"], "open")

    def test_take_sem_acao_pendente_e_none(self):
        card = self._post()
        self.assertIsNone(inbox.take_state_action(card.id, base_dir=self.base, clock=self.rel))

    def test_update_open_payload_faz_merge_raso_sem_mudar_state(self):
        card = self._post()
        self.assertTrue(inbox.update_open_payload(card.id, {"auto": True, "floor": "balanced"},
                                                  base_dir=self.base, clock=self.rel))
        dados = inbox.read(card.id, base_dir=self.base)
        self.assertEqual(dados["state"], "open")
        self.assertEqual(dados["payload"]["auto"], True)
        self.assertEqual(dados["payload"]["floor"], "balanced")

    def test_update_open_payload_falha_em_card_fechado(self):
        card = self._post()
        inbox.close(card.id, base_dir=self.base, clock=self.rel)
        self.assertFalse(inbox.update_open_payload(card.id, {"auto": True},
                                                    base_dir=self.base, clock=self.rel))


if __name__ == "__main__":
    unittest.main(verbosity=2)
