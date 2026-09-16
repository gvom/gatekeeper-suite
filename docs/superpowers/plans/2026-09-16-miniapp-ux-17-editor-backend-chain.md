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
- Allowlist de backends conhecidos: `SETTINGS["GATEKEEPER_BACKEND"].choices`
  (`config_registry.py:294-297`, 8 backends, mesma usada pela validação nova de `validate()`,
  Task 1). **Correção sobre o rascunho original desta fase**: `GATEKEEPER_BACKEND` também é
  `deprecated="GATEKEEPER_BACKEND_CHAIN"` — `config_handler()` (`routes_read.py:40`) filtra TODA
  chave deprecada da resposta `/config` (mesmo achado da Fase 15 com `GATEKEEPER_FALLBACK_BACKEND`),
  então o front-end NÃO consegue ler os `choices` de `GATEKEEPER_BACKEND` a partir dos dados já
  carregados — teria de ser uma chave visível pra isso funcionar, e não é. Front-end precisa de uma
  lista própria, hardcoded (mesmo padrão já aceito em `SMART_REVIEW_TIERS_CONHECIDOS`/
  `MODELO_CHAVE_BACKEND` das Fases 15/16 — mapa pequeno, sem módulo compartilhado entre Python e
  JS, duplicação aceitável).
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

- [x] `GATEKEEPER_BACKEND_CHAIN`: acrescenta `remote_editable=True`.
- [x] `validate()`: special-case pra esta chave — quebra o CSV, cada parte não-vazia precisa estar
  em `SETTINGS["GATEKEEPER_BACKEND"].choices`; erro cita os backends aceitos (mesmo estilo de
  mensagem do branch `enum`).
- [x] `test_a_critical_key_is_only_editable_when_it_is_reversible_by_one_tap`: lista passa a
  `["GATEKEEPER_AUTO_FLOOR", "GATEKEEPER_BACKEND_CHAIN"]` — docstring atualizado explicando o
  motivo de cada uma ser "reversível num toque".
- [x] Testes novos (TDD, RED confirmado antes da implementação): CSV com backend desconhecido é
  rejeitado (`validate()`); CSV vazio e CSV com backends válidos (1 ou vários, com espaço extra)
  são aceitos.
- [x] Suíte completa verde.
- [x] Commit.

## Task 2: Controle de reordenar/adicionar/remover no front-end

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] Novo branch em `attachEditor()` pra `item.key === 'GATEKEEPER_BACKEND_CHAIN'`
  (`attachBackendChainEditor()`): lista os backends atuais (do CSV) com `▲`/`▼`/`✕` por linha;
  `<select>` + botão "Adicionar" abaixo com os backends de `BACKEND_CHAIN_CONHECIDOS` (mapa
  hardcoded, espelha `SETTINGS["GATEKEEPER_BACKEND"].choices` do backend) que ainda não estão na
  lista atual. Toda mudança acumula em `pendencias` como CSV (mesmo mecanismo da Fase 14/15),
  nunca grava direto.
- [x] Achado durante a implementação: número de linhas muda (add/remove), diferente de todo outro
  controle (número fixo de elementos) — `lista()` espera poder travar/destravar setando
  `.disabled` num controle estático. Resolvido com `Object.defineProperty(wrap, 'disabled', ...)`
  no wrapper devolvido: o setter re-renderiza a lista interna com o novo estado de trava, então
  `lista()` continua funcionando sem precisar saber que este controle é dinâmico.
- [x] CSS pro controle novo (`.chain-editor`/`.chain-list`/`.chain-item`/`.chain-add-row`, mesmo
  vocabulário visual dos outros controles nativos — nada de framework novo).
- [x] Validado com simulação de DOM em Node (mesma técnica usada pra investigar o achado da
  Fase 16): reordenar, remover, adicionar e travar/destravar via `wrap.disabled` funcionam
  corretamente rodando o `screens_read.js` real.
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (mesmos 5 achados advisories já
  aceitos, nada novo); suíte completa verde.
- [x] Commit.

## Task 3: Gate manual da Fase 17 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-21-editor-backend-chain.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting pra v=21).
- [x] Reinstalar + reiniciar o daemon (mudança de backend na Task 1).
- [x] Gate manual com o dono no Telegram real:
  1. Card de `GATEKEEPER_BACKEND_CHAIN` aparece com o controle novo (não mais travado).
  2. Reordenar com `▲`/`▼` funciona; remover com `✕` funciona; adicionar via select funciona.
  3. Salvar grava o CSV certo (na ordem certa); confirmação de chave crítica aparece (mesmo aviso
     de sempre pra chave crítica).
  4. Nenhum jeito de digitar texto livre em nenhum ponto do controle.
  5. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fases 13-16).
- [x] Registrar gate (`GATE-20260916-21`); atualizar `docs/context/INDEX.md`.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 17 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-18-gate-final-rodada-3.md` (Fase 18 — gate final
consolidado da Rodada 3 inteira, `/impeccable document` de novo).
