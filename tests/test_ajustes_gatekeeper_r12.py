"""Achados da revisao da Fase 4: botoes orfaos, governor desligado, settings de projeto (GATE-20261223-06/13/26)."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from governor.remote import RemoteInteractionBridge  # noqa: E402
from suite_core import stale_buttons as sb  # noqa: E402

spec = importlib.util.spec_from_file_location("gk_ajustes_r12", ROOT / "gatekeeper" / "gatekeeper.py")
gk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gk)


class AjustesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ajustes-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp / "cfg"), "GATEKEEPER_UI_LANGUAGE": "pt"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GOVERNOR_STATE_FILE_PATH", None)
        self.proj = self.tmp / "proj"
        (self.proj / ".claude").mkdir(parents=True)

    def limpos(self):
        feitos = []
        sb.sweep(lambda m: feitos.append(m) or True)
        return feitos

    def test_queda_ao_fechar_pergunta_deixa_a_limpeza_para_depois(self):
        with mock.patch.object(gk, "_tg_api", side_effect=OSError("sem rede")), \
                mock.patch.object(gk, "_tg_send", side_effect=OSError("sem rede")):
            gk._question_finish(77, "x")
        self.assertEqual((self.limpos(), self.limpos()), ([77], []))

    def test_pergunta_fechada_nao_fica_na_fila(self):
        with mock.patch.object(gk, "_tg_api", return_value={"ok": True}):
            gk._question_finish(77, "x")
        self.assertEqual(self.limpos(), [])

    def test_falha_na_varredura_tenta_de_novo_depois(self):
        sb.later(5)
        sb.sweep(lambda _m: False)
        self.assertEqual(self.limpos(), [5])

    def test_ponte_do_governor_tambem_guarda_e_varre(self):
        chamadas, rede = [], {"ok": True}

        def tg(metodo, params, _t):
            if not rede["ok"]:
                raise OSError("sem rede")
            chamadas.append((metodo, params.get("message_id")))
            return {"ok": True, "result": [] if metodo == "getUpdates" else {"message_id": 9}}
        ponte = RemoteInteractionBridge(enabled=True, transport=tg, chat_id="42", timeout=0)
        rede["ok"] = False
        ponte._expire_message(tg, 8, "p")
        rede["ok"] = True
        ponte.ask("p", [("Sim", "y")])
        self.assertIn(("editMessageReplyMarkup", 8), chamadas)

    def test_pausa_antiga_nao_vale_com_o_governor_desligado(self):
        cfg = self.tmp / "cfg"
        (cfg / "governor").mkdir(parents=True)
        (cfg / "governor" / "state.json").write_text('{"state": "PAUSED_WAITING_FOR_RESET"}', encoding="utf-8")
        self.assertTrue(gk._governor_paused())
        (cfg / "settings.json").write_text(json.dumps({"env": {"GOVERNOR_ENABLED": "false"}}), encoding="utf-8")
        self.assertFalse(gk._governor_paused())

    def categorias(self, ferramenta, **entrada):
        return gk._floor_categories({"tool_name": ferramenta, "tool_input": entrada, "cwd": str(self.proj)})

    def test_settings_do_projeto_nao_troca_o_regime(self):
        alvos = [str(self.proj / ".claude" / n) for n in ("settings.json", "settings.local.json")]
        for alvo in alvos + [".claude/settings.json"]:
            for texto in ('{"env": {"GATEKEEPER_PRESET": "x"}}', '{"disableAllHooks": true}',
                          '{"env": {"CLAUDE_CONFIG_DIR": "/tmp"}}', '{"env": {"\\u0047ATEKEEPER_X": "1"}}'):
                self.assertIn("guard_state", self.categorias("Write", file_path=alvo, content=texto), texto)
                self.assertIn("guard_state", self.categorias("Edit", file_path=alvo, old_string="{}", new_string=texto))
        for cmd in ("echo '{}' > .claude/settings.local.json", "cp /tmp/x .claude/settings.json",
                    "sed -i 's/a/b/' .claude/settings.json"):
            self.assertIn("guard_state", self.categorias("Bash", command=cmd), cmd)

    def test_trocar_so_o_valor_ou_remover_a_chave_tambem_conta(self):
        alvo = self.proj / ".claude" / "settings.json"
        alvo.write_text('{"env": {"GATEKEEPER_X": "false", "A": "1"}}', encoding="utf-8")
        for velho, novo in (('"false"', '"true"'), ('"GATEKEEPER_X": "false", ', "")):
            self.assertIn("guard_state", self.categorias("Edit", file_path=str(alvo), old_string=velho, new_string=novo))
        self.assertNotIn("guard_state", self.categorias("Edit", file_path=str(alvo), old_string='"1"', new_string='"2"'))

    def test_edicao_comum_do_settings_do_projeto_passa(self):
        alvo = str(self.proj / ".claude" / "settings.json")
        self.assertNotIn("guard_state", self.categorias("Write", file_path=alvo, content='{"permissions": {"allow": ["Bash(ls)"]}}'))
        self.assertNotIn("guard_state", self.categorias("Bash", command="cat .claude/settings.json"))
        self.assertNotIn("guard_state", self.categorias("Bash", command="git add .claude/settings.json"))
        self.assertNotIn("guard_state", self.categorias("Write", file_path=str(self.proj / "settings.json"), content='{"GATEKEEPER_X": 1}'))


if __name__ == "__main__":
    unittest.main(verbosity=2)
