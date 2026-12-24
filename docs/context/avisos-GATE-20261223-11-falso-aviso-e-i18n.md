# GATE-20261223-11 — Aviso falso "needs your permission" e i18n

**Estado:** implementado; correção de 24/12 pendente de gate. **Fase:** 3. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

No autônomo chega "o terminal está esperando você - Claude needs your permission" sem haver nada a decidir, com texto misturado. Corrigir também os demais textos fora do i18n.

## Causa

- **Provado:** `_notify_terminal_waiting` (`:8674`) só olha pedido pendente no Telegram. O aviso sai ~7 s após o `PermissionRequest`. Em 22/12: pedido 16:10:49, aviso 16:10:56, allow autônomo 16:10:58.
- **Provado:** `{mensagem}` recebe o texto cru do Claude Code (`:8689`, `i18n.py:342`).
- Avisos reais a preservar: `ExitPlanMode` em 21/12 00:08 e 22/12 15:23.

## Mudança

- Registro por sessão (`inflight`/`resolved`) gravado no `PermissionRequest`. Cala com pedido em curso e PID vivo, ou resolvido há menos de 15 s. Avisa em `ask`, plano parado, registro ausente ou hook morto.
- Chave i18n por `notification_type`.
- Migrar: `governor/monitor.py`, `governor/recovery.py`, `plan_gate.py`, `plan_review/{manual,mutation,engine,autonomy}.py`, `suite_core/{completion_check,remote_health,health,session_status,async_watch,content_analysis}.py`, `suite_core/miniapp/{tunnel,api_process,plan_reader}.py`, `broker_process.py`, motivos em `gatekeeper.py`, `screens_read.js:152`, `register.mjs`.
- `suite_cli.py` segue em inglês; sai só o português misturado.

## Testes

- Os três casos reais; hook morto avisa; duas sessões não se calam entre si.
- AST em Python e varredura em JS falham com literal novo.

## Risco

Calar um aviso real. Por isso não se suprime só por ser autônomo.

## Aceite

- [ ] Autônomo resolvido não avisa; teste de literais passa em Python e JS.

## Execução

- Parte 1 (aviso falso): commit `a4a2ac5`.
- Parte 2: textos visíveis ao dono passam por `tr(pt, en)`, pelos catálogos de `i18n.py` ou pelo dicionário da tela. O mod lê `GATEKEEPER_UI_LANGUAGE`.
- Trava: `tests/test_i18n_literais_r12.py`, com teto por arquivo; arquivo fora da lista tem teto zero.
- Continuam em português, de propósito: prompts e textos lidos pelo modelo, log, telemetria e motivos de infraestrutura comparados por texto.
- Os textos de ajuda e as descrições das configurações ganharam acentuação.
- Gate ao vivo: pendente.
- Gate ao vivo, 24/12: aviso falso às 01:39, logo depois de a pergunta ser respondida no terminal. O hook fechava a chamada como "sobrou para o dono". Agora a resposta no terminal conta como resolvida. O aviso das 02:24, na volta da hibernação, era verdadeiro: a pergunta seguia aberta no terminal.
