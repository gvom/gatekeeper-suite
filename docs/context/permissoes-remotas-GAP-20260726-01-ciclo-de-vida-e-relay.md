# GAP-20260726-01 — Ciclo de vida das permissões remotas e migração para o relay

> Registro completo da investigação, decisões, dados medidos e caminho de migração.
> Escopo: `gatekeeper/gatekeeper.py` (`remote_ask` e vizinhança), `scripts/harden_gatekeeper.py`.
> Estado: **plano executado e implantado** (Fases 0-5). Migração para o híbrido: **pendente de
> teste manual** (seção 10).

> **APOSENTADORIA PARCIAL (2026-08-14).** O desenho de híbrido deste registro — channel + OTel
> `tool_decision` + launcher + shell integration — está **aposentado**, morto pelas medições:
> a política da organização pula channel notifications para QUALQUER servidor MCP (linha literal
> no log de debug, 2026-08-13), o que torna D1 indecidível nesta máquina **e irrelevante** — sem
> channels, OTel/launcher/shell-integration não compram comportamento nenhum. A capacidade
> `loads_channel()` em `suite_core/remote/mode.py` está morta e será removida. O que o híbrido
> prometia e as medições mostraram faltar — poller único multiplexando sessões — vira o novo
> desenho: [permissoes-remotas-ETAPA-B-20260814-01-broker-multiplexador.md](permissoes-remotas-ETAPA-B-20260814-01-broker-multiplexador.md).
> O relay de permissão em si já existe pelo hook `PermissionRequest` no legado (D7, medido).

## 0. Resultado da execução

Fases 0 a 5 concluídas, implantadas e verificadas na cópia instalada. **460 OK / 0 FAIL** no
harness do gatekeeper, **183 passed** nas demais suítes.

O que ficou no código, além do previsto no plano:

- `_tg_api` devolve o corpo do Telegram e classifica em `ok`/`benign`/`terminal`/`retry`/
  `conflict`/`unknown`, com teto de tempo de parede opcional. `_tg_send` preserva a forma de 3
  argumentos quando não há teto, porque `_tg_api` é **contrato entre módulos** —
  `governor/remote.py` a resolve por `getattr` e chama com três.
- Store indexada por nonce, com migração do formato antigo **derivando o estado da idade**
  (marcar tudo como `pending` fazia um registro velho parecer reaproveitável e o teclado dele
  nunca sairia).
- Varredura ancorada só no ramo de envio, com backoff e teto de tentativas.
- `409` encerra o laço com log; `429` respeita `retry_after`.

### Três defeitos meus, achados pelos próprios testes

1. **Migração marcava tudo como `pending`** — corrigido; o estado deriva da idade.
2. **Perdi a limpeza do pedido anterior** ao reescrever o ramo de envio — corrigido, e a
   correção virou o gancho da varredura.
3. **Falso positivo grave:** "timeout → mensagem intacta" continuava verde porque o
   `wall_clock=` estourava `TypeError` em dublês de três parâmetros, e os helpers de
   finalização engoliam. O teste não provava nada. Seis dublês corrigidos, mais uma **trava**
   que falha se qualquer dublê voltar a ter assinatura rígida.

---

## 1. O defeito relatado

Permissões cujo prazo no Telegram expirou continuam exibindo os botões Allow/Deny, e eles
aparentam estar ativos mesmo depois de o terminal assumir a solicitação.

### Causa raiz

A limpeza do teclado **existe** (`gatekeeper.py:5401-5405`), mas é **lazy e condicionada à mesma
`cache_key`**: o teclado antigo só é removido quando um **novo pedido idêntico** é enviado. Como a
chave é o fingerprint do tool call (`make_cache_key`, `:1170`), ela quase nunca repete. O
`message_id` é podado da store em `2 × REMOTE_TIMEOUT` (120s no default) e o teclado fica **órfão
para sempre** — nem uma correção futura consegue apagá-lo, porque o `message_id` se perdeu.

### Os dois pontos de morte do prazo

| Local | O que faz | O que falta |
|---|---|---|
| `:5504` | fim do laço: `log("timeout sem resposta"); return "ask"` | não edita a mensagem, não remove o teclado |
| `:5396-5398` | retorno antecipado quando o prazo já passou | idem |

