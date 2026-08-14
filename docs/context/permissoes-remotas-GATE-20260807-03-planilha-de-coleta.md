# Planilha de coleta — legacy replica o híbrido?

Fases 2 e 3 do [roteiro de remediação](permissoes-remotas-GATE-20260807-02-medicao-do-caminho-legado.md).
Preencha as células; cada uma pede a **hora do `gatekeeper.log`**, não uma impressão. Célula sem
hora é fluxo não medido, e não fluxo aprovado.

## Antes de cada bloco

```powershell
python scripts/medicao_remota.py --preparar     # carimba o inicio; avisa de lease residual
# ... rode o fluxo ...
python scripts/medicao_remota.py --relatorio    # so os eventos desde o carimbo, ja contados
```

`GATEKEEPER_REMOTE_TIMEOUT` desta instalação: **200s**. Considere ao cronometrar a expiração.

Para provocar o `ask` de permissão, use a regra nativa (`rm -rf` em arquivo descartável). Um `rm`
comum é liberado pelo pré-filtro e depois pelo classificador — medido, custou duas rodadas.

---

## Fase 2 — Legacy, sete fluxos × três cenários

Legenda: **RD** responde no celular · **RL** responde no terminal · **2S** duas sessões

### 1. Permissão (`PermissionRequest`)

| Cenário | Chegou ao celular? | Destravou? | Msg remota encerrada? | Hora no log |
|---|---|---|---|---|
| RD | **sim** | **NÃO** (D12) | — | 2026-08-13 20:33:06 → 20:33:14 |
| RL | **sim** | — | só por expiração (previsto) | 20:39:44 → 20:43:06 expired → 20:43:07 cleaned |
| 2S | A: **sim** B: **não** (recusa limpa) | A: remoto B: local | — | A 20:52:01→20:53:41 · B 20:52:38→20:52:43 |

**RD — o `Allow` do dono foi autenticado e mesmo assim o terminal ficou travado.** A sequência:

```
[20:33:06] [REMOTE] 42a540b9: pending -> answered_remote
[20:33:08] [REMOTE] decisao remota autenticada: allow
[20:33:08] ← allow | [REMOTE] aprovado remotamente pelo dono        (PreToolUse)
[20:33:09] → PermissionRequest | Bash | ...med2                      (regra ask nativa re-pergunta)
[20:33:14] [REMOTE] pedido recente desta chamada ja venceu; ask local sem reenviar
```

