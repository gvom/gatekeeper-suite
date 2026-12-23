# GATE-20261223-20 — Gatekeeper bloqueia o próprio registro de fases

**Estado:** implementado, pendente de gate. **Fase:** 1. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

O comando `suite_cli.py manifest phase … done` passou duas vezes e foi negado na terceira, por "risco de exfiltração".

## Causa

- **Provado:** negação em 02/12, sessão 29dc9028; o comando vinha encadeado com `cd` e `sed -i`.
- **Provado:** `.claude/gatekeeper-suite/` casa com `SENSITIVE_PATH_PATTERNS` (`:749`) mesmo só executando: tier `veto`, categoria `secrets`. Daí em diante o LLM decide, e o veredito varia. Entre 19 e 21/12 houve allow e deny para comandos quase iguais.
- **Hipótese:** com `cd` antes e caminho relativo, a regex não casa; `configure` e `disable` podem passar igual.

## Mudança

- `_is_safe_suite_cli(command, cwd)`, via AST: comando único, sem `;`, `&&`, `|`, redirecionamento, `$()`, variável ou prefixo de ambiente (aceita `2>&1`); `realpath` igual ao instalado; lista fechada: `status`, `doctor`, `decisions`, `explain`, `manifest list`, `manifest phase`, `governor status`, `broker status`, `miniapp status`, `policy show`.
- `manifest phase`: status válido, `--session` igual à do evento, `--evidence` no projeto e não sensível.
- Avaliar antes de `_floor_hard_stop` e após `[NATIVA]`. Encadeado: por segmento.
- A mensagem de retomada do `stop_verifier.py` passa a usar o caminho instalado.

## Testes

- Positivos: as duas formas de caminho, com e sem `2>&1`.
- Negativos: `configure`, `disable`, `policy set`, `governor off`, `secrets`, `manifest prune`, `&& curl`, script homônimo, symlink, `PYTHONPATH=`, `cd … && configure`, sessão alheia.

## Risco

Médio: allow determinístico. A lista não contém nenhuma mutação de regime.

## Aceite

- [ ] (gate) `manifest phase` nunca é negado por risco.

## Execução

- Baseline vermelha: incluída nas 24 falhas de `tests/test_classificador_r12.py`.
- Implementado: `guard_policy.is_safe_suite_command`, antes do piso. Aceita o CLI instalado, a própria sessão e leitura simples encadeada. O verificador passou a sugerir o caminho instalado.
- Commit: o mesmo do ticket 06.
- Gate ao vivo: pendente, após a Reinstalação 1.
