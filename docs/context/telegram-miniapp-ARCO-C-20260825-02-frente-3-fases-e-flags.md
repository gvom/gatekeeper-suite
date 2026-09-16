# Design — Frente 3: Fases e feature flags

**Gap:** ARCO-C-20260825-02 (anexo, frente 3 de 3)
**Área:** Telegram Mini App híbrida — chaves `GATEKEEPER_MINIAPP_*`, resolvedor de superfície por fluxo, plano de 7 fases, escopo negativo, impacto em docs
**Estado:** design entregue 2026-08-25 por subagente `Plan`; consolidado em `telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (que prevalece em caso de divergência — a chave `GATEKEEPER_MINIAPP_URL` deste anexo foi renomeada para `GATEKEEPER_MINIAPP_STATIC_URL` no plano unificado)

**Princípio mecânico (do requisito verbatim "NÃO MIGRAR O BOT PARA A MINI APP"):** com toda chave nova no default, o byte enviado ao Telegram é idêntico ao de hoje; em qualquer valor não-default a superfície de chat **continua sendo emitida** — a Mini App só *acrescenta*. Não existe valor de flag que remova botão, comando ou mensagem de chat.

## 0. O que a base já oferece

| Mecanismo | Onde | Por que importa |
|---|---|---|
| Declaração `_s(key, category, kind, default, description, **extra)` | `suite_core/config_registry.py:76-78`; inventário `:93-448` | Único formato aceito |
| Enum editável remotamente, essencial | `GATEKEEPER_UI_LANGUAGE`, `:97-99` | Molde da preferência de superfície |
| Bool opt-in de canal | `GATEKEEPER_LIVE`, `:145-147` | Molde do interruptor mestre |
| Texto crítico, só CLI | `GATEKEEPER_REMOTE`, `:153-154`; `GATEKEEPER_REMOTE_CHAT_ID`, `:155-157` | Molde da URL |
| `needs_restart=True` | `GATEKEEPER_REMOTE_MODE`, `:173-175`; `config_ui._apply` reinicia daemon (`governor/config_ui.py:472-478`) | Republicar Menu Button |
| Precedência única | `effective()`, `:631-686` | Nenhum leitor reimplementa |
| Escrita segura | `settings_writer.set_key`, `:221-300` | Zero código novo de escrita |
| Regra "editável ⟺ sensibilidade normal e tipo por botão" | `tests/test_config_registry.py:56-70`; crítica editável só `AUTO_FLOOR` (`:72-76`) | **Força** bool/enum normais a `remote_editable=True` |
| Paridade obrigatória | `DESCRIPTIONS_EN` = `SETTINGS` (`tests/test_p07_configure_disable.py:353-357`); `HELP`/`HELP_EN` 100% (`tests/test_config_groups.py:154-168`) | Checklist: registry + `config_registry_en.py` + `config_help.py` + `config_help_en.py` |
| Subgrupos por regex | `suite_core/config_groups.py:56-95` (`_RULES`), `:99-124` (`LABELS`) | Grupo "Mini App" sem tocar `config_ui.py` |
| Hook lê env reconciliado no import | `gatekeeper/gatekeeper.py:207-211` → `env_snapshot.reconcile()` | Flag gravada pelo `/config` vale na próxima ferramenta |
| Guardião como arquivo único | `gatekeeper.py:6595` (`_FALLBACK_PT`), `tests/test_i18n.py:207-219` | Consulta de flag precisa fallback → **`chat`** |
| Allowlist do broker | `broker_protocol.py:37-44` | `setChatMenuButton` explícito |

## 1. Chaves novas

### 1.1 Nomenclatura e categoria

- **Prefixo único `GATEKEEPER_MINIAPP_`.** Regex `^GATEKEEPER_MINIAPP` em `_RULES` agrupa tudo; não colide com `GATEKEEPER_NOTIFY_*` (tratamento especial em `effective()` `:650-657`).
- **Categoria `remoto`** ("📱 Telegram", `config_ui.py:136`), subgrupo novo **`miniapp`**. Descartada categoria nova (exigiria `_CATEGORY_META` `:133-141` e botão na home).
- **Bloco novo no FIM de `_INVENTORY`** (após `GOVERNOR_RECOVERY_DIR_PATH`, `:446-447`) — `config_ui.index_of()` usa posição como `callback_data` (`config_ui.py:34-39`); precedente `GATEKEEPER_LIVE` fora do bloco da categoria (`:145`).

### 1.2 Inventário (núcleo desta frente)

| Chave | kind | default | sens. | remote_editable | needs_restart | essential | Obs. |
|---|---|---|---|---|---|---|---|
| `GATEKEEPER_MINIAPP_ENABLED` | bool | `false` | normal | **True** | **True** | não (Fase 7) | Interruptor mestre. `false` ⇒ tudo como hoje |
| `GATEKEEPER_MINIAPP_URL` → **`_STATIC_URL`** no plano unificado | text | `""` | **critical** | False | True | não | URL HTTPS da página estática. Só CLI (vetor de phishing) |
| `GATEKEEPER_MINIAPP_SURFACE` | enum `chat\|miniapp\|auto` | `chat` | normal | True | False | não (Fase 7) | Preferência **global** |
| `GATEKEEPER_MINIAPP_FLOW_NOTIFY` | enum `inherit\|chat\|miniapp\|auto` | `inherit` | normal | True | False | não | Botão nas notificações do governor e "plano pronto" |
| `GATEKEEPER_MINIAPP_FLOW_STATUS` | idem | `inherit` | normal | True | False | não | `/status` |
| `GATEKEEPER_MINIAPP_FLOW_CONFIG` | idem | `inherit` | normal | True | False | não | `/config` (leitura Fase 4; escrita Fase 6) |
| `GATEKEEPER_MINIAPP_FLOW_PLAN` | idem | `inherit` | normal | True | False | não | Leitura do plano (Fase 5); decisão (Fase 6) |
| `GATEKEEPER_MINIAPP_FLOW_QUESTION` | idem | `inherit` | normal | True | False | não | `AskUserQuestion` (Fase 6) |

Chaves da **frente 2** (registradas para sequência/paridade): `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE` (duration_s, critical), `GATEKEEPER_MINIAPP_API_PORT` (int, critical, needs_restart). Nunca editáveis remotamente.

**Fluxos deliberadamente SEM chave:** permissão remota e elicitação MCP. A ausência da chave garante — por construção — que nenhuma configuração leva decisão de segurança para a Mini App.

### 1.3 Declaração

```python
    # ─── Mini App (Arco C) ──────────────────────────────────────────────────────
    # Contrato: com TODAS estas chaves no default, o payload enviado ao Telegram e
    # identico ao de antes do arco. Nenhum valor aqui remove botao, comando ou mensagem.
    _s("GATEKEEPER_MINIAPP_ENABLED", "remoto", "bool", "false",
       "Liga a Mini App do Telegram como segunda superficie (o chat continua integral).",
       remote_editable=True, needs_restart=True),
    _s("GATEKEEPER_MINIAPP_STATIC_URL", "remoto", "text", "",
       "URL HTTPS da pagina da Mini App. Vazia, tudo segue no chat.",
       sensitivity="critical", needs_restart=True),
    _s("GATEKEEPER_MINIAPP_SURFACE", "remoto", "enum", "chat",
       "Superficie preferida: chat, miniapp ou auto (miniapp quando disponivel).",
       choices=_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_NOTIFY", "remoto", "enum", "inherit",
       "Superficie das notificacoes; inherit segue a preferencia global.",
       choices=_FLOW_SURFACES, remote_editable=True),
    # ... FLOW_STATUS, FLOW_CONFIG, FLOW_PLAN, FLOW_QUESTION no mesmo molde
