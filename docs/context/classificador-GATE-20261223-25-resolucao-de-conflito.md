# GATE-20261223-25 — Resolução de conflito bloqueada

**Estado:** aberto. **Fase:** 1. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Edição que removia 4 linhas duplicadas e marcadores de conflito em `classes.context.md` foi negada duas vezes, mesmo com o objetivo reafirmado.

## Causa

- Sessão 1e211373, 10/11. **O motivo literal não é recuperável:** transcript apagado e log rotacionado.
- **Hipótese forte, por casos iguais de 02/12:** `_FORBIDDEN_PATTERNS` (`:2533`) roda também em `.md`, e `system\s*\(` casa com prosa. A edição vira `suspicious`; o Smart Review recebe campos cortados em 1200 caracteres e nega por "conteúdo truncado".
- Reafirmar o objetivo não ajudava: o Smart Review não o recebe (ticket 06).

## Mudança

- `_is_conflict_resolution(old, new)`, após os testes de caminho: `new` é subsequência das linhas de `old`, sem marcadores.
- Padrões de código deixam de valer em `.md` do projeto, exceto `.claude/**`, `CLAUDE.md`, `AGENTS.md` e `SKILL.md`. Detecção de segredo continua.
- Enviar o diff, não os campos cortados.

## Testes

- Positivos: remover marcadores e duplicatas; `.md` com `System(`.
- Negativos: linha nova, ordem trocada, `.env`, `.git/hooks`, `.py` com `os.system(`, fora do projeto, `~/.claude/commands/x.md`.

## Risco

Escolher um lado pode perder conteúdo; é reversível pelo git.

## Aceite

- [ ] Remover marcadores e duplicatas passa.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
