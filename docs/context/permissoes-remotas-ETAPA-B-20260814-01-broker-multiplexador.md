# Etapa B revisada — broker multiplexador, sem channels

**Aprovado em 2026-08-14** pelo dono, após painel de três revisores (concorrência, segurança,
compatibilidade/remoção) em dois ciclos: 3× REPROVADO no primeiro, 24 achados incorporados,
3× APROVADO no segundo — com as ressalvas não-bloqueantes também incorporadas antes da aprovação.

**Exceção de contrato decidida na aprovação**: a Fase 5 (encerrar a mensagem remota na decisão
local) toca comportamento visível do legado **somente como opt-in** (`GATEKEEPER_CLOSE_ON_LOCAL`,
default off). O contrato "legado intocado por default" permanece.

Reescrita da Etapa B com base nas medições das Fases 2–5 do roteiro de remediação
(GATE-20260807-02/03). O híbrido deixa de ser "channel + OTel + primeira resposta vence" e passa a
ser "mesma UX do legado, com um poller único multiplexando sessões" — porque foi isso que as
medições mostraram faltar, e só isso.

## O que as medições decidiram

| Medição (data, evidência) | Consequência no desenho |
|---|---|
| Política da org pula channel notifications para QUALQUER servidor (2026-08-13, linha literal no log de debug) | channel próprio, plugin oficial, OTel `tool_decision`, launcher e shell integration **saem** — nada disso compra comportamento com channels desligados |
| Relay via hook entrega allow/deny remoto para permissões (D7 medido 2×; destravou em 21:28:55; D11 `6ef6504` e D12 `a945dbe` corrigidos) | o relay que o híbrido prometia **já existe** pelo hook `PermissionRequest` — não precisa de channel |
| 2S: segunda sessão recusa limpa por lease; o dono não recebe o pedido dela (20:52:38→20:52:43) | **o broker é o que falta**: poller único, multiplexação por consumidor — cada sessão entrega e recebe a própria resposta |
| Resposta local nunca encerra a mensagem remota; só expiração (20:39:44→20:43:07) | encerrar a mensagem na decisão local **entra** como fase própria (híbrido por padrão; legado opt-in — ver Fase 5) |
| Conclusão de plano anunciada só no terminal (21:36) | notificação de conclusão no celular **entra** |
| `AskUserQuestion`: formulário nativo só aparece após timeout; sem paralelo local (21:08–21:12) | limitação de plataforma sem channels — **registrada, fora de escopo** |
| Zero 409 na rodada de 2026-08-13 com duas sessões | a serialização de `0d088c2` aguenta o legado; o broker melhora entrega, não conserta corrupção |

## Semântica nova do modo `hybrid`

- `GATEKEEPER_REMOTE_MODE=hybrid` = **broker**: todos os fluxos Telegram (permissão, pergunta,
  elicitação, governor, plan review, `/config`, `/status`) falam com a Bot API através do broker;
  `getUpdates` sai apenas do broker, com cursor por consumidor;
- a UX de permissão continua a do legado (hook espera `GATEKEEPER_REMOTE_TIMEOUT`).
  `permission_timeout_applies` passa a devolver `True` incondicional — a promessa "ask retorna
  imediatamente" dependia de channel e morre com ele. A edição em `mode.py` (código + docstring,
  que hoje afirma o oposto) é tarefa da **Fase 4**, com teste próprio e item de gate na Fase 7;
- broker indisponível → `GATEKEEPER_HYBRID_DEGRADED_POLICY` (`local`/`abort`), **sem** fallback
  para polling direto (o token tem um consumidor só; fallback automático recriaria o 409);
- **modo misto declarado**: o modo é congelado por processo. Enquanto uma sessão/daemon legado
  vivo detiver o lease de polling, `ensure_broker` recusa com diagnóstico; e com o broker de posse
  do lease, o legado recebe a recusa limpa já existente ("outra solicitação remota em andamento")
  — perda de função aceita durante a transição, não bug. O daemon grava em disco o modo com que
  subiu, e o `doctor` compara com o configurado;
- **escopo do singleton**: um broker por `config_base_dir` (é onde vivem lease, segredo e PID).
  Duas instalações com o mesmo bot continuam sendo dois consumidores do token — o `doctor` avisa;
- `legacy` continua intocado e default — Etapa A garante.

## Fases

### Fase 1 — Registro e aposentadoria formal

