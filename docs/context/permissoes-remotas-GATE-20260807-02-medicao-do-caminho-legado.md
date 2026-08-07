# Medição do caminho legado — as três perguntas que decidem a Etapa B

Em 2026-08-06 o [gate manual §1.1](permissoes-remotas-GATE-20260806-01-registro-do-gate-manual.md)
reprovou o relay por channels, e no meio da apuração apareceu o D7: **o hook `PermissionRequest`
já entrega, em `legacy`, o comportamento que o plano atribuía ao modo híbrido.** Diálogo local
imediato, pedido no Telegram em paralelo, e o `Allow` do celular destravando o terminal — medido,
com o log inteiro registrado lá.

Uma execução não fecha a questão. Este documento mede as três coisas que faltam, e a resposta delas
decide se as fases 7 a 13 continuam justificadas.

Por que aqui e não por channels: `legacy` usa código já instalado, não precisa de `--channels`, e
não esbarra na política da organização que barrou a sonda (D6). É o caminho que demonstrou
funcionar.

---

## O que o código já promete, e portanto não precisa ser descoberto

Ler antes de medir evita gastar rodada com o que está escrito:

| Peça | O que faz | Onde |
|---|---|---|
| Resposta do hook | `PermissionRequest` devolve `{"decision": {"behavior": "allow"\|"deny"}}`, ou nada quando é `ask` | `gatekeeper.py:5460` |
| Limpeza do teclado | no `finally` do fluxo remoto | — |
| Backstop | `_remote_ask_sweep` retira o teclado de pedidos **vencidos** cuja limpeza não foi confirmada, no máximo 1 por invocação, com backoff | `gatekeeper.py:6192` |
| Buraco declarado | o `finally` **não roda quando o processo morre por SIGKILL** — timeout de 420s do hook, ou `Esc` do usuário | mesmo docstring |

Disto sai uma previsão verificável para a pergunta 1: responder no terminal provavelmente **não**
retira o teclado na hora. O registro só vira `expired` depois de `REMOTE_TIMEOUT`, e só então o
sweep o alcança — na **próxima chamada de ferramenta**, uma por vez. Se for isso, a mensagem fica
com botões vivos por `REMOTE_TIMEOUT` + o tempo até a próxima ferramenta.

Nesta instalação `GATEKEEPER_REMOTE_TIMEOUT` é **220s**, não o default 60. Considere isso ao
cronometrar.

---

## Preparação

Nada de desligar o remoto desta vez — é justamente ele que se quer medir. Confirme que está ligado
e em `legacy`:

```powershell
cd C:\Users\gvome\Documents\GitHub\gatekeeper-suite
python suite_cli.py doctor | Select-String "remote_mode|telegram"
```

Esperado: `remote_mode: legacy` e `telegram: configured`.

Mate o servidor `bun` órfão do plugin oficial, se ainda estiver de pé — ele disputa o token e
polui a medição:

```powershell
Get-CimInstance Win32_Process -Filter "Name='bun.exe'" |
  Where-Object { $_.CommandLine -match 'telegram' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

Deixe o log aberto numa janela à parte — ele é a evidência:

```powershell
Get-Content "$env:USERPROFILE\.claude\gatekeeper.log" -Wait -Tail 5
```

Use uma pasta descartável para provocar os pedidos, e a regra `ask` nativa (`rm -rf` em arquivo
descartável) — um `rm` comum é liberado pelo pré-filtro.

---

## Pergunta 1 — responder no terminal retira o teclado do Telegram?

**Passos.** Provoque o `ask`. Espere a mensagem chegar ao celular. Responda **no terminal**
(`1. Yes`). Depois, **sem tocar em nada no Telegram**, cronometre e faça uma chamada de ferramenta
qualquer a cada ~30s (pedir um `ls` serve) — o sweep só roda no caminho de uma ferramenta.

**Registre:**

| | |
|---|---|
| Hora da resposta no terminal | |
| Botões sumiram na hora? | sim / não |
| Se não: hora em que sumiram | |
| Quantas chamadas de ferramenta até sumirem | |
| Linhas `[REMOTE]` no log entre os dois momentos | |

**Como interpretar.** Botões vivos por até ~220s é o previsto pelo desenho, não defeito novo — mas
é UX ruim e, pior, é a janela em que um toque tardio pode acontecer. Se sumirem imediatamente, o
`finally` rodou, e a previsão acima está errada — o que também é bom saber.

**Complemento barato:** repita respondendo `2. No` no terminal. O gate anterior mostrou que
`Deny` e `Allow` percorrem o mesmo caminho no plugin; confirme se aqui é igual.

## Pergunta 2 — sem resposta nenhuma, o que prende?

**Passos.** Provoque o `ask` e **não responda em lugar nenhum**. Deixe correr, cronometrando.

**Registre:**

| | |
|---|---|
| Hora do pedido (log: `→ PermissionRequest`) | |
| O diálogo do terminal aceitou resposta durante a espera? | sim / não |
| Hora em que o hook devolveu (log: `←`) | |
| Decisão registrada | |
| A sessão ficou utilizável durante a espera? | sim / não |
| Mensagem do Telegram: virou o quê? | |

**Como interpretar.** O ponto não é o hook esperar — é se ele **prende a sessão**. Se o diálogo
local continua aceitando resposta durante toda a espera, o custo é um processo ocupado, não uma
sessão travada, e isso enfraquece bastante o argumento para o broker. Se a sessão fica inerte por
220s, o argumento se mantém de pé.

Atenção ao teto de 420s do hook: se o `REMOTE_TIMEOUT` de 220s for respeitado, ele devolve antes;
se algo passar de 420s, o processo é morto e o `finally` não roda — que é o buraco declarado.

## Pergunta 3 — duas sessões simultâneas

**Passos.** Dois terminais, duas pastas descartáveis diferentes. Provoque um `ask` em **A**;
enquanto a mensagem dele está viva no celular, provoque outro em **B**. Responda no Telegram
observando qual sessão reage.

**Registre:**

| | |
|---|---|
| A mensagem de B chegou ao celular? | sim / não |
| Ao responder o pedido de A, quem destravou? | A / B / ninguém |
| Ao responder o de B, quem destravou? | |
| Alguma sessão ficou sem receber, em silêncio? | |
| Ocorrências de `409` no log durante o teste | |
| `telegram-poll.lock` existiu durante o teste? | |

**Como interpretar.** Este é o item 7 do gate original, que lá não pôde ser testado por falta de
premissa. Aqui ele é testável. O `FileLease("telegram-poll")` serializa quem pesca, mas serializar
não é multiplexar: se as duas sessões pescam em turnos, uma pode consumir o update da outra. Se
cada uma receber só o seu, o lease basta e o broker perde a sua terceira justificativa.

---

## Decisão

| Resultado | Consequência |
|---|---|
| As três respondem bem | As fases 7 a 13 deixam de ser justificadas pelo benefício principal. Sobra o escopo estreito — não bloquear o processo do hook, e cobrir `AskUserQuestion` e a elicitação MCP, que o relay nunca cobriu. Replanejar a Etapa B em torno disso, ou encerrá-la |
| 1 falha, 2 e 3 passam | Defeito de UX com janela de toque tardio. Corrigir a limpeza no caminho local — pequeno, dentro do legado, sem broker |
| 2 falha (sessão presa) | O argumento do broker se mantém: o valor dele passa a ser não bloquear, não o relay |
| 3 falha (sessões se atrapalham) | O broker vira necessário por multiplexação, como o plano dizia — mas por outra razão que a original, e sem depender de channels |

Qualquer que seja, registre aqui e no `INDEX.md`. E note que **D6 não desaparece**: enquanto a
política da organização bloquear channels manuais, o desenho original da fase 10 continua
inviável nesta máquina, independentemente do que estas três perguntas responderem.

---

# Execução — 2026-08-07 00:13 a 00:20

Três pedidos, duas pastas. O log completo está no fim desta seção.

## P1 — responder no terminal **não** retira o teclado. Previsão confirmada.

Pedido às `00:14:39`, respondido no terminal. A mensagem no celular **permaneceu com os botões** e
só foi desativada por expiração. É exatamente o que o docstring de `_remote_ask_sweep` previa: a
resposta local mata o processo do hook, o `finally` não roda, e a limpeza fica para o sweep depois
de o registro vencer.

Não é defeito novo — é o buraco declarado, agora medido no caminho legado. Mas a janela é real: com
`REMOTE_TIMEOUT=220s`, são até quase quatro minutos de botões vivos para um pedido já decidido.

## P2 — a espera não prende a sessão, e revelou algo pior

Segundo pedido às `00:16:54`, na mesma sessão, sem resposta em lugar nenhum. **Não chegou ao
celular.** O log diz por quê, em duas linhas:

```
00:16:54  [REMOTE] pedido remoto ainda vivo; aguardando resposta sem reenviar
00:16:55  [REMOTE] getUpdates em conflito (409): outro poller no mesmo token
```

A primeira é a janela anti-reenvio funcionando como projetada (`gatekeeper.py:7108`): o pedido de
`00:14:39` ainda estava dentro do prazo, então não mandou uma segunda mensagem. Correto — mas o
efeito colateral é que **o segundo pedido ficou sem notificação nenhuma**, e nada no terminal disse
isso.

A segunda é o achado. Ver D8.

Sobre a pergunta como formulada: a sessão **não** ficou presa. O diálogo local continuou aceitando
resposta o tempo todo, e o hook devolveu `ask` sem travar nada. O custo é um processo ocupado, não
uma sessão inerte.

## P3 — a sessão nova funcionou; a antiga ficou para trás

Terceiro pedido às `00:19:45`, em `medicao-legado-2`, com o diálogo da primeira sessão ainda aberto.
Chegou ao celular, o toque destravou e fechou:

```
00:20:13  [REMOTE] ef912a5f: pending -> answered_remote
00:20:15  [REMOTE] decisao remota autenticada: allow
00:20:15  ← allow | [REMOTE] aprovado remotamente pelo dono
```

Não houve troca de permissões entre sessões — cada uma tratou o seu. Mas também não houve
coexistência: a sessão 1 ficou sem relay (P2) enquanto a 2 funcionava. O padrão é o mesmo do D4 do
gate anterior, por outra causa: **quem chega depois é atendido, quem estava antes fica em silêncio.**

---

## D8 — o laço do `remote_ask` legado pesca sem lease

`FileLease("telegram-poll")` aparece em três lugares de `gatekeeper.py`, e todos no contexto de
`_question_lease` (`:6537`, `:6548`). O laço de `getUpdates` do `_remote_ask_legacy` (`:7100` em
diante) **não o toma**.

Por isso o `409` das `00:16:55`: dois processos de hook da mesma máquina pescando o mesmo token ao
mesmo tempo. Não é o plugin oficial, não é outra máquina — é a suíte competindo consigo mesma.

Isto é a terceira justificativa do broker, e agora está medida em vez de suposta. Serializar por
lease resolveria a disputa; multiplexar resolveria também o D4/P3 — que uma sessão não fique sem
notificação porque outra chegou depois.

## D9 — escrita do store falha sob concorrência no Windows

```
00:19:47  AVISO remote-ask write: [WinError 5] Acesso negado:
          tmprxx_qh6k.tmp -> gatekeeper_remote_asks.json
