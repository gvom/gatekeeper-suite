"""O que identifica um pedido e uma configuração para quem decide pelo celular."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from suite_core import config_registry as reg  # noqa: E402
from suite_core import config_titles as titles  # noqa: E402
from suite_core import session_registry  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox  # noqa: E402
from suite_core.miniapp import routes, routes_read  # noqa: E402

VERIFIED = SimpleNamespace(user_id=1)


class CardContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def _card(self, kind, payload, sessao="s-1"):
        return inbox.post_card(kind, payload, ["a"], 600, session_id=sessao)

    def test_card_diz_projeto_e_hora(self):
        card = self._card("permission", {"tool": "Bash"})
        viva = SimpleNamespace(session_id="s-1", cwd="C:\\x\\checkout-api\\")
        with mock.patch.object(session_registry, "live_sessions", return_value=[viva]):
            corpo = routes.card_get(VERIFIED, {}, card.id)[1]
        self.assertEqual(corpo["project"], "checkout-api")
        self.assertAlmostEqual(corpo["ts"], card.ts)

    def test_sessao_desconhecida_ou_registro_ilegivel_nao_derruba_o_card(self):
        card = self._card("permission", {})
        for efeito in ({"return_value": []}, {"side_effect": OSError("x")}):
            with mock.patch.object(session_registry, "live_sessions", **efeito):
                status, corpo = routes.card_get(VERIFIED, {}, card.id)
            self.assertEqual((status, corpo["project"]), (200, ""))

    def test_sessao_parada_usa_o_projeto_guardado(self):
        card = self._card("session_stopped", {"project": "site", "reason": "Qual banco?"})
        with mock.patch.object(session_registry, "live_sessions", return_value=[]):
            self.assertEqual(routes.card_get(VERIFIED, {}, card.id)[1]["project"], "site")

    def test_lista_traz_a_pergunta_e_o_motivo_da_parada(self):
        self._card("question", {"questions": [{"question": "Qual banco\nusar?"}]})
        self._card("session_stopped", {"reason": "Publicar agora?"})
        self.assertEqual({c["label"] for c in inbox.list_open()}, {"Qual banco usar?", "Publicar agora?"})

    def test_segredo_na_pergunta_sai_mascarado(self):
        segredo = "gh" + "p_" + "a1B2" * 9
        self._card("question", {"questions": [{"question": f"Uso o token {segredo}?"}]})
        self.assertNotIn(segredo, inbox.list_open()[0]["label"])

    def test_pergunta_malformada_nao_derruba_a_lista(self):
        for perguntas in (None, [], ["x"], {"a": 1}):
            self._card("question", {"questions": perguntas})
        self.assertEqual({c["label"] for c in inbox.list_open()}, {""})


class ConfigTitleTests(unittest.TestCase):
    def test_toda_configuracao_visivel_tem_nome_nos_dois_idiomas(self):
        for chave, item in reg.SETTINGS.items():
            if item.deprecated:
                continue
            pt, en = titles.title_for(chave, lang="pt"), titles.title_for(chave, lang="en")
            for texto in (pt, en):
                self.assertTrue(texto and texto != chave and len(texto) <= 48, (chave, texto))

    def test_nome_nao_se_repete(self):
        for lang in ("pt", "en"):
            vistos = [titles.title_for(k, lang=lang) for k, s in reg.SETTINGS.items() if not s.deprecated]
            self.assertEqual(sorted(vistos), sorted(set(vistos)), lang)

    def test_unidade_vem_do_tipo(self):
        for chave, unidade in (("GATEKEEPER_TIMEOUT", "s"), ("GOVERNOR_MONITORING_INTERVAL_MS", "ms"),
                               ("GOVERNOR_MAX_USAGE_FIVE_HOUR", "%"), ("GATEKEEPER_CONFIDENCE_MIN", ""),
                               ("GOVERNOR_RESUME_HORIZON_FACTOR", "")):
            self.assertEqual(titles.unit_for(chave), unidade, chave)

    def test_config_manda_nome_unidade_e_categoria_legivel(self):
        for lang, categoria in (("pt", "Guardião"), ("en", "Guardian")):
            with mock.patch.object(routes_read, "_lang", return_value=lang):
                corpo = routes_read.config_handler(VERIFIED, {})[1]
            self.assertEqual(set(corpo["categoryLabels"]), set(corpo["categories"]))
            self.assertEqual(corpo["categoryLabels"]["guardiao"], categoria)
            item = next(s for s in corpo["settings"] if s["key"] == "GATEKEEPER_TIMEOUT")
            self.assertEqual((item["title"], item["unit"]), (titles.title_for("GATEKEEPER_TIMEOUT", lang=lang), "s"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