O bundle 2.1.229 inocenta a plataforma no passo final: um `decision.behavior=allow` devolvido **no
PermissionRequest** fecha o diálogo (função `ifS`; a re-checagem de regra só roda com
`updatedInput`). O desperdício é **nosso**: o `allow` remoto chegou no PreToolUse, a regra `ask`
nativa forçou o pipeline completo (`fxb`: "Hook returned 'allow' ... but ask rule ... requires full
permission pipeline"), e no PermissionRequest 1s depois o hook caiu na janela anti-reenvio
(`_remote_ask_resend_block`) e devolveu `ask` local — jogando fora uma decisão do dono com 3s de
idade. A entrada `answered_remote` guarda o `outcome`; dava para reusar. **É o D12.**

**2S confirmou o desenho de `0d088c2`**: a primeira sessão (20:52:01) enviou e foi respondida
remotamente; a segunda (20:52:38) recebeu recusa limpa — `outra solicitacao remota esta em
andamento; confirmacao local necessaria` — e decidiu no terminal. Zero 409 na rodada inteira.

### 2. `AskUserQuestion`

| Cenário | Chegou? | Destravou? | Msg encerrada? | Hora |
|---|---|---|---|---|
| RD | **sim** | **sim** | — | 2026-08-07 18:44:33 → 18:45:19 · 2026-08-13 20:59:01 → 20:59:12 |
| RL | **impossível** — o formulário nativo não aparece enquanto o remoto pesca | — | — | 21:08:41 → 21:11:59 |
| 2S | A: **sim** B: **sim** | ambas aplicaram a escolha certa | — | A 21:08:41→21:11:59 · B 21:11:47→21:12:03 |

RL não é medível por desenho do legado: o hook bloqueia no PreToolUse e o terminal não exibe nada
até a resposta remota ou o timeout — "responder no terminal" só existe depois de 200s. É exatamente
a lacuna que o híbrido prometia fechar (paralelo local+remoto). 2S sem silenciamento: as janelas
se sobrepuseram (21:11:47–21:11:59) e cada sessão recebeu a própria resposta.

**RD confirmado, com evidência.** `gatekeeper.log`:

```
[18:44:33] [QUESTION] 1 pergunta(s) | Alvo=4op
[18:45:19] [QUESTION] respondido remotamente:
           {'Onde provocar o ask na proxima tentativa?': 'Dentro do cwd do projeto (Recomendado)'}
```

E o hook devolveu a escolha para a sessão via `updatedInput` — 46s entre a pergunta e a resposta.
Este é o primeiro fluxo do legado medido ponta a ponta pelo Telegram.

### 3. Elicitação MCP

**Não provocável em 2026-08-13** — nenhum MCP da instalação elicitou durante a rodada. Célula
honesta: fluxo não medido.

### 4. Governor (pausa/retomada por pressão de uso)

**Não provocável em 2026-08-13** — sem pressão de uso real durante a rodada. Fluxo não medido.

### 5. Plan review

| Cenário | Chegou? | Decisão aplicada? | Hora |
|---|---|---|---|
| RD | **sim** (decisão + permissão) | **sim** | decisão 21:22:10→21:23:00 · permissão 21:28:17→21:28:55 |

Durante a execução do plano, uma permissão foi aprovada remotamente **e destravou** (21:28:55 —
era ask do LLM no PreToolUse, sem regra nativa re-perguntando: o caminho onde o relay funciona).
A conclusão do plano foi anunciada **só no terminal**; no Telegram, o que chegou foi a pergunta do
verificador ("Contagem entregue. Há próximos passos?" 21:36:35 → "Concluída" 21:36:56). Não há
notificação explícita de "execução concluída" no celular — anotado para a Fase 6.

### 6. `/config` (config-trigger)

Não reportado nesta rodada — fluxo não medido.

### 7. `/status`

| Cenário | Chegou? | Conteúdo correto? | Hora |
|---|---|---|---|
| RD | **sim** | **NÃO** (D13) | rodada de 2026-08-13, ~21h40 |

**D13 — `/status` reportou a sessão errada.** Com a sessão `df9ce950` (contagem de extensões)
ativa, o `/status` devolveu "Estado indeterminado" da sessão `2d73e7ea` — **fechada** naquele
momento, mas dona do manifesto mais recente com fases abertas (`fase-2`, `fase-6`). A seleção
olha o manifesto, não a vida do processo: sessão encerrada com fase `waiting_user` vence a sessão
viva. Não corrigido: precisa de decisão.

### O que já se espera, e por quê

Anotar a previsão evita confundir "defeito novo" com "desenho conhecido":

| | Previsão | Origem |
|---|---|---|
| RL encerra a mensagem remota | **não** — só por expiração | o `finally` não roda no SIGKILL (`_remote_ask_sweep`) |
| 2S: a segunda sessão | **não recebe** — recusa por lease, decisão local | `0d088c2`; antes era 409 |
| conflitos `409` | **zero** | idem — se aparecer, o lease não cobre aquele fluxo |

Se algum fluxo divergir da previsão, é achado. Se confirmar, é desenho — e a Etapa B decide se vale
mudar.

---

## Fase 3 — Plugin oficial, lendo o log do MCP

O log do MCP **não vai para arquivo**. Suba com `--debug` e guarde a saída:

```powershell
claude --debug --channels plugin:telegram@claude-plugins-official
```

Provoque um `ask`, toque `Allow`, e procure a linha:

```
notifications/claude/channel/permission: <request_id> → <behavior> (...)
```

| O que aparece | Causa | Consequência para a Etapa B |
|---|---|---|
| `matched pending`, mas o diálogo não fecha | o `resolve` casou e o efeito se perde depois | defeito do Claude Code; reportar upstream |
| `no pending entry — stale or unknown ID` | chegou, e o `request_id` não casa | defeito do plugin; **channel próprio resolve** |
| nenhuma linha | não chegou — capability, filtro ou registro | investigar na Fase 5 |

Registre a linha inteira, literal:

```
2026-08-13T19:15:49.700Z [DEBUG] MCP server "plugin:telegram:telegram": Channel notifications
skipped: channels not enabled by org policy (set channelsEnabled: true in managed settings)
```

### Execução de 2026-08-13 — a Fase 3 está respondida, e a resposta é a política

A linha esperada (`notifications/claude/channel/permission: ...`) **nunca vai aparecer nesta
máquina**: a plataforma pula o envio de notificações de channel para QUALQUER servidor enquanto a
política da organização não ligar `channelsEnabled`. Não é capability, não é filtro, não é
registro — o log diz a causa com todas as letras. Consequências:

1. **D1 é indecidível nesta máquina** — e deixa de importar: com channels desligados por política,
   o híbrido-via-channels está inviável aqui independentemente de onde estivesse o defeito;
2. **a Fase 4 morre no mesmo portão.** A sonda instala (`plugin install
   permission-probe@gatekeeper-local` aceito em 2026-08-13), conecta, declara a capability — e a
   plataforma pula as notificações do mesmo jeito. Não há o que medir;
3. a Fase 5 (bundle) perde valor de decisão: saber se D1 era do plugin não muda a Etapa B.

**A rodada também NÃO vale como medição RD da Fase 2**, por dois vícios independentes:

- a sessão estava em permission mode **auto**: a plataforma decidiu `allow` sozinha em 7s
  (`Slow permission decision: 7109ms (mode=auto, behavior=allow)`) — o diálogo nunca ficou
  esperando ninguém;
- o plugin oficial estava carregado e **pescando o mesmo token**: `gatekeeper.log` 16:32:37
  `lease ocupado por outro fluxo`, 16:32:43 `getUpdates em conflito (409)` → o pedido caiu para o
  terminal em ~11s. É o D4 em ação, agora com o poller do plugin no papel de segundo consumidor.

Para as próximas medições da Fase 2: permission mode **default** (não auto), **sem** `--channels`,
plugin oficial desabilitado, e nenhum servidor `bun` vivo.

### D11 — 2.1.229 rejeita a saída do hook `PermissionRequest`

```
2026-08-13T19:32:44 Hook JSON output validation failed — (root): Invalid input
  saída: {"hookSpecificOutput": {"hookEventName": "PermissionRequest"}, "systemMessage": "..."}
```

Lido direto do bundle 2.1.229 (offsets 281524700 e 297100062): a variante `PermissionRequest`
**existe**, mas `decision` virou obrigatório (`Ss([allow…, deny…])`, sem `.optional()`) e
`additionalContext` sumiu dela. Consequências, mais estreitas do que a primeira leitura sugeria:

- `allow`/`deny` com `decision.behavior` continuam válidos — **o relay D7 não quebrou**;
- a **abstenção** (a saída mais comum: todo `ask` que cai para o terminal) reprovava o schema
  inteiro, virava erro de hook e perdia o `systemMessage`;
- a razão do `deny` viajava em `additionalContext`, que o schema novo descarta em silêncio.

A doc pública ainda mostra o formato antigo (abstain = omitir `decision` dentro da variante); o
binário instalado manda. **Corrigido**: abstenção agora emite só `{"systemMessage": ...}` (o
`hookSpecificOutput` é opcional no topo), e o deny carrega a razão em `decision.message`. Duas
guardas novas no harness, ambas provadas por mutação (703 OK; cada defeito reintroduzido → 1 FAIL).
Reinstalado e conferido na cópia em uso.

### Execução de 2026-08-07 — inválida, e por quê

Duas causas independentes, ambas identificadas:

1. **o plugin não recebeu os pedidos.** O log de debug traz
   `plugin:telegram:telegram: Channel notifications skipped: channels not enabled by org policy`.
   As mensagens `🔐 Permission: Bash` que chegaram ao celular são **resíduo** do servidor `bun`
   ainda pescando (`polling as @gatekeeper_cc_bot`) — tocá-las não podia destravar nada, porque
   nenhuma sessão estava esperando por elas. Isso explica "cliquei Allow e não destravou" sem
   envolver D1;
2. **os pedidos da suíte não saíram**, pelos `[REMOTE] outro fluxo esta pescando` de 18:42, 18:47 e
   18:49 — a regressão que `283f11d` corrigiu, **mas o hook instalado ainda era o antigo**. Commitar
   não basta: o hook em uso vive em `<config>/hooks/`, e só `install.py` o atualiza. Reinstalado
   depois desta execução, verificado na linha 7145 do arquivo instalado.

Antes de repetir: matar o servidor `bun` (mensagens fantasma), fechar a sessão concorrente (competiu
o log inteiro), e conferir que o governor não vai pausar no meio — ele pausou por `usage_threshold`
durante esta.

### D10 — o `WinError 5` também atinge o cache

```
[18:43:34] AVISO cache write: [WinError 5] Acesso negado:
           tmpnugfa_c8.tmp -> gatekeeper_cache.json
[18:44:29] AVISO cache write: [WinError 5] ... tmpd_51dz63.tmp -> gatekeeper_cache.json
```

D9 foi corrigido só no store de pedidos. `gatekeeper_cache.json` tem o mesmo `os.replace` sem
retry e falha na mesma disputa entre sessões — duas ocorrências neste log.

**Corrigido em `e17ebfd`.** Retry extraído do store para `_troca_atomica`, compartilhado pelos dois
arquivos. Guarda mutation-tested no harness (698→700 OK), `pytest` 1707 passed, reinstalado e
verificado na cópia em uso.

---

## Resultado

| Pergunta | Resposta |
|---|---|
| legacy replica o híbrido em todos os sete fluxos? | **não integralmente.** Perguntas: sim, inclusive 2S. Permissões: o relay funciona quando o ask nasce no PreToolUse (21:28:55), mas a resposta remota é desperdiçada quando a regra `ask` nativa re-pergunta (D12, corrigível) |
| onde falha, se falhar? | (a) D12 — janela anti-reenvio descarta decisão remota fresca no PermissionRequest; (b) resposta local nunca encerra a mensagem remota (desenho, P1); (c) `AskUserQuestion` sem paralelo local (desenho do legado); (d) D13 — `/status` reporta sessão fechada; (e) sem notificação de conclusão no celular |
| D1 é do plugin ou da plataforma? | **indecidível nesta máquina, e irrelevante**: a política da org desliga channels globalmente (linha literal acima, 2026-08-13) — híbrido-via-channels inviável aqui seja qual for a resposta |

Medição de 2026-08-13 (20:25–21:40): 5 de 7 fluxos cobertos; elicitação, governor e `/config` não
provocáveis/não reportados. Zero 409, zero recusas indevidas de lease — a serialização de `0d088c2`
segurou a rodada inteira com duas sessões.

Com isso preenchido, a Fase 6 reescreve a Etapa B.
