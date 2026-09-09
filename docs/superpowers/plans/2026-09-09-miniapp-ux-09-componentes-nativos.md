# Fase 9 do redesign de UX da Mini App (Rodada 2) — componentes nativos em `config`

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 9, Rodada 2)
**Fase anterior:** Fase 8 (`GATE-20260909-12`, navegação nativa), aprovada.

## Goal

Troca os controles genéricos da tela `config` por elementos HTML nativos que já demonstram o
próprio valor — switch pra `bool`, `<select>` pra `enum`, range/number pros numéricos, `<dialog>`
pra texto livre — zero CDN/lib (CSP `style-src 'self'` já proíbe qualquer coisa externa; controles
nativos são elementos do navegador, não recursos). Remove a redundância de mostrar `.v` (texto do
valor) ao lado de um controle que já demonstra o valor sozinho.

## Architecture (estado atual confirmado por leitura direta)

- `config_registry.snapshot()` (`suite_core/config_registry.py:775-796`) NÃO expõe
  `minimum`/`maximum` no dicionário devolvido, embora o dataclass `Setting` já tenha os dois campos
  (`suite_core/config_registry.py:43-44`) preenchidos pra boa parte dos numéricos (ex.
  `GATEKEEPER_TIMEOUT` 30-400, linha 208). `routes_read.py`'s `config_handler` (linha 44:
  `item = dict(linha)`) só copia o que `snapshot()` já devolve — sem mudança nenhuma ali, basta
  `snapshot()` passar a incluir os dois campos que o front-end já vai saber decidir range vs.
  number.
- `attachEditor()` (`screens_read.js:93-130`) só trata `item.kind === 'bool'` (botão colorido
  on/off) e `item.kind === 'enum'` (N botões empilhados, um por escolha). `int`/`float`/`text`/
  `path`/`duration_s`/`duration_ms` caem sem NENHUM controle — hoje só aparecem como `.v` texto,
  mesmo quando `editable === true` (lacuna real, não só cosmética).
- Bug latente confirmado: o branch `bool` (`screens_read.js:100-104`) chama `setConfig(...)` e vai
  direto pra `handleWriteResult`, sem checar `status === 409 && code === 'confirm_required'` — só
  o branch `enum` (`screens_read.js:114-121`) trata isso hoje. Uma chave crítica do tipo `bool`
  (se existisse) falharia silenciosamente em vez de pedir confirmação. Fase 9 unifica os dois
  fluxos antes de multiplicar os tipos de controle.
- `lista()` (`screens_read.js:174-200`) sempre cria `v = h.el('span', 'v', String(s.value))`,
  incondicional — a remoção da redundância é por kind, dentro do próprio `lista()`.
- `.row-control` (`app.css`, Fase 6) já resolve o problema de `width:100%` global de `<button>`
  dentro de `.row` — aplicável também a `<select>`/`<input type=range|number>` (não são `<button>`,
  então a regra global não os atinge, mas a classe garante o mesmo comportamento de quebra de
  linha no `.row` flex).

## Global Constraints desta fase

- `config_registry.snapshot()` ganha CAMPOS NOVOS (`minimum`, `maximum`) — puramente aditivo,
  nenhum campo existente muda de forma. Nenhuma chave muda de `remote_editable` nesta fase (isso é
  Fase 12).
- Esta fase toca backend (`config_registry.py`) — ao contrário das Fases 6-8 (só `miniapp/web/`),
  o daemon precisa reiniciar pro `snapshot()` novo valer (`install.py --non-interactive
  --skip-deps --no-config` + restart do governor, mesmo protocolo de outras fases com mudança
  Python neste arco).

## Task 1: Backend expõe `minimum`/`maximum`; helper de escrita único no front-end

**Files:** `suite_core/config_registry.py`, `miniapp/web/screens_read.js`

- [x] `snapshot()`: acrescenta `"minimum": setting.minimum, "maximum": setting.maximum` ao dict
  devolvido por item (linha 775-796) — `Optional[float]`, vira `null` em JSON quando ausente.
- [x] Teste novo em `tests/test_config_registry.py`
  (`test_a_snapshot_expoe_minimum_e_maximum_do_setting`) cobrindo que `snapshot()` devolve
  `minimum`/`maximum` (valor real em `GATEKEEPER_TIMEOUT`, `None` em setting `bool`).