Documento de contexto novo (`permissoes-remotas-ETAPA-B-...md`) com este desenho; INDEX atualizado
— inclusive corrigindo o estado de GATE-20260807-03 (coleta executada em 2026-08-13, não mais
pendente); GAP-20260726-01 anotado: channels/OTel/launcher/shell-integration aposentados **com as
medições que os mataram** (política da org; D1 indecidível e irrelevante). `loads_channel()` em
`mode.py` marcado como capacidade morta a remover. Registrar a exceção de contrato da Fase 5
(legado opt-in) para decisão explícita do dono na aprovação deste plano. Sem código de produto
nesta fase.

### Fase 2 — Protocolo e estado do broker

`suite_core/remote/broker_protocol.py` (versão, endpoints, dataclasses, validação de
identificadores) e `broker_state.py` (ring buffer de updates, cursores por consumidor, TTL,
deduplicação, thread-safety). Invariantes de corrida, cada um com guarda por mutação:

- **filtros**: o broker pesca a **união** dos tipos (na prática, omite `allowed_updates`) e aplica
  o filtro de cada consumidor **na leitura do buffer**; o `allowed_updates` do chamador é parâmetro
  local e nunca é repassado à Bot API — confirmar `offset` no Telegram apaga inclusive o que o
  filtro escondeu, e o cursor de um consumidor não pode apagar as mensagens de outro;
- **cursor × offset do chamador**: `cursor = max(cursor_do_consumidor, offset_do_chamador)`;
  consumidor **novo** posiciona na cabeça do buffer (nunca no início — receber backlog aplicaria um
  `Allow` velho a um pedido novo); offset só avança, nunca retrocede. Guarda cobre o padrão real
  dos call sites ("primeiro `getUpdates` sem offset, depois `offset=ultimo+1`");
- **durabilidade**: o offset só é confirmado à Bot API depois de o lote estar persistido
  (high-water de `update_id` por consumidor em disco); broker novo retoma do **menor** high-water
  entre consumidores vivos, e os cursores por consumidor descartam o já entregue — nem perde
  decisão do dono, nem reentrega lote antigo;
- **consumidor lento**: entrada não lida por consumidor vivo não é despejada dentro do TTL; leitura
  de cursor já despejado devolve erro tipado de lacuna (nunca lista vazia); consumidor tem
  heartbeat e expira para GC de cursores órfãos — e **leitura em andamento renova o heartbeat**
  (a permissão fica até 200s numa leitura só; expirar o cursor no meio dela é a perda silenciosa
  que este bullet existe para impedir);
- **isolamento**: `/v1/updates/read` exige o identificador de consumidor e só devolve updates do
  cursor **daquele** consumidor; requisição sem identificador, ou pedindo cursor alheio, recebe
  403. `getUpdates` tem UMA porta: `/v1/bot-api` o recusa e o transporte roteia para
  `/v1/updates/read` — regra de isolamento válida numa rota e ausente na outra não protege nada.

**Não** persiste `input_preview`, comando não redigido nem token. Endpoints de
channel/permission/context do desenho antigo **não existem**. Atualizar o docstring de remoção em
`suite_core/remote/__init__.py` e o `required` de `scripts/verify-npm-package.js` com os arquivos
novos desta fase.

### Fase 3 — Servidor, cliente e processo

`broker_server.py` (`ThreadingHTTPServer`, bind `127.0.0.1`, porta dinâmica), `broker_client.py`
(`urllib.request`, retries curtos, erro tipado, valida versão do protocolo, não inicia broker
implicitamente em hook) e `broker_process.py` (`ensure/start/stop/status`, processo destacado nos
dois SOs, arquivo PID). Endpoints mínimos: `/v1/health`, `/v1/bot-api`, `/v1/updates/read`,
`/v1/shutdown`. Especificações que a implementação não pode escolher sozinha:

- **segredo**: `secrets.token_urlsafe(32)` gerado a cada `start`, gravado em arquivo próprio (não
  o PID) com `mode=0o600`, nunca logado; o client lê do mesmo arquivo. O arquivo que anuncia a
  porta dinâmica tem a mesma proteção (`mode=0o600`, mesmo diretório). **Todo endpoint exceto
  `/v1/health` exige `Authorization: Bearer`** — inclusive `/v1/shutdown`; o health sem auth
  devolve só `{"ok": true}`;
- **`/v1/bot-api`**: allowlist dos métodos que a suite realmente usa (`sendMessage`,
  `editMessageText`, `editMessageReplyMarkup`, `getUpdates`, `answerCallbackQuery`,
  `deleteMessage`, `setMyCommands`); `sendMessage` para `chat_id` diferente do configurado é
  recusado;