Depois disso **o processo do hook encerra**. Não existe daemon: o "bot" é o próprio hook enquanto
roda.

---

## 2. Investigação — os 7 pontos

**1. Estados atuais.** Não existe máquina de estados. O estado é implícito em
`{nonce, message_id, ts}` (`REMOTE_ASK_FILE`), derivado de idade:

| Estado real | Derivação |
|---|---|
| nunca perguntado | sem registro |
| pendente | `now - ts < REMOTE_TIMEOUT` |
| **expirado-mas-retido** | `REMOTE_TIMEOUT ≤ idade < 2×REMOTE_TIMEOUT` |
| coletado | idade ≥ TTL → podado na próxima escrita |
| respondido | registro apagado + mensagem editada |

**2. Timeout.** Nasce em `:5387` (`time.time() + REMOTE_TIMEOUT`) ou `:5393` no reaproveitamento
(`ts + REMOTE_TIMEOUT`). Morre nos dois pontos da tabela acima.

**3. Fallback para o terminal.** `:5803`, único chamador. Recebe `("ask", reason)` e segue o fluxo
local. Correto — o problema não está aqui.

**4. Validação de `callback_query`.** Duas camadas sólidas: `chat_id` em allowlist (`:5472`) e
`data.endswith(":" + nonce)` (`:5475`). Um clique tardio **não altera decisão**: o ramo novo avança
o offset e descarta updates velhos, e o nonce novo não casa. Mas **não recebe
`answerCallbackQuery`** — ninguém está polando —, então o spinner do cliente gira e o botão parece
ter funcionado.

**5. Identificador / estado persistido.** Nonce existe (`secrets.token_hex(4)`, one-shot). **Campo
de estado não existe.** Não há como distinguir "expirado e mensagem já atualizada" de "expirado e
mensagem intocada", logo não há como retentar a edição nem saber, após reinício, que um pedido foi
superado.

**6. Corridas.** `_remote_ask_write` (`:4783-4811`) é read-modify-write com `os.replace` atômico
mas **sem lock** — perda de atualização medida pelo painel. O endurecimento envolve `remote_ask`
num `FileLease("telegram-poll")`, que **não cobre** a escrita da store.

**7. Após reinício.** Reinício = nova invocação do hook. O registro sobrevive até a poda; depois
dela o teclado é irrecuperável.

### Achado que reduziu o risco do plano

**O fluxo de decisões já faz certo.** `_question_ask_remote` (`:5165-5171`) tem um `finally` que
sempre finaliza a mensagem — remove o teclado e escreve `⌨️ Respondido no terminal` quando o
formulário fica incompleto, inclusive por timeout. `_remote_choice` (elicitação MCP) idem.
**Só `remote_ask` não tem.** Existe precedente funcionando 350 linhas acima.

### Requisito que não é implementável como pedido

**"respondida pelo terminal"** não é observável: o Claude Code não informa ao hook o que o usuário
escolheu no prompt local. Daria para *inferir* aprovação com um hook novo de `PostToolUse` — e
negação, nunca. O estado terminal do lado do Telegram é `encaminhada ao terminal`.

---

## 3. Painel de revisão — reprovou 3-0

Três lentes (corridas/atomicidade, realidade da API do Telegram, latência/falha), ~20 objeções
bloqueantes. As cinco que mudaram o núcleo do desenho:

**A Bot API não tem `getMessage`.** Não se lê o texto de uma mensagem de volta. Ele só existe no
callback, que na expiração não há. Editar o texto exige persistir o texto — e isso **vazaria**,
porque `Motivo: {reason}` **não passa por `redact()`** (`:5411` cru vs. `:5374-5376` redigido).

**`_tg_api` não tem teto de tempo real.** Medido: `urlopen(timeout=2)` retornou em **59,2s** contra
servidor lento — o timeout é por operação de socket e o `getaddrinfo` fica fora dele.

**`_tg_api` não consegue classificar erro.** `urlopen` levanta `HTTPError` e descarta o corpo JSON,
então não se distingue `message is not modified` (sucesso idempotente) de `message to edit not
found` (irrecuperável) de `429` (`retry_after`) de `409` (Conflict).

**Encurtar a janela de reaproveitamento ressuscitaria a pergunta dupla.** A TTL de 2× existe de
propósito. Precisa de **três** janelas.

