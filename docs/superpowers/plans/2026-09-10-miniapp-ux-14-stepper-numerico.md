# Fase 14 do redesign de UX da Mini App (Rodada 3) — stepper numérico

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 14, Rodada 3)
**Fase anterior:** Fase 13 (`GATE-20260910-17`, edição travada + toast), aprovada.

## Goal

`<input type=range>`/`<input type=number>` (Fase 9) ganham botões `−`/`+` ao lado, reaproveitando
`steps_for()` do backend (mesmo helper que já dá os incrementos ao chat) — incremento/decremento
aplica o passo e respeita `minimum`/`maximum` quando existem (clamping, nunca ultrapassa; botão
correspondente desabilita no limite). Valor inicial sempre exibido. Digitação direta continua
funcionando nos dois tipos de input.

## Architecture (estado atual confirmado por leitura direta)

- `config_registry.snapshot()` (`suite_core/config_registry.py:785-808`) NÃO expõe `steps` hoje —
  só `minimum`/`maximum` (linhas 805-806, adicionados na Fase 9). `steps_for(setting)`
  (`config_registry.py:634-655`) já existe e é usado pelo chat (`governor/config_ui.py:760-775`,
  `_render_value_buttons`) — declarado (`setting.steps`) ou derivado de 2%/10%/25% da faixa
  quando `maximum` existe, ou fallback fixo `(1, 5, 10)` quando não existe `maximum` — NUNCA
  devolve vazio pra um `kind` numérico, então o stepper sempre tem pelo menos um incremento pra
  usar.
- `attachEditor()` (`miniapp/web/screens_read.js:192-232`): branch numérico já distingue `range`
  (com `minimum`/`maximum`, linhas 197-218) de `number` (sem intervalo, linhas 219-231+) — os dois
  já são devolvidos pela função (Fase 13). `range.onchange`/`num.onchange` já chamam
  `writeSetting()` — o stepper reaproveita o MESMO caminho de escrita, só monta o valor antes de
  chamar.
- Nenhuma mudança de contrato de API além do campo novo `steps` — aditivo, mesmo padrão de
  `minimum`/`maximum` na Fase 9.

## Task 1: Backend expõe `steps`

**Files:** `suite_core/config_registry.py`

- [x] `snapshot()`: acrescenta `"steps": list(steps_for(setting))` ao dict devolvido por item
  (junto de `minimum`/`maximum`).
- [x] Teste novo em `tests/test_config_registry.py`
  (`test_a_snapshot_expoe_steps_do_setting`) confirmando que `snapshot()` devolve `steps`
  não-vazio pra `GATEKEEPER_TIMEOUT` batendo com `steps_for()` chamado direto, e `[]` pra kind
  não-numérico — TDD, RED confirmado antes da implementação.
- [x] Suíte completa verde (1917 passed, 6 skipped).
- [x] Commit.

## Task 2: Botões `−`/`+` no range e no number

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `attachEditor()`, branch numérico: monta um par de botões `−`/`+` — glifo de texto simples
  (não ícone SVG; `aria-label` cobre acessibilidade, mais compacto que `iconLabel` pra um controle
  tão pequeno). Incremento = `item.steps[0]` (menor passo declarado/derivado) quando presente,
  senão fallback fixo (`1`/`0.01`, mesmo valor de `passo`).
- [x] Clique em `−`/`+`: calcula o novo valor, aplica `Math.min`/`Math.max` contra
  `item.minimum`/`item.maximum` quando existem (sem clamping pro `number` sem intervalo), atualiza
  o `value` do input (e o `range-val` quando for range), chama `writeSetting()` pelo MESMO caminho
  já usado no `onchange`.
- [x] Botão `−` desabilita quando o valor já está no `minimum`; botão `+` desabilita no `maximum`
  (só quando `temIntervalo`).