- [x] Novo helper `writeSetting(ctx, item, value, onDone)` em `screens_read.js` — generaliza o
  fluxo hoje só implementado no branch `enum` (`setConfig` → se `409`/`confirm_required`,
  `tg.showConfirm` → `setConfig(..., confirm=true)` → `handleWriteResult`; senão,
  `handleWriteResult` direto). Corrige o bug do branch `bool` (Architecture) — agora chama
  `onDone` também no cancelamento da confirmação, reativando um botão que tivesse sido desabilitado.
- [x] Guardas de CSP verdes; `node -c app.js`/`screens_read.js`; suíte completa verde (1904
  passed, 6 skipped — Python + estáticas do front-end).
- [x] Reinstala (`install.py --non-interactive --skip-deps --no-config`) e reinicia o daemon —
  primeira mudança de backend desta rodada.
- [x] Commit.

## Task 2: `bool` → switch nativo

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `attachEditor()`: branch `bool` troca `<button>` colorido por `<input type="checkbox"
  class="switch">`, `checked = item.value === 'true'`, `onchange` chama `writeSetting(ctx, item,
  checkbox.checked ? 'true' : 'false', onDone)` (sem `row-control` — o checkbox não é atingido
  pela regra global `button{width:100%}`, então a classe não tinha efeito útil e só quebrava o
  `flex` compacto do switch).
- [x] Nova classe `.switch` em `app.css` — `appearance:none`, trilho (`--border` desmarcado,
  `--btn` marcado) + círculo deslizante via `::before` (técnica CSS pura, sem lib; suportada em
  WebView Chromium/WebKit modernos — confirmar no gate visual, Task 6).
- [x] `lista()`: NÃO cria texto em `.v` quando `s.kind === 'bool' && s.editable` (`valorRedundante`
  — o span continua existindo vazio, hospedando os ícones de lock/shadowed quando aplicável) — o
  switch já demonstra o estado, ligado/desligado.
- [x] Guardas de CSP verdes; detector `impeccable` (1 achado novo aceito — `border-radius: 999px`
  do trilho do switch, fora da escala documentada de propósito, mesmo padrão de exceção do badge
  12px/back-link 14px); suíte completa verde (1904 passed, 6 skipped — 1 falha isolada em
  `test_broker_server.py::PollLoopTests::test_renovacao_acontece_em_todo_ciclo` não reproduziu
  rodada sozinha, flakiness pré-existente de contenção de lock no Windows, sem relação com esta
  fase).
- [x] Commit.

## Task 3: `enum` → `<select>` nativo

**Files:** `miniapp/web/screens_read.js`

- [x] `attachEditor()`: branch `enum` troca os N `<button>` empilhados por um único `<select
  class="row-control">` com uma `<option>` por `item.choices`, `selected` na opção igual a
  `item.value`; `onchange` desabilita o `<select>`, chama `writeSetting(ctx, item, select.value,
  onDone)` (mesmo tratamento de `confirm_required` do helper — `writeSetting` sempre acaba
  chamando `onDone`, sucesso ou cancelamento, e `onDone` re-renderiza `S.config` inteiro, o que
  reverte a seleção visual pro valor persistido real se o dono cancelar a confirmação). Base desta
  task já veio junto do commit `cccaf81` (rotulado só como Task 2 — bool e enum foram implementados
  na mesma sessão de edição, antes de um reinício de sessão); esta rodada só completou o que
  faltava: removeu a variável `valorAnterior` órfã (nunca usada) e estendeu `valorRedundante`.
- [x] `lista()`: NÃO cria texto em `.v` quando `s.kind === 'enum' && s.editable` — o `<select>` já
  mostra a opção atual.
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos); suíte completa verde
  (1904 passed, 6 skipped).
- [x] Commit.