- **log**: nunca inclui o header `Authorization` nem corpo bruto de erro do Telegram além da
  classificação (`ok`/`error_code`);
- **vida do singleton**: o broker adquire e **mantém pela vida inteira** o lease de polling que o
  legado usa (`telegram-poll`), renovado; `FileLease("telegram-broker-start")` serializa apenas a
  partida, e a partida faz double-check de `/v1/health` **dentro** do lease de partida, soltando-o
  só após health OK — sem isso, duas sessões sobem dois pollers e o 409 volta. **`FileLease` hoje
  não sabe renovar** (`_stale()` é idade ≥ `stale_after` OU pid morto — um broker vivo há 10min
  teria o lease roubado): a renovação (touch com cadência menor que `stale_after`) é edição
  nomeada em `suite_core/locks.py`, desta fase, **e toca código compartilhado com o legado** —
  diff com atenção redobrada do painel;
- **partida concorrente não é degradação**: quem encontra o lease de partida ocupado espera pelo
  menos `GATEKEEPER_HYBRID_BROKER_START_TIMEOUT` antes de aplicar a política degradada;
- **órfão**: broker que responde `/v1/health` é **adotado**, nunca morto; só é substituído quem não
  responde e cujo PID morreu, sob o lease de partida. `/v1/shutdown` drena: recusa enquanto houver
  consumidor com atividade recente.

Atualizar docstring de remoção em `__init__.py` e `verify-npm-package.js` com os arquivos desta
fase.

### Fase 4 — Rotear o híbrido pelo broker

`telegram_transport.telegram_api()` no modo `hybrid` → `BrokerClient.bot_api`; `getUpdates` leva o
consumidor corrente. **Auditoria enumerada dos call sites** (`gatekeeper.py` remote_ask/question/
elicitação, `governor/remote.py`, `governor/config_trigger.py`, `plan_review/telegram.py`,
`suite_core/remote_health.py`, e `installer_wizard.py` `discover_telegram_chat_id` — que hoje faz
`getUpdates` por `urllib` cru em laço de até 90s e, com broker vivo, geraria 409 recíproco: a
descoberta de chat id **recusa rodar** enquanto o broker detém o lease, com mensagem dizendo como
proceder): cada um envolto em `telegram_consumer(...)`; o broker recusa `getUpdates` com o rótulo
default `anonymous:<pid>` — no daemon do governor, que roda três fluxos no mesmo processo, o
default viraria cursor compartilhado. `permission_timeout_applies` passa a
`True` incondicional (código + docstring + teste). Governor daemon ganha `ensure_broker` no início
de ciclo — único ponto que inicia broker; grava o modo do processo em disco para o `doctor`.
Instalador oferece o modo com aviso experimental; `suite_cli.py doctor` diagnostica broker (vivo,
porta, lease, modo do daemon × configurado). Resultado observável: no híbrido, 2S entrega **nas
duas** sessões.

### Fase 5 — Encerrar a mensagem remota na decisão local

**Híbrido por padrão; legado opt-in** (capacidade nova em `mode.py`, lida de
`GATEKEEPER_CLOSE_ON_LOCAL`, default off no legado) — o contrato "legado intocado" vale, e a
exceção fica registrada na Fase 1 para o dono decidir. A capacidade fica em `mode.py` e
**sobrevive à remoção do híbrido** (serve o legado opt-in), como `polls_directly` hoje; a variável
entra em `config_registry.py`/`config_groups.py`/`.env.example`/`docs/CONFIGURATION.md` nesta
fase. Mecânica, com as corridas resolvidas por desenho:

- fecha por **identidade do pedido** (nonce/`message_id` gravado no store pelo hook que enviou),
  com casamento de `session_id` — nunca por `cache_key`: no 2S medido (20:52), duas sessões com o
  mesmo comando compartilham a `cache_key`, e fechar por ela retiraria o teclado do pedido **da
  outra sessão**, que ainda espera o dono;
- transição por CAS `pending → resolved_local`, executado **sob o lease do store** (a mesma seção
  crítica de `_remote_ask_write` — ler, comparar e escrever no mesmo closure, nunca
  read-modify-write solto entre processos: `resolved_local` sobrescrito por `answered_remote`
  reabriria o reuso do D12 com decisão remota posterior à local); callback remoto que encontre a
  entrada fora de `pending` é descartado e **nunca reusado** (o reuso do D12 só vale para
  `answered_remote`);
