# Superfície atual da experiência Telegram — Gatekeeper Suite

**Gap:** ARCO-C-20260822-01
**Área:** Modernização híbrida Bot + Mini App no Telegram (fase de pesquisa/planejamento — nenhum código escrito)
**Estado:** mapeamento concluído via 4 agentes Explore (transporte remoto, governor, plan_review+UI core, gatekeeper.py Telegram), citações `arquivo:linha` reais

Este documento é o inventário COMPLETO da experiência Telegram atual, pré-requisito para classificar cada fluxo (permanece chat / funciona nas duas superfícies / preferencialmente Mini App / depende de recurso não disponível) no plano do Arco C.

---

## 1. Transporte e arquitetura de rede

- **100% polling via `getUpdates`** — `suite_core/remote/`. **Nunca webhook.** Dois `getUpdates` simultâneos no mesmo token = `409 Conflict` (`TG_CONFLICT`). Essa restrição é estrutural para qualquer decisão futura sobre como o Mini App recebe eventos em tempo real — o Mini App em si não usa polling (é um webview), mas qualquer notificação que o bot envie continua saindo pelo mesmo poller único.
- Modos: **LEGACY** (um poller por sessão, serializado por lease de arquivo) e **HYBRID** (broker HTTP loopback único faz todo o polling; sessões falam com o broker).
- Broker HTTP loopback — allowlist de métodos: `sendMessage, editMessageText, editMessageReplyMarkup, answerCallbackQuery, deleteMessage, setMyCommands`. **Qualquer método novo necessário para o Mini App (ex.: `answerWebAppQuery`, `setChatMenuButton`) precisa entrar nessa allowlist explicitamente** — não é automático.
- `parse_mode="HTML"` em todo lugar; `TELEGRAM_LIMIT=4096`, `SAFETY_MARGIN=220`, `MAX_CONTINUATIONS=4`, `FIRST_BUDGET=3876` (`suite_core/telegram_format.py:35-40`).
- `FileLease` (`gatekeeper.py:7354-7380`) serializa o polling em modo legado; no híbrido a sessão não toma lease (`polls_directly()` decide).
- Classificação de resposta: `TG_OK/TG_BENIGN/TG_RETRY/TG_CONFLICT/TG_TERMINAL/TG_UNKNOWN` (`suite_core/remote/`, replicado com fallback local em `gatekeeper.py:6047-6069`).
- Divergência de default encontrada: `governor/remote.py:92` usa timeout default **60s**; `gatekeeper.py:514` e `hook_budget.py:32` usam **200s**. Sem a env exportada, os dois caminhos esperam prazos diferentes — relevante se o Mini App também herdar algum desses defaults.

---

## 2. Inventário completo de fluxos, comandos, mensagens, teclados, callbacks, estados e timeouts

### 2.1 Aprovação de permissão remota (fluxo mais complexo)

- **Gatilho:** hooks `PreToolUse`/`PermissionRequest` no `gatekeeper.py`, decisão `ask`/`deny` após análise de conteúdo + modo autônomo.
- **Mensagem:** cabeçalho fixo de 5 linhas (`🛡 Guardian pede confirmacao`, ferramenta, sessão+piso autônomo, risco, motivo) + corpo (comando/caminho redigido) em `<blockquote expandable>`.
- **Teclado (`_permission_keyboard`, `gatekeeper.py:7867-7932`):**
  - Linha fixa: `✅ Allow` (`a:{nonce}`), `❌ Deny` (`d:{nonce}`), `🤔 Local` (`l:{nonce}`).
  - Linhas de estado (não decidem a permissão): ativar/desativar autônomo (`A:`/`C:{nonce}`), subir/descer piso (`U:`/`B:{nonce}`).
- **Estados:** `pending → answered_remote | expired | cleaned | unrecoverable | cancelled | unsent | resolved_local`. Três janelas de tempo: espera (`REMOTE_TIMEOUT`=200s), anti-reenvio (`2×REMOTE_TIMEOUT`), tumba (25h, cap 200 registros).
- **Reaproveitamento:** pedido idêntico em voo é reusado entre `PreToolUse` e `PermissionRequest` (mesma `message_id`); decisão já dada é reaplicada sem reperguntar (D12).
- **Timeout → sempre `ask` local, nunca `deny` automático.** `deny` só existe por resposta remota autenticada.
- **Fechamento por decisão local (Etapa B Fase 5):** se o dono decide no terminal enquanto a pergunta está aberta no Telegram, a mensagem remota é fechada por identidade de nonce (`_close_remote_ask_on_local`).
- **Decisão autônoma via LLM** (`_autonomous_resolve`, roda ANTES do remoto): pisos `strict/balanced/open`, cada um com categorias que nunca resolve sozinho (`_FLOOR_BLOCKS`); `guard_state` nunca é resolvido por nenhum piso.

