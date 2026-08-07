# Gate manual §1.1 — registro

Registro de execução do gate que destrava a Etapa B dos modos remotos. Ele existe porque a §1.1 do
[GAP de permissões remotas](permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md) exige sete
confirmações antes de qualquer linha do modo híbrido, e porque a §7 do mesmo documento mediu que
**agente em background não consegue concluí-lo**: o gate valida que tocar um botão no celular fecha
um diálogo aberto no terminal. Precisa de prompt interativo e de um dedo humano.

A Etapa A não depende disto. `legacy` é o default, o comportamento observável é o de sempre, e nada
do que já está commitado muda se o gate reprovar.

---

## Antes de começar

```powershell
python scripts/gate_manual.py --preparar
```

Confere Claude Code ≥ 2.1.216 e a existência de `--channels`, faz backup do `settings.json` e
esvazia `GATEKEEPER_REMOTE`.

**Por que desligar o remoto da suíte não é opcional.** O plugin oficial de Telegram assume um único
consumidor de `getUpdates` por token, e o ask remoto do gatekeeper também pesca. Os dois no mesmo
bot dão `409`, e o gate passaria a medir briga de poller em vez do relay.

**Use um token novo.** O passo `/telegram:configure` pede um; é o momento natural de usar o que
sair do BotFather depois de revogar o anterior.

## Roteiro

```powershell
claude plugin marketplace add anthropics/claude-plugins-official
claude plugin install telegram@claude-plugins-official --scope user
claude --channels plugin:telegram@claude-plugins-official
```

Na sessão:

```
/telegram:configure <token novo>
# mande qualquer mensagem ao bot — ele responde com um código
/telegram:access pair <codigo>
/telegram:access policy allowlist
```

Depois provoque algo que o guardião escale para `ask`.

> **Correção medida em 2026-08-06.** "Um `rm` num arquivo descartável" **não serve** — foi tentado
> duas vezes e liberou nas duas:
>
> | Tentativa | Resultado |
> |---|---|
> | `rm .../scratchpad/alvo-1.txt` | `← allow \| [Pre-filtro] rm de arquivos temporarios/log nao-sensiveis` |
> | `rm <repo>/alvo-gate-a` (sem extensão) | escapou do pré-filtro, mas `← allow \| [ollama] não há sinais de remoção recursiva, sudo ou alteração de sistema` |
>
> O whitelist de `rm` (`gatekeeper.py:1965-1989`) exige as três condições: sem `-r`/`--recursive`,
> sem wildcard, e todo path com extensão segura **ou** palavra temporária no caminho. Um `rm` que
> escape dele ainda cai no classificador, que também libera remoção simples e não-recursiva.
>
> **Use uma regra `ask` nativa** de `settings.json` (`permissions.ask`) — determinística, sem
> variância de LLM. Hoje são três: `Bash(git push*)`, `Bash(curl*)`, `Bash(rm -rf*)`. A terceira é
> a adequada: `rm -rf <arquivo descartável untracked>`, path literal, sem glob. O `-r` também
> derruba o whitelist do pré-filtro, então a escalada é garantida pelos dois caminhos.

---

## Ambiente

| | |
|---|---|
| Data | 2026-08-06 |
| Claude Code | 2.1.223 (≥ 2.1.216 exigido; `--channels` presente) |
| Plugin telegram | 0.0.6 — `telegram@claude-plugins-official`, escopo user |
| SO / shell | Windows 11 build 10.0.26200 / PowerShell 5.1 + Git Bash (MINGW64) |
| `GATEKEEPER_REMOTE` durante o teste | vazio — `""` em `settings.json` e em `os.environ`; `--preparar` rodou (backup `settings.json.gate-manual.bak`, 06/08 12:25) |

Sessão sob teste: PID 252216, `claude.exe --channels plugin:telegram@claude-plugins-official`.
Servidor do canal: PID 238316 (`bun run --cwd .../telegram/0.0.6 start`).
Allowlist do canal: `dmPolicy=allowlist`, único remetente `6113579726`.

## Os sete itens

O roteiro da §10 traz quatro checagens; a §1.1 exige sete. Os itens **6 e 7 não estão escritos lá**
e precisam dos passos indicados.

### 1. O diálogo abre no terminal

- [x] confirma
- Evidência: `gatekeeper.log`, 2026-08-06:

  ```
  [21:00:06] → PermissionRequest | Bash | C:\Users\gvome\Documents\GitHub\gatekeeper-suite
  [21:00:06] [NATIVA] PermissionRequest apos allow: regra nativa pediu decisao → fluxo de resolucao
  [21:00:06] ← ask | [ollama] ... | [NATIVA] a plataforma exige decisao para esta chamada
             (regra 'ask' sobrepoe o allow do hook)
  ```

  Diálogo permaneceu aberto de 21:00:06 até ~21:05, quando foi interrompido no terminal.

