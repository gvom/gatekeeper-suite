# Fase 17 do redesign de UX da Mini App (Rodada 3) — editor de `GATEKEEPER_BACKEND_CHAIN`

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 17, Rodada 3)
**Fase anterior:** Fase 16 (`GATE-20260916-20`, validação real de modelo via API do provedor), aprovada.

## Goal

`GATEKEEPER_BACKEND_CHAIN` (lista ordenada em CSV, governa a cadeia PRINCIPAL de decisão do
guardião) passa a ser editável pela Mini App através de um controle que só permite reordenar/
adicionar/remover backends de uma allowlist conhecida — nunca aceita texto livre, então elimina por
construção o risco que mantinha essa chave travada (typo silencioso que só quebra depois, derrubando
toda decisão pra `'ask'`).

## Architecture (estado atual confirmado por leitura direta)

- `GATEKEEPER_BACKEND_CHAIN` (`config_registry.py:298-300`, hoje `kind="text"`, default `""`,
  `sensitivity="critical"`, `essential=True`, SEM `remote_editable`): nunca foi liberada, nem na
  leva de destravamento da Fase 12 (que excluiu explicitamente chaves críticas). Docstring já
  documenta o risco: "Um valor invalido derruba toda decisao para 'ask'".
- `test_a_critical_key_is_only_editable_when_it_is_reversible_by_one_tap`
  (`tests/test_config_registry.py:78-82`) hoje afirma que `GATEKEEPER_AUTO_FLOOR` é a ÚNICA chave
  crítica editável — precisa mudar pra aceitar as DUAS (cada uma com seu próprio motivo de ser
  "reversível num toque": `AUTO_FLOOR` por confirmação reforçada, `BACKEND_CHAIN` porque o
  controle novo só aceita valores da allowlist, nunca texto livre — errar é só remover/adicionar de
  novo, nunca digitar um typo que passa batido).
- `test_the_editable_rule_is_type_and_sensitivity_not_a_hand_list`
  (`tests/test_config_registry.py:56-76`) hoje EXCLUI qualquer chave `sensitivity="sensitive"` da
  regra de editável, mas não impede `critical` — `GATEKEEPER_BACKEND_CHAIN` com `remote_editable=True`
  continua batendo nessa regra sem precisar mudar ela (kind continua `text`, dentro de
  `POR_DIALOG_COM_LIMITE`).
- Allowlist de backends conhecidos: `providers.SPECS` (`suite_core/providers.py:44-52`) — mesma
  fonte já usada pela rota `GET /v1/miniapp/providers/<backend>` da Fase 16
  (`suite_core/miniapp/routes_read.py`). Front-end precisa da MESMA lista — como não há módulo
  compartilhado entre Python e JS (mesmo padrão da Fase 16), a rota de config já expõe os `choices`
  de `GATEKEEPER_BACKEND` (`config_registry.py:294-297`, enum com os 8 backends conhecidos, incluindo
  `huggingface` que não tem probe dedicado ainda) — reaproveitar esses `choices` no front-end em vez
  de duplicar mais uma lista hardcoded.
- Fluxo de escrita: mesmo caminho de sempre (`writeSetting()`/`salvarPendencias()`, Fase 14) — grava
  o CSV final no Salvar do card. Chave crítica continua pedindo a confirmação reforçada já existente
  desde a Fase 6a (`setConfig()` com `confirm: true` no segundo POST).
- Front-end: novo branch em `attachEditor()` (paralelo ao de `GATEKEEPER_SMART_REVIEW_TIERS` da
  Fase 15, mesmo princípio — checa `item.key === 'GATEKEEPER_BACKEND_CHAIN'` direto, é a ÚNICA chave
  com esse padrão). Lista atual (do CSV) com botões `▲`/`▼` por linha pra reordenar e `✕` pra
  remover; abaixo, um `<select>` com os backends da allowlist AINDA NÃO usados + botão "Adicionar".
  Nada de digitação livre em nenhum ponto do controle.
