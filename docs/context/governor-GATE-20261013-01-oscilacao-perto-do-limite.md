# GATE-20261013-01 — Governor alternando pausa/retomada perto do limite semanal (investigação)

**Origem:** achado do gate ao vivo da Rodada 10 ([GATE-13](rodada10-GATE-20261010-13-gate-ao-vivo.md)).
**Estado:** corrigido (A–D, decisão do dono 2026-10-13); pendente de reinstalação para valer.

## Evidência (`~/.claude/governor/governor.log`, 11–12/10)

**1. O endpoint de uso devolve 429 o tempo todo.**
- `metrics unavailable (http 429, retry-after=0)` aparece 66 vezes em 12/10 e 482 no log inteiro,
  em rajadas de mais ou menos uma a cada 6 min.
- Quem consulta `/api/oauth/usage` (endpoint não documentado):
  - o monitor, a cada 30s, com cache de 15s;
  - o `gk status` (`gatekeeper.py:9986`);
  - o `suite_cli status --force` (`suite_cli.py:948`).
- O backoff (`backoff_seconds`) zera a cada leitura boa, então a cadência volta a 30s e o 429 volta.

**2. A oscilação: o "ponto cego" pausa e retoma no mesmo valor.** Sequência de 12/10, 03:30–04:00 UTC:

```
03:30:31 PAUSE  usage_threshold                 util(efetiva)=100
03:35:39 RESUME condition_cleared               util=94   (100 − histerese 5 = 95 → 94 solta)
03:39:23 429  → PAUSE metrics_unavailable_near_limit  ultima_leitura=95
03:41:49 RESUME condition_cleared               util=95   (95 ≤ 95 → solta)
03:43:54 429  → PAUSE metrics_unavailable_near_limit  ultima_leitura=95
03:48:08 RESUME …   (repete até 04:00)
```

- **Entrada** (`monitor.py:_metrics_failure`): **um único** 429 basta para pausar, se a última leitura
  estiver ≥ teto − histerese (≥ 95).
- **Saída** (`decision.may_resume`, motivo desconhecido cai na regra genérica):
  efetiva ≤ teto − histerese (≤ 95).
- O limiar de entrada e o de saída são o **mesmo número**, então não há histerese. Cada 429
  transitório gera um ciclo de pausa e retomada de ~4 min, e a sessão para de verdade a cada ciclo.

**3. Depois das 04:58 a pausa é legítima.** O uso semanal ficou em 98–100%: `PAUSE usage_threshold`
e depois `still paused util=98.0` até o reset de 13/10, 16:00 UTC. Não é oscilação: é o limite real
(`GOVERNOR_MAX_USAGE_SEVEN_DAY=100`).

**4. Conflito novo com a Rodada 10: barreira + `onFailure: block`.**
- O `governor_barrier.py` (PreToolUse `*`, timeout 21600s) **segura** a ferramenta durante a pausa
  e solta sozinho em `GOVERNOR_HOOK_WAIT_TIMEOUT_MS` (21.000s, `return 0`).
- Em 12/10 a chamada ficou presa até o Claude Code matar o hook. Com `onFailure: "block"` ela
  **falhou com bloqueio** (`timed out; blocking because onFailure is "block"`). Antes, a ferramenta
  rodava.
- A barreira é um hook de **espera**, não de decisão. Por isso o timeout dela não deveria virar
  bloqueio, do mesmo jeito que a pergunta e o plano.
- Causa provável do estouro: a margem de 10 min entre o teto interno (21.000s) e o timeout do hook
  (21.600s), somada a suspensão ou hibernação da máquina. No Windows, `time.monotonic` não anda
  durante o sono, e o relógio do Claude Code pode andar. Não foi reproduzido.

## Correções propostas

| # | Correção | Efeito |
|---|---|---|
| A | `metrics_unavailable_near_limit` só depois de cegueira **persistente**: N falhas seguidas ou X min sem leitura boa | Acaba a oscilação causada por 429 isolado |
| B | Backoff com decaimento: depois de um 429, a cadência volta ao normal aos poucos, em vez de zerar na primeira leitura boa; e um cache em arquivo compartilhado pelo `gk status` e pela CLI | Menos 429 na origem |
| C | Fonte oficial do uso: o mod `gatekeeper-session` grava `$.session.usage().rateLimits` (evento `session.measure`) num arquivo, e o monitor lê esse arquivo antes do endpoint OAuth | Elimina o endpoint não documentado quando há sessão aberta |
| D | Tirar o `governor_barrier.py` do `onFailure: block` | Timeout de espera volta a liberar, como antes |

## Implementado (decisão do dono: A, B, C e D)

| # | O que mudou | Teste (antes → depois) |
|---|---|---|
| D | `ON_FAILURE_SKIP_SCRIPTS = ("plan_gate", "governor_barrier")` em `managed_settings.py`: a barreira não recebe `onFailure: block` | `BarreiraTests`: com block → sem block |
| A | `Monitor.blind_pause_after_s()` = max(90s, 3 ciclos). `metrics_unavailable_near_limit` só pausa depois desse tempo sem leitura boa | `test_one_isolated_429_near_the_ceiling_does_not_pause`: pausava → não pausa. A cegueira persistente continua pausando. |
| B | Memória do 429: por 10 min depois de uma recusa (`RATE_LIMIT_MEMORY_S`), a cadência fica em 2× a base. O `gk status` usa `_governor_usage_snapshot()`, o estado do monitor com menos de 2 min, e só chama o endpoint se a leitura estiver velha. | `RateLimitMemoryTests`; `tests/test_gk_status_governor_cache.py` (3) |
| C | O mod grava `rateLimits` em `<config>/gatekeeper-suite/usage/mod.json` no `session.measure`. `UsageMetricsProvider.fetch_usage` lê esse arquivo antes do endpoint (≤120s). `usage/` entra no `guard_state`, porque um uso forjado por baixo burlaria o governor. O instalador cria a pasta. | `tests/test_governor_mod_usage.py` (4, com o contrato JS↔Python); node +1; guard_state +1 |

**Suítes:**
- `gatekeeper/test_gatekeeper.py`: 868 OK.
- `npm test`: 28 passed.
- `governor/tests`: as mesmas 4 falhas de antes (`test_config_ui` ×2, `TestWatchdogDeInatividade` ×2), nenhuma nova.

**Para valer:** reinstalar (`install.py … --security-mode hardened`, como admin). Isso atualiza o
governor, o fragmento sem block na barreira e o mod. Nas sessões abertas, rodar `/reload-plugins`.