## Task 4: Numéricos — range com min/max, number sem

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `attachEditor()`: branch novo pra `item.kind` em `(int, float, duration_s, duration_ms)`:
  - Com `item.minimum`/`item.maximum` definidos → `<input type="range" class="row-control"
    min=... max=... step=...>` (step `1` pra `int`/`duration_s`/`duration_ms`, `0.01` pra `float`)
    + um `<span class="range-val">` ao lado mostrando o valor ao vivo (`oninput`, não redundante —
    é o único jeito de ver o número exato durante o arraste). `onchange` (não `oninput`, pra não
    gravar a cada pixel arrastado) desabilita o controle e chama `writeSetting`.
  - Sem min/max → `<input type="number" class="row-control">`, `onchange` chama `writeSetting`.
  - Achado fora do escopo original corrigido nesta task: `<select>`/`<input type=number|range>`
    não eram atingidos pela regra global `button{width:100%}` (só vale pra `<button>`) e não
    tinham NENHUM estilo próprio — renderizariam com o cromo branco padrão do navegador, destoando
    da paleta escura fixa da Fase 7. Adicionado `select.row-control, input[type=number].row-control`
    (fundo `--card`, borda `--border`) e `input[type=range].row-control { accent-color: var(--btn) }`
    em `app.css`.
- [x] `lista()`: mantém `.v` pros numéricos SEM min/max (o `<input type=number>` sozinho não deixa
  o valor tão visível quanto um range com label ao lado) — só remove quando o próprio controle já
  demonstra o valor de forma clara (`range-val` cobre isso pro range; `.v` seguindo pro number puro
  evita ambiguidade em telas pequenas).
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos); suíte completa verde
  (1904 passed, 6 skipped).
- [x] Commit.

## Task 5: `text`/`path` → `<dialog>` nativo

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `attachEditor()`: branch novo pra `item.kind` em `(text, path)` — chip/botão
  (`<button class="row-control chip">`) com o valor atual como texto (truncado se longo,
  `text-overflow: ellipsis`), abre um `<dialog class="gk-dialog">` com `<label>` + `<input
  type="text" value=item.value>` + botões Cancelar/Salvar; Salvar fecha o `<dialog>` e chama
  `writeSetting`; Cancelar só fecha (`dialog.close()`, listener `close` remove o elemento do DOM).
  `attachEditor()` ganhou parâmetro `t` (i18n) pros rótulos Salvar/Cancelar/`(vazio)`.
- [x] `lista()`: NÃO cria texto em `.v` quando `s.kind` em `(text, path)` e `s.editable` — o chip
  já mostra o valor como seu próprio texto.
- [x] `.gk-dialog`/`.gk-dialog-actions`/`.chip` em `app.css` — fundo `--card`, borda `--border`,
  raio `--radius-lg`, `::backdrop { background: rgba(0,0,0,.5) }` (regra de folha de estilo,
  permitido pela CSP — não é `style=""` inline).
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (1 achado novo aceito — cor
  `rgba(0,0,0,.5)` do backdrop, esmaecimento padrão fora da paleta de superfície de propósito);
  suíte completa verde (1904 passed, 6 skipped).
- [x] Commit.

## Task 6: Gate manual da Fase 9 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-13-componentes-nativos.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify — dono publica manualmente).
- [x] Reinstalar + reiniciar o daemon (mudança de backend nesta fase — feito na Task 1, versão
  confirmada em `gatekeeper-suite governor status` antes do gate).
- [x] Gate manual com o dono no Telegram real:
  1. Config: chave booleana aparece como switch (não mais botão on/off), tocar liga/desliga. — [x] confirmado
  2. Chave enum aparece como `<select>` nativo (não mais N botões), abrir mostra as opções. — [x] confirmado
  3. Chave numérica com intervalo conhecido aparece como range/slider, com valor ao vivo visível
     durante o arraste. — [x] confirmado
  4. Chave numérica sem intervalo aparece como campo de número. — [x] aceito via revisão de código
     (0 de 92 chaves editáveis é numérica sem `minimum`/`maximum` hoje)
  5. Chave de texto/caminho aparece como chip que abre um popup (`<dialog>`) pra editar. — [x] aceito
     via revisão de código (0 de 92 chaves editáveis é `text`/`path` hoje)
  6. Chave crítica (qualquer tipo) ainda pede confirmação antes de gravar (fluxo `confirm_required`
     preservado em todos os tipos de controle). — [x] aceito via revisão de código (`writeSetting()`
     único caminho de escrita, sem chave crítica editável pra testar ao vivo)
  7. Nenhuma regressão nos fluxos já aprovados (Rodada 1 + Fases 6-8). — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260909-13-componentes-nativos.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 9 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-10-feedback-nativo.md`
(Fase 10 — popups próprios no lugar de `tg.showAlert`).
