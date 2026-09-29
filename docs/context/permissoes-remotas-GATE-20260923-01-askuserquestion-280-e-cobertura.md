# GATE-20260923-01 — Decisões do Telegram que não resolviam no terminal, e pedidos que não chegavam (Rodada 7)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Fases 0–8, aprovado via
`ExitPlanMode` depois de três rodadas do painel de revisores: viabilidade, segurança e escopo,
com consenso 3/3).

**Pedido do dono:**
1. Decisões respondidas no Telegram reaparecem no terminal, e é preciso responder de novo.
2. Algumas decisões, permissões e confirmações nem chegam ao Telegram.

**Decisões do dono no caminho:**
- O modo autônomo nunca para esperando o dono.
- O núcleo inegociável continua bloqueado, mas nega com alternativa em vez de perguntar.
- `AskUserQuestion` no autônomo é respondido pelo resolvedor.
- Aviso "terminal esperando você" via hook `Notification`.

## Diagnóstico (evidência)

| ID | Causa | Evidência |
|---|---|---|
| D1 | **Regressão do Claude Code 2.1.280.** O `allow` + `updatedInput{answers}` do `PreToolUse` deixou de suprimir o `PermissionRequest` do `AskUserQuestion`. O hook respondia `allow` sem `updatedInput` e o terminal abria o diálogo. | Cruzamento de todos os transcripts × stdout do hook: de 2.1.220 a 2.1.273, a resposta chegava em ~1-2s depois do `updatedInput`; em 2.1.280 (Langgo, 2026-09-23T00:29:48Z) chegou 9 min depois, com a mesma opção escolhida de novo no terminal. Baseline reproduzido ao vivo na Fase 0 (19:44:17Z hook → 19:44:52Z terminal). A doc oficial diz que "`allow` alone is not sufficient" para `AskUserQuestion` e que o `PermissionRequest` aceita `decision.updatedInput`. |
| D2 | Permissão aprovada no Telegram era redecidida no `PermissionRequest` pela revisão de conteúdo e pelo resolvedor autônomo, antes do reuso D12. | Auditoria, chave `77079dc8…`: PreToolUse `allow/remoto` → PermissionRequest `autonomo`. |
| D3 | A mesma pergunta passava 2× pelo `PreToolUse`: 400s de espera e mensagem duplicada. | Log de 2026-09-22 15:27:57 e 15:31:20, um único `tool_use`. |
| D4 | O resolvedor autônomo recebia só `Alvo: <caminho>` em Edit/Write e negava por "diff omitido". São os "falsos positivos do Guardian". | 22 `deny` de origem `autonomo` na auditoria. Continuou acontecendo durante a própria Rodada 7, até a reinstalação. |
| D5 | A cópia instalada em `~/.claude/hooks/` estava desatualizada (16/09): as Rodadas 5 e 6 não estavam ativas nos hooks. | `diff -rq` repo × instalado. |
| D6 | Prompts que nunca passam por hook com decisão: rede do sandbox, aprovação nativa de plano com a revisão de plano desligada, pedidos expirados. | Doc do `PermissionRequest`; `plan_review.config.is_active() == False`; logs de prazo esgotado (25 permissões e 22 perguntas). |

**Achado da Fase 0:** o `PermissionRequest` do `AskUserQuestion` **não traz `tool_use_id`**, e o
`tool_input` vem só com `questions`. Por isso a chave do store é sessão + formulário.

**Descartados com evidência:**
- `governor_barrier.py` não emite saída.
- Os 41 "nonce não confere" são cliques em botões de perguntas anteriores do mesmo formulário, e a
  resposta chegou em todos.
- O caso 23:46 "Confirmar" foi rejeição do dono no terminal.
- Elicitation não passa por `PermissionRequest`.

## O que mudou

| Fase | Mudança | Commit |
|---|---|---|
| 0 | Reinstalação do estado atual e baseline ao vivo do sintoma | — |
| 1 + 3 | Store `gatekeeper_question_answers.json` (sessão + hash de perguntas, headers e rótulos; TTL 10 min). O `PermissionRequest` entrega `decision.updatedInput` e, sem resposta, se abstém. Uma segunda passagem `PreToolUse` do mesmo `tool_use` (ou na janela de 60s, sem id) reaproveita o desfecho em vez de reenviar. | `57a5988` |
| 2 | Helper único `_remote_answered_decision` (D12). No `main()`, o `PermissionRequest` reusa a decisão do dono **antes** da revisão de conteúdo e do autônomo. | `959183a` |
| 4 | O resolvedor recebe o conteúdo redigido e truncado da edição e o último pedido do dono, entre os marcadores `USER_DATA_*_{nonce}`. `stop` → `steer` com `alternative` obrigatória. Hard-stop, resolvedor indisponível e `ask` residual no autônomo → `deny` com alternativa, sem Telegram nem terminal. | `9d60eb6` |
| 5 | `AskUserQuestion` no autônomo: o resolvedor escolhe entre as opções (rótulo validado); o fallback é "(Recommended)" ou a primeira. O dono recebe aviso sem botões. | `dd0d734` |
| 6 | Hook `Notification` (`permission_prompt\|elicitation_dialog`): aviso de texto de "terminal esperando você", com dedup de 120s. Nunca decide nem escreve no stdout. | `8f7661f` |