```
`_SURFACES = ("chat", "miniapp", "auto")`, `_FLOW_SURFACES = ("inherit",) + _SURFACES` ao lado de `_FLOORS`/`_MODES` (`:81-91`).

### 1.4 `/config` e i18n

- **Sem mudança em `governor/config_ui.py`.** `config_groups._RULES`: `("remoto", r"^GATEKEEPER_MINIAPP", "miniapp")` antes de `^GATEKEEPER_REMOTE(_MODE|_TIMEOUT)?$` (`:90`); `LABELS`: `"miniapp": {"pt": "Mini App", "en": "Mini App"}`. `remoto` já em `SUBDIVIDED` (`:168`). Resultado: `⚙ Configuração › 📱 Telegram › Mini App` (cabe em `PAGE_SIZE=8`).
- Rótulos via `_short()` (`config_ui.py:159-165`) ≤ 22 chars. Bool toggle 🟢/🔴 (`:659-664`); enums 3 botões/linha (`:734-751`). `STATIC_URL` com 🔒 (`:717-718`).
- **Textos obrigatórios:** `DESCRIPTIONS_EN`, `HELP` (bloco `_OUTROS`, `:447-449`), `HELP_EN`. Ajuda de `ENABLED`/`SURFACE` **deve dizer** "não remove nada do chat; sem `STATIC_URL` tudo segue no chat".
- **Rótulos novos** (Fase 3): `btn_open_miniapp` {"pt": "📱 Abrir na Mini App", "en": "📱 Open in Mini App"} em `i18n.GATEKEEPER` **e** `_FALLBACK_PT` — `tests/test_i18n.py:216-219` reprova se divergir.
- `.env.example`, `docs/CONFIGURATION.md`: todas as chaves.

### 1.5 Alternativas descartadas

| Alternativa | Por que não |
|---|---|
| Enum único `GATEKEEPER_MINIAPP=off\|chat\|miniapp\|auto` | Dois eixos num valor (mesmo erro documentado em `:170-172`) |
| `SURFACE` crítica | Reprovaria teste de crítica-editável; ou perderia edição pelo celular |
| `ENABLED` crítica | Perde kill-switch pelo celular; ligar com URL vazia é no-op |
| Bool por fluxo | Perde `auto` e `inherit` |
| Pin por projeto em `.gatekeeper-suite.json` | Escopo negativo |
| Preferência em `CloudStorage` | Guardião decide no servidor |

## 2. Resolução em runtime — `suite_core/miniapp_flags.py`

```python
FLOWS = ("notify", "status", "config", "plan", "question")
def surface_for(flow: str, *, cwd: str = "", available: Optional[bool] = None) -> str:
    """'chat' ou 'miniapp'. Nunca levanta; toda duvida resolve para 'chat'."""