### 2. A permissão chega ao Telegram com os botões esperados

Esperado: `🔐 Permission: Bash` com `[See more] [✅ Allow] [❌ Deny]`.

- [x] confirma
- Evidência: operador confirmou o formato exato — `🔐 Permission: Bash` com os três botões
  `[See more] [✅ Allow] [❌ Deny]`. Relay de saída funciona.

### 3. `Allow` no Telegram fecha o diálogo do terminal

- [ ] confirma → **REPROVADO**
- Evidência: operador tocou `✅ Allow` no celular. O plugin **recebeu e processou** o callback —
  a mensagem no Telegram foi editada confirmando a decisão. O diálogo do terminal **não fechou**;
  seguiu bloqueado por ~5 min até interrupção manual. A decisão não chegou ao resolvedor de
  permissão da sessão.

  Causas alternativas descartadas:

  | Hipótese | Como foi descartada |
  |---|---|
  | Briga de poller (`409`) | Últimos quatro `409` em `gatekeeper.log` às 02:15, 02:30, 08:18 e **14:46**; nenhum na janela 21:00–21:05. Sessão subiu 20:25. |
  | Remoto da suíte interceptou | `GATEKEEPER_REMOTE=""`; `gatekeeper_remote_asks.json` com mtime **19:05:42**, ~2 h antes do ask. Não foi escrito durante o teste. |
  | Callback não entregue | Refutada pelo próprio sintoma: a mensagem foi editada, logo o servidor do canal recebeu e tratou o callback. |
  | Callback expirado | Toque ocorreu dentro da janela de ~5 min; sem aviso `query is too old` no cliente. |

  Conclusão: a falha está na **correlação callback → sessão**, não no transporte.

### 4. Responder no terminal desativa ou encerra a mensagem remota

Provoque outro `ask` e responda no terminal.

- [ ] confirma → **REPROVADO**
- Evidência: `ask` nativo às **21:28:52** (`rm -rf alvo-gate-b`), respondido `Allow` no terminal —
  o comando executou. No Telegram a mensagem **continuou ativa, com os botões clicáveis**, como se
  o pedido seguisse pendente. Não há caminho de invalidação da mensagem remota quando a decisão
  vem do terminal.

### 5. Um callback posterior não muda a decisão

Depois de já ter respondido no terminal, toque um botão no Telegram.

- [x] confirma — nada muda **na decisão**, mas ver ressalva
- Evidência: com o pedido das 21:28:52 já resolvido no terminal, o operador tocou um botão da
  mensagem ainda ativa. A sessão **não foi afetada** — `gatekeeper.log` na janela 21:28:52→21:31
  não registra segunda resolução de permissão nem tool injetada (as entradas de 21:29:45, 21:30:05
  e 21:30:58 são comandos do próprio roteiro de verificação). A decisão é imutável depois de
  tomada. ✅
- **Ressalva:** o plugin editou a mensagem confirmando a decisão que ele **não** aplicou.

### Padrão que une os itens 3, 4 e 5

Os três medem o mesmo defeito por ângulos diferentes: **a confirmação exibida no Telegram não
carrega informação sobre a decisão ter surtido efeito.** O plugin edita a mensagem para "confirmado"
tanto quando não resolveu nada (item 3 — terminal seguiu travado) quanto quando o terminal já havia
resolvido por conta própria (item 5). Somado ao item 4 — a mensagem nunca é invalidada pela via
local — o resultado é que **o estado mostrado no celular é decorativo**.

Para a Etapa B isso é mais forte que "o relay tem um bug": não existe, no plugin oficial, o canal de
retorno callback → sessão de que o modo híbrido depende. O broker deixa de ser detalhe de
implementação e vira requisito.

### 6. `Deny` local também encerra a mensagem remota

**Não coberto pela §10.** Repita o item 4 negando no terminal, em vez de permitir. O caminho de
recusa pode ter tratamento diferente do de aprovação, e é o que menos se exercita por acidente.

