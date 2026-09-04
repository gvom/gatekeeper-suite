# ARCO-C-20260825-02 — Plano híbrido Bot + Mini App: design unificado e gap analysis

**Gap:** ARCO-C-20260825-02
**Área:** Telegram Mini App como segunda superfície, coexistindo com o bot de chat (que permanece integral e é fallback permanente)
**Estado:** design unificado 2026-08-25 a partir de três frentes paralelas; C1 e C2 **decididos pelo dono em 2026-08-25** (C1: permissão remota entra na Fase 6d; C2: `POLL_CAP_S=5`). Pronto para Fase 1.

Anexos (designs brutos de cada frente — preservados na íntegra porque a sessão anterior perdeu esse material):
- [Frente 1 — divisão bot/Mini App e API única](telegram-miniapp-ARCO-C-20260825-02-frente-1-divisao-e-api.md)
- [Frente 2 — hospedagem e segurança](telegram-miniapp-ARCO-C-20260825-02-frente-2-hospedagem-e-seguranca.md)
- [Frente 3 — fases e feature flags](telegram-miniapp-ARCO-C-20260825-02-frente-3-fases-e-flags.md)

Insumos: [telegram-miniapp-research.md](telegram-miniapp-research.md), [telegram-superficie-atual.md](telegram-superficie-atual.md), [retomada ARCO-C-20260825-01](telegram-miniapp-ARCO-C-20260825-01-retomada-pos-sessao-corrompida.md).

**Requisito inviolável do dono (verbatim):** "IMPORTANTE: NÃO MIGRAR O BOT PARA A MINI APP." Solução híbrida e coexistente; interface de chat não é removida, desativada nem substituída por padrão; serve como fallback permanente.

**Decisão do dono já tomada:** hospedagem "Opção 1 — página estática pública + túnel só para a API", isolamento estrito por usuário, hospedagem única da página.

---

## 1. Arquitetura consolidada (uma página)

```
 Telegram (celular)                        Máquina do dono (100% local, como hoje)
 ┌──────────────────────┐                  ┌─────────────────────────────────────────────┐
 │ chat do bot          │◄── getUpdates ───┤ poller único (legacy: hook | hybrid: broker) │
 │  botões inline atuais│   sendMessage    │ gatekeeper.py / governor / plan_review        │
 │  + 1 linha web_app   │                  │        │ lê/escreve                            │
 └───────┬──────────────┘                  │        ▼                                      │
         │ toque no botão                  │ Decision Inbox (cards JSON, CAS, 0o600)        │
         ▼                                 │        ▲ answer()            ▲ take()          │
 ┌──────────────────────┐   HTTPS          │ ┌──────┴────────────┐        │ laço do hook    │
 │ página estática única│──── túnel ──────►│ │ API Mini App      │────────┘ (já existente)  │
 │ (GitHub/CF Pages)    │  X-Telegram-     │ │ 127.0.0.1:porta   │ snapshot()/set_key()/    │
 │ lê #screen&card&api  │  Init-Data       │ │ HMAC initData     │ session_status/plan store│
 └──────────────────────┘                  │ └───────────────────┘                          │
                                           └─────────────────────────────────────────────┘
```

Pilares (cada um rastreável ao anexo que o originou):

