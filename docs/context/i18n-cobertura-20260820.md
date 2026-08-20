# Cobertura i18n — revisão de 2026-08-20 (aprovada pelo dono)

Regra da migração: **pt fica caractere-por-caractere idêntico** ao literal anterior
(é o default e o que suíte/harness assertam); só o `en` nasce novo.

## Migrado para o catálogo GATEKEEPER (i18n + espelho `_FALLBACK_PT`)

| Superfície | Chaves |
|---|---|
| Acks do laço de pesca (answerCallbackQuery) | `ack_*` (13) |
| Formulário AskUserQuestion | `question_*` (6) |
| Respostas `gk` no chat (auto/floor/live/help/status) | `gk_*` (35) + `floor_legend_*` (3) |
| Motivos fixos de decisão | `reason_*` (17) + `hint_autonomous` |

## Catálogo próprio `CONFIG_WRITER` (i18n, sem espelho no hook)

`settings_writer` (details do /config e do CLI `configure`): `cw_*` (17). Decisão
registrada: o `detail` gravado em `config-audit.jsonl` acompanha o idioma vigente no
momento da alteração.

## Prompts de LLM

Todo system prompt cujo texto livre chega ao dono ganha `_llm_lang_note()` (língua da
resposta = `GATEKEEPER_UI_LANGUAGE`): decisão principal (`build_system_prompt`), Smart
Review (cadeia + headless), análise de conteúdo (fluxo pequeno e map-reduce do P10).

## Salvaguardas

- `_INFRA_REASON_MARKS` ganhou o marcador `en` ("LLM unavailable") — a heurística de
  não-cachear decisão de infra casa os dois idiomas.
- `candidatos:` (trilha da cadeia) fica FORA do catálogo de propósito: é marcador de
  infra e rótulo técnico, estável nos dois idiomas.
- CLI (`suite_cli`) permanece **inglês fixo** — padrão próprio, não usa i18n.
- `_FLOOR_LEGEND` (dict pt) continua como fonte do PROMPT do resolvedor; o que o dono
  lê usa `_floor_legend()` (i18n).

## Pendência (bloqueada pelo próprio guardião — aguarda aprovação manual do dono)

- 1 call site sem a nota de idioma: `system = _build_resolver_system()` (resolvedor do
  modo autônomo, gatekeeper.py ~:5788). O hard-stop `guard_state` recusou a edição
  automática — corretamente: nenhum piso resolve mudança no próprio guard. Aplicar
  `+ _llm_lang_note()` manualmente quando aprovado.

## Fora do escopo (precedente mantido / decisão anterior)

- ~~Descrições do registry + `config_help` (131 chaves): projeto próprio~~ —
  **EXECUTADO** no plano de simplificação (2026-08-20, fase 4): mapas irmãos
  `config_registry_en.DESCRIPTIONS_EN` e `config_help_en.HELP_EN` (133 cada, testes
  de cobertura), `registry.describe(key, lang)`, `help_for(..., lang=)`, busca
  bilíngue; /config e CLI resolvem pelo idioma vigente.
- Conteúdo do modo live: é o terminal do dono, não traduzível.