**Dois testes codificam a invariante oposta:** `test_gatekeeper.py:991-995` exige zero edição no
timeout; `:1041-1048` exige zero rede e retorno <1s no prazo esgotado. Foram escritos
deliberadamente.

Outros bloqueantes relevantes: o `finally` sem blindagem converte decisão autenticada em perdida
(`:5803-5807` descarta a decisão numa exceção); `FileLease` **não é reentrante** (medido: segundo
`acquire` no mesmo pid falha após esperar o timeout inteiro); o wrapper do endurecimento devolve
`ask` **antes** de chamar a impl quando o lease falha; a store indexada por `cache_key` destrói o
túmulo quando o mesmo comando repete; nonce perdido se `sendMessage` sucede no servidor mas a
leitura HTTP levanta; `answerCallbackQuery` vale ~10-60s, então responder clique tardio descoberto
depois é impossível; ler updates pendentes e avançar o offset **apaga o update para todos**.

---

## 4. Decisões tomadas

| Decisão | Escolha | Consequência |
|---|---|---|
| Texto da expiração | **Guardar o texto e editar** | Obriga corrigir que `reason` não passa por `redact()`, senão o motivo vai em claro para o disco |
| Fase 0 (`_tg_api`) | **Incluir agora** | Toca o transporte de todas as chamadas remotas, inclusive o fluxo de decisões que funciona |

---

## 5. Plano aprovado

### Máquina de estados

Indexada por **nonce**, não por `cache_key`.

```
(sem registro) ──► pending ──► answered_remote        (CAS, callback autenticado)
                     │
                     └──► expired ──► cleaned         (teclado removido, confirmado)
                                 └──► unrecoverable   (Telegram: não editável)
```

`deciding` não existe: um só consumidor em processo sob o lease, e o CAS a partir de `pending`
**é** a reivindicação — callback duplicado encontra `answered_remote` e é respondido
idempotentemente sem agir. `answered_terminal` não é observável.

**Três janelas:** espera = `ts + T`; anti-reenvio = `2T`; túmulo = ~25h por nonce, mais uma **fila
de limpeza sem prazo**, retida até `cleaned` ou `unrecoverable`.

### Fases

**Fase 0 — `_tg_api` utilizável.** Capturar `HTTPError`, ler o corpo, devolver
`{ok, error_code, description, parameters}`. Teto de parede real com relógio próprio. Classificador:
benigno (`message is not modified`), terminal (`message to edit not found`, `message can't be
edited`), retentável (`429` + `retry_after`), conflito (`409`). Revisar chamadores que hoje
dependem de exceção.

**Fase 1 — estado persistido + redação do motivo.** `reason` passa por `redact()`. Registro
indexado por nonce, com `state` e o texto já redigido, gravado **antes** do `sendMessage`. CAS
dentro do closure de mutação, sob `FileLease("remote-asks")`. Permissão restrita via
`suite_core.paths.secure_permissions`.

**Fase 2 — finalizar na expiração.** `finally` no padrão do `_question_ask_remote`, com
`try/except` interno e flag `decided` local. Com texto: `editMessageText` + `⏳ Expirada — responda
no terminal` + teclado vazio. Sem texto: só `editMessageReplyMarkup`. Uma chamada, teto de 2s,
desistência silenciosa.

**Fase 3 — varredura da fila.** Só no ramo `else` (onde já há rede). Uma edição por invocação, com
backoff guiado pela classificação da Fase 0. **Nunca** no `UserPromptSubmit` (`timeout: 10` contra
420 dos outros — `install.py:316` e vizinhança) nem no caminho rápido de prazo esgotado.

**Fase 4 — callback tardio e 409.** `answerCallbackQuery` só dentro do laço em execução. Não ler
updates pendentes antes do envio. Tratar `409`, que hoje vira `sleep(1); continue` queimando o
prazo.

**Fase 5 — testes, doc, implantação.** Suítes → `install.py --non-interactive --no-config --force
--components both` → verificar cópia instalada → `suite_cli.py doctor`.

### Testes mínimos