| # | Pilar | Origem |
|---|---|---|
| P1 | O hook síncrono continua sendo o **único** consumidor da decisão. A Mini App nunca decide sozinha; ela deposita a resposta num **Decision Inbox** local que o laço de espera já existente relê entre dois `getUpdates`. | F1 §1, §3.3 |
| P2 | Botão `web_app` é **uma linha a mais** no `reply_markup` existente, só quando `surface_for(flow) == "miniapp"`. Com flags default, payload byte-idêntico ao de hoje (teste de snapshot). | F1 §3.4, F3 §2.2 |
| P3 | API HTTP em **processo próprio** (`suite_core/miniapp/`), loopback, **porta fixa configurável**, sem Bearer, sem contato com a Bot API, independente de `legacy`/`hybrid`. Broker intocado salvo allowlist (`setChatMenuButton`). | F1 §4, F2 D2/D3 |
| P4 | Auth **stateless por request**: `initData` HMAC-SHA256 (chave = HMAC("WebAppData", token)), janela `auth_date`, `str(user.id) == GATEKEEPER_REMOTE_CHAT_ID`. Falha → **404 sem corpo** (espelho do silêncio do bot). | F2 §2, F1 §4.3 |
| P5 | Página estática única + túnel só API; host da API e roteamento de tela chegam pelo **fragmento** da URL (`#screen=…&card=…&api=…`), nunca query string, nunca hardcode. Túnel recomendado: cloudflared named tunnel. | F2 D1, D6, D7 |
| P6 | Chaves `GATEKEEPER_MINIAPP_*` no registry existente; `surface_for()` fail-closed para `chat`; nenhum valor de flag remove nada do chat. | F3 §1-2 |
| P7 | 7 fases; cada capacidade de **escrita** é sub-fase própria; reversão em runtime (`ENABLED=false`) e em código (1 commit/fase). | F3 §3 |
| P8 | Isolamento: uma instalação = um bot = um túnel = um dono; página única serve N instalações; `initData` de outro bot é inútil contra este backend; toda operação escopada pelo `user_id` verificado. | F2 §5 |

## 2. Conflitos entre frentes e resolução

| # | Conflito | F1 | F2 | F3 | Resolução adotada | Status |
|---|---|---|---|---|---|---|
| **C1** | Permissão remota (Allow/Deny/Local) pela Mini App? | **(a) só chat**; costura existe (`gatekeeper.py:8406-8411`) mas portão mais sensível, UX não melhora | Desenhou `POST permission/{nonce}` via `_remote_ask_cas` + patch de ~6 linhas em `:8406-8411` | **Sem chave, por construção** (escopo negativo item 2) | **Dono decidiu (2026-08-25): incluir, como Fase 6d** — última sub-fase de escrita, após 6a-6c provarem a inbox. **Mecanismo (decisão técnica Fable 5, 2026-08-25, ESC-20260825-01 — Opção A):** a Mini App **não** chama `_remote_ask_cas` nem exige patch em `gatekeeper.py:8406-8411`. A API grava um card `kind="permission"` no Decision Inbox (`POST cards-answer/{id}` com `{decision: a|d|l}`); o **laço de permissão** (`_remote_ask_legacy`/`_hybrid`) consome o card via `take()` entre dois `getUpdates` (intervalo `POLL_CAP_S`) e executa **ele mesmo** o `_remote_ask_cas(nonce, (ASK_PENDING,), ASK_ANSWERED, outcome=code)` + `_remote_resolve_message`, exatamente como faz para um callback do chat. Motivo: uma única autoridade sobre a store; nenhum processo externo importa `gatekeeper.py`; coerente com P1 e com 6b/6c. A proposta original de F2 §3.2 (API chamando o CAS) fica descartada — exigiria extrair a store para `suite_core/ask_store.py`. Chave `GATEKEEPER_MINIAPP_FLOW_PERMISSION` (default `inherit`; tudo default = chat). Recomendação técnica (2 de 3 frentes) era só chat; risco extra registrado em G15. | **Decidido: incluir (6d)** |
| **C2** | Latência de a decisão da Mini App chegar ao hook | `wait = min(wait, MINIAPP_POLL_CAP_S)` (default 5s) **só** enquanto há card aberto | Aceitar ~25s (um ciclo de `getUpdates`); medir antes de mexer | — | **Adotar F1**: chave `GATEKEEPER_MINIAPP_POLL_CAP_S` (int, default 5, critical, só CLI). Custo: ~5× requests à Bot API só durante espera de fluxo (c) com flag ligada; no híbrido é local. Medir no gate da Fase 6. | **Decidido pelo dono (2026-08-25): `POLL_CAP_S=5`** |
| C3 | Porta da API | Fixa configurável (túnel precisa destino estável) | Dinâmica + `miniapp-port.json` | `GATEKEEPER_MINIAPP_API_PORT` (critical, needs_restart) | **Fixa**: `GATEKEEPER_MINIAPP_API_PORT`. Anúncio `miniapp-api.json` mantido para pid/protocol_version. | Resolvido |
| C4 | Transporte do id opaco na URL | Query string `?screen=&card=` | Fragmento `#api=&s=` (não vai a logs de CDN) | — | **Fragmento** `#screen=<tela>&card=<id>&api=<host>`. Para Main App/Direct link, `startapp=<card_id>` (autenticado pelo HMAC como `start_param`). | Resolvido |
| C5 | Tabela de deep links separada (`miniapp-links.json`) | Inbox de cards já tem id opaco + TTL + owner | `links.py` com `create_link()` | — | **Só o Decision Inbox**. Card id (`token_urlsafe(16)`) **é** o id opaco. Telas sem card (`status`, `config`, `plan/current`) não precisam de link — só `#screen=`. `links.py` **não** é criado. | Resolvido |
| C6 | Nomes das chaves | — | `GATEKEEPER_MINIAPP`, `_STATIC_URL`, `_API_URL`, `_TUNNEL`, `_INITDATA_MAX_AGE`, `_LINK_TTL` | `_ENABLED`, `_URL`, `_SURFACE`, `_FLOW_*` | Inventário unificado em §3. `_URL`→`_STATIC_URL`; `_LINK_TTL` cai (C5); `GATEKEEPER_MINIAPP` bool → `_ENABLED`. | Resolvido |
| C7 | Resposta a auth inválida | 404 sem corpo | 401 `{"ok": false}` | — | **404 sem corpo** (não distingue "existe" de "não autorizado"; espelha `config_trigger.py:5-6`). | Resolvido |
| C8 | `answerWebAppQuery` na allowlist | Não usado | Só se F1 usar | Listou | **Não entra.** Só `setChatMenuButton`. | Resolvido |
| C9 | Sub-fase 6c "decisão de plano" | Inbox via `bridge.ask(inbox_token=)` | Endpoint chamando a mesma função do callback | Fase 6c | Via **inbox** (P1). `MODIFY` da Mini App já carrega `feedback`. | Resolvido |
| C10 | Multiusuário | — | Isolamento estrutural por instalação + escopo por `user_id` | Fora de escopo (um `chat_id`) | Ambos compatíveis: um dono por instalação **e** escopo por `user_id` em toda operação (barato, protege contra bug e prepara futuro). | Resolvido |