**Classificação preliminar (a confirmar no plano):** fluxo crítico de segurança, com estado efêmero por nonce e teclado que muda dinamicamente — **candidato a permanecer majoritariamente no chat**; qualquer versão Mini App teria que replicar toda a máquina de estados (reuso, anti-reenvio, fechamento cruzado) sem ganho de UX óbvio, já que é um SIM/NÃO com poucos cliques.

### 2.2 `AskUserQuestion` remota

- Constantes: `QUESTION_BTN_MAX=40`, `QUESTION_TEXT_MAX=3500`, `QUESTION_CONTEXT_CHARS=1500` (env, 0 desliga).
- Uma única mensagem por formulário, reescrita a cada pergunta (`editMessageText`). Suporta `multiSelect` (toggle + botão "Confirmar").
- `callback_data`: `t:{token}:{q}:{o}` (opção), `k:{token}:{q}` (confirmar múltipla escolha), `x:{token}` (terminal).
- Contexto do transcript injetado (últimos N chars, redigido) para dar ao dono pista do que está sendo perguntado.
- Timeout = `REMOTE_TIMEOUT`; qualquer falha cai pro terminal, nunca `deny`.

**Classificação preliminar:** formulário com múltiplas perguntas e opções longas — **forte candidato a Mini App** (a UI de blocos de texto + botões empilhados no chat é limitada a 40 chars por rótulo e a poucas opções antes de ficar ilegível; um formulário real com campos, sliders, texto livre validado client-side é isso que a Mini App resolve bem). Mas precisa permanecer disponível também via chat (regra de não-remoção).

### 2.3 Elicitação MCP

- Só elicitações **sem campos** (schema vazio) vão ao Telegram — com campos, fica sempre no terminal (preencher schema arbitrário pelo Telegram é inviável hoje).
- Botões aceitar/recusar + terminal. Saída mapeada para `hookSpecificOutput.action`.

**Classificação preliminar:** a parte "sem campos" pode continuar chat-only (é um sim/não simples); a parte "com campos" hoje é **território não coberto por nenhuma das duas superfícies** — é exatamente o tipo de gap que uma Mini App poderia fechar no futuro (formulário dinâmico a partir de JSON Schema), mas isso é trabalho novo, não migração de algo existente.

### 2.4 Notificações informativas (sem decisão)

- **"Plano pronto"** (`_notify_plan_ready`): texto puro, sem `parse_mode`, sem teclado, dedup por hash de 6h. É exatamente a mensagem citada pelo dono no pedido original ("plan ready — waiting for your approval in the terminal") — **hoje é só aviso, não tem decisão embutida**. Isso é o que o Arco B endereçou (fluxo de decisão via Telegram) — este Arco C não deve duplicar aquele trabalho, só decidir se o Mini App participa da apresentação/decisão do plano.
- **Modo live (P11):** espelho do terminal, 1 mensagem por sessão, editada in-place, throttle 3s, `disable_notification=True`. Texto puro (assistant apenas, sem resultado de ferramenta).
- **Notificações do Governor** (pause/resume/recovery/heartbeat/completion): `sendMessage` puro via `RemoteInteractionBridge.notify()` — **hoje sem `parse_mode` e sem teclado** (`governor/remote.py:118`). É aqui que a Seção 6 da pesquisa de Mini App (botão com URL parametrizada) se aplicaria como capacidade NOVA, não existente hoje.

**Classificação preliminar:** notificações continuam chat (são pushes, não telas). O que pode mudar é anexar um botão `web_app` a elas para abrir o Mini App numa tela específica — capacidade nova, opcional, aditiva.

### 2.5 Comandos de bot Telegram reais

- **`/config`** (`governor/config_ui.py`): único ponto (com `/status`) onde a suite lê *texto* do Telegram, não só callbacks. `callback_data`: `c:{nonce}:{verbo}[:{args}]` — verbos `home cat grp ess page key tog set yes undo restart close`. Paginado (`PAGE_SIZE=8`), sessão de 30min. Só chaves `remote_editable=True` aparecem; segredos (`GATEKEEPER_REMOTE`, tokens, chat id) nunca.
- **`/status`** (`suite_core/session_status.py`): read-only, HTML, sem teclado. Estados running/idle/waiting_user/paused/stale/unknown.
- **Tela de sugestões** (`governor/suggestion_ui.py`): `callback_data` `s:{nonce}:{verbo}:{arg}` — `pick ok defer rej det okall page back close`.
- Comandos publicados via `setMyCommands` em 3 escopos (`chat`, `all_private_chats`, `default`).
- Autorização: `from.id` contra chat configurado; remetente não autorizado **não recebe resposta nenhuma** (silêncio total, por design — "o bot não vira alvo conversável").