- [ ] confirma → **REPROVADO**
- Evidência: `ask` nativo às **21:33:53** (`rm -rf alvo-gate-c`), respondido `Deny` no terminal.
  A recusa surtiu efeito local — `alvo-gate-c` sobreviveu, verificado por `ls`. No Telegram,
  relato do operador: *"nada mudou, a mensagem não foi desativada e os botões continuam
  aparecendo"*.

  **O caminho de recusa não tem tratamento diferente do de aprovação.** A hipótese que motivava
  este item — de que `Deny` pudesse percorrer código distinto e ser o menos exercitado — foi
  testada e refutada: itens 4 e 6 falham de forma idêntica. A mensagem remota sobrevive ativa a
  qualquer decisão local, seja ela permitir ou negar.

### 7. Duas sessões simultâneas não trocam permissões entre si

**Não coberto pela §10, e o de maior consequência.** Abra dois terminais com o mesmo comando,
provoque um `ask` em cada um, e responda no Telegram observando qual sessão recebe cada resposta.

O plugin oficial assume um consumidor de `getUpdates` por token e **descarta callbacks fora do
namespace dele**. Se as sessões trocarem permissões, o desenho da Etapa B muda: o broker deixa de
ser detalhe de implementação e passa a ser o único jeito de manter sessões separadas.

- [ ] sessão A respondeu apenas ao seu próprio pedido → **não verificável**
- [ ] sessão B idem → **não verificável**
- Evidência: a premissa do item não se sustenta — **nenhuma sessão responde a resposta remota**,
  então não há o que trocar entre elas. O que a execução mediu é um modo de falha diferente e mais
  consequente.

  **Despejo exclusivo do token.** Com a sessão A já rodando, subir a sessão B com o mesmo comando
  produziu:

  | Observação | Antes da B | Depois da B (21:39:10) |
  |---|---|---|
  | `bot.pid` | `238316`, mtime 20:29:11 | `403584`, mtime **21:39:10** |
  | Servidor de canal da A (PID 238316) | vivo | **morto** |
  | Servidores `bun` vivos | 1 | 1 (PID 73920) — não é o da A |
  | MCP `plugin:telegram:telegram` na sessão A | conectado | **desconectado** |
  | `ask` da sessão A chegando ao Telegram | sim (21:00, 21:28, 21:33) | **não chegou** |
  | `ask` da sessão B chegando ao Telegram | — | chegou |

  Há **um servidor de canal por token**, com `bot.pid` compartilhado. A segunda sessão reescreveu
  o pidfile, o servidor da primeira morreu, e a sessão A perdeu o relay **em silêncio**: nenhum
  erro foi exibido na sessão A, o pedido dela simplesmente nunca apareceu no celular. Uma sessão
  que perde o canal não tem como saber disso.

  Ressalva de medição: `gatekeeper.log` continuou com **4** ocorrências de `409` (última 14:46:21,
  anterior à sessão). Isso **não** prova ausência de conflito — o remoto da suíte estava desligado,
  logo esse log não captura erro de polling do plugin oficial. Só se pode afirmar que nada foi
  registrado ali.

  **Cross-check decisivo.** Tocar `✅ Allow` na mensagem da sessão B — a **dona** do canal naquele
  momento — desativou a mensagem e exibiu `allowed`, mas **a sessão B permaneceu travada pedindo
  permissão**. A falha de correlação callback → sessão independe de qual sessão detém o token: ela
  é universal.

---

## Resultado

- [ ] **Os sete confirmam** — a Etapa B está destravada. Próximo passo: fase 7 do plano.
- [x] **Algum falhou** — parar. A §1.1 manda não implementar o híbrido, não alterar o legado, e
  produzir relatório com versões, comandos e divergências. Anote abaixo qual item, o que aconteceu
  e o que se esperava.

**Placar: 3 confirmam, 3 reprovam, 1 não verificável. A Etapa B permanece travada.**

| Item | Resultado |
|---|---|
| 1. Diálogo abre no terminal | ✅ confirma |
| 2. Permissão chega ao Telegram com os botões | ✅ confirma |
| 3. `Allow` remoto fecha o diálogo local | ❌ **reprova** |
| 4. Resposta local desativa a mensagem remota | ❌ **reprova** |
| 5. Callback posterior não muda a decisão | ✅ confirma (com ressalva) |
| 6. `Deny` local desativa a mensagem remota | ❌ **reprova** |
| 7. Duas sessões não trocam permissões | ⚠️ não verificável — premissa vazia; mediu despejo de token |

## Divergências

**D1 — Não existe canal de retorno callback → sessão.** *Esperado:* tocar `✅ Allow` no Telegram
fecha o diálogo do terminal (item 3). *Ocorrido:* o plugin recebe o callback, edita a mensagem para
`allowed`, e a sessão nunca é notificada; o diálogo fica aberto até intervenção local. Verificado
com a sessão sozinha (21:00:06) e repetido no cross-check com a sessão dona do canal — **falha nos
dois casos**. Descartadas: briga de poller, interceptação pelo remoto da suíte, callback não
entregue, callback expirado.