## 3. Inventário unificado de chaves `GATEKEEPER_MINIAPP_*`

Categoria `remoto`, subgrupo `miniapp` (regex em `config_groups._RULES`), bloco no fim de `_INVENTORY`. Sub-subgrupos geral/fluxos/hospedagem (ESC-20260826-01).

| Chave | kind | default | sens. | remote_editable | needs_restart | Fase | Dono |
|---|---|---|---|---|---|---|---|
| `GATEKEEPER_MINIAPP_ENABLED` | bool | `false` | normal | True | True | 1 | F3 |
| `GATEKEEPER_MINIAPP_STATIC_URL` | text | `""` | critical | False | True | 1 | F3/F2 |
| `GATEKEEPER_MINIAPP_SURFACE` | enum `chat\|miniapp\|auto` | `chat` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_NOTIFY` | enum `inherit\|chat\|miniapp\|auto` | `inherit` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_STATUS` | idem | `inherit` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_CONFIG` | idem | `inherit` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_PLAN` | idem | `inherit` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_QUESTION` | idem | `inherit` | normal | True | False | 1 | F3 |
| `GATEKEEPER_MINIAPP_FLOW_PERMISSION` | idem | `inherit` | normal | True | False | 1 (declarada), 6d (consumida) | C1 — decisão do dono |
| `GATEKEEPER_MINIAPP_API_PORT` | int | (a definir, faixa alta) | critical | False | True | 2 | F2 |
| `GATEKEEPER_MINIAPP_API_URL` | text | `""` | critical | False | False | 2 | F2 — hostname público estável (named tunnel); vazio ⇒ descoberta via `tunnel.py` |
| `GATEKEEPER_MINIAPP_TUNNEL` | enum `none\|cloudflared\|ngrok\|tailscale` | `none` | critical | False | True | 2 | F2 |
| `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE` | duration_s | `3600` (min 60, max 86400) | critical | False | False | 2 | F2 |
| `GATEKEEPER_MINIAPP_POLL_CAP_S` | int | `5` | critical | False | False | 6 | F1 (C2) |

Sem chave, por construção: elicitação MCP. (Permissão remota ganhou chave por decisão do dono — C1.)

## 4. Classificação final dos fluxos (preenche `telegram-superficie-atual.md` §6)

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

---

## GAP ANALYSIS: Telegram Mini App híbrida (Arco C)

### 1. Resumo executivo

| Campo | Descrição |
|---|---|
| **ID** | GAP-20260825-01 (arco ARCO-C-20260825-02) |
| **Objetivo** | Adicionar Telegram Mini App como segunda superfície para leitura de plano, formulário de pergunta, `/config` e `/status`, com botões `web_app` aditivos em notificações — sem tocar no comportamento default do chat |
| **Escopo** | Incluído: §3 chaves, §4 fluxos (b)/(c), API loopback + túnel, página estática, Decision Inbox, 7 fases. Excluído: F3 §4 itens 1, 3-12 (elicitação pela Mini App, webhook, formas 5/7, OIDC, multi-tenant, pagamentos, dívidas do Arco B) |
| **Conclusão inicial** | Viável com stdlib + infra existente (`config_registry`, `settings_writer`, `FileLease`, `atomic_write_json`, padrão `ensure_broker`). Risco concentrado na Fase 6 (escrita) e na dependência de túnel externo (mitigado por fallback permanente ao chat). |

### 2. Contexto: atual vs desejado

- **Estado atual:** 100% chat via `getUpdates`; plano truncado a 3000 chars em `<blockquote>` (`plan_review/telegram.py`); `AskUserQuestion` limitado a rótulos de 40 chars; `/config` paginado 8/página com sessão de 30 min; notificações do Governor sem teclado (`governor/remote.py:118`); nenhuma chave `GATEKEEPER_MINIAPP_*`; broker allowlist sem `setChatMenuButton` (`broker_protocol.py:37-44`); laço do hook devolve `ask` quando store sai de `pending` por outro caminho (`gatekeeper.py:8406-8411`).
- **Estado desejado:** tudo do atual **intacto** + com `ENABLED=true` e `STATIC_URL` HTTPS: botão `web_app` nas mensagens dos fluxos (b)/(c); Menu Button; API loopback autenticada por `initData` atrás de túnel; página estática única; resposta da Mini App chega ao hook via Decision Inbox; `SURFACE=auto` degrada para chat quando túnel cai.
- **Critérios de aceite:**
  - [ ] Snapshot: com todas as chaves default, cada `sendMessage`/`editMessageText` dos fluxos tocados é byte-idêntico ao anterior ao arco.
  - [ ] Com `miniapp`: mesmo payload + exatamente uma linha de teclado a mais.
  - [ ] `initData` forjado, `auth_date` velho, `user.id` alheio, `Origin` errado → 404/403 sem corpo; nenhum log com `initData`/token.
  - [ ] Corrida chat × Mini App no mesmo card → exatamente uma decisão; perdedor 409.
  - [ ] Túnel derrubado → botões omitidos, chat funciona, nenhum timeout alterado.
  - [ ] `python -m pytest tests/ -q` verde em cada fase; gates manuais registrados.

### 3. Catálogo de gaps

| ID | Gap | Evidência | Causa raiz | Impacto | Sev. | Solução | Est. |
|---|---|---|---|---|---|---|---|
| G1 | Não há chaves de configuração da Mini App | `config_registry.py:93-448` | Feature nova | Alto | S2 | 13 chaves §3 + `config_groups` + paridade EN/HELP + `miniapp_flags.surface_for()` | 4h |
| G2 | Não há validação de `initData` | — | Feature nova | Alto (segurança) | S1 | `suite_core/miniapp/initdata.py` puro, vetores congelados, ordem HMAC→parse | 4h |
| G3 | Não há servidor HTTP da Mini App nem ciclo de vida | `broker_process.py` como molde | Feature nova | Alto | S2 | `api_server.py` + `api_process.py` + `tunnel.py`; `monitor.run_once` chama `ensure_miniapp` | 10h |
| G4 | Hook não tem canal para receber decisão de outra superfície | `governor/remote.py:163`, `gatekeeper.py:7467` | Laço só observa `getUpdates` | Alto | S2 | Decision Inbox + `take()` no laço + `POLL_CAP_S` | 6h |
| G5 | `RemoteInteractionBridge.notify/ask` não aceitam teclado extra | `governor/remote.py:106-187` | API mínima | Médio | S3 | kwargs `reply_markup=None`, `extra_rows=()`, `inbox_token=""` | 2h |
| G6 | `_question_ask_remote` sem ponto de injeção | `gatekeeper.py:7286, 7398-7565` | Idem | Médio | S3 | `_question_keyboard(extra_rows=())` + 4 pontos cirúrgicos | 3h |
| G7 | `PlanDecisionChannel.ask_decision` sem card | `plan_review/telegram.py:94-113` | Idem | Médio | S3 | post_card + kwargs em `bridge.ask` + `close` no `finally` | 2h |
| G8 | `_status_payload` e `_restart` presos em presenters | `config_trigger.py:237-271`, `config_ui.py:492-498` | Acoplamento | Baixo | S4 | Extrair para `session_status.default_payload()` e `monitor.restart_daemon()` | 1h |
| G9 | Allowlist do broker sem `setChatMenuButton` | `broker_protocol.py:37-44` | Método novo | Médio | S3 | +1 linha + teste | 0.5h |
| G10 | Não existe página estática | — | Feature nova | Alto | S2 | `miniapp/web/{index.html,app.js,app.css}` vanilla; CSP; `textContent` only; fallback "responda no chat" | 12h |
| G11 | `doctor`/CLI não conhecem a Mini App | `suite_core/health.py`, `suite_cli.py` | Feature nova | Médio | S3 | itens `miniapp_server/tunnel/public_probe`; `miniapp start\|stop\|status` | 3h |
| G12 | `verify-npm-package.js` não lista arquivos novos | `scripts/verify-npm-package.js` | Lista `required` | Médio | S3 | Adicionar por fase | 0.5h |
| G13 | Hipótese "notificação do SO → Mini App direto" não validada | `telegram-miniapp-research.md` §6 | Não documentado pelo Telegram | Baixo (design não depende) | S4 | Testar no gate da Fase 3 e registrar | 0.5h |
| G14 | Campos exatos do data-check-string com `signature` | F2 §7.1 | Doc ambígua | Médio (auth) | S2 | Capturar `initData` real no gate da Fase 2; congelar vetor | 1h |
| G15 | Laço de permissão só conhece callbacks do chat | `_remote_ask_legacy` (`gatekeeper.py:7995-8437`) | Laço só observa `getUpdates` | Alto (segurança — decisão do dono, C1) | S1 | Card `kind="permission"` no inbox; laço faz `take()` e executa o mesmo CAS + `_remote_resolve_message` do callback; `wait` limitado a `POLL_CAP_S`; rotas `GET cards/{id}` + `POST cards-answer/{id}`. Gate com células de corrida + card reusado + `initData` alheio. (ESC-20260825-01, Opção A) | 5h |

### 4. Roadmap de implementação

Fases de F3 §3, com ajustes de C1-C9. Aceitação comum: `python -m pytest tests/ -q` + gate manual + linha de estado atualizada aqui.

| Fase | Entrega | Gaps | Gate manual | Estado |
|---|---|---|---|---|
| **1** | Registry, grupo, EN/HELP, `miniapp_flags.surface_for()`, `.env.example`, `docs/CONFIGURATION.md`, `tests/test_miniapp_flags.py` — **zero comportamento** | G1 | `/config › Telegram › Mini App` lista chaves; toggle grava + auditoria; `STATIC_URL` 🔒; `configure --set/--unset` | **CONCLUÍDA** 2026-08-26 (gate: CLI ok, /config ok, auditoria ok) |
| **2** | `initdata.py`, `api_server.py` (só `health` + `whoami`), `api_process.py`, `tunnel.py`, allowlist, chaves de F2, `doctor` | G2, G3, G9, G11, G12, G14 | off: nenhuma porta; on: health responde; `initData` forjado/velho recusado; vetor real congelado | **CONCLUÍDA** 2026-08-26 (gate 1-6 ok; vetor real: ok) |
| **3** | `notify(reply_markup=)`, `_notify_plan_ready` com botão, página "shell" lendo `#screen=`, `btn_open_miniapp` i18n + `_FALLBACK_PT` | G5 (parte), G10 (shell), G13 | legado e híbrido: off = mensagem de ontem; on = +1 botão; abre tela `pause`; hipótese do SO registrada em `telegram-miniapp-GATE-<data>-01-*.md` | **CONCLUÍDA** 2026-09-01 (gate: GATE-20260901-01, 6/6 células ok; hipótese do SO: sem atalho direto) |
| **4** | `GET config`, `GET status` read-only; Menu Button só se `ENABLED`; `default_payload()`/`to_dict()`; botão na home do `/config` | G8, G10 (telas) | off sem Menu Button; on com; chat idêntico; Mini App nunca mostra token inteiro | **CONCLUÍDA** 2026-09-01 (gate: GATE-20260901-02) |
| **5** | `GET plan/current`; linha "Ler plano completo" em `build_prompt`; tela de leitura | G10 (tela) | plano > 4096: chat corta declarado, Mini App íntegro, mesmo hash; decidir no chat fecha | **CONCLUÍDA** 2026-09-02 (gate 1-4 ok; `miniapp.log` 13:02-13:03 confirma `plan/current` 200; item 4 `SURFACE=chat` sem 4ª linha, sem chamada à API) |
| **6a** | `POST config/{key}`, `config/undo`, `daemon/restart` via `settings_writer.set_key` | G8 | toggle pela Mini App aparece no chat e na auditoria; chave crítica exige `confirm` | **CONCLUÍDA** 2026-09-02 (gate 1-5 ok; item 4 desfez a última entrada real do audit — Auto Floor, não Live, comportamento correto de `recent()`; item 5 confirmado por log: restart mudou pid do monitor e a API caiu por estar desligada, fail-closed correto) |
| **6b** | Decision Inbox; `_question_ask_remote` com card + `take()` + `POLL_CAP_S`; `POST cards/{id}/answer` | G4, G6 | células de corrida (molde GATE-20260814-02) em `telegram-miniapp-GATE-<data>-02-*.md` | **CONCLUÍDA** 2026-09-02 (gate 1-5 do plano 02/Task 11 ok, testado ao vivo: pergunta com botão, resposta pela Mini App honrada, "já respondida" ao tentar de novo após responder no chat, card fecha ao vencer prazo, `FLOW_QUESTION=chat` sem botão; corrida CAS coberta por `test_concorrencia_uma_resposta_vence` automatizado) |
| **6c** | `bridge.ask(extra_rows, inbox_token)`; `ask_decision` com card; `MODIFY` com `feedback` | G5, G7 | idem; `DEFER` por silêncio intocado | **CONCLUÍDA** 2026-09-02 (gate 1,2,3,5 ok ao vivo: Executar/Modificar com feedback exato pela Mini App, "já decidido pelo chat" ao tentar depois de decidir no chat, DEFER com card `closed` ao vencer prazo; item 4 — corrida chat×Mini App <2s — coberto por `test_concorrencia_uma_resposta_vence` automatizado, aceito pelo dono) |
| **6d** | Permissão remota pela Mini App (C1, Opção A): `FLOW_PERMISSION` consumida; card `permission` no inbox; laço de permissão consome card e faz o CAS; linha `web_app` em `_permission_keyboard`; `_remote_resolve_message` após CAS | G15 | células: chat×Mini App simultâneos ⇒ 1 decisão; nonce reusado ⇒ 409; `initData` alheio ⇒ 404; timeout ⇒ `ask` local nunca `deny`; toggle A/C/U/B não consome nonce | **CONCLUÍDA** 2026-09-03 (gate GATE-20260903-02: allow/deny/local pela Mini App confirmados ao vivo — card `consumed` com `decision` real; timeout sem toque → `ask`, nunca `deny`, card `closed`; corridas e casos curl cobertos por automação equivalente) |
| **7** | `miniapp_health.is_available()` (arquivo com TTL); `auto` real; `ENABLED`/`SURFACE` → `essential`; `superficie-atual.md` §6 preenchido; gate final | — | derrubar túnel com `auto` ⇒ sem botão; regressão dos 5 fluxos do GATE-20260814-02 com off/on; `telegram-miniapp-GATE-<data>-03-*.md` | **CONCLUÍDA** 2026-09-03 (GATE-20260903-03 aprovado) |

