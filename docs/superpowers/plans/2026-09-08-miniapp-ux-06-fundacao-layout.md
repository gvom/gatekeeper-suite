# Fase 6 do redesign de UX da Mini App (Rodada 2) — fundação: corrigir overflow de layout

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 6, Rodada 2)
**Rodada 1 (histórico, concluída):** Fases 1-5, gates `GATE-20260906-04`, `GATE-20260907-05/06`,
`GATE-20260908-07/08`.

## Goal

Corrigir o bug de overflow real na tela `config`: componentes ultrapassam a borda do `.card`.
Bug-fix isolado, CSS-only, sem mudança de comportamento — pré-requisito pras Fases 7-12 (não faz
sentido reestilizar/trocar componentes que hoje já transbordam).

## Architecture (causa raiz confirmada por investigação prévia)

- `.row` (`app.css`) é `display:flex; justify-content:space-between; gap:12px` sem `flex-wrap` —
  default `nowrap`.
- `.k`/`.v` sem `min-width:0`/`flex-basis`/`overflow-wrap` — um flex item sem `min-width:0` recusa
  encolher abaixo do conteúdo intrínseco.
- Regra global `button { width:100% }` se aplica a QUALQUER botão dentro de `.row` — o toggle
  booleano (1 botão) e o enum (N botões, um por escolha) são todos irmãos de `.k`/`.v` no MESMO
  flex row sem wrap.
- `.card` sem `overflow:hidden` — nada clipa o transbordamento visível.

## Task 1: `.row` quebra de linha + `.k`/`.v` encolhem corretamente

**Files:** `miniapp/web/app.css`

- [x] `.row { flex-wrap: wrap; }`.
- [x] `.k { min-width: 0; overflow-wrap: break-word; flex: 1 1 160px; }` (quebra de linha da
  chave antes de espremer o valor pra ilegibilidade).
- [x] `.v { flex: 0 1 auto; min-width: 0; }` (já tinha `word-break`, ganhou `min-width:0` pra
  realmente poder encolher num flex row).
- [x] `.card { overflow: hidden; }` como rede de segurança contra qualquer transbordamento
  residual.
- [x] Guardas de CSP verdes; `node -c app.js`/`screens_read.js`.

## Task 2: Botões dentro de `.row` não usam mais `width:100%` da regra global

**Files:** `miniapp/web/app.css`, `miniapp/web/screens_read.js`

- [x] Nova classe `.row-control { width: auto; flex: 1 1 100%; }` (cai pra linha própria quando o
  row quebra, sem forçar 100% da largura do row inteiro enquanto compartilha linha com `.k`/`.v`).
- [x] `attachEditor()` (bool e enum branches) aplica `.row-control` em cada botão criado, ADEMAIS
  da classe de cor semântica já existente (`btn-success`/`btn-danger` no bool; enum ganhou a
  classe nova onde antes não tinha nenhuma).
- [x] Guarda visual a confirmar no gate manual (Task 3) — sem teste automatizado de layout/pixel,
  mesma limitação já aceita em fases anteriores pra CSS puro.
- [x] Detector `impeccable`: só os 2 achados advisory já conhecidos/aceitos (badge 12px,
  back-link 14px), nenhum novo. Suíte completa verde (1903 passed, 6 skipped).
- [x] Commit:
```bash
git add miniapp/web/app.css miniapp/web/screens_read.js docs/superpowers/plans/2026-09-08-miniapp-ux-06-fundacao-layout.md
git commit -m "fix: corrige overflow de layout na tela config da Mini App"
```

## Task 3: Gate manual da Fase 6 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-09-fundacao-layout.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` atualizado (Netlify).
- [x] Gate manual com o dono no Telegram real:
  1. Abrir Config: nenhum botão/controle ultrapassa a borda do card. — [x] confirmado
  2. Chave com nome longo: quebra de linha em vez de espremer o valor pra fora. — [x] confirmado
  3. Nenhuma regressão nos fluxos já aprovados. — [x] confirmado
- [x] Registrado: `docs/context/telegram-miniapp-GATE-20260908-09-fundacao-layout.md`;
  `docs/context/INDEX.md` atualizado.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 6 fechada: escrever `docs/superpowers/plans/2026-09-0X-miniapp-ux-07-identidade-visual.md`
(Fase 7 — paleta fixa independente do Telegram, atualização de `DESIGN.md`).
