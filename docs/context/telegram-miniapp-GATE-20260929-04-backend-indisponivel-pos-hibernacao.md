# GATE-20260929-04 — "Backend indisponível" depois de hibernação / uso longo

**Sintoma relatado:** depois de dias com terminais abertos e hibernações, a Mini App abre e
mostra "Backend indisponível — responda pelo chat.".

## Diagnóstico

Medido ao vivo em 2026-09-29, 13:4x:

| Verificação | Resultado |
|---|---|
| `suite_cli.py miniapp status` | API pid 275252 viva, health **OK**, URL `counseling-application-html-cottage.trycloudflare.com` |
| `GET http://127.0.0.1:47831/v1/miniapp/health` | 200 |
| `GET https://counseling-…trycloudflare.com/v1/miniapp/health` | **000** — `Could not resolve host` |
| `nslookup` do hostname | **Non-existent domain** |
| `cloudflared.exe` | 1 processo, pid 276044, **vivo** (subido em 2026-09-23 16:25) |
| `miniapp.log` | nenhuma linha de 2026-09-23 21:33 até a correção |
| `governor.log` `[MINIAPP]` | última linha em 2026-09-23 19:36, "tunel: running — cloudflared vivo" |
| Eventos de energia (System, Id 42/107/1) | suspensão/retomada todo dia de 25/09 a 29/09 |

**Causa raiz:** o quick tunnel da Cloudflare (`*.trycloudflare.com`) perdeu o hostname depois das
suspensões, mas o processo `cloudflared` continuou vivo. O único critério de saúde do túnel em
`ensure_tunnel()` era "pid vivo". Por isso, a cada ciclo o daemon respondia `running`, nunca
recriava o túnel e continuava publicando a URL morta. Como `governor/monitor.py` só loga quando o
resultado muda, também não ficava rastro. E o `miniapp status` só testava o health **local**, que
estava OK.

**Achado secundário (no próprio gate):** a URL do quick tunnel era capturada por uma thread que lia
o stdout do cloudflared por pipe, dentro do processo que subiu o túnel. Recriado a partir de um
processo de vida curta, o túnel ficou 11 min vivo **sem URL gravada**, porque a thread morreu com o
processo. A linha "url publica anunciada" de 2026-09-23 só apareceu no `miniapp.log` quando o pipe
fechou, porque estava presa no buffer da thread do monitor antigo.

Hipóteses descartadas:
- API com socket morto: o health local deu 200.
- Processo adotado com código velho: o `/dashboard` respondeu 200 depois da troca do túnel.
- Vários daemons: havia 1 cloudflared e 1 API.
- Relógio/initData: o GET autenticado passa com `auth_date` atual.

## Correção

`suite_core/miniapp/tunnel.py`:
- `ensure_tunnel()` sonda a URL pública de verdade (`probe_public`: GET em `/v1/miniapp/health`
  pela URL `trycloudflare`), no máximo uma vez a cada `PROBE_INTERVAL_S` = 60s. O estado da sonda
  fica em `miniapp-tunnel.json` (`probe_ts`, `probe_fails`).
- O túnel é recriado depois de `PROBE_FAILS_TO_RESTART` = 2 falhas seguidas, ou já na primeira
  falha quando o relógio de parede saltou mais de `SUSPEND_GAP_S` = 300s desde a última sonda (a
  máquina dormiu). A recriação encerra o pid, limpa a URL e sobe outro túnel pelo caminho normal,
  sob a mesma lease. O código de retorno é `respawned`.
- O túnel também é recriado quando o processo está vivo mas não anuncia URL há mais de
  `URL_ANNOUNCE_GRACE_S` = 120s.
- Com hostname fixo (`GATEKEEPER_MINIAPP_API_URL`, named tunnel), nada é sondado.
- `start_cloudflared()` passa a usar `--logfile <suite>/cloudflared.log`, truncado a cada partida,
  com stdout em DEVNULL. `discover_url()` lê a URL desse arquivo, e `public_url()` o consulta quando
  `miniapp-tunnel.json` está sem URL. Isso deixa de depender de quem subiu o túnel, e os erros do
  cloudflared ficam gravados.
- O daemon já reregistrava o Menu Button quando `public_url()` muda (`governor/monitor.py`). Com a
  URL nova gravada, o botão passa a apontar para ela sem mudança no front.

`suite_cli.py miniapp status` ganha a linha `publico:`, que sonda a URL pública.

## Verificação

- `tests/test_miniapp_tunnel.py` (15 testes, incluindo os novos de `TunelZumbiTests`) e
  `tests/test_cli_miniapp.py` passam. As suítes `-k "miniapp or tunnel or deeplink or governor"`
  deram 332 passed.
- Ao vivo, com o código do repo contra o túnel zumbi real:
  - 1ª chamada: `running` (falha 1);
  - 61s depois: `respawned — url publica nao responde (2 sondas seguidas)`;
  - o túnel recriado ficou sem URL (achado secundário acima); depois da mudança para `--logfile`,
    `respawned — cloudflared vivo ha 674s sem anunciar URL`, e a URL nova
    `preferred-born-program-ready.trycloudflare.com` foi descoberta pelo log;
  - `probe_public` True; GET autenticado em `/v1/miniapp/dashboard` pela URL pública → 200;
  - `getChatMenuButton` aponta para a URL nova, reregistrada pelo daemon.

## Limitações e pendências

- **A proteção só vale para o daemon depois da reinstalação** (`install.py`, Fase 7 da Rodada 7).
  O monitor em execução roda a cópia instalada, que ainda só confere "pid vivo".
- Botões `web_app` enviados em mensagens antigas carregam a URL antiga no fragmento (`#api=`) e
  continuam mostrando "Backend indisponível". Menu Button e mensagens novas usam a URL atual. A
  solução definitiva para isso é um hostname fixo (named tunnel + `GATEKEEPER_MINIAPP_API_URL`).
- Entre a retomada e o próximo ciclo do daemon, mais a subida do túnel novo, a Mini App fica
  indisponível por até ~1-2 min.
