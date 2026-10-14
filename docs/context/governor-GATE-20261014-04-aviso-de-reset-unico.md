# GATE-20261014-04 — Aviso de reset/recuperação uma vez só (Rodada 11, Fase 3)

## Sintoma

Quando o reset de limite era detectado, o Telegram recebia várias mensagens iguais.

## Causa (`~/.claude/governor/governor.log`)

O que repetia não era o "▶ execução retomada", e sim o **aviso de recuperação**: "the usage limit
reset, but a paused call could not be resumed automatically… `claude --resume <sid>`".

- A barreira (`governor_barrier.py`) criava **um registro por chamada presa**. Uma sessão parada
  por horas juntava dezenas de registros.
- `monitor.py` chamava `recovery.check_and_notify(True)` em **toda** retomada, inclusive em
  `condition_cleared`, que não é reset.
- `recovery.check_and_notify` mandava **uma mensagem por registro** `abandoned`, com
  `critical=True`.
- O reset de 13/10 às 16:00:18 gerou 12 mensagens, todas `claude --resume e9380c74…`. Os disparos
  de 07/10 e 06/10 geraram 5 e 8. O diretório `recovery/` acumulava 602 arquivos.
- O `ResetDetector` só guarda a amostra anterior em memória. Por isso, um reset que acontecia com o
  monitor parado ou a máquina dormindo virava `condition_cleared`, sem o aviso de reset.

## Correção

- `recovery.check_and_notify` agrupa por `sessionId` e manda **uma** mensagem com um comando por
  sessão (`build_grouped_notice`). Todos os registros são fechados, e a pasta passa por
  `journal.prune()`, que mantém 100 registros terminais.
- `monitor.py` passa a chamar `check_and_notify(reset_detected)`: retomada sem reset não manda
  aviso de recuperação.
- `governor_barrier._reuse_recovery` reaproveita o registro `waiting` ou `abandoned` da mesma sessão
  em vez de criar outro.
- `Monitor._reset_previsto_passou` trata como reset a condição limpa cujo `expected_reset_at`
  gravado na pausa já passou. Isso cobre o caso do monitor reiniciado ou da máquina que dormiu.

## Testes (antes → depois)

| Caso | Antes | Depois |
|---|---|---|
| 12 registros da sessão A + 1 da B (`test_doze_registros…`) | 13 mensagens | 1 mensagem, cada sessão uma vez |
| 5 chamadas presas na mesma sessão (`test_barreira_reaproveita…`) | 5 registros | 1 registro |
| Retomada por condição limpa, sem reset | aviso de recuperação enviado | nenhum |
| Reset previsto já passado, monitor reiniciado | `condition_cleared`, sem "retomada" | reset reconhecido: 1 retomada e 1 recuperação |

**Suíte `governor/tests`:** 358 passed. As 4 falhas são as mesmas de antes:
- `test_config_ui` ×2;
- `TestWatchdogDeInatividade` ×2.

`tests/test_governor_hardening.py` está verde.