Estimativa total: ~55h de implementação + gates.

### 5. KPIs de validação

- [ ] **Paridade de payload:** teste parametrizado por fluxo tocado — `flags default ⇒ payload == snapshot pré-arco`; `miniapp ⇒ payload == snapshot + 1 linha`.
- [ ] **Auth fail-closed:** 100% dos casos (`no_hash/bad_hash/stale/future/no_user/uid_mismatch/origin`) → 404/403 sem corpo; grep em `miniapp.log` não encontra `X-Telegram-Init-Data`, token, `user.id`.
- [ ] **Uma decisão por card:** teste de concorrência com 2 threads (`answer` + callback) ⇒ exatamente 1 `consumed`, 1 recusa.
- [ ] **Fallback:** com API parada, `surface_for(*)` devolve `chat` para todo fluxo; nenhum timeout de hook alterado (asserção sobre `REMOTE_TIMEOUT`, `decision_timeout_s`).
- [ ] **Regressão do chat:** Bloco A do GATE-20260814-02 (5/5) reproduzido com `ENABLED=false` e `true`.
- [ ] **Custo de polling (C2):** medir requests/min à Bot API durante espera de plano com `POLL_CAP_S=5` vs. sem card; registrar no gate da Fase 6.
- [ ] `python -m pytest tests/ -q` verde ao fim de cada fase.

