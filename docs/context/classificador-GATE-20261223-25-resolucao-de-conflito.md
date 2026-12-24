# GATE-20261223-25 — Resolução de conflito bloqueada

**Estado:** implementado, pendente de gate. **Fase:** 1. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- [ ] (gate) Remover marcadores e duplicatas passa.

## Execução

- Baseline vermelha: incluída nas 24 falhas de `tests/test_classificador_r12.py`.
- Implementado: `_only_resolves_conflict` em Edit, MultiEdit e Write; padrões de código deixam de valer em `.md` comum do projeto, e continuam valendo em arquivos de instrução.
- Não provado: o motivo literal do bloqueio original em `classes.context.md`.
- Commit: o mesmo do ticket 06.
- Gate ao vivo: pendente, após a Reinstalação 1.
- Conferência final (`31ba099`): a análise recebe o diff da edição grande, até 4000 caracteres, com começo e fim do que entra e do que sai e o corte declarado; antes via só os primeiros 600 e 800. O conteúdo novo é mascarado antes do corte.