```

**Precedência:** (1) `flow not in FLOWS` → `chat`; (2) `ENABLED` falso → `chat`; (3) `STATIC_URL` vazia ou não-`https://` → `chat`; (4) `FLOW_<FLOW>` ≠ `inherit` → usa; senão `SURFACE`; (5) `auto` → `miniapp` se `available` `True`, senão `chat` (`available=None` consulta `miniapp_health.is_available()`, Fase 7; até lá `False`); (6) exceção → `chat` com traço no log.

`effective()` e não `os.getenv`: daemon longevo leria valor de quando subiu. Custo só no envio de mensagem; cache 5 s opcional.

**Consulta no guardião** (com guarda de import, igual `_t` `:6766-6791`):
```python
def _miniapp_surface(flow: str) -> str:
    try:
        from suite_core.miniapp_flags import surface_for
        return surface_for(flow)
    except Exception:
        return "chat"
```
Uso sempre **aditivo**: `if _miniapp_surface("notify") == "miniapp": rows.insert(0, [web_app_button(...)])` — nunca `else: remover`.

**Regra testável:** "payload com flags default == payload de hoje" (snapshot) e "payload com `miniapp` == payload de hoje + exatamente uma linha a mais".

Descartados: `GATEKEEPER_SURFACE_*` sem `MINIAPP` (regex teria de listar; sugere que chat é configurável); `GATEKEEPER_MINIAPP_FLOWS="plan,config"` csv (text ⇒ não editável).

## 3. Plano de migração — 7 fases

Unidade de corte: **cada capacidade de escrita da Mini App é fase própria** (escrita = risco de segurança, precisa ser abandonável isoladamente). Leitura e botões aditivos agrupam-se.

