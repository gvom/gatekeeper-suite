# GATE-20260917-02 — Dashboard de uso/sessões (Rodada 5)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (7 fases, aprovado via
`ExitPlanMode`).

**Pedido do dono:** a tela inicial da Mini App vira um dashboard gráfico de limites de uso (5h e
semanal, com reset) e sessões ativas (status, tempo rodando, tokens, % estimado do limite
semanal), com botão pausar/continuar por sessão. A Home antiga (decisões pendentes) vira aba
"Ações", separada por sessão, com estado vazio ilustrado.

## O que existia vs. o que foi construído

Investigação prévia (3 agentes de exploração) confirmou que boa parte do pedido não tinha fonte de
dados nenhuma:

- Limites de uso (5h/semanal, real, da conta): já existia (`governor/metrics.py`), só não estava
  exposto pra Mini App.
- Sessões ativas: já existia (`ManifestStore.open_runs()`), já exposto em `GET sessions`.
- Pausar/continuar **por sessão**: não existia — só a pausa GLOBAL de cota do Governor.
- Tokens gastos por sessão: não existia nenhum contador no projeto.
- % do limite semanal por sessão: impossível exato — a API da Anthropic só devolve % da conta.

Decisões de escopo confirmadas com o dono antes de codar:
- Pausa por sessão: trava **nova e aditiva**, sem tocar a pausa global (que continua idêntica).
- % por sessão: **estimativa rotulada**, só das sessões ativas agora — histórico completo fica
  fora desta rodada.
- Botão pausar/continuar só aparece quando a sessão não está esperando reset de limite.

## As 7 fases

1. `suite_core/miniapp/session_pause.py` (novo) — trava por sessão, um JSON por sessão.
   `governor_barrier.py` ganhou o checkpoint aditivo (nunca lê/escreve o estado global). Rotas
   `POST sessions-pause/<id>` / `sessions-resume/<id>`.
2. `suite_core/miniapp/session_usage.py` (novo) — soma `message.usage` de todo o
   `transcript.jsonl` de uma sessão.
3. `GET dashboard` — agrega janelas de uso reais + sessões ativas (filtradas por frescor, mesmo
   achado de manifesto zumbi do `GATE-20260906-04`) com status/tempo/tokens/% estimado, calculado
   no servidor.
4. `SCREENS.home` vira o dashboard: barras de progresso (cor por faixa de utilização), card por
   sessão com selo de status, tempo, tokens, % estimado (sempre rotulado) e o botão
   Pausar/Continuar.
5. Corpo antigo da Home migrou pra `SCREENS.actions`, agrupado por `sessionId` (campo que já
   existia no card e era ignorado), com estado vazio ilustrado (`empty.svg`, fornecido pelo dono).
6. Navegação: aba "Ações" nova, ícone `pause` novo, i18n pt/en completo.
7. Gate ao vivo (este documento).

Commits: `ea30f2b` (Fases 1-2), `001e9b8` (Fase 3), `53ec3f8` (Fases 4-6, comitadas juntas —
trocar `SCREENS.home` só faz sentido com `SCREENS.actions` e a aba nova já existindo).

## Gate ao vivo (Fase 7)

**Backend, provado com código de produção real (não mock), script descartável, sem custo:**
- Pausar a sessão A via `routes.sessions_pause()` bloqueou SÓ ela em `governor_barrier.run()`
  real (2 ciclos de espera até o `resume`); a sessão B, no mesmo intervalo, nunca esperou nenhum
  ciclo.
- `session_pause.is_paused("sess-A")` confirmou `False` depois do resume.
- A pausa GLOBAL do Governor (`GlobalPauseStateStore.request_pause`) continuou bloqueando
  IDÊNTICO a antes desta fase (3 ciclos de espera) — nenhuma trava por sessão estava ativa,
  provando que a fiação aditiva não mudou o caminho global em nada.

**Processo real da API:**
- `python suite_cli.py miniapp stop -y` + relançamento automático (`GATEKEEPER_MINIAPP_ENABLED`)
  — PID trocou (17852 → 111032), confirmando código novo carregado.
- `curl http://127.0.0.1:47831/v1/miniapp/dashboard` devolveu `403` (rejeitado por falta de
  `initData` válido) — não `404`, confirmando a rota registrada no processo ao vivo.

**Frontend:** publicado no `gh-pages` (`c1440ff`), cache-busting `v=26`.

**Confirmação visual do dono:** feita ao vivo, com um obstáculo real no meio do caminho (ver
achado abaixo) — depois de resolvido, dono confirmou "funcionou".

## Achados fora do plano (não bloqueantes, registrados)

1. 12 falhas pré-existentes em `governor/tests/` (`test_config_ui.py`, `test_monitor.py`,
   `test_pause_notices.py`) confirmadas via `git stash` como anteriores a esta rodada — não
   relacionadas às fases construídas aqui, fora de escopo para corrigir agora.

2. **Incidente real durante o gate, não causado por código desta rodada:** ao tentar confirmar
   visualmente, o dono via "Endereço da API inválido". Investigação (curl direto, `netstat`,
   `sign_init_data` pra montar um `initData` válido de teste) revelou **27 processos duplicados
   `cloudflared.exe`** e, depois, **27 processos duplicados de `python -m
   suite_core.miniapp.api_server`** — todos escutando `127.0.0.1:47831` ao mesmo tempo (Windows
   permite múltiplos binds na mesma porta com `SO_REUSEADDR`, sem erro de "porta em uso"; cada
   requisição caía num processo aleatório, e um deles tinha um túnel morto/diferente registrado).
   `FileLease("miniapp-api-start")` existe justamente para impedir partidas concorrentes
   (`suite_core/miniapp/api_process.py`), então a causa raiz de COMO 27 partidas concorrentes
   escaparam da lease não foi investigada a fundo — mitigado matando os processos duplicados
   (mantendo só o PID "anunciado" oficial em cada caso), não corrigido na raiz. Fica como item
   pendente pra uma rodada futura, se o dono quiser.

**Verificação real do fix:** 5 chamadas HTTP consecutivas com `initData` assinado (token real via
`SecretStore`) + header `Origin` correto, todas devolvendo `api_url` consistente, depois de matar
os duplicados.

## Verificação end-to-end

`python -m pytest tests/ -q` verde (1976 passed) após cada fase. Suíte de `governor/` roda com
as mesmas 12 falhas pré-existentes, sem nenhuma nova.