**Classificação preliminar:** `/config` é uma UI de navegação paginada com toggles e formulários curtos — **candidato natural a Mini App** (telas de configuração são o caso de uso clássico documentado pelo próprio Telegram/turumburum). Mas o comando `/config` deve continuar funcionando via chat como está (regra de não-remoção); a Mini App seria uma segunda forma de chegar à mesma função, não substituta.

### 2.6 Comandos de chat `gk` (dentro do Claude Code — não são comandos de bot Telegram)

- `/gk auto|status|floor|help|live` interceptados em `UserPromptSubmit` antes de ir ao modelo.
- **Defeito encontrado (não relacionado ao Arco C, mas registrado):** `_PROMPT_CMD_RE` não reconhece o verbo `live` — `gk live on` não casa o regex, embora `_handle_prompt_command` e `_help_report` tratem esse verbo como existente. Fora de escopo deste plano; mencionar como achado, não corrigir aqui.

### 2.7 Plan review — decisão de plano (Arco B, já implementado)

- Telegram mostra o **plano integral** (não resumo) — `plan_review/telegram.py`, `PLAN_EXCERPT_CHARS=3000`, limite efetivo dinâmico.
- Botões: `▶ Executar` (`execute`), `✏ Modificar` (`modify`), `🔍 Auto revisar` (`auto_review`, condicional). `callback_data = {value}:{nonce8}`.
- "Modificar" abre captura de texto livre com consumidor dedicado.
- `decision_timeout_s` default 300s, cap 330s, piso 5s; sem resposta → sempre `DEFER` (nunca aprovação automática por timeout).
- Autonomia por piso (`plan_review/autonomy.py`): `strict` nunca auto-aprova; `balanced`/`open` podem, com `FIX_THEN_ASK`/`FIX_THEN_DECIDE` conforme unanimidade dos revisores.
- **Gap de i18n confirmado:** `plan_review/*.py` não usa `suite_core.i18n` — textos hardcoded em português, diferente do resto da UX (que já suporta pt/en via `i18n.py`, default `en`).

**Classificação preliminar:** apresentar um plano de várias páginas com formatação markdown é exatamente o tipo de conteúdo que um `<blockquote expandable>` de 3000 chars deforma — **forte candidato a Mini App** para leitura confortável (scroll, syntax highlight, busca), mantendo os 3 botões de decisão disponíveis também via chat como hoje. É a superfície mais citada pelo pedido original do dono.

---

## 3. Segurança e validação — o que já existe e serve de modelo

- **Autorização por `from.id`** em todo callback e toda leitura de texto — é o padrão que o backend de `initData` do Mini App deveria espelhar (comparar `user.id` do `initData` validado com o `chat_id` autorizado da sessão).
- **Redação de segredos (`redact()`)** aplicada sistematicamente antes de qualquer texto ir ao Telegram ou ao disco — mesma disciplina deve valer para qualquer payload que o Mini App envie ao backend (nunca logar `initData` cru com dados de usuário sem necessidade).
- **Fail-closed** em vários pontos (broker indisponível → não vira `allow`; revisão de plano indisponível → `deny`) — princípio a preservar: se o Mini App não conseguir validar `initData`, a ação correspondente deve falhar fechado, nunca cair para uma permissão implícita.
- **Nonces de uso único** (`secrets.token_hex(3)` a `token_hex(4)` conforme o fluxo) com anti-replay (`data.endswith(f":{nonce}")`) — mesmo princípio (nonce/CSRF token) deve proteger ações críticas disparadas pela Mini App.

---

## 4. Config/feature flags — mecanismo já existente para reaproveitar

- `suite_core/config_registry.py`: `Setting` com precedência clara (projeto → notifications.json → env de processo → settings.json → cofre → default), e o atributo `remote_editable` já filtra o que pode ser exposto/editado remotamente.
- `settings_writer.py`: grava com allowlist, backup(10), rollback, audit log — infraestrutura pronta para adicionar uma flag nova tipo "preferência de superfície" (chat/Mini App/automático) sem inventar mecanismo do zero.

**Implicação direta para a Seção 20/21 do pedido do dono** (config de preferência do usuário com feature flags granulares): já existe o barramento certo — a tarefa é adicionar chaves novas (`remote_editable=True`, sensibilidade normal) neste registry, não criar um sistema paralelo.

---

## 5. Achados de risco/dívida técnica relevantes ao Arco C (não bloqueantes, registrar)