| Caso | Como fica honesto |
|---|---|
| timeout sem interação | `editMessageText` com texto de expiração + teclado vazio, `state=cleaned` |
| callback antes do timeout | `answered_remote`, decisão preservada, zero edição de expiração |
| callback exatamente no timeout | relógio injetado. Regra: honrado se o `getUpdates` **começou** antes do prazo **e** o CAS a partir de `pending` vencer |
| callback depois do timeout | nonce em túmulo com `state != pending` → ignorado |
| terminal simultâneo ao callback | **não observável como descrito.** Testa a invariante da store: depois de `expired`, nenhum CAS produz decisão remota |
| edição falha | cada classe de erro: benigno→`cleaned`, terminal→`unrecoverable`, 429→respeita `retry_after` |
| reinício antes do timeout | `pending` com prazo futuro → reaproveita, não reenvia |
| reinício depois da expiração | `expired` dentro da janela anti-reenvio → `ask` sem reenviar; varredura finaliza |
| callback duplicado | segundo encontra `answered_remote` → ack idempotente |
| mensagens antigas com botões | registro sem texto → varredura remove só o teclado |

Os dois testes atuais com a invariante oposta serão reescritos **com justificativa no CHANGELOG**.

### Limite honesto

O `finally` **não roda** em `TerminateProcess`/`SIGKILL` — timeout de 420s do hook ou `Esc`. A Fase
2 é necessária mas insuficiente; a varredura é o backstop e só roda no próximo pedido remoto.

---

## 6. Pesquisa: o Claude Code já faz "os dois ao mesmo tempo"

### Channels + permission relay — o mecanismo

Citação literal da doc:

> "When Claude calls a tool that needs approval, the local terminal dialog opens and the session
> waits. A two-way channel can opt in to receive the same prompt in parallel and relay it to you on
> another device. **Both stay live: you can answer in the terminal or on your phone, and Claude Code
> applies whichever answer arrives first and closes the other.**"

| Peça | Detalhe |
|---|---|
| Capacidade | `capabilities.experimental['claude/channel/permission'] = {}` |
| Ida | `notifications/claude/channel/permission_request` → `request_id` (5 letras minúsculas, sem `l`), `tool_name`, `description`, `input_preview` |
| Volta | `notifications/claude/channel/permission` → `request_id` + `behavior: allow\|deny` |
| Cobertura | só aprovação de ferramenta (`Bash`, `Write`, `Edit`). **Não** relaya confiança de projeto nem consentimento de MCP |
| ID errado | descartado em silêncio; diálogo continua aberto |
| Formato errado | cai como mensagem normal para o Claude |

O relay já implementa a máquina de estados do plano acima — do lado do Claude Code.

### O plugin oficial de Telegram usa botões

Do fonte (`external_plugins/telegram/server.ts`):

```ts
const text = `🔐 Permission: ${tool_name}`
const keyboard = new InlineKeyboard()
  .text('See more', `perm:more:${request_id}`)
  .text('✅ Allow', `perm:allow:${request_id}`)
  .text('❌ Deny', `perm:deny:${request_id}`)
```

E ao responder, edita a mensagem com o resultado e remove os botões — comentário do fonte:
*"so the same request can't be answered twice and the chat history shows what was chosen"*.

O handler de callback **engole qualquer callback que não seja o dele**:

```ts
const m = /^perm:(allow|deny|more):([a-km-z]{5})$/.exec(data)
if (!m) { await ctx.answerCallbackQuery().catch(() => {}); return }
```

Grupos são excluídos de propósito ("single-user mode for official plugins"); só DMs da allowlist.

### Remote Control — a alternativa sem flag

`claude --remote-control`, ou `/config` → **Enable Remote Control for all sessions = true** (é a
única das duas que **dispensa flag**). Cobre permissões: `/config` → **Push when actions required**
é descrito como *"for permission prompts and questions"*, e a doc menciona a notificação
**"Approve tool calls from your phone"**. Superfície: app do Claude / claude.ai, **não** Telegram.

⚠️ Para o relay de channels a doc afirma explicitamente *"whichever answer arrives first and closes
the other"*. Para Remote Control **não** soletra isso — é inferência, **não testada**.

### `--permission-prompt-tool`

Existe na 2.1.220, mas **só em modo não-interativo** (`-p`): *"Specify an MCP tool to handle
permission prompts in non-interactive mode."* **Substitui** o prompt, não o duplica.

### Referências

