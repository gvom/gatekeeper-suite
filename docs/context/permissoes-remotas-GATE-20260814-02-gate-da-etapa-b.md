# Gate manual da Etapa B revisada (Fase 7)

Nos moldes da [GATE-20260807-03](permissoes-remotas-GATE-20260807-03-planilha-de-coleta.md): cada
célula pede a **hora do log**, não uma impressão. Célula sem hora é fluxo não medido.

## Pré-requisito ÚNICO desta rodada (uma vez, terminal ELEVADO)

O hook novo da Fase 5 (`PostToolUse::CloseOnLocal`) está registrado no instalador, mas o modo
hardened guarda os hooks na política em `C:\Program Files\ClaudeCode\managed-settings.d\`, que só
administrador escreve. Num PowerShell **como administrador**:

```powershell
cd C:\Users\gvome\.claude\gatekeeper-suite
python -c "import install as inst; from suite_core import managed_settings as ms; print(ms.install_fragment(inst._hook_specs(inst.hooks_dir_for_policy(), ('gatekeeper','governor'))))"
```

Deve imprimir o caminho do fragmento. Sem isso, o fechamento-na-decisão-local não dispara em
sessão real e as células da Fase 5 abaixo sairão vermelhas por registro, não por defeito.

## Antes de cada bloco

```powershell
python scripts/medicao_remota.py --preparar
# ... rode o fluxo ...
python scripts/medicao_remota.py --relatorio
```

Modo de permissão **default** (não auto), sem `--channels`, plugin oficial desabilitado, sem `bun`
vivo. Para trocar de modo: gravar `GATEKEEPER_REMOTE_MODE` no settings.json e abrir **sessão
nova** (o modo é congelado por processo). Para o híbrido, o daemon do governor precisa estar de
pé (ele sobe o broker sozinho; `suite_cli.py doctor` mostra `hybrid_broker`).

## Bloco A — Legado (não pode regredir vs 2026-08-13)

| Fluxo | Cenário | Resultado esperado | Hora no log |
|---|---|---|---|
| Permissão | RD | chega, destrava (D12 corrigido) | ✅ 2026-08-14 20:45:14 allow autenticado; 20:45:21 reuso no re-ask da regra nativa (D12 exercitado) |
| Permissão | RL | mensagem fica até expirar (opt-in OFF) | ✅ 20:51:13 `← ask` (dono pediu decisão local); teclados retirados = 0 — mensagem ficou, como esperado. Nota: botão "responder localmente" precisou de >1 toque (latência do long-poll ~55s até captar o callback) |
| Permissão | RL com `GATEKEEPER_CLOSE_ON_LOCAL=1` | mensagem encerra ao rodar a ferramenta | ✅ re-run 2026-08-14 22:44:28 `ef6acd31: pending -> resolved_local` → "decidido no terminal; encerrando a mensagem remota" → 22:44:29 `resolved_local -> cleaned`; fechamento **imediato** no celular (teclados retirados 2→3, agora pelo CloseOnLocal); poller irmão saiu limpo ("pedido resolvido em outro caminho; encerrando a espera"). 1ª tentativa (21:28/21:36) fora: pedidos expiraram antes da decisão local — vide nota abaixo |
| Permissão | 2S | 1ª envia; 2ª recusa limpa, decide local; zero 409 | ✅ 21:47:48/21:47:54 `← ask` ("outra solicitação remota em andamento; confirmação local necessária") na 2ª sessão; zero 409, zero recusas por lease. 2ª rodada: entrega **serializada** nas duas (21:56:18 e 21:57:53) — melhora vs 13/08, quando só uma enviava. Nota: destravamento da 2ª levou minutos (latência de long-poll com lease ocupado) |
| AskUserQuestion | RD | chega e aplica | ✅ 22:04:39 envio; 22:04:59 respondido remotamente e aplicado ("Opção A") |

### Nota sobre a 1ª tentativa da A3 (superada pelo re-run verde)

Anomalia da 1ª sessão explicada (não é defeito): o prompt do terminal só aparece após o timeout
remoto porque o hook espera a decisão remota até expirar — é o desenho do RL. E o "apareceu no
terminal antes de chegar no Telegram" da 2ª sessão é o dedup documentado: `21:36:24 pedido recente
desta chamada ja venceu; ask local sem reenviar` — o re-ask da mesma chamada com pedido recém-expirado
pergunta local sem reenviar; o pedido novo do Telegram (21:38:41) veio do re-ask da regra nativa.

## Bloco B — Híbrido (o que a Etapa B comprou)

Preparação medida em 2026-08-15 ~02:30: daemon subiu em `hybrid` (pid 8640) e broker saudável
(pid 7088) **só depois** de exportar o bloco `env` do settings.json no shell antes do
`governor restart`. Achado de processo (não bloqueia o gate): `spawn_detached()` não injeta o
bloco `env`, então restart de PowerShell puro sobe o daemon em `legacy` e a remediação do doctor
("Reinicie o daemon") reproduz o problema que aponta. Registrado para triagem pós-gate. O DEGRAD
`remote_mode_flow` ("hibrido ainda esta incompleto") é texto estático de `remote_health.py`
anterior à Etapa B revisada — também para triagem, não é medição.

| Fluxo | Cenário | Resultado esperado | Hora no log |
|---|---|---|---|
| Permissão | RD | chega, destrava | ✅ 2026-08-14 23:39:21 `a0bc99b5: pending -> answered_remote`; 23:39:32 `decisão remota autenticada: allow` → destravou; 23:39:34 reuso D12 no re-ask da regra nativa. **Nota UX (não regressão)**: prompt do terminal só aparece após a resposta remota — desenho atual (o hook bloqueia esperando o Telegram); vide "Achados de UX" abaixo |
| Permissão | RL | mensagem encerra ao rodar a ferramenta (padrão do modo) | ⚠️ 2026-08-14 23:48:10 `timeout sem resposta; ask local`; `8d65ace3: pending -> expired -> cleaned`; 23:48:12 re-ask deduplicado ("pedido recente desta chamada ja venceu"). Mecânica correta, mas o dono só conseguiu decidir no terminal **após a expiração remota** — mesma causa do achado de UX (espera bloqueante). O botão "responder localmente" não foi usado nesta célula |
| Permissão | **2S** | **as DUAS sessões recebem no celular** — o critério central | ✅ com ressalva: as duas chegaram (23:53:50 `53fa1a9d` e 23:54:58 `3a34ef6d`, ambas `answered_remote → allow`), **mas em série** — a 2ª só apareceu no celular depois de a 1ª ser respondida (23:54:35). Critério central (entrega nas duas) atendido; paralelismo real não. Vide "Achados de UX", item 3. **CORREÇÃO (2026-08-17, SUB-07)**: nonce correto é `3a340f6d`; 23:54:35 é o `PermissionRequest` da 2ª sessão, não a resposta da 1ª (respondida 23:53:50/23:53:52); e a série NÃO foi serialização do broker — a 2ª sessão passou 23:52–23:54 presa no classificador local (ollama, inferências de 58.7s/66.6s) e só entrou no caminho remoto às 23:54:35. Broker e lease verificados limpos (diagnóstico no SUBGAPS-20260817-01) |
| AskUserQuestion | RD | chega e aplica | ✅ 2026-08-14 23:57:36 envio; 23:58:00 `decisão remota autenticada: allow`; 23:59:13 respondido remotamente e aplicado ("Opção A"). Mesma nota UX: pergunta não visível no terminal durante a espera |
| Plan review | RD | decisão aplicada | ✅ 2026-08-15 00:19:22 pergunta; 00:19:47 respondido remotamente ("Criar README novo") e destravou. Mesma nota UX de simultaneidade |
| Conclusão | — | aviso-rótulo no celular ao concluir (sessão curta + fases N/M) | ❌ tarefa curta terminou (ExitPlanMode 2026-08-15 00:25:41) e **nenhum aviso chegou** no celular. Hipótese: sessão encerrou em estado não notificável (`WAITING_USER`/`PENDING_WORK` no doctor: `last verdict WAITING_USER at 2026-08-15T01:50:31`), fases do plano ficaram `planned` — o verificador só notifica veredito de conclusão. Triagem pós-gate |
| `/status` | — | reporta a sessão VIVA (D13 corrigido) | ✅ funcionou corretamente (sessão `4dd28f56-358`, objetivo/fase/última atividade corretos) |

### Célula extra B8 (adicionada pelo dono)

`/config` responde corretamente no chat, mas **não aparece no menu de comandos do bot**. Causa
provável no código: `register_commands()` roda uma única vez no start do daemon
(`governor/monitor.py:695`) — no híbrido o broker ainda não subiu nesse instante, o transporte
levanta `RemoteTransportUnavailable` e a publicação falha em silêncio, sem retry. Correção
pequena, fora do escopo do gate: re-tentar a publicação no ciclo até suceder (idempotente).
Triagem pós-gate.

### Achados de UX do Bloco B (registrados; correção fora do escopo desta fase)

1. **Permissão/pergunta não aparece no terminal enquanto o celular espera.** É estrutural no
   desenho atual: o hook (`_remote_ask_legacy`, reusado pelo híbrido) **bloqueia** até resposta
   remota, e o prompt nativo do terminal só é exibido quando o hook devolve `ask`. Simultaneidade
   verdadeira (prompt nativo vivo + resposta remota destravando esse prompt) não existe na
   plataforma: não há API para responder o prompt nativo interativo de fora. **Decisão do dono
   (2026-08-15): aceitar o desenho atual como limitação conhecida** — para decidir no terminal,
   usar o botão "responder localmente". Sem mudança de código.
2. Consequência direta em RL: sem tocar no botão "responder localmente", o terminal só destrava na
   expiração remota.
3. 2S em série no celular: a 2ª mensagem só saiu após a resposta da 1ª — investigar se o broker ou
   o lease `telegram-poll` serializa o `sendMessage` (o desenho promete envio independente por
   consumidor). Triagem pós-gate. **RESOLVIDO (2026-08-17, SUB-07): hipótese refutada.** Nem o
   broker nem o lease serializam; a 2ª sessão estava presa na latência do classificador local
   (ollama, 58–90s por inferência) e só pediu o remoto depois de a 1ª ser respondida. Envio agora
   logado com instante e elapsed (`[REMOTE] pedido enviado`); a latência do classificador fica
   registrada como tema próprio, fora deste escopo.

## Bloco C — Células de corrida (uma por invariante do painel)

| Célula | Como provocar | Esperado | Hora |
|---|---|---|---|
| Matar o broker durante ask pendente | `taskkill /PID <pid do broker> /F` no meio da espera | decisão volta ao terminal; broker renasce no ciclo do daemon; nenhum clique perdido após o restart | ✅ 2026-08-17 12:00:36 hook detectou broker morto ("transporte remoto indisponivel: broker inalcancavel") → `ask local` (decisão voltou ao terminal); broker renasceu 12:00:47 (`no ar em 127.0.0.1:54319`). Clique tardio no pedido expirado foi **ignorado com segurança** (não aplicou decisão fantasma; "nada acontece" é o correto — o pedido já tinha caído pro terminal). Ressalva: teclado órfão ficou até a varredura (12:09:52 `expired -> cleaned`) porque a limpeza imediata falhou com o broker morto — inerente ao cenário, varredura cobriu |
| Sessão legada viva + sessão híbrida | abrir uma de cada | `ensure_broker` recusa com "poller direto vivo (pid X)" no log do governor | ✅ fechada por teste automatizado (2026-08-17): `python -m pytest tests/test_broker_server.py -k "poller or reciclado"` → **3 passed** (`test_poller_legado_vivo_recusa_com_diagnostico`, `test_residuo_de_anuncio_nao_desliga_a_recusa_do_poller_legado`, `test_lock_velho_com_pid_reciclado_nao_bloqueia_o_hibrido`) — o contrato `refused_legacy_poller` → "poller direto vivo (pid X)" é exercitado com pid vivo, com resíduo de anúncio e com pid reciclado. Repro vivo declarado **inviável nesta máquina** (vide nota de campo na triagem): a janela exige broker morto + lease legado no mesmo instante, e o broker é efetivamente imortal durante uso normal |
| 2S da Fase 5 | duas sessões, mesmo comando; B decide local | teclado de A continua vivo; só o de B encerra | ✅ re-run 2026-08-17 16:16–16:19 (med9=A, med8=B): 16:19:09 `0f163c52: answered_remote` → `← ask` ("dono pediu decisao local") em B; **confirmação visual do dono: teclado de A continuou vivo; teclado de B sumiu**. Nota: sem `resolved_local` no log porque a decisão local veio pelo botão "responder localmente" — o pedido liquida como respondido (ask) e o próprio answer retira o teclado; o caminho `resolved_local -> cleaned` do CloseOnLocal é o da decisão local SEM botão (exercitado na célula A3 do Bloco A) |
| Timeout do híbrido | não responder | cai no terminal em ~`GATEKEEPER_REMOTE_TIMEOUT` (o prazo VALE no híbrido) | ✅ 12:28:48 envio → 12:32:09 `timeout sem resposta; ask local` (~3min21s ≈ prazo configurado); `7da90ca6: pending -> expired -> cleaned` (teclado retirado). Prazo valeu no híbrido |
| Partida concorrente | duas sessões híbridas abrindo juntas | um broker só; sem "degradado" falso no log | ✅ 13:27:29 e 13:28:26 dois pedidos; ambos respondidos no celular (13:28:39 e 13:28:40, `allow` autenticado). broker.log sem partida nova entre 12:00:47 e a célula → um broker só; nenhum "degradado" falso; replay ignorado com segurança (13:28:38 "nonce nao confere") |
| União de filtros | `/config` no chat com uma permissão pendente | os dois respondem; nenhum some | ✅ 15:56:14 pedido respondido no celular (`allow` 15:56:16), teclados retirados 0 — permissão não sumiu. `/config` respondeu no chat (comportamento já demonstrado na célula B8). |

### Achados de triagem do Bloco C (não bloqueiam o gate)

**Correção autorizada pelo dono em 2026-08-17** — entrar como fases novas de correção após o
fechamento do gate (SUB-GAP da Etapa B):

- **broker.log com tempestade de `ciclo de pesca falhou: URLError`** (~1/min entre 11:24 e 12:12
  de 2026-08-17, e `TimeoutError` esparso nos dias anteriores) mesmo com asks entregues e
  respondidos no mesmo intervalo — a pesca falha e se recupera por ciclo. O governor.log mostra o
  mesmo padrão em `metrics unavailable (request failed: URLError/TimeoutError)`, sugerindo causa
  de rede comum às duas frentes. Investigar causa (rede/Telegram vs bug), classificar o erro no
  log (hoje só o nome da exceção) e definir taxa aceitável.
- **`[BROKER] erro nao tratado no handler HTTP` em 2026-08-17 12:12:20** (`broker_server.py:74`) —
  capturar o traceback completo (linha inteira no broker.log) e tratar a exceção no handler.
- **Nota de campo (célula "sessão legada + híbrida"): não existe caminho educado de parar o
  broker com a máquina em uso.** `stop_broker` retorna True (shutdown aceito), mas o dreno
  reinicia a cada consumo e qualquer sessão híbrida ativa consome o broker a cada <30s — o
  broker segue vivo renovando `telegram-poll` (medido 2026-08-17: shutdown aceito com lease
  `createdAt` 1787001087, renovado às 1787001455 pelo mesmo pid 18824). Consequências: (a) o
  repro vivo da recusa `refused_legacy_poller` é impraticável em máquina em uso (broker vivo →
  legado nunca toma o lease, "seguindo sem serializar"); (b) desligamento real exige
  `taskkill /F` no pid do broker. Avaliar pós-gate se `stop_broker` merece um modo
  "parar de verdade" (recusar novos consumos durante o dreno ou prazo duro).

Elicitação MCP e governor: fora da planilha **pelo mesmo motivo de 2026-08-13** (não provocáveis),
não por omissão.

## Critério de aprovação

- Bloco B: 2S entrega nas duas sessões;
- Bloco A: reproduz os resultados de 2026-08-13 ou melhora;
- Bloco C: nenhuma célula vermelha.

## Resultado

| Pergunta | Resposta |
|---|---|
| o híbrido entrega a multiplexação prometida? | **Sim, com ressalva.** Critério central atendido: 2S entregou nas DUAS sessões no celular (23:53:50 e 23:54:58, ambas `answered_remote → allow`) — em 13/08 só uma enviava. Ressalva: entrega em série, não paralela (2ª só após resposta da 1ª); serialização do `sendMessage` em triagem pós-gate |
| o legado regrediu em algo? | **Não.** Bloco A reproduziu 2026-08-13 ou melhorou: RD/RL/A5 iguais, RL+CloseOnLocal com fechamento imediato no celular (novo), 2S melhorou (entrega serializada nas duas vs uma só em 13/08) |
| células de corrida verdes? | **Sim, 6/6.** Cinco medidas ao vivo em 2026-08-17; a célula "sessão legada + híbrida" fechada por teste automatizado (3 passed) com nota de campo sobre a inviabilidade do repro vivo (broker imortal em uso normal) |

**VEREDITO DO GATE (2026-08-17): APROVADO.** Os três critérios de aprovação satisfeitos. Pendências
registradas como triagem pós-gate (SUB-GAPs da Etapa B), nenhuma bloqueante: tempestade de URLError
na pesca, erro não tratado no handler HTTP, aviso de conclusão não notificável, `/config` fora do
menu do bot, `spawn_detached` sem bloco `env`, texto estático `remote_mode_flow`, serialização do
2S no celular, e o modo "parar de verdade" do `stop_broker`.
