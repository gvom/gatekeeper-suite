# GATE-20261010-04 — "Sessão retomada" só quando o limite muda (Rodada 10, Fase 1)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 1.
**Sondagem:** [GATE-20261010-03](claude-code-GATE-20261010-03-sondagens-rodada-10.md), item 0.4.

## Pedido do dono

A notificação "execução retomada" deve sair só quando o limite muda de fato. Isso acontece em dois
casos: o limite reseta, ou o dono altera a config e libera mais uso. Hoje ela chega várias vezes
durante a execução.

## Causas (evidência em `governor.log` e `telemetry.jsonl`)

1. **Limite observado em ping-pong.**
   - Uma linha `You've hit your … limit` continua no fim do transcript por até 6h (`MAX_AGE_S`).
   - O watermark era um único uuid global. Cada sessão concorrente tem a própria cópia do registro,
     com outro uuid, então uma sessão re-pausava por cima da outra.
   - Pior: `reset_at()` resolvia "resets 9pm" a partir de **agora**. Depois das 21h a mensagem virava
     "amanhã às 21h" e continuava valendo como bloqueio atual.
   - Em 30/09 isso deu 14 `RESUME condition_cleared` entre 19:00 e 19:39, todos com o uso entre 73 e
     81%.
2. **Histerese assimétrica.** A pausa somava o custo em voo calculado pelo burn rate. A retomada
   somava 1% por chamada. Com o mesmo uso bruto, pausava em 99,6 e retomava em 84.
3. **Restart do monitor pausado.** Sem `_pause_started_at`, o dwell vale na hora: o monitor soltava
   no primeiro ciclo e notificava (09/10 20:43:13).
4. **Reset semanal sem data.** `resets Oct 13, 1pm` não casava `_RESET_TEXT` (o mês vem antes do
   dígito), e `reset_at()` devolvia `None`.

## O que mudou

| Arquivo | Mudança |
|---|---|
| `governor/limit_detector.py` | `_RESET_TEXT` aceita `Mon DD,`. `reset_at()` resolve a partir do timestamp do registro. Registro cujo reset já passou é ignorado. Watermark de tempo (`observed_limit_at`): registro não mais novo que o último tratado é a cópia de outra sessão. |
| `governor/state_store.py` | Campos `observed_limit_at` e `pause_ceiling`. `request_pause(..., pause_ceiling=)` grava o teto. `mark_running` limpa o teto. |
| `governor/decision.py` | `may_resume[_windows](..., inflight_cost=)`: a retomada usa o mesmo custo em voo da pausa. |
| `governor/monitor.py` | A pausa grava `threshold_for(pressure)`. A retomada **notifica só** com `reset_detected`, ou com teto atual > teto gravado (`ceiling_raised` no log), ou com erro na retomada. Os demais casos só ficam no log e na telemetria. O texto ganha o gatilho "teto de uso elevado na configuração". |

**Por que a config não é relida a cada ciclo.** A config do governor vem do ambiente do processo.
Mudar a config pela Mini App ou pelo chat chama `restart_daemon()`. O monitor novo lê o teto atual e
o compara com o `pause_ceiling` gravado no estado. Esse é o caminho real do "dono liberou mais
limite", e o teste cobre exatamente ele.

**Fora do código:** o `notifications.json` do dono tem `"pause": false`, que vence o env
`GATEKEEPER_NOTIFY_PAUSE=true`. Por isso o dono via retomadas sem ver as pausas. A config do dono não
foi alterada.

## Verificação

`tests/test_governor_resume_notify.py` tem 11 testes. Nove eram RED antes da mudança:

| Caso | Antes → depois |
|---|---|
| `condition_cleared` sem mudança de teto | notifica → não notifica |
| restart pausado sem mudança | notifica → não notifica |
| restart com teto maior (85 → 99) | — → notifica |
| reset real da janela | notifica → notifica (preservado) |
| replay de duas sessões com o mesmo limite | re-pausa → 0 pausas |
| registro com reset já vencido | re-pausa → ignora |
| `resets Oct 13, 1pm` | `None` → 13/10 13h |
| `may_resume` com custo em voo de 9,6 | retoma → segura |

Falhas que já existiam antes desta mudança:
- `governor/tests/test_pause_notices.py`: o falso `Notificador` não aceitava `reply_markup`. O monitor
  caía no fallback `notify(text)` e o evento virava `pause`. O falso foi corrigido e as 19 passam,
  com uma retomada por reset real.
- Outras falhas que **não** são desta área, conferidas com `git stash`:
  - `test_config_ui` (2);
  - `test_monitor::TestWatchdogDeInatividade` (2).
