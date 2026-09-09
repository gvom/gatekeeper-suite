# Fase 8 do redesign de UX da Mini App (Rodada 2) — navegação nativa

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 8, Rodada 2)
**Fase anterior:** Fase 7 (`GATE-20260909-11`, identidade visual própria), aprovada.

## Goal

Substitui a barra de abas atual (topo, texto puro, `#tabs { display:flex; gap:8px; padding:0 16px
8px }`) por uma barra inferior fixa com ícone + rótulo, no padrão de navegação de app nativo
mobile — decisão do dono confirmada em plan mode (Rodada 2). `Home` (`app.js:538`, já em
`NAV_SCREENS` desde a Fase 1 mas ausente de `TABS`) vira uma aba de verdade, acessível a qualquer
momento a partir de Status/Config.

## Architecture (estado atual confirmado por leitura direta)

- `NAV_SCREENS = ['home', 'status', 'config']` (`app.js:538`) — já inclui `home`.
- `TABS = ['status', 'config']` (`app.js:539`) — `home` fica de fora; é por isso que não existe
  caminho de volta pra Home a partir de Status/Config (achado da revisão da Rodada 1).
- `renderTabs()` (`app.js:542-559`): itera `TABS`, cria um `<button class="tab">` só com
  `textContent` (sem ícone), marca `tab-active` no nome igual a `activeScreen`.
- `#tabs` (`index.html:16`) fica entre `<header id="topbar">` e `<main id="screen">`, escondido
  (`hidden`) quando a tela ativa não está em `NAV_SCREENS` (telas contextuais `plan`/`question`/
  `permission`).
- CSS (`app.css:42-45`): `#tabs` em fluxo normal de documento, no topo; `.tab`/`.tab-active` sem
  ícone, só cor de fundo/texto.
- `ICON_SHAPES` (`app.js:84-110`) não tem forma de "casa" — precisa de uma nova entrada `home`
  (primitivas simples, mesmo padrão das demais: linha/polígono, sem `path` bezier à mão exceto
  onde já existe precedente de arco simples).
- `iconLabel(tag, name, texto)` (`app.js:119-124`) já é a função certa pra "ícone + texto" — usada
  em botões (`<button>`) e cabeçalhos (`<h1>`/`<h2>`); `renderTabs` precisa passar a usá-la em vez
  de só `textContent`.
- `#foot`/telas contextuais escondem `#tabs` (`nav.hidden = true` quando `activeScreen` não é de
  navegação) — nenhuma sobreposição entre a barra inferior nova e o rodapé de fallback (nunca
  aparecem ao mesmo tempo).

## Task 1: `TABS` inclui `home`; ícone novo; `renderTabs` usa ícone + rótulo

**Files:** `miniapp/web/app.js`

- [x] `TABS = ['home', 'status', 'config']`.
- [x] Nova entrada em `ICON_SHAPES`: `home` — casa simples (triângulo do telhado + retângulo da
  base, primitivas `polyline`/`rect`, mesmo estilo traçado das demais).
- [x] `renderTabs()`: cada botão passa a usar `iconLabel('button', <ícone-da-aba>, L[name])` em vez
  de só `btn.textContent = L[name] || name` — mapa de ícone por aba (`TAB_ICONS`): `home`→`home`,
  `status`→`shield` (reaproveita o ícone já usado no título de `permission`, mesma raiz semântica
  de "estado protegido"; sempre acompanhado do rótulo, sem ambiguidade), `config`→`edit`
  (reaproveita o ícone já usado em "Modificar" plano; configurar é editar).
- [x] Guardas de CSP verdes (ícone via `createElementNS`, já é o padrão — nenhuma string HTML
  nova); `node -c app.js`; detector `impeccable` (zero achados novos); suíte completa verde
  (1903 passed, 6 skipped).
- [x] Commit.

## Task 2: `#tabs` vira barra inferior fixa

**Files:** `miniapp/web/app.css`

- [x] `#tabs` ganha `position: fixed; left: 0; right: 0; bottom: 0; background: var(--card);
  border-top: 1px solid var(--border); padding: 8px 16px max(8px, env(safe-area-inset-bottom));
  z-index: 10;` — mantém a posição no DOM (`index.html` não muda), só a CSS reposiciona (opção já
  prevista no plano estratégico).
- [x] `#tabs .tab` ganha layout de coluna (ícone em cima, rótulo embaixo) — `display:flex;
  flex-direction:column; align-items:center; gap:2px; font-size:var(--font-sm);` — troca do
  layout de botão de texto único para o padrão "ícone em cima, rótulo pequeno embaixo" de tab bar
  nativa; aba ativa passa a se destacar por cor (`--btn`) em vez de fundo/borda sólidos (não faz
  mais sentido "caixa" quando o layout é ícone+rótulo empilhado).
- [x] `#screen` ganha `padding-bottom: calc(64px + env(safe-area-inset-bottom))` — estimativa de
  altura da barra nova (ícone+gap+rótulo+padding+borda ≈ 51px, arredondado com folga pra 64px);
  confirmado sem sobreposição no gate visual (Task 3).
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos, só os 2 advisory já
  conhecidos); suíte completa verde (1903 passed, 6 skipped).
- [x] Commit.

## Task 3: Gate manual da Fase 8 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-12-navegacao-nativa.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify — dono publica manualmente, mesmo fluxo da
  Fase 7).
- [x] Gate manual com o dono no Telegram real:
  1. Barra inferior fixa visível em Home/Status/Config, com ícone + rótulo (não mais texto puro no
     topo). — [x] confirmado
  2. A partir de Status OU Config, tocar a aba Home navega pra Home — caminho de volta que não
     existia antes desta fase. — [x] confirmado
  3. Aba ativa fica visualmente destacada (cor de acento da paleta da Fase 7). — [x] confirmado
  4. Nenhum conteúdo de tela fica escondido atrás da barra fixa ao rolar até o fim. — [x] confirmado
  5. Nenhuma regressão nos fluxos já aprovados (Rodada 1 + Fases 6-7). — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260909-12-navegacao-nativa.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 8 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-09-componentes-nativos.md`
(Fase 9 — switch/select/range/number/dialog em `config`).