---

## 5. Dívidas registradas (fora deste arco)

1. `_PROMPT_CMD_RE` não reconhece `gk live` (`telegram-superficie-atual.md` §2.6).
2. `plan_review/*.py` sem i18n (§5.3).
3. `PlanDecisionChannel.notify()` morto (§5.4).
4. `stalemate_policy`/`review_with_autofix` não ligados em produção (§5.2).
5. Divergência de timeout 60s/200s (§5.1).
6. Elicitação MCP com campos — gap próprio, pré-requisito: sonda do payload `requestedSchema`.
7. Sugestão de F2: nonce de permissão `token_hex(4)` → `token_hex(8)` (cabe em `ID_MAX=16`, `consumer.py:53`).

Todas as dívidas acima permanecem abertas ao fim do arco e são candidatas a gaps próprios
(`GAP-<data>-NN`), na ordem sugerida: 6 (elicitação com campos), 2 (i18n do plan_review),
7 (`token_hex(8)` no nonce de permissão), 1, 3, 4, 5.

## 6. Próximo passo — planos executáveis (para Sonnet 5, com escalonamento a Fable 5)

Este documento é o **spec**. A execução segue os planos passo-a-passo em `docs/superpowers/plans/`, nesta ordem:

| Plano | Fases | Arquivo |
|---|---|---|
| 00 (mestre: constraints, protocolo de escalonamento, file structure) | 1-2 | `2026-08-25-telegram-miniapp-00-mestre.md` |
| 01 | 3-4 | `2026-08-25-telegram-miniapp-01-fases-3-4.md` |
| 02 | 5-6 (6a-6d) | `2026-08-25-telegram-miniapp-02-fases-5-6.md` |
| 03 | 7 | `2026-08-25-telegram-miniapp-03-fase-7.md` |

Escalações ficam em `docs/superpowers/plans/escalations.md`. Ao concluir cada fase, atualizar a coluna "Estado" da tabela do roadmap acima.
