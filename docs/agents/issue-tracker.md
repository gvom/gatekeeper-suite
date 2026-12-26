# Issue tracker: `docs/context/`

Issues and specs for this repo live as markdown files in `docs/context/`, written in Portuguese. Do not create GitHub issues unless the owner asks: the repository is public.

## Conventions

- **One file per ticket**: `docs/context/<feature>-GATE-<YYYYMMDD>-<seq>-<descricao>.md`. `<seq>` has two digits and restarts each date; take the next number not yet used for that date.
- **Spec with several tickets**: a parent file with `<seq>` `00`, named `<feature>-GATE-<YYYYMMDD>-00-plano-e-tickets.md`, listing its tickets. Children use the parent's date.
- **Title**: `# GATE-<YYYYMMDD>-<seq> — <título>`.
- **Header line**, right below the title: `**Estado:** <estado>. **Fase:** <n>. **Pai:** [GATE-…-00](<arquivo>).` Omit `Fase` and `Pai` when there is no parent.
- **Sections**: `Pedido`, `Causa`, `Mudança`, `Testes`, `Risco`, `Aceite` (checkboxes; prefix with `(gate)` what only a live test can prove), `Execução`. Leave out the ones that do not apply.
- **Index**: every new ticket gets a row in `docs/context/INDEX.md` (`Gap | Área | Estado | Registro`). Update that row when the state changes.
- **State**: work not proven live is `implementado, pendente de gate`, never approved.
- **Triage**: a separate `**Triagem:**` line below the header line (see `triage-labels.md`). It does not replace `Estado`.
- **Comments**: append under `## Comentários` at the end of the file, each with its date.
- **Close**: set the final `Estado` with its date, in the ticket and in the index.

Older tickets do not all follow this format. Leave them as they are.

## When a skill says "publish to the issue tracker"

Create the ticket file in `docs/context/` and its row in `INDEX.md`.

## When a skill says "fetch the relevant ticket"

Read the file at the given path. Given only an ID such as `GATE-20261223-06`, match `docs/context/*-GATE-20261223-06-*.md`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is the parent file, with one **child** file per ticket.

- **Map**: the `-00-` parent file (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: a ticket file whose `Pai` is the map, with the question in the body. A `**Tipo:**` line records the ticket type (`research`/`prototype`/`grilling`/`task`).
- **Blocking**: a `**Bloqueado por:** GATE-…, GATE-…` line below the header line. A ticket is unblocked when every ticket it lists is `resolvido`.
- **Frontier**: the map's children that are open, unblocked and not `em andamento`; lowest `<seq>` first.
- **Claim**: set `**Estado:** em andamento` and save before any work.
- **Resolve**: append the answer under `## Resposta`, set `**Estado:** resolvido`, then add a pointer (gist + link) to the map's Decisions-so-far.
