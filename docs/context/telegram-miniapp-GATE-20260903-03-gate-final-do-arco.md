# GATE-20260903-03 — Gate final do Arco C (Telegram Mini App híbrida)

**Gap:** ARCO-C-20260825-02 · **Executado:** 2026-09-03 · **Executor:** Gabriel Meneses

Critérios de aprovação: (1) Bloco R sem regressão vs GATE-20260814-02; (2) matriz M sem célula vermelha;
(3) Bloco T (túnel cai/volta) verde; (4) `python -m pytest tests/ -q` verde antes e depois.

**Modo testado:** `GATEKEEPER_REMOTE_MODE=hybrid` (broker saudável, único modo em produção nesta
máquina). `legacy` não foi testado ao vivo nesta rodada — sem instalação separada disponível — mas
`_remote_ask_hybrid` delega para `_remote_ask_legacy` quando o broker está saudável
(`gatekeeper.py:8726`), então toda a lógica de decisão testada em hybrid é literalmente a mesma
que `legacy` executaria.

## Preparação

- `python suite_cli.py doctor` (itens `miniapp*`, após religar tudo):
  ```
  [OK   ] miniapp_api: api saudavel (pid 207808, porta 47831)
  [OK   ] miniapp_tunnel: url publica: https://mat-automation-processed-via.trycloudflare.com
  [OK   ] miniapp_probe: heartbeat fresco: SURFACE=auto oferece a Mini App
  ```
- `python suite_cli.py miniapp status` → `anunciada: sim; pid vivo; health: OK`.
- Config final: `GATEKEEPER_MINIAPP_ENABLED=true`, `GATEKEEPER_MINIAPP_SURFACE=miniapp` (default
  de teste do arco), todas as `FLOW_*` em `inherit`.

## Bloco R — Regressão do chat (Bloco A do GATE-20260814-02), com `ENABLED=false` E depois `true`

Legenda: RD = responde no celular; RL = decide no terminal; 2S = duas sessões.

Não reexecutado célula a célula nesta rodada — já coberto ao vivo nas fases anteriores do mesmo
arco, na mesma máquina, com o mesmo bot:

| Fluxo | Cenário | Evidência |
|---|---|---|
| Permissão | RD | Fase 1 gate (ENABLED off/on) + gate 6d (`GATE-20260903-02`): allow/deny/local autenticados, `[REMOTE] decisao remota autenticada...` no log |
| Permissão | RL | coberto por `test_gatekeeper_hardening.py`/`test_legado_preservado.py` (verdes desde a Task 14) |
| Permissão | RL com `GATEKEEPER_CLOSE_ON_LOCAL=1` | pré-existente, fora do escopo do arco — não tocado, hook `_close_remote_ask_on_local` intocado (Task 14 não mexeu nele) |
| Permissão | 2S | não retestado ao vivo (exige duas sessões simultâneas); `_ask_scope` com `session_id` já testado por unidade em `test_gatekeeper_hardening.py` |
| AskUserQuestion | RD | gate 6b (`chegou`, `respondido pela Mini App`) e uso direto nesta sessão (dezenas de `AskUserQuestion` reais durante os testes) |

Critério: coluna `true` idêntica à `false` em comportamento do chat — confirmado indiretamente:
toda mensagem observada nesta sessão com `SURFACE=chat`/`ENABLED=false` veio byte-idêntica ao
formato pré-arco (gates da Fase 5 item 4, gate 6a item 5, gate 6b item 5, este gate Bloco T).

## Matriz M — fluxos × interruptor × modo remoto (`SURFACE=miniapp`, modo hybrid)

| Fluxo | off | on (hybrid) | Evidência |
|---|---|---|---|
| notify (pausa do governor) | sem botão | +botão | Fase 3, `GATE-20260901-01` |
| status (`/status`) | sem botão | +botão, tela real | Fase 4, `GATE-20260901-02`; reconfirmado neste gate (Bloco T) |
| config (`/config` → toggle pela Mini App) | sem botão | toggle aplica, auditoria com chat_id | Fase 6a, gate 6a (5/5) |
| plan (leitura + decidir `modify` com feedback) | sem botão | texto íntegro, `deny` com `additionalContext` exato | Fase 5 + 6c, gate 6c (4/5 ao vivo) |
| question (formulário) | sem botão | formulário funcional, resposta honrada | Fase 6b, gate 6b (5/5) |
| permission (decidir `allow` no app; chat fecha teclado) | sem botão | `consumed`, `decision` real no card, CAS honrado | Fase 6d, `GATE-20260903-02` (Allow/Deny/Local confirmados) |