## Verificação

- `gatekeeper/test_gatekeeper.py`: 831 OK / 0 FAIL. Os testes que travavam a política antiga
  (`None` → `ask` no autônomo; `PermissionRequest` sem `updatedInput`) foram reescritos, cada um com
  baseline.
- `tests/test_resolver_autonomo.py` (novo): 23 testes cobrindo prompt, isolamento, redact, teto,
  objetivo, `allow_headless`, resposta autônoma e `Notification`.
- `tests/test_installer.py`: contagem de hooks 15 → 16 e spec `Notification`.

## Gate ao vivo (Fase 7)

A reinstalação foi feita com `install.py --non-interactive --skip-deps`. O `suite_core` instalado
ficou idêntico ao do repo, e o diff do `gatekeeper.py` ficou só nas linhas do hardening.

| Item | Resultado |
|---|---|
| (d) prompt real do resolvedor sobre um Edit | **OK.** O conteúdo aparece entre `USER_DATA_*_{nonce}` e `password=` sai `[REDACTED]`. **Achado:** o "objetivo" era um `<task-notification>`, que também é entrada `user`. Corrigido em `80cee66`: filtra `origin.kind == human` e a janela de leitura foi para 2 MB, porque o último pedido humano estava além de 256 KB. |
| (e) `AskUserQuestion` com o autônomo ligado | **OK.** Log de 18:42:45: "respondido pelo modo autônomo (resolvedor)" em 17s, e o `PermissionRequest` entregou a resposta gravada. O dono confirmou que o diálogo apareceu por alguns segundos no terminal e se resolveu sozinho, sem clique: no 2.1.280 o diálogo aparece enquanto o hook do `PermissionRequest` roda, e a decisão do hook o fecha. |
| (f) hard-stop com o autônomo ligado | **OK, ao vivo e sem planejar:** um comando meu que caiu em `guard_state` voltou `[AUTO-RESOLVE steer\|piso=open] … Alternativa: …`, sem Telegram e sem prompt no terminal. |
| (c) `Notification` real | **OK.** `[TERMINAL-WAIT] aviso enviado` às 18:43:16. O dono confirmou que recebeu o aviso e também o de "modo autônomo respondeu por você". |
| (a) pergunta respondida só no Telegram, com o autônomo desligado | **OK.** Resposta no Telegram às 19:45:26, `PermissionRequest: entregando a resposta gravada (telegram)` às 19:45:27, resultado no modelo às 19:45:30 (transcript 22:45:30Z). Nenhum diálogo no terminal e nenhum aviso de espera. **Baseline (Fase 0): o terminal re-perguntava.** |
| (b) `curl --version` (regra nativa `Bash(curl*)`) aprovado só no Telegram | **OK.** `[NATIVA] PermissionRequest apos allow` → pedido enviado às 19:49:25 → `aprovado remotamente pelo dono` às 19:50:09. **Achado:** às 19:49:31 saiu também o aviso de terminal, por cima do pedido que o dono já tinha no celular (no 2.1.280 o diálogo aparece enquanto o hook espera). Corrigido em `fcb56f2`: o aviso é suprimido quando há pedido remoto pendente da mesma sessão. |

**Achado da reinstalação (corrigido em `3efd346`):** no modo hardened, a reinstalação tirava do
`settings.json` todos os hooks da suite, assumindo que o fragmento gerenciado (15/08, em
`C:\Program Files\ClaudeCode\managed-settings.d\`) os declarava. O `Notification` novo não estava no
fragmento e ficava sem registro. Agora só saem os pares evento+matcher cobertos pela política, e o
instalador avisa o que falta regravar como administrador.

**Suítes (final):** `python -m pytest tests/` → 2042 passed (uma falha intermitente numa rodada,
que não se repetiu em outras duas). `gatekeeper/test_gatekeeper.py` → 831 OK / 0 FAIL.

**Gate: APROVADO**, 6/6 itens, com dois achados corrigidos no próprio gate (`80cee66`, `fcb56f2`).

**Pendência do dono:** para mover o hook `Notification` do `settings.json` para a política
gerenciada em `C:\Program Files\ClaudeCode\managed-settings.d\`, rodar o instalador hardened como
administrador. Até lá, ele funciona pelo escopo do usuário.

## Fora do escopo (registrado)

- `plan_gate.py` assume a mesma premissa de D1 ("`allow` + `updatedInput` suprime o
  `PermissionRequest`"). Está inativo nesta máquina; é risco para quando a revisão de plano for
  ligada.
- A aprovação de plano pelo Telegram exige ligar a revisão de plano (é configuração).
- Elicitation MCP no modo autônomo continua indo ao Telegram.