- **Decisão de segurança confirmada por leitura de código**: `validate()`
  (`config_registry.py:608-637`) hoje NÃO valida nada pra `kind="text"` — cai direto no
  `return True, ""` final. A restrição do controle novo (só allowlist) é só do FRONT-END; um POST
  forjado direto na API passaria batendo com qualquer string, exatamente o cenário que mantinha
  essa chave travada. Por isso a Task 1 acrescenta validação real em `validate()` pra esta chave
  específica (mesmo padrão de special-case já usado em `effective()` pro `GATEKEEPER_AUTO_FLOOR`,
  `config_registry.py:714-721`): quebra o CSV, cada parte não-vazia tem de estar em
  `SETTINGS["GATEKEEPER_BACKEND"].choices` (a mesma allowlist canônica de 8 backends, evita
  duplicar a lista). Isso fecha o mesmo buraco que a regra "UI esconde, servidor decide"
  (docstring de `validate()`) já cobre pra `enum`.

## Task 1: Backend — `GATEKEEPER_BACKEND_CHAIN` vira `remote_editable`

**Files:** `suite_core/config_registry.py`, `tests/test_config_registry.py`

- [ ] `GATEKEEPER_BACKEND_CHAIN`: acrescenta `remote_editable=True`.
- [ ] `validate()`: special-case pra esta chave — quebra o CSV, cada parte não-vazia precisa estar
  em `SETTINGS["GATEKEEPER_BACKEND"].choices`; erro cita os backends aceitos (mesmo estilo de
  mensagem do branch `enum`).
- [ ] `test_a_critical_key_is_only_editable_when_it_is_reversible_by_one_tap`: lista passa a
  `["GATEKEEPER_AUTO_FLOOR", "GATEKEEPER_BACKEND_CHAIN"]` (ordem do `SETTINGS` dict) — docstring
  atualizado explicando o motivo de cada uma ser "reversível num toque".
- [ ] Testes novos (TDD, RED antes da implementação): CSV com backend desconhecido é rejeitado
  (`validate()`); CSV vazio e CSV com backends válidos (1 ou vários, com espaço extra) são aceitos.
- [ ] Suíte completa verde.
- [ ] Commit.

## Task 2: Controle de reordenar/adicionar/remover no front-end

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [ ] Novo branch em `attachEditor()` pra `item.key === 'GATEKEEPER_BACKEND_CHAIN'`: lista os
  backends atuais (do CSV) com `▲`/`▼`/`✕` por linha; `<select>` + botão "Adicionar" abaixo com os
  backends da allowlist (`GATEKEEPER_BACKEND.choices`, resolvido via `config` já carregado) que
  ainda não estão na lista atual. Toda mudança acumula em `pendencias` como CSV (mesmo mecanismo da
  Fase 14/15), nunca grava direto.
- [ ] CSS pro controle novo (lista com os botões, mesmo vocabulário visual dos outros controles
  nativos — nada de framework novo).
- [ ] Guardas de CSP verdes; `node -c`; detector `impeccable`; suíte completa verde.
- [ ] Commit.

## Task 3: Gate manual da Fase 17 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-21-editor-backend-chain.md`
- Modify: `docs/context/INDEX.md`

- [ ] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting).
- [ ] Reinstalar + reiniciar o daemon (mudança de backend na Task 1).
- [ ] Gate manual com o dono no Telegram real:
  1. Card de `GATEKEEPER_BACKEND_CHAIN` aparece com o controle novo (não mais travado).
  2. Reordenar com `▲`/`▼` funciona; remover com `✕` funciona; adicionar via select funciona.
  3. Salvar grava o CSV certo (na ordem certa); confirmação de chave crítica aparece (mesmo aviso
     de sempre pra chave crítica).
  4. Nenhum jeito de digitar texto livre em nenhum ponto do controle.
  5. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fases 13-16).
- [ ] Registrar gate; atualizar `docs/context/INDEX.md`.
- [ ] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 17 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-18-gate-final-rodada-3.md` (Fase 18 — gate final
consolidado da Rodada 3 inteira, `/impeccable document` de novo).