```

O rename atômico falhou com dois processos disputando o arquivo. O erro é engolido — o fluxo
seguiu e o pedido funcionou —, mas um estado de permissão que não persiste é um estado que se
perde no próximo reinício. Aparece só sob concorrência, que é justamente o cenário do D8.

---

## Decisão

| Pergunta | Resultado |
|---|---|
| P1 — resposta local retira o teclado? | **não** — só por expiração, até ~220s |
| P2 — a espera prende a sessão? | **não** — mas o segundo pedido fica sem notificação |
| P3 — duas sessões coexistem? | **não** — a segunda é atendida, a primeira silencia |

**O D7 continua verdadeiro, com escopo estreito.** Para *um* pedido por vez, sem concorrência, o
caminho legado entrega o que o híbrido prometia: diálogo local imediato, pedido no celular, e o
toque destravando o terminal. Foi observado duas vezes, em sessões diferentes.

**Mas ele não sobrevive à concorrência**, e a causa está localizada: falta de lease no laço do
`remote_ask` (D8) e ausência de multiplexação (P3). São exatamente as duas coisas que o broker
existe para resolver — o que **revalida a Etapa B**, por multiplexação e exclusão mútua, e não pelo
relay, que o legado já faz.

Isso muda o que a Etapa B precisa ser. O plano original a justificava pelo relay e a construía sobre
channels; o relay já existe pelo hook, e channels estão bloqueados pela política da organização
(D6). Um broker que possua o token, serialize o `getUpdates` e entregue a decisão a quem pediu
resolve D8, P3 e D4 **sem depender de channels** — e é bem menor que as fases 7 a 13 como escritas.

### Recomendação

1. **Agora, e barato:** tomar o lease no laço do `remote_ask` (D8) e tratar o `WinError 5` (D9).
   Os dois são defeitos do legado, independentes de qualquer decisão sobre o híbrido;
2. **Replanejar a Etapa B** em torno de multiplexação, não de relay — sem `channels`, sem OTel,
   sem launcher. O que sobra é broker e cliente;
3. **Reavaliar** se `AskUserQuestion` e a elicitação MCP, que o relay nunca cobriu, justificam
   sozinhos o restante.

## Log

Trechos relevantes das `00:13:45` às `00:20:15` — pedido 1 (`00:14:39`, respondido no terminal),
pedido 2 (`00:16:54`, sem resposta, 409), pedido 3 (`00:19:45`, respondido no celular).