**Reversão transversal:** (a) runtime com `ENABLED=false` (ou `SURFACE=chat`) sem reinício de sessão; (b) código com `git revert` de um commit por fase — toda fase adiciona módulos novos e toca existentes só em `if surface == "miniapp":`.

**Aceitação comum:** `python -m pytest tests/ -q` verde + gate manual + linha da fase atualizada no doc.

### Fase 1 — Registry, grupo, textos e resolvedor (sem comportamento)
- Chaves em `config_registry.py`; `_RULES` + `LABELS`; `DESCRIPTIONS_EN`, `HELP`, `HELP_EN`; `miniapp_flags.py`; `.env.example`, `docs/CONFIGURATION.md`; `tests/test_miniapp_flags.py` (tabela de precedência).
- Não quebra: nenhum leitor consome. Testes existentes passam a cobrir.
- Gate: `/config` › Telegram › Mini App mostra chaves; toggle grava, reinicia daemon, auditoria; `STATIC_URL` 🔒; `configure --set/--unset` funciona.
- Risco aceito: botões inertes até Fase 3 — ajuda explícita.

### Fase 2 — Fundação de backend (frente 2), atrás do interruptor
- `initdata.py` (vetores de teste); `BOT_API_METHODS` += `setChatMenuButton`; chaves `INITDATA_MAX_AGE`/`API_PORT`; processo da API + túnel; `doctor` reporta.
- Não quebra: API só sobe se `ENABLED=true`.
- Gate: `doctor` off não menciona porta; on sobe e responde health; `initData` forjado/velho recusado.
- Restrição: não alterar semântica de `legacy`/`hybrid` (`session_frozen`, `:173-175`).

### Fase 3 — Primeiro consumidor: botão `web_app` em notificações (`FLOW_NOTIFY`)
- `governor/remote.py:notify(..., reply_markup=)`; `_notify_plan_ready` com botão; página estática "shell" que lê a tela do fragmento; `btn_open_miniapp` em `i18n` + `_FALLBACK_PT`; `link_preview_options` (estilo novo).
- Não quebra: snapshot "flags default ⇒ `sendMessage` byte-idêntico" (dedup 6h intacto).
- Gate (legado e híbrido): pausa do governor off = mensagem de ontem; on = mesma + 1 botão; toque abre tela `pause`; hipótese "notificação do SO pula para Mini App" **testada e registrada** (fecha [HIPÓTESE A VALIDAR] da pesquisa §6).

### Fase 4 — Telas de leitura: `/status` e `/config` read-only (`FLOW_STATUS`, `FLOW_CONFIG`)
- GET read-only autenticados; Menu Button `MenuButtonWebApp` publicado no start do daemon **só se** `ENABLED=true` (`MenuButtonDefault` restaurado quando false — por isso `needs_restart`); botão `web_app` no topo de `/status` e `/config`.
- Não quebra: chat inalterado; `snapshot()` já mascara.
- Gate: off sem Menu Button; on com; `/config` chat paginado/editável como hoje; Mini App mostra `source`/`shadowed`, nunca token inteiro.

### Fase 5 — Leitura do plano integral (`FLOW_PLAN`, read-only)
- GET do plano por id opaco (`revision_hash` já existe); linha "📱 Ler plano completo" em `build_prompt`; tela de leitura.
- Não quebra: `PLAN_EXCERPT_CHARS`, timeouts, `DEFER` intocados.
- Gate: plano > 4096 chars: chat corta declarado; Mini App íntegro; hash igual nos dois; decidir no chat fecha.
- Dívida: `plan_review/*.py` sem i18n — registrar.

### Fase 6 — Escritas pela Mini App
- Sub-fases, menor → maior risco, commit e gate próprios: **6a** toggles de `/config` (`settings_writer.set_key` com `authorized_chat_id`); **6b** `AskUserQuestion` (`FLOW_QUESTION`); **6c** decisão de plano.
- POST com `initData` validado **e** id/nonce de uso único por formulário; resposta espelhada no chat (`editMessageText` da mesma mensagem).
- Não quebra: botões do chat funcionam **em paralelo**; primeiro a chegar vence (CAS); segunda descartada.
- Gate (células de corrida, molde GATE-20260814-02): chat e Mini App quase simultâneos ⇒ uma decisão; `initData` de outro `user.id` ⇒ recusado; id reusado ⇒ recusado; timeout ⇒ `ask` local / `DEFER`.