- o fechamento é `editMessageReplyMarkup` — **não** toma o lease de polling; "message is not
  modified" e "message to edit not found" contam como sucesso (a varredura pode ter chegado antes;
  a corrida entre `PostToolUse` e varredura é benigna e classificada); é **best-effort**: broker
  indisponível no híbrido → no-op registrado no log, nunca bloqueia a ferramenta e nunca cai para
  o transporte direto;
- guarda por mutação: decisão local → mensagem resolvida sem esperar expiração; e a guarda do 2S:
  B decide local e o teclado de A continua vivo.

### Fase 6 — Notificação de conclusão no celular

O verificador de encerramento, ao dar a execução por concluída (fases do manifesto fechadas), envia
um aviso pelo transporte compartilhado, respeitando as preferências de notificação existentes. O
texto é **rótulo, não conteúdo**: id da sessão curto + "execução concluída" + contagem de fases —
sem objetivo, sem corpo de tarefa, sem trecho de manifesto (o chat tem superfície de acesso maior
que o terminal). Critério verificável: encerrar uma execução com o remoto ligado produz exatamente
uma mensagem, com hora no log; encerrar com preferência desligada não produz nenhuma.

### Fase 7 — Gate manual da Etapa B revisada

**EXECUTADA e APROVADA em 2026-08-17** — registro completo (tabelas, horas de log, achados de UX
e triagem pós-gate) em
[permissoes-remotas-GATE-20260814-02-gate-da-etapa-b.md](permissoes-remotas-GATE-20260814-02-gate-da-etapa-b.md).
Bloco A 5/5 sem regressão vs 2026-08-13; Bloco B com 2S entregando nas DUAS sessões (critério
central; entrega em série, não paralela — triagem); Bloco C 6/6 verdes.

Planilha nova nos moldes da GATE-20260807-03: permissão RD/RL/2S **nos dois modos**, pergunta,
plan review, `/config`, `/status`, com hora de log por célula. Elicitação MCP e governor seguem
fora da planilha **pelo mesmo motivo de 2026-08-13** (não provocáveis), não por omissão. Células
novas de corrida, uma por invariante: matar o broker durante um ask pendente (durabilidade);
sessão legada viva + sessão híbrida (modo misto → recusa diagnosticada); 2S da Fase 5 (B local, A
com teclado vivo); tempo de espera da permissão híbrida (timeout vale); partida concorrente (duas
sessões híbridas abrindo juntas → um broker só, sem degradação falsa); união de filtros (`/config`
respondido enquanto uma permissão está pendente → cada consumidor recebe o seu). Critério de aprovação: no
híbrido, 2S entrega nas duas sessões; planilha do legado reproduz os resultados de 2026-08-13 ou
melhora; nenhuma célula de corrida vermelha.

## Rito (o mesmo da Etapa A)

Cada fase: âncoras por `rg`/AST (nunca número de linha antigo) → diff completo → painel de três
revisores (concorrência, segurança, compatibilidade/remoção) → consenso 3-0 → aplicar → guardas por
mutação → harness + pytest + npm verdes → `python install.py` quando tocar hook → commit.

## Removabilidade

- **Remover o híbrido**: apagar `broker_*.py` + edições enumeradas (ramo `hybrid` do
  `telegram_transport`, `ensure_broker` e o arquivo de registro de modo do daemon —
  `governor-mode.json`, nomeado aqui para a lista não depender de memória —, oferta do instalador,
  `hybrid_config.py`, offset `config-trigger-hybrid.json`, capacidade `loads_channel`/variáveis
  `GATEKEEPER_HYBRID_*` na doc e no instalador, o arquivo de pausa `broker-hold.json` com
  `hold_broker`/`resume_broker`/`broker_hold_active` — artefato do SUB-08, nomeado aqui pelo
  mesmo motivo do `governor-mode.json` —, e o comando `broker` do CLI (sub-parser +
  `command_broker` em `suite_cli.py` + `tests/test_cli_broker.py`), que importa
  `broker_process` e quebraria com ele removido); legado não referencia nada disso. A capacidade da
  Fase 5 (`GATEKEEPER_CLOSE_ON_LOCAL`) **fica** — serve o legado. O docstring de
  `suite_core/remote/__init__.py` e o `verify-npm-package.js` são mantidos em dia fase a fase;
- **Remover o legado** (futuro): `_remote_ask_legacy` + store + leases de polling direto, atrás do
  dispatcher — inalterado desde a Etapa A.

## Fora de escopo

Channels em qualquer forma (política da org); OTel; launcher/shell integration; paralelo
local+remoto para `AskUserQuestion`; revogação do token (pendência do dono); reabrir D1.
