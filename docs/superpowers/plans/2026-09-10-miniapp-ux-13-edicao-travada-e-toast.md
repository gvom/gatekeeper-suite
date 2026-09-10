# Fase 13 do redesign de UX da Mini App (Rodada 3) — edição travada por card + toast reposicionado

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 13, Rodada 3)
**Fase anterior:** Fase 12 (`GATE-20260909-16`, gate final da Rodada 2), aprovada — fecha a Rodada 2.

## Goal

Duas entregas: (1) cada `.card` de config nasce travado, um botão "Editar" (topo-direita) destrava
os controles daquele card e vira "Salvar" (só um dos dois visível por vez) — evita gravação
acidental ao tocar um campo sem querer; cada campo continua salvando sozinho ao mudar (decisão do
dono: sem buffer/lote). (2) `showToast` muda de posição (topo da tela) e duração (2.5s → 5s), pra
TODOS os toasts do app.

## Architecture (estado atual confirmado por leitura direta)

- `lista(ctx, itens, t, h, onDone)` (`screens_read.js:280-...`) monta UM `.card` por
  categoria/grupo (ou essenciais), com N `.row` dentro, cada um chamando `attachEditor(ctx, r, s,
  onDone, t, h)`. O card não tem cabeçalho próprio hoje — `h2`/`<summary>` ficam FORA do `.card`
  (em `S.config`).
- `attachEditor()` (`screens_read.js:118-...`) cria o controle nativo por `kind` (switch/select/
  range/number/dialog-chip) diretamente interativo — nenhum estado de "travado" existe.
- `showToast(msg, kind)` (`app.js`, Fase 10) cria/reaproveita `#toast`, `_toastTimer =
  setTimeout(..., 2500)`. CSS `#toast` (`app.css`, Fase 10) fixa `bottom: calc(72px +
  env(safe-area-inset-bottom))` — acima da barra de navegação.
- Ícones disponíveis em `ICON_SHAPES` (`app.js`): `edit` (lápis, já usado em "Modificar" plano) e
  `check` (já usado em Allow) são candidatos prontos pra Editar/Salvar — sem precisar de forma SVG
  nova.

## Task 1: Trava por card (Editar/Salvar)

**Files:** `miniapp/web/screens_read.js`, `miniapp/web/app.css`

- [x] `lista()`: acrescenta um cabeçalho interno ao `.card` (`.card-head`) com um botão
  Editar/Salvar alinhado à direita. Card nasce travado (só aplica quando o card tem pelo menos um
  item `editable` — cards 100% somente-leitura não ganham o botão).
- [x] `attachEditor()`: cada controle criado (`chk`/`sel`/`range`/`num`/`chip`) recebe
  `.disabled = true` na criação e passa a ser DEVOLVIDO pela função (antes não devolvia nada);
  `lista()` coleta esses retornos num array `controles` pra alternar `disabled` de uma vez.
  Achado durante a implementação: `onDone` (chamado após CADA escrita) reconstrói `S.config`
  inteiro — sem guardar o estado de destravado em algum lugar que sobrevivesse a essa
  reconstrução, o card se travaria de novo depois do PRIMEIRO campo editado, antes do dono editar
  o segundo. Resolvido com `cardEditState` (objeto no escopo do módulo, chaveado por
  `'essentials'` ou `'<categoria>/<grupo>'`) — sobrevive ao reload completo, só reseta ao recarregar
  a página.
- [x] Clique em "Editar": `disabled = false` em todos os controles do card, botão vira "Salvar"
  (ícone `check`). Clique em "Salvar": `disabled = true` de novo, botão volta a "Editar" — nenhuma
  chamada de rede em nenhum dos dois cliques (cada campo já salvou sozinho ao mudar, se mudou).
- [x] CSS: `.card-head` (flex, `justify-content: flex-end`), `.edit-toggle` (`width: auto`, não o
  botão de 100% da regra global).
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (zero achados novos); suíte completa
  verde (1916 passed, 6 skipped).
- [x] Commit.

## Task 2: Toast reposicionado (topo, 5s, todos os toasts)

**Files:** `miniapp/web/app.js`, `miniapp/web/app.css`

- [x] `showToast()`: `_toastTimer = setTimeout(function () { no.hidden = true; }, 5000)` (era 2500).
- [x] CSS `#toast`: reposiciona pro topo (`top: max(56px, env(safe-area-inset-top) + 44px)`,
  remove `bottom`) — abaixo do cabeçalho (`#topbar`), altura exata calibrada no gate visual
  (Task 3). Aproveitado pra corrigir comentário desatualizado (ainda descrevia o desenho de faixa
  lateral rejeitado na própria Fase 10, nunca implementado de fato).
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos); suíte completa verde
  (1916 passed, 6 skipped).
- [x] Commit.

## Task 3: Gate manual da Fase 13 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-17-edicao-travada-e-toast.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split` — 5 rodadas nesta fase,
  v=13 a v=15, uma por achado investigado/corrigido).
- [x] Gate manual com o dono no Telegram real:
  1. Config: card nasce travado; Editar destrava; Salvar re-trava. — [x] confirmado
  2. Editar um campo enquanto destravado salva imediatamente. — [x] confirmado
  3. Toast aparece no TOPO, some em ~5s. — [x] confirmado
  4. Nenhuma regressão (Rodadas 1-2 inteiras). — [x] confirmado
  5. **Achados fora do checklist original, investigados e corrigidos no mesmo gate:** categoria
     de config (`<details>`) fechando sozinha ao editar campo dentro dela (diagnóstico inicial
     errado — hipótese de gesto Android — revertido; causa real: reload completo após cada
     escrita sempre recriava `<details>` fechado; corrigido com `categoryOpenState`, mesmo padrão
     de `cardEditState`) — [x] confirmado corrigido. Redesenho da barra de categoria (seta à
     direita, gira, conteúdo em caixa) — [x] confirmado. Controles travados cinza + camada de
     desfoque sobre o card (exceto botão) — [x] confirmado.
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260910-17-edicao-travada-e-toast.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 13 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-14-stepper-numerico.md` (Fase 14 — botões −/+ nos
controles numéricos, reaproveitando `steps_for()`).
