# GATE-20261104-01 — Pausa que "retoma e pausa de novo"

**Origem:** relato do dono. Com uma sessão pausada por longos períodos, de tempos em tempos ela
voltava a executar e pausava de novo logo em seguida.

## Causa 1 — pausa pelo card: a barreira soltava a ferramenta no teto

- A barreira (`governor_barrier.run`) segura a ferramenta enquanto a sessão está pausada pelo
  dono, mas só até `GOVERNOR_HOOK_WAIT_TIMEOUT_MS` (21.000s ≈ 5h50).
- O teto existe porque o Claude Code mata o hook em 21.600s, e a barreira está fora do
  `onFailure: block` (GATE-20261013-01).
- No teto ela fazia `return 0`: a ferramenta **rodava com a sessão ainda pausada**, e a chamada
  seguinte travava de novo.

**Evidência** (transcript desta sessão, pausada de 14/10 18:45 a 15/10 14:57 UTC):

| Chamada | Resultado | Espera |
|---|---|---|
| Bash às 18:46:20 | 00:38:06 | 5h52 |
| Write às 03:11:01 | 09:01:13 | 5h50 |
| Edit às 03:11:03 | 14:51:27 | 11h40 (2 × 5h50) |

**Correção (decisão do dono: parar o turno e continuar ao retomar):**
- No teto, se a sessão **segue pausada pelo dono**, a barreira grava `stoppedTurn` no arquivo de
  pausa e responde:
  - `permissionDecision: deny`;
  - `continue: false` e `stopReason`: "Sessao pausada pelo dono…".
- Resultado: o turno acaba e nada roda.
- A pausa global por limite continua soltando no teto.
- `sessions-resume`: se havia `stoppedTurn` e a sessão está viva e ociosa, posta "continue" no
  inbox assinado. O mod entrega por `$.prompt.submit`.
- A resposta traz `continued`, e a Mini App avisa "Sessão retomada e continuando de onde parou".
  Cache `?v=34`.

## Causa 2 — pausa automática: o custo das chamadas em andamento contava em dobro

Trecho do `governor.log` de 04/11:

| Hora | Evento | Uso efetivo | Uso real |
|---|---|---|---|
| 01:02 | PAUSE | 100 | 82 |
| 01:06 | RESUME | — | 83 |
| 01:16 | PAUSE | 100 | 89 |
| 01:20 | RESUME | — | 90 |
| 01:24 | PAUSE | 99 | 92 |
| 01:30 | RESUME | — | 94 |

- `inflight_cost` era `ritmo × idade` das chamadas em andamento. O que uma chamada já consumiu
  **já está no uso real**, então um subagente rodando havia 30 min somava dezenas de pontos
  repetidos.
- Quando o subagente terminava, o custo sumia, o governor retomava, e logo pausava de novo.

**Correção (decisão do dono: corrigir junto):**
- O custo das chamadas em andamento agora é o consumo **até a próxima leitura**:
  `max(count × piso, ritmo × intervalo de monitoramento)`.
- A idade da chamada não entra mais.
- Pausa e retomada continuam usando o mesmo número.

## Testes

| Teste | Antes | Depois |
|---|---|---|
| Sessão pausada no teto (`test_sessao_pausada_pelo_dono_no_teto_encerra_o_turno`) | libera, rc 0, sem saída | deny + `continue:false` + `stoppedTurn` |
| Pausa global no teto | libera | libera (preservado) |
| Retomar com `stoppedTurn` | nenhum "continue" | 1 entrada no inbox, `continued: true` |
| Retomar sem `stoppedTurn` | — | nenhuma entrada (preservado) |
| Sessão ocupada ao retomar | — | nenhuma entrada (não atropela o turno) |
| Uso real 82 com chamadas antigas (`test_call_age_is_not_counted_twice`) | PAUSE (efetivo 100) | sem pausa |
| Consumo até a próxima leitura | — | `ritmo × intervalo`, com o piso preservado |

O teste antigo `test_a_long_running_call_costs_more_than_the_flat_floor` codificava a contagem
dupla e foi substituído.

**Para valer:** reinstalar (governor, barreira, rotas e Mini App) e publicar `?v=34`.
