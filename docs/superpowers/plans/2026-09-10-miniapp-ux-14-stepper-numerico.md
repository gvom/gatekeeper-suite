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

## Task 3: Gate manual da Fase 14 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-18-stepper-numerico.md`
- Modify: `docs/context/INDEX.md`

- [ ] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting).
- [ ] Reinstalar + reiniciar o daemon (mudança de backend na Task 1).
- [ ] Gate manual com o dono no Telegram real:
  1. Campo numérico com intervalo (range): botões `−`/`+` incrementam/decrementam pelo passo
     certo, valor exibido atualiza, salva sozinho.
  2. No limite (`minimum`/`maximum`), o botão correspondente fica desabilitado.
  3. Campo numérico sem intervalo (number): botões `−`/`+` funcionam sem travar em limite nenhum.
  4. Digitação direta continua funcionando nos dois tipos.
  5. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fase 13).
- [ ] Registrar gate; atualizar `docs/context/INDEX.md`.
- [ ] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 14 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-15-reclassificar-enum.md` (Fase 15 — reclassificar
chaves de texto com escolha fixa, multi-seleção de tiers).