- [x] Achado durante a implementação: `attachEditor()` agora pode devolver mais de um controle
  (os botões + o input) — `lista()` atualizada pra aceitar array além de elemento único, sem
  quebrar os outros `kind`. Novo wrapper `.stepper-wrap` (carrega o `row-control` que antes ia
  direto no input) mantém botões e input juntos numa linha só; CSS de `select`/`input[number]`/
  `input[range]` deixou de depender da classe `.row-control` (selecionado por tag+type direto),
  já que agora moram dentro do wrapper.
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (1 achado novo aceito — `font-size:
  18px` do glifo `−`/`+`, fora da escala, intencional pra legibilidade num botão pequeno); suíte
  completa verde (1917 passed, 6 skipped).
- [x] Commit.

## Task 3: Gate manual da Fase 14 (1ª rodada)

**Files:**
- Publicado `miniapp/web/` v=16.

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting pra v=16).
- [x] Reinstalar + reiniciar o daemon (mudança de backend na Task 1).
- [x] Gate manual com o dono no Telegram real: todo campo numérico configurado hoje tem
  `minimum`/`maximum` declarados -- na prática só existe o caso "com intervalo" (slider com
  `−`/`+`), o caso "sem intervalo"/`number` puro não tem dado real pra testar agora (não é bug,
  é o estado real do registry). Slider com `−`/`+` funciona; nada da Fase 13 regrediu (card
  trava, overlay cinza com desfoque, toast no topo).
- [x] **Achado durante o gate**: o dono pediu pra trocar "cada campo salva sozinho ao mudar" por
  **salvamento em lote** -- editar vários campos do card, só gravar tudo ao tocar "Salvar", e um
  botão "Cancelar" novo pra descartar as edições sem gravar nada (reverter aos valores atuais).
  Isso substitui a decisão "Editar/Salvar = imediato por campo" tomada no planejamento da Fase 13
  -- decisão nova do dono, dada ao vivo no gate da Fase 14, tratada como Task 4 abaixo (mesmo
  padrão da Fase 13: achado no gate vira task na mesma fase, sem reabrir `ExitPlanMode`).

## Task 4: Salvamento em lote por card + botão Cancelar

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `attachEditor()`: cada `kind` (bool/enum/numérico/texto) passa a só acumular a edição num
  objeto `pendencias` (novo parâmetro, escopo do card) em vez de chamar `writeSetting()` na hora --
  controle mostra o novo valor localmente, mas nada vai pro servidor ainda.
- [x] `salvarPendencias()` (nova função): ao tocar "Salvar", percorre `pendencias` e grava uma
  chave de cada vez pelo MESMO caminho de sempre (`writeSetting()`, preserva o aviso de chave
  crítica quando cabe), encadeado -- só recarrega a tela (`onDone`) depois da última gravação.
- [x] Cabeçalho do card: travado mostra só "Editar"; destravado mostra DOIS botões, "Salvar"
  (grava `pendencias` e re-trava) e "Cancelar" (descarta `pendencias` sem gravar nada -- como
  nenhuma escrita foi feita ainda, um `onDone()` puro já basta pra recarregar com os valores
  originais do servidor e re-travar).
- [x] CSS: `.edit-toggle.cancel` (botão secundário, mesma cara do `.cancel` do diálogo de
  texto/caminho); `.card-head` ganha `gap` pros dois botões.
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (mesmos achados advisories já
  aceitos, nada novo); suíte completa verde.
- [x] Commit.

## Task 5: Gate manual da Fase 14 (2ª rodada, com salvamento em lote) e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-18-stepper-numerico.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting pra v=17).
- [x] Gate manual com o dono no Telegram real:
  1. Editar destrava o card; editar vários campos NÃO grava nada ainda (confirma que não fica
     pipocando toast a cada campo).
  2. Tocar "Salvar" grava tudo que mudou de uma vez, card volta a travar.
  3. Tocar "Cancelar" descarta as edições (volta aos valores antigos), card volta a travar, nada
     foi gravado no backend.
  4. Botões `−`/`+` do stepper continuam funcionando durante a edição (sem gravar até Salvar).
  5. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fase 13).
- [x] Registrar gate (`GATE-20260910-18`); atualizar `docs/context/INDEX.md`.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 14 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-15-reclassificar-enum.md` (Fase 15 — reclassificar
chaves de texto com escolha fixa, multi-seleção de tiers).
