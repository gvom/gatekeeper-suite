"""Registry de configuração: schema, precedência e mascaramento.

Não existia schema por chave em lugar nenhum. `_validate_config()` do guardião é um
verificador cruzado que devolve avisos ("cerebras na cadeia mas chave ausente"), não um
schema com tipo, faixa, default e descrição — e sem isso nenhuma interface consegue mostrar
valores permitidos nem validar entrada.

Duas medições que a UI precisa respeitar, e que contrariam a intuição:

  * `load_secrets_into_environ` usa `setdefault`, então uma chave no `env` do settings.json
    SOMBREIA o cofre de segredos;
  * a política de projeto, aplicada pelo guardião, SOBRESCREVE o piso da sessão.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import config_registry as reg  # noqa: E402


class SchemaTests(unittest.TestCase):
    def test_every_setting_has_what_an_interface_needs(self):
        self.assertGreater(len(reg.SETTINGS), 60, "o inventario precisa cobrir a suite")
        for setting in reg.SETTINGS.values():
            self.assertTrue(setting.category, setting.key)
            self.assertTrue(setting.description, f"{setting.key} sem descricao")
            self.assertIn(setting.kind, reg.KINDS, setting.key)
            self.assertIn(setting.sensitivity, ("normal", "sensitive", "critical"), setting.key)
            if setting.kind == "enum":
                self.assertTrue(setting.choices, f"{setting.key} enum sem choices")
                self.assertIn(str(setting.default), setting.choices, setting.key)

    def test_keys_are_registered_under_their_own_name(self):
        for key, setting in reg.SETTINGS.items():
            self.assertEqual(key, setting.key)

    def test_the_original_low_risk_set_stayed_editable(self):
        # A ampliacao da Fase 5 nao pode ter derrubado nenhuma das primeiras oito.
        for key in ("GATEKEEPER_UI_LANGUAGE", "GATEKEEPER_NOTIFY_PAUSE",
                    "GATEKEEPER_NOTIFY_RESUME", "GATEKEEPER_NOTIFY_RECOVERY",
                    "GATEKEEPER_NOTIFY_HEARTBEAT", "GATEKEEPER_REMOTE_TIMEOUT",
                    "GATEKEEPER_TIMEOUT", "GATEKEEPER_AUTO_FLOOR",
                    "GOVERNOR_MONITORING_INTERVAL_MS"):
            self.assertTrue(reg.SETTINGS[key].remote_editable, key)

    def test_the_editable_rule_is_type_and_sensitivity_not_a_hand_list(self):
        """Editável ⟺ sensibilidade normal e tipo delimitado por botão OU texto com limite.

        Uma lista escrita à mão divergiria do inventário na primeira chave nova. Até a Fase 9 do
        redesign de UX da Mini App (Rodada 2), `text` exigia digitar sem nenhuma validação — daí
        a exclusão original. Desde a Fase 9, a Mini App edita `text` via `<dialog>` nativo com
        limite de tamanho (mesma disciplina do `feedback` de `plan`/`permission`), então passou a
        ser uma superfície segura o bastante para isso — `path` continua excluído (arquivo/
        diretório do sistema, risco de redirecionamento maior que uma string qualquer).
        """
        POR_BOTAO = {"bool", "enum", "int", "float", "duration_s", "duration_ms"}
        POR_DIALOG_COM_LIMITE = POR_BOTAO | {"text"}
        for setting in reg.SETTINGS.values():
            if setting.remote_editable:
                self.assertIn(setting.kind, POR_DIALOG_COM_LIMITE,
                              f"{setting.key}: {setting.kind} exigiria digitar sem limite")
                self.assertNotEqual(setting.sensitivity, "sensitive", setting.key)
            # Completude só vale pro subconjunto por-botão original: `text` passou a ter
            # candidatas curadas uma a uma (Fase 12), não "todo normal vira editável".
            elif setting.sensitivity == "normal" and setting.kind in POR_BOTAO:
                self.fail(f"{setting.key} qualifica pela regra mas nao esta habilitada")

    def test_a_critical_key_is_only_editable_when_it_is_reversible_by_one_tap(self):
        # `AUTO_FLOOR` passa por confirmacao reforcada. `BACKEND_CHAIN` (Fase 17 do redesign de
        # UX, Rodada 3) e reversivel porque o controle novo da Mini App so aceita valores de uma
        # allowlist -- nunca texto livre, entao nao ha typo silencioso pra reverter.
        # `BACKEND_DISABLED` (Rodada 6) tem a MESMA guarda de validate() -- csv contra a mesma
        # allowlist, nenhum valor invalido chega a ser gravado em nenhuma superficie.
        # `GOVERNOR_ENABLED` e um liga/desliga: o mesmo toque desfaz.
        criticas = [s.key for s in reg.SETTINGS.values()
                    if s.sensitivity == "critical" and s.remote_editable]
        self.assertEqual(criticas, ["GATEKEEPER_AUTO_FLOOR", "GATEKEEPER_BACKEND_CHAIN",
                                    "GATEKEEPER_BACKEND_DISABLED", "GOVERNOR_ENABLED"])

    def test_most_of_the_inventory_is_now_editable(self):
        # Fase 5: de 9 para a maioria, sem tocar em segredo, chave critica nem caminho.
        self.assertGreater(len(reg.editable()), len(reg.SETTINGS) // 2)

    def test_nothing_forbidden_is_editable(self):
        # Trocar chat id ou token pelo Telegram e o caminho para se trancar fora do canal.
        for key in ("GATEKEEPER_REMOTE_TOKEN", "GATEKEEPER_REMOTE_CHAT_ID",
                    "GATEKEEPER_REMOTE", "GATEKEEPER_CEREBRAS_API_KEY",
                    "GATEKEEPER_GEMINI_API_KEY", "GATEKEEPER_CUSTOM_API_KEY",
                    "OPENROUTER_API_KEY"):
            self.assertIn(key, reg.SETTINGS, key)
            self.assertFalse(reg.SETTINGS[key].remote_editable, f"{key} nao pode ser editavel")

    def test_launched_by_e_fallback_backend_viraram_enum_com_escolha_fixa(self):
        # Fase 15 do redesign de UX (Rodada 3): eram `text` livre -- o dominio real de valores e
        # pequeno e conhecido (confirmado por grep no codigo antes de reclassificar), entao viram
        # `enum` e ganham `<select>` automatico na Mini App em vez de campo de texto livre.
        lancado_por = reg.SETTINGS["GATEKEEPER_SUITE_LAUNCHED_BY"]
        self.assertEqual(lancado_por.kind, "enum")
        self.assertEqual(lancado_por.choices, ("python", "npm"))

        fallback = reg.SETTINGS["GATEKEEPER_FALLBACK_BACKEND"]
        self.assertEqual(fallback.kind, "enum")
        self.assertEqual(fallback.choices,
                          ("", "ollama", "gemini", "cerebras", "custom", "claude", "openai",
                           "openrouter", "huggingface", "omniroute"))

    def test_openrouter_key_is_registered_under_its_provider(self):
        # `OPENROUTER_API_KEY` nao segue o prefixo `GATEKEEPER_`; sem alias cairia em "outros"
        # e `configure --set` a recusaria como chave desconhecida.
        from suite_core.config_groups import subcategory_for
        setting = reg.SETTINGS["OPENROUTER_API_KEY"]
        self.assertEqual(setting.category, "backends")
        self.assertEqual(setting.sensitivity, "sensitive")
        self.assertEqual(subcategory_for("OPENROUTER_API_KEY", "backends"), "provedor/openrouter")

    def test_every_secret_is_marked_sensitive(self):
        for key, setting in reg.SETTINGS.items():
            if any(t in key for t in ("TOKEN", "API_KEY", "SECRET")):
                self.assertEqual(setting.sensitivity, "sensitive", key)

    def test_the_governor_interval_is_the_one_needing_a_restart(self):
        self.assertTrue(reg.SETTINGS["GOVERNOR_MONITORING_INTERVAL_MS"].needs_restart)
        self.assertFalse(reg.SETTINGS["GATEKEEPER_TIMEOUT"].needs_restart,
                         "o guardiao e processo novo a cada hook; nao precisa reiniciar")

    def test_every_numeric_editable_offers_steps_declared_or_derived(self):
        # Uma chave numerica sem botao de ajuste so poderia ser mudada digitando, e este caminho
        # nao aceita texto livre. Derivar da faixa garante cobertura sem 71 tuplas manuais.
        for setting in reg.editable():
            if setting.kind in ("int", "float", "duration_s", "duration_ms"):
                passos = reg.steps_for(setting)
                self.assertTrue(passos, f"{setting.key} sem passos de ajuste")
                self.assertEqual(sorted(passos), list(passos),
                                 f"{setting.key}: passos fora de ordem crescente")
                if setting.maximum is not None:
                    faixa = float(setting.maximum) - float(setting.minimum or 0)
                    self.assertLessEqual(max(passos), faixa,
                                         f"{setting.key}: passo maior que a faixa")

    def test_a_derived_step_is_a_number_you_can_read_on_a_button(self):
        # 1, 2 ou 5 x 10^n. Um passo de 37 seria tecnicamente correto e inutil na tela.
        for setting in reg.SETTINGS.values():
            if setting.steps:
                continue
            for passo in reg.steps_for(setting):
                mantissa = passo / (10 ** (len(str(passo)) - 1))
                self.assertIn(mantissa, (1.0, 2.0, 5.0), f"{setting.key}: passo {passo}")

    def test_a_declared_ladder_always_contains_the_default(self):
        # Escada e opcional — os passos cobrem o resto. Mas quando existe, omitir o padrao
        # deixaria o usuario sem como voltar a ele num toque.
        for setting in reg.SETTINGS.values():
            if setting.ladder:
                self.assertIn(setting.default, setting.ladder, setting.key)

    def test_categories_are_browsable(self):
        categorias = reg.categories()
        self.assertIn("notificacoes", categorias)
        self.assertTrue(all(reg.by_category(c) for c in categorias))
        # Toda chave aparece em exatamente uma categoria.
        vistas = [s.key for c in categorias for s in reg.by_category(c)]
        self.assertEqual(sorted(vistas), sorted(reg.SETTINGS))

    def test_search_finds_by_key_and_by_description(self):
        self.assertIn("GATEKEEPER_NOTIFY_PAUSE", [s.key for s in reg.search("notify_pause")])
        self.assertTrue(reg.search("heartbeat"), "busca por descricao deve achar algo")
        self.assertEqual(reg.search("nada-que-exista-xyz"), [])


class MaskTests(unittest.TestCase):
    def test_a_secret_never_comes_back_whole(self):
        segredo = "0000000000:AAGJabcdefghijklmnopqrstuvwxyz0123456"
        mascarado = reg.mask("GATEKEEPER_REMOTE_TOKEN", segredo)
        self.assertNotIn(segredo, mascarado)
        self.assertNotIn(segredo[:20], mascarado)
        self.assertTrue(mascarado.endswith(segredo[-4:]), "os 4 ultimos ajudam a identificar")
        self.assertLess(len(mascarado), 20)

    def test_a_short_secret_reveals_nothing_at_all(self):
        # Com 4 caracteres, mostrar "os 4 ultimos" seria mostrar o segredo inteiro.
        self.assertNotIn("abcd", reg.mask("GATEKEEPER_GEMINI_API_KEY", "abcd"))

    def test_an_absent_secret_says_so_instead_of_pretending(self):
        self.assertEqual(reg.mask("GATEKEEPER_GEMINI_API_KEY", ""), "(não definido)")

    def test_a_normal_value_is_not_masked(self):
        self.assertEqual(reg.mask("GATEKEEPER_TIMEOUT", "240"), "240")


class ValidateTests(unittest.TestCase):
    def test_bool_accepts_only_what_the_guard_reads(self):
        ok, _ = reg.validate("GATEKEEPER_NOTIFY_PAUSE", "true")
        self.assertTrue(ok)
        ok, motivo = reg.validate("GATEKEEPER_NOTIFY_PAUSE", "sim")
        self.assertFalse(ok)
        self.assertIn("true", motivo, "o erro precisa dizer o que e aceito")

    def test_enum_rejects_a_value_outside_the_choices(self):
        self.assertTrue(reg.validate("GATEKEEPER_AUTO_FLOOR", "balanced")[0])
        ok, motivo = reg.validate("GATEKEEPER_AUTO_FLOOR", "yolo")
        self.assertFalse(ok)
        self.assertIn("balanced", motivo)

    def test_the_floor_default_is_balanced_and_strict_is_legacy(self):
        # GATE-20261104-03: strict saiu das escolhas, mas uma config antiga continua valida.
        self.assertEqual(reg.SETTINGS["GATEKEEPER_AUTO_FLOOR"].default, "balanced")
        self.assertEqual(reg.SETTINGS["GATEKEEPER_AUTO_FLOOR"].choices, ("balanced", "open"))
        self.assertTrue(reg.validate("GATEKEEPER_AUTO_FLOOR", "strict")[0])

    def test_backend_chain_aceita_csv_de_backends_conhecidos_e_rejeita_lixo(self):
        # Fase 17 do redesign de UX (Rodada 3): destrava GATEKEEPER_BACKEND_CHAIN -- so aceita CSV
        # com backends da allowlist canonica (mesma de GATEKEEPER_BACKEND), nunca texto livre --
        # elimina o typo silencioso que motivou manter a chave travada ate aqui.
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_CHAIN", "")[0])
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_CHAIN", "gemini")[0])
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_CHAIN", "gemini, cerebras , ollama")[0])
        ok, motivo = reg.validate("GATEKEEPER_BACKEND_CHAIN", "gemini,backend-que-nao-existe")
        self.assertFalse(ok)
        self.assertIn("gemini", motivo)

    def test_backend_disabled_aceita_csv_de_backends_conhecidos_e_rejeita_lixo(self):
        # Rodada 6: mesma guarda de GATEKEEPER_BACKEND_CHAIN, mesmo dominio.
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_DISABLED", "")[0])
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_DISABLED", "openrouter")[0])
        self.assertTrue(reg.validate("GATEKEEPER_BACKEND_DISABLED", "openrouter, ollama")[0])
        ok, motivo = reg.validate("GATEKEEPER_BACKEND_DISABLED", "openrouter,backend-que-nao-existe")
        self.assertFalse(ok)
        self.assertIn("openrouter", motivo)

    def test_fallback_backend_reclassificado_ainda_aceita_vazio_e_rejeita_lixo(self):
        # Fase 15 (Rodada 3): reclassificado de `text` pra `enum` -- vazio (sem fallback) continua
        # valido, mas um valor fora do conjunto conhecido de backends agora e rejeitado (antes,
        # como `text`, qualquer string passava).
        self.assertTrue(reg.validate("GATEKEEPER_FALLBACK_BACKEND", "")[0])
        self.assertTrue(reg.validate("GATEKEEPER_FALLBACK_BACKEND", "gemini")[0])
        ok, motivo = reg.validate("GATEKEEPER_FALLBACK_BACKEND", "backend-que-nao-existe")
        self.assertFalse(ok)
        self.assertIn("gemini", motivo)

    def test_a_number_out_of_range_is_refused_with_the_range(self):
        ok, motivo = reg.validate("GOVERNOR_MONITORING_INTERVAL_MS", "10")
        self.assertFalse(ok)
        self.assertIn("1000", motivo)
        self.assertTrue(reg.validate("GOVERNOR_MONITORING_INTERVAL_MS", "30000")[0])

    def test_a_non_numeric_duration_is_refused(self):
        self.assertFalse(reg.validate("GATEKEEPER_TIMEOUT", "muito")[0])

    def test_an_unknown_key_is_refused_rather_than_accepted_by_default(self):
        ok, motivo = reg.validate("GATEKEEPER_NAO_EXISTE", "1")
        self.assertFalse(ok)
        self.assertIn("desconhecida", motivo)

    def test_a_read_only_key_is_refused_at_the_server(self):
        # A UI esconde, mas um callback_data forjado nao pode passar.
        ok, motivo = reg.validate("GATEKEEPER_REMOTE_TOKEN", "abc", require_editable=True)
        self.assertFalse(ok)
        self.assertIn("nao e editavel", motivo)


class EffectiveSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cfg-reg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        (self.tmp / "settings.json").write_text(json.dumps({"env": {}}), encoding="utf-8")
        self.limpar = []
        # `governor/config.py` chama `load_secrets_into_environ()` no import, entao os segredos
        # reais da maquina ja estao em `os.environ` quando a suite roda inteira. Sem limpar,
        # estes casos leriam o ambiente do desenvolvedor em vez do cofre de teste.
        self.restaurar = {}
        for chave in ("GATEKEEPER_GEMINI_API_KEY", "GATEKEEPER_CEREBRAS_API_KEY",
                      "GATEKEEPER_REMOTE_TOKEN", "GATEKEEPER_TIMEOUT",
                      "GATEKEEPER_NOTIFY_HEARTBEAT"):
            if chave in os.environ:
                self.restaurar[chave] = os.environ.pop(chave)

    def tearDown(self):
        for chave in self.limpar:
            os.environ.pop(chave, None)
        os.environ.update(self.restaurar)
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _settings(self, env: dict):
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": env, "hooks": {"PreToolUse": []}}), encoding="utf-8")

    def test_with_nothing_set_the_source_is_the_default(self):
        valor, origem = reg.effective("GATEKEEPER_TIMEOUT")
        self.assertEqual(valor, "180")
        self.assertEqual(origem, "default")

    def test_settings_env_wins_over_the_default(self):
        self._settings({"GATEKEEPER_TIMEOUT": "240"})
        self.assertEqual(reg.effective("GATEKEEPER_TIMEOUT"), ("240", "settings.json:env"))

    def test_a_process_env_var_shadows_the_file_and_is_reported_as_such(self):
        # E o caso que faz uma alteracao gravada nao ter efeito: a UI precisa avisar em vez
        # de oferecer um botao que nao muda nada.
        self._settings({"GATEKEEPER_TIMEOUT": "240"})
        os.environ["GATEKEEPER_TIMEOUT"] = "999"
        self.limpar.append("GATEKEEPER_TIMEOUT")
        valor, origem = reg.effective("GATEKEEPER_TIMEOUT")
        self.assertEqual(valor, "999")
        self.assertEqual(origem, "process-env")
        self.assertTrue(reg.shadowed_by_process_env("GATEKEEPER_TIMEOUT"))

    def test_a_value_equal_to_the_file_is_not_reported_as_shadowed(self):
        self._settings({"GATEKEEPER_TIMEOUT": "240"})
        os.environ["GATEKEEPER_TIMEOUT"] = "240"
        self.limpar.append("GATEKEEPER_TIMEOUT")
        self.assertFalse(reg.shadowed_by_process_env("GATEKEEPER_TIMEOUT"))

    def test_a_secret_reports_the_store_as_its_source(self):
        from suite_core.secrets import SecretStore
        SecretStore().write({"GATEKEEPER_GEMINI_API_KEY": "AIzaSecretoQualquer1234"})
        valor, origem = reg.effective("GATEKEEPER_GEMINI_API_KEY")
        self.assertEqual(origem, "secret-store")
        self.assertNotIn("Secreto", reg.mask("GATEKEEPER_GEMINI_API_KEY", valor))

    def test_settings_env_shadows_the_secret_store(self):
        # `load_secrets_into_environ` usa setdefault: quem esta no env vence o cofre.
        from suite_core.secrets import SecretStore
        SecretStore().write({"GATEKEEPER_GEMINI_API_KEY": "do-cofre"})
        self._settings({"GATEKEEPER_GEMINI_API_KEY": "do-settings"})
        self.assertEqual(reg.effective("GATEKEEPER_GEMINI_API_KEY")[1], "settings.json:env")

    def test_the_floor_reports_the_project_policy_when_one_pins_it(self):
        projeto = self.tmp / "proj"
        projeto.mkdir()
        (projeto / ".gatekeeper-suite.json").write_text('{"floor": "open"}', encoding="utf-8")
        from suite_core import policy_consent, project_policy
        policy_consent.decide(project_policy.load_project_policy(str(projeto)), policy_consent.ALLOW)
        self._settings({"GATEKEEPER_AUTO_FLOOR": "strict"})
        valor, origem = reg.effective("GATEKEEPER_AUTO_FLOOR", cwd=str(projeto))
        self.assertEqual(valor, "open")
        self.assertEqual(origem, ".gatekeeper-suite.json")

    def test_notification_keys_write_to_the_store_not_to_the_env(self):
        # `NotificationPreferenceStore.load()` devolve `from_dict(payload)` sempre que
        # notifications.json existe e nao esta vazio, e so cai em `from_env()` na ausencia
        # dele. Gravar a variavel de ambiente com esse arquivo presente seria inerte — e basta
        # um `gatekeeper-suite notifications set` para cria-lo.
        for key in ("GATEKEEPER_NOTIFY_PAUSE", "GATEKEEPER_NOTIFY_RESUME",
                    "GATEKEEPER_NOTIFY_RECOVERY", "GATEKEEPER_NOTIFY_HEARTBEAT"):
            self.assertEqual(reg.SETTINGS[key].target, "notification-store", key)
        self.assertEqual(reg.SETTINGS["GATEKEEPER_TIMEOUT"].target, "settings-env")

    def test_the_notification_store_is_reported_as_the_source_when_it_exists(self):
        from suite_core.notifications import NotificationPreferenceStore, NotificationPreferences
        self._settings({"GATEKEEPER_NOTIFY_HEARTBEAT": "true"})
        # Sem o arquivo, a env vale.
        self.assertEqual(reg.effective("GATEKEEPER_NOTIFY_HEARTBEAT")[1], "settings.json:env")
        NotificationPreferenceStore().save(NotificationPreferences(heartbeat=False))
        valor, origem = reg.effective("GATEKEEPER_NOTIFY_HEARTBEAT")
        self.assertEqual(origem, "notifications.json")
        self.assertEqual(valor, "false", "o store vence a env, e a UI tem de dizer isso")

    def test_a_snapshot_covers_every_setting_without_leaking_a_secret(self):
        from suite_core.secrets import SecretStore
        SecretStore().write({"GATEKEEPER_REMOTE_TOKEN": "0000000000:AAGJsegredointeiro"})
        linhas = reg.snapshot()
        self.assertEqual(len(linhas), len(reg.SETTINGS))
        bruto = json.dumps(linhas, ensure_ascii=False)
        self.assertNotIn("AAGJsegredointeiro", bruto)
        self.assertNotIn("segredointeiro", bruto)
        uma = next(l for l in linhas if l["key"] == "GATEKEEPER_TIMEOUT")
        for campo in ("key", "category", "kind", "value", "default", "source",
                      "editable", "needsRestart", "sensitivity", "minimum", "maximum"):
            self.assertIn(campo, uma)

    def test_a_snapshot_expoe_minimum_e_maximum_do_setting(self):
        linhas = reg.snapshot()
        por_chave = {l["key"]: l for l in linhas}
        # GATEKEEPER_TIMEOUT declara minimum=30, maximum=400 (Fase 9 do redesign de UX da Mini
        # App precisa disso pra decidir range vs. number no front-end).
        self.assertEqual(por_chave["GATEKEEPER_TIMEOUT"]["minimum"], 30)
        self.assertEqual(por_chave["GATEKEEPER_TIMEOUT"]["maximum"], 400)
        # Setting sem minimum/maximum declarado (kind bool) devolve None, nao ausencia de campo.
        sem_intervalo = next(l for l in linhas if l["kind"] == "bool")
        self.assertIsNone(sem_intervalo["minimum"])
        self.assertIsNone(sem_intervalo["maximum"])

    def test_a_snapshot_expoe_steps_do_setting(self):
        # Fase 14 do redesign de UX da Mini App (Rodada 3): stepper -/+ precisa do mesmo
        # incremento que o chat ja usa via steps_for().
        linhas = reg.snapshot()
        por_chave = {l["key"]: l for l in linhas}
        esperado = list(reg.steps_for(reg.SETTINGS["GATEKEEPER_TIMEOUT"]))
        self.assertTrue(esperado, "GATEKEEPER_TIMEOUT deveria ter passos nao-vazios")
        self.assertEqual(por_chave["GATEKEEPER_TIMEOUT"]["steps"], esperado)
        # Setting nao-numerico (bool) nao tem passos.
        sem_passos = next(l for l in linhas if l["kind"] == "bool")
        self.assertEqual(sem_passos["steps"], [])

    def test_fase_12_destrava_as_13_chaves_candidatas(self):
        # Fase 12 do redesign de UX (Rodada 2): auditoria das chaves travadas sem motivo de
        # seguranca declarado (exceto URL/caminho/segredo) -- destravadas nesta fase.
        candidatas = (
            "GATEKEEPER_NOTIFY_QUIET_START", "GATEKEEPER_NOTIFY_QUIET_END",
            "GATEKEEPER_SMART_REVIEW_TIERS", "GATEKEEPER_MODEL", "GATEKEEPER_GEMINI_MODEL",
            "GATEKEEPER_CEREBRAS_MODEL", "GATEKEEPER_CUSTOM_MODEL", "GATEKEEPER_OPENAI_MODEL",
            "GATEKEEPER_OPENROUTER_MODEL", "GATEKEEPER_CLAUDE_MODEL",
            "GATEKEEPER_CLAUDE_HEADLESS_MODEL", "GATEKEEPER_SUITE_LAUNCHED_BY",
            "GATEKEEPER_FALLBACK_BACKEND",
        )
        for chave in candidatas:
            self.assertTrue(reg.SETTINGS[chave].remote_editable, chave)

    def test_fase_12_mantem_travadas_url_caminho_segredo_e_binario(self):
        # Chaves de URL (risco de redirecionamento de chamada de API), de caminho/diretorio do
        # governor (mesmo risco, mas pra disco), de segredo, e o binario/CLI invocado como
        # fallback continuam travadas -- exclusao deliberada, nao esquecimento.
        continuam_travadas = (
            "GATEKEEPER_OLLAMA_URL", "GATEKEEPER_GEMINI_URL", "GATEKEEPER_CEREBRAS_URL",
            "GATEKEEPER_CUSTOM_URL", "GATEKEEPER_OPENAI_BASE_URL", "GATEKEEPER_HF_URL",
            "GATEKEEPER_GEMINI_API_KEY", "GATEKEEPER_CEREBRAS_API_KEY",
            "GATEKEEPER_CUSTOM_API_KEY", "OPENROUTER_API_KEY",
            "GATEKEEPER_PROJECT_CWD", "GOVERNOR_STATE_FILE_PATH", "GOVERNOR_CHECKPOINT_PATH",
            "GOVERNOR_LOCK_FILE_PATH", "GOVERNOR_LOG_FILE_PATH", "GOVERNOR_INFLIGHT_DIR_PATH",
            "GOVERNOR_RECOVERY_DIR_PATH", "GATEKEEPER_CLAUDE_CLI",
        )
        for chave in continuam_travadas:
            self.assertFalse(reg.SETTINGS[chave].remote_editable, chave)


class DisabledBackendsTests(unittest.TestCase):
    """Rodada 6: `disabled_backends()` e o ponto unico de leitura -- gatekeeper.py, providers.py
    e plan_review/backends.py todos chamam esta funcao em vez de reparsear o CSV cada um."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cfg-reg-disabled-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        (self.tmp / "settings.json").write_text(json.dumps({"env": {}}), encoding="utf-8")
        self.restaurar = os.environ.pop("GATEKEEPER_BACKEND_DISABLED", None)

    def tearDown(self):
        if self.restaurar is not None:
            os.environ["GATEKEEPER_BACKEND_DISABLED"] = self.restaurar
        else:
            os.environ.pop("GATEKEEPER_BACKEND_DISABLED", None)
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _settings(self, valor: str):
        (self.tmp / "settings.json").write_text(
            json.dumps({"env": {"GATEKEEPER_BACKEND_DISABLED": valor},
                       "hooks": {"PreToolUse": []}}), encoding="utf-8")

    def test_vazio_por_padrao(self):
        self.assertEqual(reg.disabled_backends(), frozenset())

    def test_le_o_csv_gravado(self):
        self._settings("openrouter, ollama")
        self.assertEqual(reg.disabled_backends(), frozenset({"openrouter", "ollama"}))

    def test_nome_desconhecido_e_ignorado_em_vez_de_desativar_algo_errado(self):
        self._settings("openrouter,nome-que-nao-existe")
        self.assertEqual(reg.disabled_backends(), frozenset({"openrouter"}))


if __name__ == "__main__":
    unittest.main()