**D2 — A confirmação exibida no Telegram é decorativa.** O plugin edita a mensagem para
"confirmado" tanto quando não resolveu nada (D1) quanto quando o terminal já havia resolvido por
outra via (item 5). O estado mostrado no celular não carrega informação sobre a decisão ter surtido
efeito. É pior que ausência de feedback: é feedback afirmativo e falso.

**D3 — A mensagem remota nunca é invalidada pela via local.** *Esperado:* responder no terminal
encerra ou desativa a mensagem no Telegram (itens 4 e 6). *Ocorrido:* a mensagem sobrevive ativa,
com botões clicáveis, tanto após `Allow` quanto após `Deny` local. A hipótese de que o caminho de
recusa teria tratamento distinto foi testada e refutada — 4 e 6 falham identicamente. Consequência:
botões vivos de pedidos já resolvidos acumulam no histórico do chat.

**D4 — Duas sessões não coexistem; a última despeja a primeira, em silêncio.** *Esperado pela
§1.1:* risco de sessões trocarem permissões entre si. *Ocorrido:* risco diferente. Há um servidor
de canal por token com `bot.pid` compartilhado; a segunda sessão reescreve o pidfile, mata o
servidor da primeira e assume o token. A sessão despejada **não recebe erro algum** — seus pedidos
apenas deixam de chegar ao celular. Um operador em duas sessões perde o relay de uma delas sem
qualquer sinal.

**D5 — O roteiro de provocação deste documento estava errado.** "Um `rm` num arquivo descartável"
não escala para `ask`; liberou nas duas tentativas. Corrigido na seção *Roteiro* — usar regra `ask`
nativa (`rm -rf`). Custou duas rodadas de execução.

## Consequência para o desenho da Etapa B

D1 é bloqueante e não é contornável por configuração: o modo híbrido pressupõe um retorno
callback → sessão que **o plugin oficial não oferece**. D4 remove a saída de "uma sessão por vez
resolve o problema" — sem broker, a segunda sessão quebra a primeira silenciosamente.

O broker deixa de ser detalhe de implementação e passa a ser **requisito de viabilidade**: ele
precisa possuir o token, multiplexar as sessões e devolver a decisão a quem pediu. Enquanto isso
não existir, `legacy` continua sendo o único modo com comportamento correto.

Nada da Etapa A foi alterado por esta execução.

## O que este gate NÃO respondeu, e por que isso decide o plano

O gate mediu o **plugin oficial**. O plano da Etapa B nunca previu usá-lo: a fase 10 constrói um
channel próprio (`channels/gatekeeper-telegram-hybrid/`), e o GAP já dizia, na §6, para não usar o
plugin oficial inalterado em produção. Então D1 admite duas leituras muito diferentes:

| Leitura | Consequência |
|---|---|
| **O plugin não implementa** o retorno callback → sessão | D1 é defeito dele. Um channel próprio que resolva o `permission_request` fecha o buraco, e o plano segue com o broker promovido a requisito |
| **O mecanismo não oferece** esse retorno a channel nenhum | A Etapa B é inviável como desenhada. Não adianta broker: nada consegue devolver a decisão à sessão |

A execução não distingue as duas. O cross-check — tocar `Allow` na sessão dona do canal e ela
seguir travada — mostra que o problema não é *qual* sessão detém o token, mas não diz se o
protocolo tem o caminho de volta.

A favor da primeira leitura: um "permission relay" cujo channel não pudesse resolver o pedido não
teria função. Contra: channels estão em research preview e a documentação não é contrato.

### Gate menor, proposto

Um channel mínimo — dezenas de linhas, não a fase 10 inteira — que receba `permission_request` e
responda `allow`. Se o diálogo do terminal fechar, D1 é do plugin e o plano vive. Se não fechar com
um channel próprio respondendo diretamente, o plano morre e a decisão passa a ser outra: manter
`legacy` como único modo e remover o híbrido do roadmap.

Isto é barato e decide tudo o que vem depois. **Deve ser feito antes de qualquer linha da fase 7**,
que hoje é o próximo passo do plano e assume viabilidade que este gate não estabeleceu.

---

## Execução da sonda, 2026-08-06 23:33 — dois achados que reformulam o plano

A sonda não chegou a medir o que foi construída para medir, e o que apareceu no lugar vale mais.