- https://code.claude.com/docs/en/channels
- https://code.claude.com/docs/en/channels-reference (seção `#relay-permission-prompts`)
- https://code.claude.com/docs/en/remote-control
- https://code.claude.com/docs/en/cli-reference
- https://github.com/anthropics/claude-plugins-official/tree/main/external_plugins/telegram
- https://core.telegram.org/bots/api#getupdates (retenção de 24h)
- https://core.telegram.org/bots/api#deletemessage (48h é do `deleteMessage`, **não** do `editMessageText`)

---

## 7. Dados medidos nesta investigação

| Medição | Resultado |
|---|---|
| `--permission-prompt-tool` / `--channels` / `--dangerously-load-development-channels` | existem na 2.1.220 (`argument missing` vs. `unknown option` para flag inventada) |
| Variável de ambiente de channels | **não existe** (verificado na doc de env-vars) |
| Chave de settings para opt-in de channel | **não existe**; doc: *"no channel runs until a user opts it in for the session with `--channels`"* |
| `claude plugin install` / `plugin marketplace add` | **existem como subcomando de CLI**, com `--scope` e `--config` ("stored via the same path as the interactive `/plugin configure` flow") |
| Canal-sonda sob `claude -p` + flag de desenvolvimento | **conecta** (`{"tag":"connected"}` no log) — a flag não bloqueia o spawn em headless |
| Relay sob `claude -p` com `ask` forçado por regra | **não dispara**: resultado foi `permission_denials` preenchido. Sem TTY não há diálogo, logo não há o que relayar |
| Camada de permissão vs. hook | o gatekeeper auto-aprovou `ls -1` e **nenhum diálogo abriu** — o relay só vê o que o guardião escala para `ask` |
| Bun | 1.3.8 instalado |
| `fakechat` | **não** implementa relay de permissão; só Telegram e Discord |

**Conclusão do teste:** o relay só é verificável em **sessão interativa com humano no prompt**.
Agente em background não consegue concluir.

---

## 8. O híbrido de um bot — o que é possível

| Quem | O quê |
|---|---|
| Relay (Claude Code) | diálogo do terminal aberto, primeira resposta vence, ID validado, tardio/duplicado descartado |
| Suite | mensagem de contexto: tier + motivo do LLM + detalhe redigido |

**Um bot só funciona**, com uma condição: a suite passa a **só enviar, nunca pescar**. O conflito é
**409** em dois `getUpdates` no mesmo token; `sendMessage` não conflita com polling.

**O que se perde:**

- **Botão "Allow + Autônomo"** — impossível com um bot e o plugin intocado: o plugin é o único
  poller e engole callbacks que não sejam dele. Alternativas: segundo bot, ou canal próprio.
- **Redação de segredo no `input_preview`** — o relay sanitiza para exibição (caracteres de direção,
  teto de 3.500 code points) mas **não redige segredo**. Hoje a suite manda `redact(command)`.
  Um `curl -H "Authorization: Bearer sk-ant-…"` iria em claro. **Regressão nesse canal.**
- **Ligação entre as duas mensagens** — o hook roda antes de o diálogo abrir, então não conhece o
  `request_id`. As duas mensagens ficam correlacionadas só por adjacência.

**O que se ganha:** prompt no terminal **imediato** (hoje o hook bloqueia até 60s em silêncio), sem
timeout, resposta nos dois lados, e o bug dos botões órfãos **impossível** (a suite deixa de ter
teclado). O botão "Local" perde sentido — ele só existia porque o prompt do terminal não aparecia.

**Ordem das mensagens:** contexto (suite, do hook) primeiro; acionável (relay) depois.

### Custos operacionais