### Fase 7 — `auto`, doctor, essenciais, gate final
- `miniapp_health.py` (arquivo de saúde com TTL, escrito pela API; `is_available()` lê sem rede); `ENABLED` e `SURFACE` → `essential=True`; doctor consolidado; planilha de gate completa.
- Não quebra: `auto` com probe ausente/velho = chat.
- Gate: derrubar túnel com `SURFACE=auto` ⇒ próxima mensagem sem botão; subir ⇒ volta; regressão dos 5 fluxos do GATE-20260814-02 com `ENABLED=false` e `true`.

## 4. Escopo negativo

1. Remover/desativar/encolher/trocar default de qualquer comando, botão, mensagem ou estado do chat (`_permission_keyboard`, `REMOTE_TIMEOUT`, dedup, `PLAN_EXCERPT_CHARS`, textos pt).
2. Permissão remota e elicitação MCP pela Mini App — sem chave, por construção.
3. Elicitação MCP **com campos** — gap próprio.
4. Webhook. Transporte segue `getUpdates`.
5. Attachment Menu (forma 7) e Inline Mode (forma 5).
6. OIDC.
7. Multiusuário real: um `chat_id` autorizado; isolamento = `initData.user.id == GATEKEEPER_REMOTE_CHAT_ID`.
8. Pin por projeto.
9. Semântica/defaults de `GATEKEEPER_REMOTE_MODE`, `GATEKEEPER_HYBRID_*`, divergência 60s/200s.
10. `_PROMPT_CMD_RE` para `gk live`, i18n de `plan_review`, `PlanDecisionChannel.notify()` morto, `stalemate_policy` desligado — dívidas registradas.
11. Pagamentos, `CloudStorage`/`SecureStorage`, biometria, sensores, `shareToStory`.
12. Remoção de chaves do registry.

## 5. Impacto em `docs/context/`

| Quando | Doc | Ação |
|---|---|---|
| Síntese | `telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` | Plano único; tabela de fases com "Estado" |
| Idem | `INDEX.md` | Linha ARCO-C-…-02; ARCO-C-20260825-01 → EXECUTADA |
| Fase 1 | `config-audit-20260818.md` | Nota de rodapé com novo inventário |
| Fase 1 | `docs/CONFIGURATION.md`, `.env.example` | Chaves |
| Fase 3 | `i18n-cobertura-20260820.md` | `btn_open_miniapp` |
| Fase 3 | `telegram-miniapp-GATE-<data>-01-notificacao-e-hipotese-do-so.md` | Gate + hipótese da pesquisa §6 |
| Fase 5/6 | `telegram-miniapp-GATE-<data>-02-escritas-e-corridas.md` | Células de corrida |
| Fase 7 | `telegram-miniapp-GATE-<data>-03-gate-final-do-arco.md` | Regressão completa |
| Cada fase | `telegram-superficie-atual.md` §6 | Preencher tabela-resumo |

## 6. Riscos

| Risco | Mitigação |
|---|---|
| Fase 1 botões inertes | Ajuda explícita; Fase 3 é a próxima |
| `gatekeeper.py` sem `suite_core` | Guarda de import → `chat`; teste com `sys.path[0]=gatekeeper/` |
| Esquecer allowlist | Teste em `test_broker_server` |
| `effective()` custoso | Só no envio; cache 5 s |
| Hospedeiro da API em `legacy` | Frente 2; não alterar `session_frozen` |
| `len(editable()) > len(SETTINGS)//2` (`:78-80`) | +6 editáveis em +8 chaves mantém razão |
| `essential` sem curadoria | Só Fase 7, só `ENABLED` + `SURFACE` |
| Nonce/CAS Fase 6 | Reusar seção crítica existente |