### D6 — A política da organização proíbe channels manuais

Com `--channels server:permission-probe` e depois com
`--dangerously-load-development-channels server:permission-probe`, a mesma recusa:

```
blocked by org policy (server:permission-probe)
Inbound messages will be silently dropped
Have an administrator set channelsEnabled: true in managed settings
```

A flag não contorna. O aviso nomeia a entrada `server:` e o `plugin:` do marketplace oficial
continuou operando, o que é consistente com o `strictKnownMarketplaces` da versão 2.1.223: channels
de marketplace conhecido passam, servidores manuais não.

Consequência para o roadmap, independente de tudo o mais: **o channel próprio da fase 10 é um
servidor manual.** Nesta organização ele não sobe sem um administrador ligar `channelsEnabled`.
A viabilidade do híbrido por channels deixa de ser questão técnica e passa a ser questão de
política corporativa.

Efeito colateral registrado: o servidor `bun` do plugin oficial (PID 230100) continuou **vivo e
servindo** depois de `claude plugin disable`. Foi ele que entregou mensagens durante uma tentativa
em que o plugin estava desabilitado. D4 é mais amplo do que a medição original sugeria — o servidor
sobrevive não só à troca de sessão, mas ao desligamento do próprio plugin, sem sinal na interface.

### D7 — O caminho de volta existe, e não é o relay: é o hook `PermissionRequest`

Durante a tentativa acima, com a sonda bloqueada e o plugin desabilitado, uma permissão foi
provocada. O que chegou ao celular não foi `🔐 Permission: Bash` — foi `guardian pede confirmacao`,
o formato do **modo legado da própria suíte**. E tocar `Allow` **destravou o terminal**.

`gatekeeper.log`:

```
23:33:55  → PermissionRequest | Bash | ...\sonda-relay
23:33:55  [NATIVA] PermissionRequest apos allow: regra nativa pediu decisao → fluxo de resolucao
23:35:53  [REMOTE] c9cdd1a3: pending -> answered_remote
23:35:54  [REMOTE] decisao remota autenticada: allow
23:35:54  ← allow | [REMOTE] aprovado remotamente pelo dono
```

Dois minutos entre o pedido e o toque, com o diálogo nativo aberto no terminal o tempo todo.

**Este é o item 3 do gate — o que reprovou com o plugin — funcionando.** Por outra via: o hook
`PermissionRequest`, que a suíte já registra (`install.py`) e já trata (`gatekeeper.py:3044`), e que
devolve a decisão pelo protocolo de hooks em vez de pelo relay de channels.

O que o plano atribuía ao modo híbrido — diálogo local imediato, pedido no Telegram em paralelo,
primeira resposta válida vence — **foi observado hoje, em `legacy`, sem broker, sem channel e sem
OTel**. O diálogo apareceu em 23:33:55 e não esperou os 220s do `REMOTE_TIMEOUT` desta instalação.

### O que isto não estabelece

Uma execução. Três perguntas ficam abertas, e são as mesmas do gate original aplicadas ao caminho
que funciona em vez do que falhou:

1. respondendo **no terminal** primeiro, a mensagem do Telegram é encerrada? (itens 4 e 6);
2. sem resposta nenhuma, o hook segura o processo por `REMOTE_TIMEOUT` inteiro — e isso prende a
   sessão ou só uma thread?
3. duas sessões simultâneas: o `FileLease("telegram-poll")` basta, ou reaparece disputa?

Se as três responderem bem, a Etapa B como desenhada — broker, channel, OTel, launcher, fases 7 a
13 — deixa de ser necessária para o benefício principal, e o esforço passa a ser justificado apenas
pelo que sobra: não bloquear o processo do hook, e cobrir `AskUserQuestion` e a elicitação MCP, que
o relay não cobria de qualquer maneira.

**Próximo passo recomendado:** medir as três perguntas acima em `legacy`, que não precisa de
channels, não esbarra na política da organização e usa código já instalado. É mais barato que a
sonda e mede o caminho que demonstrou funcionar.

---

## Ao terminar, em qualquer caso

```powershell
python scripts/gate_manual.py --restaurar
```

Religa `GATEKEEPER_REMOTE` a partir do backup. Esquecer disto deixa o remoto da suíte desligado em
silêncio, e o sintoma aparece dias depois como "o Telegram parou de avisar". Confira com
`python suite_cli.py doctor`.

O plugin oficial pode ficar instalado — ele só age quando a sessão sobe com `--channels`. Se
preferir tirá-lo:

```powershell
claude plugin uninstall telegram@claude-plugins-official
```