1. Divergência de timeout default (60s vs 200s) entre `governor/remote.py` e `gatekeeper.py`/`hook_budget.py`.
2. `stalemate_policy`/`review_with_autofix` (Arco B) só testados, não ligados em produção — `manual.py` chama `engine.review()` direto. Se o Arco C reaproveitar esse motor para apresentar planos na Mini App, isso precisa ser resolvido antes (é do Arco B, não deste plano — só registrar dependência).
3. `plan_review/*.py` sem i18n — se a Mini App exibir textos desse módulo, herda o hardcode em português; decidir escopo (traduzir junto ou aceitar por ora).
4. `PlanDecisionChannel.notify()` é código morto — não usar como base sem revisar primeiro.
5. Dois estilos de "desabilitar preview de link" coexistindo (`disable_web_page_preview` legado vs `link_preview_options` novo) — ao adicionar chamadas novas (Mini App), usar o estilo novo (`link_preview_options`).
6. Allowlist do broker HTTP loopback (híbrido) precisa de entrada explícita para qualquer método Bot API novo que a integração do Mini App passe a usar (`answerWebAppQuery`, `setChatMenuButton`, etc.) — isso é tarefa de implementação, não risco, mas fácil de esquecer.

---

## 6. Tabela-resumo — classificação final (Arco C, 2026-08-25; implementação ver plano ARCO-C-20260825-02)

| Fluxo | Cat. | Fase | Mudança no chat |
|---|---|---|---|
| Permissão remota | (c) — por decisão do dono (C1) | 6d | +1 linha `web_app` "Ver detalhes / decidir no app" abaixo das linhas de estado; CAS da store de asks compartilhado; laço em `:8406-8411` honra `ASK_ANSWERED` |
| `AskUserQuestion` | (c) | 6b | +1 linha `web_app` na 1ª pergunta; inbox observada |
| Elicitação MCP sem campos | (a) | — | nenhuma |
| Elicitação MCP com campos | (d) | — | gap futuro; sonda do payload primeiro |
| "Plano pronto" | (b) | 3 | +`reply_markup` com 1 botão |
| Modo live | (a) | — | nenhuma |
| Notificações do Governor | (b) | 3 | `notify(reply_markup=None)` |
| `/config` | (c) | 4 (leitura), 6a (escrita) | +1 linha na home; Menu Button |
| `/status` | (b) | 4 | nenhuma |
| Sugestões | (b) | pós-arco | nenhuma |
| `setMyCommands` | infra | 4 | irmão `register_menu_button` |
| `gk *` | fora de escopo | — | — |
| Decisão de plano (Arco B) | (c) | 5 (leitura), 6c (decisão) | +1 linha "Ler plano completo"; inbox via `bridge.ask` |

Categorias: (a) só chat · (b) ambas em paridade · (c) preferência Mini App com fallback chat · (d) depende de recurso não confirmado. Em toda linha o chat permanece integral.

**Nota 2026-09-01 (Task 11, plano 01):** a classificação final já está preenchida em
`telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` §4 desde a fase de design
— não duplicada aqui por desenho desta seção. Estado de entrega (Fases 3-4 concluídas): plano
pronto (b, Fase 3) e notificações do governor (b, Fase 3) com botão aditivo; `/status` (b, Fase 4)
e `/config` (c, leitura, Fase 4) com botão aditivo e tela read-only na Mini App. Gate: GATE-20260901-02.

**Nota 2026-09-03 (Task 15, plano 02):** Fases 5-6 concluídas — `/config` ganhou escrita (c, Fase
6a); `AskUserQuestion` (c, Fase 6b) e Decisão de plano (c, Fases 5 leitura/6c decisão) com Decision
Inbox e tela própria; Permissão remota (c, Fase 6d, decisão do dono C1) com card `permission`,
laço de permissão consumindo o CAS e tela allow/deny/local na Mini App. Gate: GATE-20260903-02.
Arco C (ARCO-C-20260825-02) com Fases 1-6 concluídas — pendente só a Fase 7 (plano 03).

**Nota 2026-09-08 (redesign de UX pós-arco, plano `pure-hatching-cloud`):** com o Arco C encerrado
(GATE-20260903-03), a Mini App passou por um redesign de UX em 5 fases — não muda a classificação
de superfície desta tabela (nenhum fluxo migrou de chat-only para Mini App ou vice-versa), só a
qualidade da experiência dentro do que já existia: Fase 1 shell de navegação + Home
(`GATE-20260906-04`); Fase 2 paridade do modo autônomo (A/U/B/C) na tela `permission`
(`GATE-20260907-05`); Fase 3 sistema de design — tokens, cores semânticas, ícones SVG, skeleton,
fallback com retry, largura máxima, transições (`GATE-20260907-06`); Fase 4 componentes de
interação — categorias expansíveis em `config`, ajuda tocável, validação inline + progresso em
`question`, atalho de decisão em `plan` (`GATE-20260908-07`). Sistema de design carbonizado em
`DESIGN.md` (raiz do repo) via `/impeccable document`.
