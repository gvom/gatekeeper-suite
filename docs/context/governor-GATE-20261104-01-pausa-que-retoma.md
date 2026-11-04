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

## Gate ao vivo (2026-11-04, depois da reinstalação do dono)

**Instalação:**
- O código novo está na cópia instalada: `_stop_turn_paused_by_owner`, `ate_a_proxima_leitura`,
  `_continuar_sessao`, `stopped_turn`.
- O monitor reiniciou às 15:41 (build `d6a990c33878`).
- O GitHub Pages serve `app.js?v=34`.

**Barreira instalada, executada de verdade** num `CLAUDE_CONFIG_DIR` isolado, com teto de 3s (o
padrão é ~5h50), sem tocar no estado real:

| Cenário | Resultado |
|---|---|
| (a) sessão pausada até o teto | rc 0 em 6,1s; `permissionDecision: deny`; `continue: false`; `stoppedTurn: true` |
| (b) sessão não pausada | rc 0, sem saída, 0,7s (libera como antes) |
| (c) Retomar pela rota real | 200 `{ok: true, continued: true}`; 1 entrada no inbox com o texto `"continue"`; a sessão deixa de estar pausada |

A entrega do inbox pelo mod (`$.prompt.submit`) é a mesma do Play, já aprovada ao vivo na
Rodada 10.

**Governor:**
- Desde a reinstalação não houve PAUSE/RESUME. O uso é de 35% (5h) e 64% (semana), longe do limite.
- Replay das leituras de 01:02–01:30 com o **motor instalado**, ritmo de 1,5%/min e 2–3 chamadas
  em andamento:

  | Uso real | Antes (subagente de 30 min) | Agora | Pausa? |
  |---|---|---|---|
  | 82% | efetivo 100 | efetivo 84 | não |
  | 89% | efetivo 100 | efetivo 91 | não |
  | 92% | efetivo 100 | efetivo 95 | não |
  | 97% | — | efetivo 99 (teto de 5h = 99) | sim, como deve |

- A observação natural perto do limite de 5h fica para a próxima vez que o uso chegar lá. O que se
  espera é a ausência do par PAUSE/RESUME com uso real abaixo de ~95%.