Bun instalado; `--channels` em toda sessão; research preview (*"the `--channels` flag syntax and
protocol contract may change"*); não disponível em Bedrock/Vertex/Foundry; `AskUserQuestion` e
elicitações MCP continuam na suite (e já funcionam), então dois modelos convivem.

---

## 9. O alias que torna a flag invisível

No PowerShell, `Set-Alias` **não aceita argumentos**. Precisa ser função no `$PROFILE`:

```powershell
function claude {
    # -p nao abre dialogo de permissao, entao nao vale subir um canal
    if ($args -contains '-p' -or $args -contains '--print' -or $env:GATEKEEPER_INSIDE -eq '1') {
        & "$env:USERPROFILE\.local\bin\claude.EXE" @args
    } else {
        & "$env:USERPROFILE\.local\bin\claude.EXE" `
            --channels plugin:telegram@claude-plugins-official @args
    }
}
```

A chamada continua sendo `claude`. Função é nível de shell: **não** afeta git-bash, cmd, scripts,
nem o filho headless da suite, que resolve o binário por caminho absoluto (`_resolve_claude_cli()`).

**Não usar shim no PATH:** um `claude` que sombreia o binário afetaria todas as invocações, e
`_resolve_claude_cli()` faz `shutil.which("claude")` primeiro — acharia o shim e a flag vazaria para
dentro do filho headless, subindo um processo Bun por chamada.

---

## 10. Prompt de teste manual (para você rodar)

Pré-requisito crítico do desenho de um bot: **desligar o ask remoto da suite** antes, senão os dois
pollers brigam (409). Deixar `GATEKEEPER_REMOTE` vazio no `settings.json`.

```powershell
claude plugin marketplace add anthropics/claude-plugins-official
claude plugin install telegram@claude-plugins-official --scope user
claude --channels plugin:telegram@claude-plugins-official
```

Dentro da sessão:

```
/telegram:configure <token do bot>
# manda qualquer mensagem ao bot -> ele responde com um codigo
/telegram:access pair <codigo>
/telegram:access policy allowlist
```

Depois, provocar uma permissão que o guardião escale para `ask` e verificar:

1. o diálogo abre no terminal **e** chega `🔐 Permission: Bash` com `[See more] [✅ Allow] [❌ Deny]`?
2. tocar **Allow** no celular → o diálogo do terminal **fecha**?
3. repetir e responder **no terminal** → a mensagem do Telegram para de agir e mostra o resultado?
4. tocar um botão **depois** de já ter respondido no terminal → nada muda?

Se os quatro confirmarem, a doc está correta e o arranjo funciona.

---

## 11. Prompt para a migração (sessão futura)

```
Migrar o gatekeeper-suite para o híbrido relay + suite com UM bot, conforme
docs/context/permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md.

Resultado esperado:
- a suite para de PESCAR o Telegram no fluxo de permissão (só envia), para não
  conflitar 409 com o poller do plugin oficial no mesmo token;
- o hook continua decidindo allow/ask/deny e, quando decidir ask, envia UMA
  mensagem de contexto sem botões: tier + motivo do LLM + detalhe redigido;
- a ação (Allow/Deny) fica com o plugin oficial via permission relay;
- `AskUserQuestion` e elicitação MCP continuam como estão hoje (funcionam);
- o instalador oferece: instalar/configurar o plugin pela CLI, escrever a função
  do alias no $PROFILE (com a guarda de -p), e deixar GATEKEEPER_REMOTE vazio.

Antes de codar:
1. confirmar com teste manual que o relay se comporta como documentado (seção 10);
2. decidir o que fazer com "Allow + Autônomo", que não sobrevive a um bot só;
3. avaliar a regressão de redação: o input_preview do relay NÃO é redigido.

Restrições: só gatekeeper.py vai para <config>/hooks/; suite_core é importável
de lá; painel de revisão antes de aprovar o plano.
```

---

## 12. Pendências e riscos

| Nível | Item |
|---|---|
| **ALTO** | **Rotação do token do bot** — vazou no histórico do PowerShell e segue válido. `/revoke` no BotFather → `install.py --configure-only` → limpar PSReadline |
| **ALTO** | Fase 0 toca o transporte de todas as chamadas remotas, inclusive o fluxo de decisões que funciona |
| MÉDIO | Regressão de redação se migrar: `input_preview` do relay não é redigido |
| MÉDIO | Channels em research preview — contrato pode mudar |
| MÉDIO | `FileLease` não é reentrante; wrapper do endurecimento devolve `ask` antes da impl quando o lease falha |
| BAIXO | Correlação por adjacência entre as duas mensagens, sob chamadas concorrentes |

### Defeito conhecido já registrado no CHANGELOG

`SESSION_FILE`/`LOG_FILE` foram corrigidos nesta sessão para respeitar `CLAUDE_CONFIG_DIR` — antes
só a cópia instalada resolvia certo, e rodar o fonte direto escrevia no diretório do usuário.
