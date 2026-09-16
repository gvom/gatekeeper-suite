# Design — Frente 1: Divisão bot/Mini App e arquitetura de API única

**Gap:** ARCO-C-20260825-02 (anexo, frente 1 de 3)
**Área:** Telegram Mini App híbrida — classificação de fluxos, camada de Application Services, relação API HTTP × broker loopback
**Estado:** design entregue 2026-08-25 por subagente `Plan`; consolidado em `telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (que prevalece em caso de divergência)

**Restrição inviolável aplicada em todas as decisões:** a interface de chat do bot permanece íntegra, ativa por default e é o fallback permanente. Tudo abaixo é **aditivo e opt-in**; nenhum caminho existente é removido, desativado ou substituído por padrão.

Base lida integralmente: `docs/context/telegram-miniapp-research.md`, `docs/context/telegram-superficie-atual.md`, `docs/context/telegram-miniapp-ARCO-C-20260825-01-retomada-pos-sessao-corrompida.md`, todo `suite_core/remote/`, `governor/remote.py`, `governor/config_ui.py`, `governor/config_trigger.py`, `plan_review/telegram.py`, `plan_review/manual.py`, `suite_core/config_registry.py`, `suite_core/settings_writer.py` (`set_key`), trechos relevantes de `gatekeeper/gatekeeper.py` (transporte, store de asks, permissão, pergunta, elicitação, plan-ready, live) e `governor/monitor.py` (ciclo do daemon).

---

## 1. Princípios de desenho que decorrem do código existente

1. **O hook é o único consumidor da decisão e ele é síncrono.** `_remote_ask_legacy` (`gatekeeper/gatekeeper.py:7995-8437`), `_question_ask_remote` (`:7398-7565`), `_remote_choice` (`:7586-7675`) e `RemoteInteractionBridge.ask()` (`governor/remote.py:127-187`) são laços que bloqueiam o processo do hook pescando `getUpdates` até um prazo. Uma decisão vinda da Mini App **precisa chegar a esse mesmo laço** — não existe outro lugar onde ela vire `allow`/`answers`/`execute`. Isso descarta qualquer arquitetura em que a Mini App "decide sozinha" e elimina a necessidade de a API da Mini App falar com o Telegram.

2. **O laço já relê estado local entre ciclos de poll.** O laço de permissão consulta `_remote_ask_by_nonce(nonce)` a cada ciclo para detectar "resolvido em outro caminho" (`gatekeeper.py:8406-8411`). Esse é o padrão a reaproveitar: um sinal em disco que o laço observa entre dois `getUpdates`. Injetar updates sintéticos no `BrokerState` corromperia `poll_offset()` (`broker_state.py:289-305`), então está descartado.

3. **A `WebAppInfo.url` é uma primitiva de mensagem comum.** Confirmado na pesquisa (§6): basta um `InlineKeyboardButton.web_app` em qualquer `sendMessage` a chat privado. "Anexar um botão que abre a Mini App na tela certa" é **acrescentar uma linha ao `reply_markup`** que já existe — não é um fluxo novo.

4. **Só formas de lançamento com `initData` preenchido servem.** `KeyboardButton.web_app` (forma 1) e inline mode (forma 5) chegam com `initData` vazio (pesquisa §3/§4). O design usa **apenas**: inline button (forma 2), Menu Button (forma 3) e Direct Link / Main Mini App (formas 4/6). `query_id` e `answerWebAppQuery` **não são usados** — a resposta vai pela API própria.

---

## 2. Classificação de cada fluxo inventariado

Categorias: **(a)** só chat · **(b)** ambas as superfícies em paridade · **(c)** preferência Mini App com fallback chat · **(d)** depende de recurso não confirmado.

| # | Fluxo (ref. superfície atual) | Cat. | Justificativa | O que muda no chat |
|---|---|---|---|---|
| 2.1 | Aprovação de permissão remota (`_remote_ask_legacy`/`_hybrid`, `_permission_keyboard` `:7867-7932`) | **(a)** | Fluxo crítico de segurança com máquina de estados própria (CAS `pending→answered_remote` `:6500-6527`, reuso D12 `:8112-8137`, anti-reenvio, fechamento cruzado `:8558-8603`, tumba 25h). É um SIM/NÃO/LOCAL de 1 toque; a Mini App não melhora a UX e duplicaria um portão de decisão. | **Nada**. Nem botão `web_app` nesta mensagem na fase inicial: a mensagem já tem 3-5 linhas de botões e o rótulo de estado (A/U/B/C) é recomputado in-place (`:8352-8367`). Revisão futura: tela **read-only** de detalhe do comando (o `text` já fica na store `:6547`), sem botão de decisão. |
| 2.2 | `AskUserQuestion` remota (`_question_ask_remote` `:7398-7565`) | **(c)** | Formulário multi-pergunta, rótulos limitados a 40 chars (`QUESTION_BTN_MAX`), multiSelect por toggle, contexto de 1500 chars em `<blockquote>`. Caso canônico de formulário que a Mini App resolve melhor. | Chat conduz o formulário inteiro como hoje. Aditivo: linha `web_app` "Abrir formulário" no teclado da 1ª pergunta; o laço observa a **Decision Inbox** (§3.3) entre polls. Quem responder primeiro vence. Timeout, `x:` e fail-safe inalterados. |
| 2.3a | Elicitação MCP **sem campos** (`_remote_choice` `:7586`) | **(a)** | Aceitar/Recusar/Terminal, 1 toque. | Nada. |
| 2.3b | Elicitação MCP **com campos** (`_elicitation_has_fields` `:7580`, hoje `sys.exit(0)` → terminal `:7679-7682`) | **(d)** | Não existe em NENHUMA superfície. Exigiria formulário a partir de JSON Schema arbitrário; o schema real que o Claude Code entrega ao hook não foi medido. Trabalho novo. | Nada. Gap futuro; pré-requisito: medir payload de `Elicitation` com `requestedSchema` numa sonda. |
| 2.4a | Notificação "plano pronto" (`_notify_plan_ready` `:7731-7782`) | **(b)** | Push informativo; permanece push. Acréscimo: botão `web_app` para a tela do plano. | Texto igual; ganha `reply_markup` com 1 botão quando flag ligada. Sem botão, byte-a-byte o que é hoje. |
| 2.4b | Modo live (`_live_push` `:9026`, `suite_core/live_mirror.py`) | **(a)** | Espelho editado in-place, throttle 3s. Stream de texto; sem requisito. | Nada. |
| 2.4c | Notificações do Governor (`RemoteInteractionBridge.notify()` `governor/remote.py:106-125`) | **(b)** | `sendMessage` puro. Aditivo: botão `web_app` opcional para tela de status. | `notify()` ganha kwarg `reply_markup=None`; chamadores atuais inalterados. |
| 2.5a | `/config` (`governor/config_ui.py`, `config_trigger._handle` `:364-380`) | **(c)** | Navegação paginada, toggles, escadas, confirmação para `critical`. Caso clássico de Mini App. O **backend já é Application Service pronta**: `config_registry.snapshot/effective/validate` + `settings_writer.set_key/undo/recent`. | `/config` continua idêntico. Aditivo: Menu Button (`setChatMenuButton`) e botão `web_app` "Abrir no app" na home do `/config`. |
| 2.5b | `/status` (`config_trigger._send_status` `:195-217`, `session_status.collect/render`) | **(b)** | Read-only. `collect()` já devolve dataclass. | Nada no chat. |
| 2.5c | Tela de sugestões (`governor/suggestion_ui.py`) | **(b)** (fase posterior) | Mesma natureza do `/config`. Menor prioridade. | Nada. |
| 2.5d | `setMyCommands` (`config_trigger.register_commands` `:71-106`) | **(a)** infra | Ganha irmão: `setChatMenuButton`, chamado no mesmo ponto do daemon (`monitor.py:811`). | — |
| 2.6 | Comandos `gk auto/status/floor/live` (`_handle_prompt_command` `:9055`) | **(a)** fora de escopo | Comandos do chat do Claude Code, não do Telegram. Bug do regex `live` registrado, não corrigido. | — |
| 2.7 | Decisão de plano — Arco B (`plan_review/telegram.py`, `manual.py`) | **(c)** | Plano truncado a 3000 chars; "Modificar" captura texto por `ask_text`. Leitura de plano longo + feedback é onde a Mini App mais entrega. | Os 3 botões continuam via `bridge.ask()`; `Modificar` continua no chat. Aditivo: 4ª linha `web_app` "Ler plano completo" + Decision Inbox observada por `bridge.ask()`. `DEFER`, autorização por hash (`manual.py:58-64`) e `store.record_choice` inalterados. |

**Resumo:** 3 fluxos (c) — pergunta, `/config`, plano; 4 fluxos (b) — plan-ready, notificações do governor, `/status`, sugestões; 5 fluxos (a); 1 fluxo (d). Nenhum fluxo perde a superfície de chat.

---

## 3. Camada de Application Services compartilhada — menor refactor possível

### 3.1 Tese

O projeto **já tem** a maior parte da camada de serviços: (i) serviços puros (`config_registry`, `settings_writer`, `session_status`, `plan_review.store`), (ii) *presenters* de chat acoplados ao transporte (`ConfigSession`, `_question_*`, `PlanDecisionChannel`) e (iii) laços de espera nos hooks. Regra:

- **Extrair** só o que está preso num presenter e a Mini App precisa chamar.
- **Envolver** (kwarg opcional, default = comportamento atual) os pontos de envio e os laços de espera.
- **Deixar intacto** máquina de estados, formatação de chat, lease/cursor e transporte.

Duas peças **novas** e pequenas: um **Decision Inbox** (arquivo, mesmo idioma de `config-ui.json` e da store de asks) e um **construtor de botão** `web_app`.

### 3.2 Inventário por módulo/função

| Módulo · função (file:line) | Ação | Detalhe |
|---|---|---|
| `suite_core/config_registry.py` — `snapshot()` `:718-739`, `effective()` `:631-686`, `validate()` `:535-564`, `essentials()` `:459-468`, `search()` `:501-511`, `describe()` `:483-498`, `mask()` `:516-530`, `shadowed_by_process_env()` `:702-715`, `steps_for()` `:567-589` | **Intacto** | Já é o serviço de leitura. A API consome `snapshot()` (já mascara segredos e marca `editable`/`shadowed`) mais `describe(key, lang)` e `config_help.help_for`. |
| `suite_core/settings_writer.py` — `set_key()` `:221-300`, `undo()` `:325`, `recent()` `:109` | **Intacto** | Já recebe `chat_id`/`authorized_chat_id` e faz auditoria, backup, rollback, releitura. A API chama `set_key(key, valor, chat_id=<user.id do initData>, authorized_chat_id=GATEKEEPER_REMOTE_CHAT_ID)` — mesma autorização do `ConfigSession._apply` (`config_ui.py:467`). `require_editable=True`. |
| `suite_core/config_groups.py` | **Intacto** | Hierarquia reutilizada para a árvore da Mini App. |
| `governor/config_ui.py` — `ConfigSession` `:224-811` | **Intacto** | **1 acréscimo** em `_render_home` `:552-566`: linha `web_app` "Abrir no app" quando flag ligada. |
| `governor/config_ui.py` — `_restart()` `:492-498` | **Extrair** | Vira `governor/monitor.py::restart_daemon() -> str`; `ConfigSession._restart` delega. ~6 linhas. |
| `governor/config_ui.py` — `language()` `:144-146` | **Intacto** | Função de módulo; a API a usa. |
| `governor/config_trigger.py` — `_status_payload()` `:237-271` | **Extrair** | Move para `suite_core/session_status.py::default_payload()`; `_send_status` chama `collect(default_payload())`. |
| `suite_core/session_status.py` — `collect()` `:144`, `render()` `:240`, `SessionStatus` `:40` | **Intacto** + 1 acréscimo | `to_dict()` no dataclass. |
| `governor/config_trigger.py` — `register_commands()` `:71-106` | **Envolver** | Irmão `register_menu_button(transport, url)` chamado após `register_commands()` em `monitor.py:811`. Só com flag ligada; idempotente. Exige `setChatMenuButton` na allowlist. |
| `governor/remote.py` — `notify()` `:106-125` | **Envolver** | Kwarg `reply_markup: Optional[dict] = None`. |
| `governor/remote.py` — `ask()` `:127-187` | **Envolver** | Kwargs `extra_rows: Sequence[dict] = ()` e `inbox_token: str = ""`. Com `inbox_token`, cada iteração do `while` (`:163`) tenta `decision_inbox.take(inbox_token)` antes do `getUpdates`; se houver resposta, mesma limpeza (`:183`) e devolve `value`. `wait` cai para `min(wait, MINIAPP_POLL_CAP_S)` **apenas** com `inbox_token`. |
| `plan_review/telegram.py` — `build_prompt()` `:43-67` | **Intacto** | |
| `plan_review/telegram.py` — `ask_decision()` `:94-113` | **Envolver** | Se flag ligada: `card = decision_inbox.post_card(kind="plan", payload={hash, round, plan_file_path, plan, goal_hint}, options=[...])` e `bridge.ask(prompt, opcoes, extra_rows=[web_app_row(card.id, screen="plan")], inbox_token=card.id)`. `MODIFY` da Mini App **já traz `feedback`**; do chat segue por `ask_text()`. `decision_inbox.close(card.id)` no `finally`. |
| `plan_review/telegram.py` — `ask_text()` `:115-182`, `notify()` `:184-188` (morto) | **Intacto** | `notify()` continua morto — não usar como base. |
| `plan_review/manual.py` — `resolve_manual()` `:24-92` | **Intacto** | Não sabe de onde veio a `Answer`. Opcional: `Answer.surface` para auditoria. |
| `gatekeeper/gatekeeper.py` — `_question_ask_remote()` `:7398-7565` | **Envolver** (4 pontos) | (1) após `token` `:7415`, se flag: `card = inbox.post_card(kind="question", ...)`; (2) teclado da 1ª pergunta ganha `extra_rows` — `_question_keyboard(extra_rows=())` `:7286`; (3) no `while not answered` `:7467`, antes do `getUpdates`: `inbox.take(card.id)`; se vier, **revalida** (`len == total`, índices em `range(len(options))`, `multiSelect`), preenche `chosen`/`done`, sai; (4) `wait = min(wait, MINIAPP_POLL_CAP_S)` só com card. `finally` (`:7553-7564`) vale para as duas origens. |
| `gatekeeper/gatekeeper.py` — `_notify_plan_ready()` `:7731-7782` | **Envolver** | `sendMessage` `:7764` ganha `reply_markup` com 1 linha `web_app` (tela `plan`, sem card) quando flag ligada. |
| `gatekeeper/gatekeeper.py` — `_remote_ask_legacy/_hybrid`, `_permission_keyboard`, store `_remote_ask_*` `:6208-6580`, `_close_remote_ask_on_local` | **Intacto** | Categoria (a). |
| `gatekeeper/gatekeeper.py` — `_tg_api()` `:6085-6201` | **Intacto** | A Mini App não passa por ele. |
| `suite_core/remote/*` | **Intacto** | Único toque: allowlist. |
| `suite_core/remote/broker_protocol.py` — `BOT_API_METHODS` `:37-44` | **Envolver** (1 linha) | `+ "setChatMenuButton"`. `answerWebAppQuery` **não** entra. |
| `governor/monitor.py` — `run_once()` `:605-610` | **Envolver** | `self._ensure_miniapp_api_if_enabled()`, espelho de `_ensure_broker_if_hybrid` `:429-463`. |
| `suite_core/i18n.py`, `governor/config_ui._T` | **Envolver** | Rótulos dos botões pt/en. |

### 3.3 Peça nova 1 — Decision Inbox (`suite_core/miniapp/decision_inbox.py`)

Um JSON por card em `suite_dir()/miniapp/cards/<card_id>.json`, `0o600`, `atomic_write_json`, mutação sob `FileLease("miniapp-inbox")`. API:

- `post_card(kind, payload, options, ttl_s) -> Card` — `{id, kind, payload, options, state: "open", ts, ttl}`. `id = secrets.token_urlsafe(16)`, **distinto** do nonce do chat: o id vai para URL, o nonce é anti-replay do `callback_data`.
- `answer(card_id, payload, actor) -> bool` — CAS `open → answered`; segunda resposta recusada. Só pela API HTTP.
- `take(card_id) -> Optional[dict]` — CAS `answered → consumed`; devolve payload uma vez. Só pelo laço do hook/bridge.
- `close(card_id)` — `open → closed`. API responde 409 a não-`open`.
- `gc()` — TTL = prazo do fluxo + folga.

Invariantes: **silêncio nunca vira decisão**; **revalidação no consumidor**; **fail-closed** (inbox ilegível ⇒ `take()` = `None`).

### 3.4 Peça nova 2 — Construtor de botão (`suite_core/miniapp/deeplink.py`)

`web_app_row(screen, card_id="", lang="") -> Optional[list]`: devolve `[{"text": ..., "web_app": {"url": ...}}]` ou `None` quando Mini App desligada / URL ausente / flag do fluxo desligada. Todos os pontos "Envolver" fazem `if row: rows.append(row)`. URL HTTPS obrigatória; **nenhum dado sensível na URL** — só `screen` e `card` opaco. No `gatekeeper.py`, congelar em constante de módulo junto de `REMOTE_*` (`:508-514`).

### 3.5 Alternativas descartadas

- **Refatorar `ConfigSession`/`_question_*` em Service + Presenter formais.** ~1.100 linhas testadas; ganho estético, risco de regressão.
- **Mini App responder pelo Telegram (`answerWebAppQuery`/`sendData`).** `sendData` só na forma 1 (inautenticável); `answerWebAppQuery` publica mensagem que o hook teria de pescar — mistura cursor, allowlist, e passa pelo Telegram.
- **Update sintético no broker.** Quebra `poll_offset()`; só no híbrido.
- **Decisão de permissão (2.1) pela Mini App via CAS na store de asks.** Há costura (`:8406-8411`), mas é o portão mais sensível e a UX não melhora. Reavaliar após a inbox provar-se em (c).

---

## 4. API HTTP da Mini App × broker loopback

### 4.1 Opções

**A — Estender `broker_server.py`.** Contras decisivos: (1) broker só existe em `hybrid` (`mode.py:197-200`) — obrigaria sair do legado; (2) vida do broker = lease `telegram-poll` (`broker_server.py:174-176`, `:306-309`), encerra por 409/300s sem sucesso — API cairia junto; (3) broker é proxy autenticado da Bot API; túnel público na frente dele = `/v1/bot-api` a um bug de distância da internet; (4) procedimento de remoção do híbrido (`remote/__init__.py:16-191`) apaga `broker_*.py` inteiros.

**B — Processo separado, módulo próprio, mesmos padrões (recomendada).** `suite_core/miniapp/api_server.py` (`ThreadingHTTPServer`, stdlib), bind `127.0.0.1`, **porta fixa configurável** (túnel precisa de destino estável), anúncio `miniapp-api.json` `0o600`, ciclo de vida em `api_process.py` copiando `broker_process.py`. **Não fala com o Telegram.** Token do bot só como chave HMAC, lido do `SecretStore` na partida. Funciona em `legacy` e `hybrid`. Contra: mais um processo; ~25 linhas de boilerplate duplicadas — aceito.

**C — Thread no daemon do Governor.** Daemon reinicia em chave `needs_restart` (`config_ui._apply` `:471-478`); Governor instalável sem Gatekeeper. Plano B documentado.

### 4.2 Decisão: **Opção B.**

### 4.3 Contrato da API (v1, prefixo `/v1/miniapp/`)

Auth **stateless por request**: header `X-Telegram-Init-Data`; servidor recomputa HMAC, compara em tempo constante, rejeita `auth_date` > `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE`, exige `user.id == GATEKEEPER_REMOTE_CHAT_ID`. Falha responde **404 sem corpo** — espelho do silêncio do bot (`config_trigger.py:5-6`).

| Método · rota | Serviço | Observações |
|---|---|---|
| `GET health` | — | Sem auth. |
| `GET cards/{id}` | `decision_inbox.read()` | 404 se inexistente/fechado. |
| `POST cards/{id}/answer` | `decision_inbox.answer()` | Valida contra `options`; 409 se não-`open`. Nunca decide — entrega ao laço. |
| `GET config` | `snapshot()`, `essentials()`, `categories()`, `config_groups`, `describe()/help_for()` | Já mascarado. |
| `POST config/{key}` | `settings_writer.set_key(..., chat_id=user.id, authorized_chat_id=...)` | `critical` exige `confirm=true`. `needs_restart` devolve aviso; `POST daemon/restart` separado. |
| `POST config/undo` | `settings_writer.undo()` | |
| `GET status` | `session_status.collect(default_payload()).to_dict()` | |
| `GET plan/current` | `plan_review.store` (ciclo `WAITING_USER` mais recente) | Para o deep-link do "plano pronto". |

Versionamento por `protocol_version` (página estática única para todas as instalações — cliente novo × servidor velho deve falhar alto).

### 4.4 Toques no pacote `remote/`

- `broker_protocol.BOT_API_METHODS` (`:37-44`): `+ "setChatMenuButton"`. Teste de paridade em `test_broker_server.py`.

### 4.5 Fluxo ponta a ponta (decisão de plano)

1. `plan_gate` → `resolve_manual` → `ask_decision` posta card e chama `bridge.ask(..., extra_rows=[web_app], inbox_token=card.id)`.
2. Mensagem no chat (completa + 1 botão); laço com `wait ≤ MINIAPP_POLL_CAP_S`.
3. Dono toca ▶ no chat → `execute` (caminho atual) → `finally` fecha card. **Ou** abre Mini App → `GET cards/{id}` → `POST answer {value: modify, feedback}` → `open→answered`.
4. Próxima iteração: `take()` → `consumed` → limpa teclado → `Answer(kind=modify, feedback=...)`.
5. Silêncio até o prazo: `Answer()` vazio → `DEFER`. Idêntico a hoje.
6. Túnel/API fora: botão abre página que não carrega; chat funciona; `take()` = `None`.

---

## 5. Riscos e mitigações

| Risco | Mitigação |
|---|---|
| Cadência de `getUpdates` de 1/25s para 1/`MINIAPP_POLL_CAP_S` durante fluxo (c) pendente | Só com flag ligada e card aberto; default 5s. No híbrido custo é local. |
| Corrida chat × Mini App | Primeiro observado vence; `take()` CAS; 409 ao perdedor. |
| Token do bot na memória da API | Já é assim no broker. Nunca chama Bot API, nunca loga. |
| URL pública não editável pelo Telegram | Correto: config de instalação via CLI. |
| Divergência 60s/200s | Não se agrava; fluxos (c) já recebem `timeout` explícito. |
| `plan_review/*.py` sem i18n | Mini App renderiza plano (texto do dono) e rótulos próprios. |
| Remoção do híbrido | Único toque é allowlist; `broker_protocol.py` é apagado inteiro. |
| `[WinError 5]` em `os.replace` | Inbox usa retry curto de `broker_state._persist_para_disco` (`:265-285`); leitura rasgada ⇒ `None`. |
| Elicitação com campos (d) | Fora de escopo até sonda. |

---

## 6. Arquivos tocados

**Novos:** `suite_core/miniapp/__init__.py`, `decision_inbox.py`, `deeplink.py`, `initdata.py`, `api_server.py`, `api_process.py`; `tests/test_miniapp_inbox.py`, `test_miniapp_api.py`, `test_miniapp_deeplink.py`.

**Envolvidos:** `governor/remote.py`, `plan_review/telegram.py`, `gatekeeper/gatekeeper.py` (`_question_keyboard`, `_question_ask_remote`, `_notify_plan_ready`, constantes `MINIAPP_*`), `governor/config_ui.py`, `governor/config_trigger.py`, `governor/monitor.py`, `suite_core/session_status.py`, `suite_core/remote/broker_protocol.py`, `suite_core/config_registry.py`, `suite_core/i18n.py`, `suite_cli.py` (`miniapp start|stop|status`), `suite_core/health.py`, `scripts/verify-npm-package.js`, `docs/context/INDEX.md`.

**Intactos por decisão:** todo `suite_core/remote/*` exceto allowlist; máquina de permissão do `gatekeeper.py`; `settings_writer.py`; `plan_review/manual.py`.