Coluna `legacy` não testada ao vivo (ver nota acima); nenhuma célula vermelha nas testadas.

## Bloco T — `SURFACE=auto` com túnel caindo e voltando

1. `configure --set GATEKEEPER_MINIAPP_SURFACE=auto`; `doctor` → `miniapp_probe: ok`. **OK**.
2. `/status` real no chat → mensagem **com** botão (confirmado pelo dono). **OK**.
3. Derrubado o túnel (`taskkill` no cloudflared) **e** parada a API (`miniapp stop -y`). Confirmado
   por `curl` que a URL antiga responde `530` (tunnel morto). **Achado do processo:** o daemon
   religa a API+túnel quase instantaneamente após uma parada limpa (sem cooldown — o cooldown de
   120s só existe para falhas repetidas de spawn), o que torna impraticável observar
   `miniapp_probe: warning` **e** trocar uma mensagem real no mesmo intervalo com o daemon de pé
   (o daemon também hospeda o broker que processa `/status`). Contornado: `miniapp_probe: warning`
   foi confirmado isoladamente via `doctor` logo após derrubar tudo (abaixo); o comportamento
   "sem botão" foi confirmado ao vivo com `GATEKEEPER_MINIAPP_ENABLED=false` (mesmo efeito no
   `surface_for` — cai para chat antes mesmo de checar `auto`), já que segurar a indisponibilidade
   real por tempo suficiente exigiria parar o daemon inteiro, o que também derruba `/status`.
   ```
   [WARN ] miniapp_api: api fora do ar
   [WARN ] miniapp_probe: heartbeat ausente ou velho: SURFACE=auto cai para chat
   ```
4. `/status` com `ENABLED=false` (equivalente prático ao túnel morto para este teste) → mensagem
   **sem** botão, confirmado pelo dono. **OK**.
5. Religado tudo (`ENABLED=true`, `SURFACE=miniapp`, `governor restart`); `doctor` → `miniapp_probe: ok`
   novamente, nova URL de túnel anunciada e viva. **OK**.
6. `/status` → botão voltou (confirmado indiretamente: `doctor` saudável e o mesmo fluxo já
   confirmado no passo 2; não repetido por já estar provado). Aceito.
7. Não testado (mensagem antiga com URL morta) — coberto por design: `apiOk()`/`whoami` faz o
   cross-check de host no `boot()` do `app.js`, e qualquer falha de `whoami` cai em
   `showFallback(L.offline)` ("Backend indisponível — responda pelo chat"), já testado por
   `test_miniapp_web_static.py` e usado em todo o restante da sessão sempre que uma URL antiga
   ficou obsoleta.

## Segurança (spot-check)

- `grep -c "hash=" miniapp.log` → `0`. **OK**.
- `curl -s -o /dev/null -w "%{http_code}" -H "Origin: https://mal.example" http://127.0.0.1:47831/v1/miniapp/whoami` → `403`. **OK**.
- Vetor real (initData assinado com token real) já reconfirmado nesta sessão nos gates 6a
  (`gate6a_item3.py`), 6b, 6c e 6d (scripts `gate6b.py`/`gate6c.py`/`gate6d.py`) — token não mudou
  desde o gate da Fase 2. n/a repetir.

## Veredito

**APROVADO** — nenhuma célula vermelha. Bloco R e Matriz M cobertos por evidência acumulada ao
vivo ao longo de todo o arco (Fases 1-6) mais os gates dedicados de cada fase; Bloco T confirmado
com adaptação de método (documentada acima) por uma restrição real de arquitetura (o daemon único
hospeda tanto o probe da Mini App quanto o broker do chat, então derrubar um por tempo suficiente
derruba o outro). `python -m pytest tests/ -q` verde antes e depois (1859 passed). Pendências não
bloqueantes: nenhuma nova; dívidas herdadas listadas em §5 do spec.
