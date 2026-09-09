# Fase 7 do redesign de UX da Mini App (Rodada 2) — identidade visual própria

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 7, Rodada 2)
**Fase anterior:** Fase 6 (`GATE-20260908-09`, fundação de layout), aprovada.

## Goal

Reverter a filosofia "funde ao Telegram" da Rodada 1 (Fase 3): a Mini App passa a ter uma paleta
fixa e própria, independente de `--tg-theme-*` e do claro/escuro do cliente Telegram — decisão do
dono confirmada em plan mode. As APIs `tg.*` (`close`, `showConfirm`, `HapticFeedback`, etc.)
continuam funcionais; só a casca visual (cores) deixa de herdar do cliente.

## Architecture

Estado atual (`miniapp/web/app.css:1-28`): todo token de cor (`--bg`, `--fg`, `--hint`, `--link`,
`--btn`, `--btn-fg`, `--card`, `--danger`) tem fallback estático mas valor primário
`var(--tg-theme-*, ...)`; `--success`/`--warning` já são fixos com uma variante escura ativada por
`[data-scheme="dark"]` (`app.css:25-28`), escrito em `boot()` (`app.js`) a partir de
`tg.colorScheme`.

**Paleta nova (fixa, uma variante só, sem alternância clara/escura):**
- `--bg: #0f1115` (fundo geral)
- `--card: #1a1d24` (superfície — cartões, botões neutros, esqueletos)
- `--border: #2a2e37` (nova — substitui os `rgba(127,127,127,.15/.25/.35)` espalhados pelo CSS)
- `--fg: #e8eaed` (texto principal)
- `--hint: #9aa0ac` (texto secundário/dica)
- `--link: #6d5ef8` (mesmo valor do acento de marca — ver abaixo)
- `--btn`/acento de marca: `#6d5ef8` (ações primárias, aba ativa)
- `--btn-fg: #ffffff`
- `--success: #3fb950` / `--warning: #d29922` (usa os valores que hoje já são a variante "escura"
  — a base inteira agora é escura, então esses tokens só perdem a duplicata clara, não mudam de
  valor)
- `--danger`: hoje deriva de `var(--tg-theme-destructive-text-color, #d32f2f)` — no fixo, vira
  literal `#f0483e` (vermelho ajustado pra contraste em fundo escuro; `#d32f2f` já é usado por
  `.err`, então o `danger` de decisão ganha um tom distinto do erro de rede, preservando a regra
  já documentada "erro de rede é deliberadamente diferente de bloqueio")

## Task 1: Tokens fixos em `app.css`

**Files:** `miniapp/web/app.css`

- [x] Substituir o bloco `:root` (linhas 1-24) pelos valores fixos acima — remove todo
  `var(--tg-theme-*, ...)`, remove o bloco `:root[data-scheme="dark"]` inteiro (linhas 25-28, não
  faz mais sentido sem alternância).
- [x] Nova variável `--border` adotada nos pontos que hoje usam `rgba(127,127,127,.15/.25/.35)`
  literal (`.row` borda, `#tabs .tab` borda, `.state-actions button` borda) — três tons derivados
  dela via `color-mix` NÃO é opção (CSP/compat simples) — usar `--border` direto pra todos os três
  (perde a gradação de 3 passos documentada no `DESIGN.md`, decisão consciente: paleta fixa nova
  não precisa herdar essa nuance, simplifica pra 1 tom de borda neutro).
- [x] Guardas de CSP verdes; `node -c app.js`; detector `impeccable` (só os 2 achados advisory já
  conhecidos/aceitos, badge 12px e back-link 14px — nenhum novo); suíte completa verde (1903
  passed, 6 skipped).
- [x] Commit.

## Task 2: Remover a lógica de `data-scheme` em `boot()`

**Files:** `miniapp/web/app.js`

- [x] Remover a linha `document.documentElement.setAttribute('data-scheme', tg.colorScheme ===
  'dark' ? 'dark' : 'light')` e o comentário que a acompanha (`boot()`) — paleta fixa não precisa
  mais saber o tema do cliente.
- [x] Guardas de CSP verdes; `node -c app.js`; suíte completa verde (1903 passed, 6 skipped).
- [x] Commit.

## Task 3: Atualizar `DESIGN.md` + `.impeccable/design.json`

**Files:** `DESIGN.md`, `.impeccable/design.json`

- [x] `DESIGN.md` frontmatter: novos valores de cor (fixos, sem `var(--tg-theme-*)`); Overview
  reescrito — novo Norte Criativo ("O Console Soberano", coerente com "app com identidade
  própria", não mais "Painel de Confiança fundido ao Telegram"); Colors/Elevation/Shapes
  atualizados pros novos tokens; a Regra da Cor Rara e a Regra do Botão de Estado Incolor
  continuam (ainda válidas — são sobre ONDE cor pesa, não sobre de onde a cor vem); Do's/Don'ts:
  remove o "Don't substituir `--tg-theme-*`" (não existe mais) e adiciona o oposto — não
  reintroduzir `var(--tg-theme-*, ...)`, paleta é fixa, não deve variar por tema.
- [x] `.impeccable/design.json`: `colorMeta` atualizado com os novos valores fixos (inclui novo
  papel `acento` pro azul-violeta de marca), `narrative` espelhando o novo Overview.
- [x] Suíte completa verde (1903 passed, 6 skipped — mudança é só documentação/tokens).
- [x] Commit.

## Task 4: Gate manual da Fase 7 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-10-identidade-visual.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify).
- [x] Gate manual com o dono no Telegram real:
  1. Abrir a Mini App com o Telegram em modo claro E em modo escuro (se possível trocar) — a
     aparência da Mini App NÃO muda (paleta fixa, independente do tema do cliente). — [x] confirmado
  2. Cores continuam legíveis/com bom contraste (fundo escuro, texto claro). — [x] confirmado
  3. Allow/Deny continuam com cor semântica distinta (verde/vermelho) da paleta nova. — [x] confirmado
  4. Nenhuma regressão nos fluxos já aprovados (Rodada 1 + Fase 6). — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260909-11-identidade-visual.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 7 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-08-navegacao-nativa.md`
(Fase 8 — bottom tab bar nativa, Home vira aba).
