# Fase 16 do redesign de UX da Mini App (Rodada 3) — validação real de modelo de IA via API do provedor

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 16, Rodada 3)
**Fase anterior:** Fase 15 (`GATE-20260916-19`, reclassificar enum + chips + validação de hora), aprovada.

## Goal

Os 8 campos de modelo de IA (hoje diálogo de texto livre, Fase 9) passam a buscar a lista real de
modelos disponíveis no provedor ao abrir o diálogo — sucesso vira `<select>` (edição sempre válida
por construção); falha (rede/credencial ausente) cai pro `<input type=text>` livre de sempre, com um
aviso, nunca bloqueando a edição. Reaproveita `suite_core/providers.py:probe_provider()`, que já
existe e já é usado pelo `gatekeeper-suite providers models <backend>` do CLI — nenhuma chamada de
inferência, só os endpoints de listagem de modelo de cada provedor.

## Architecture (estado atual confirmado por leitura direta)

- `probe_provider(backend, env, timeout=12.0)` (`suite_core/providers.py:149`) já devolve um
  `ProviderProbe` com `.to_dict()` (`providers.py:30-33`): `backend`, `configured`, `reachable`,
  `latency_ms`, `selected_model`, `selected_available`, `models` (lista), `detail`, `remediation`.
  Já usado por `gatekeeper-suite providers models <backend>` (`suite_cli.py:677-692`).
- **Correção sobre o caminho de rota do rascunho original** (`GET .../providers/<backend>/models`):
  `MiniAppServer.add_prefix_route()` (`suite_core/miniapp/api_server.py:115-120`) só aceita UM
  segmento de sufixo depois do prefixo, validado contra `[A-Za-z0-9_-.]{1,128}` — uma barra a mais
  (`/models`) cairia fora dessa forma e batia 404. Rota final: `GET /v1/miniapp/providers/<backend>`
  (sem o `/models` final, redundante já que a rota inteira só serve pra isso), registrada como
  `add_prefix_route("GET", ROUTE_PROVIDERS_PREFIX, ...)` — mesmo padrão de
  `ROUTE_CONFIG_PREFIX`/`make_config_set()` (`routes.py:38-59`, `routes.py:212`).
- Home da rota nova: `suite_core/miniapp/routes_read.py` (docstring já diz "Rotas GET read-only da
  Mini App"; `register()` nesse módulo, chamado de `api_server.py:388` — mesmo lugar de
  `status_handler`/`config_handler`, mesmo padrão de handler puro `(verified, body) -> (status,
  corpo)`, sem checagem manual de `verified.user_id` (rotas GET read-only não re-checam, só as de
  escrita fazem — `make_config_set`/`make_config_undo`).
- **`env` pro `probe_provider()`**: o CLI (`suite_cli.py:113-118`, `_settings_env()`) monta a partir
  do dict `"env"` gravado em `settings.json` + `SecretStore().read()` — SEM ler `os.environ` puro
  (mesmo `ANTHROPIC_API_KEY` do backend `claude` só aparece aqui se o dono gravou via
  `configure --set`, gravado no secrets.json quando o nome bate o padrão de segredo). A rota nova
  replica esse MESMO monte localmente (`load_json`/`settings_path` de `suite_core.paths`,
  `SecretStore` de `suite_core.secrets` — ambos já em `suite_core`, sem puxar `suite_cli.py` pra
  dentro de `suite_core`, direção errada de dependência).
- Mapeamento chave→backend mora NA ROTA (`routes_read.py`), não em `providers.py` — confirmado por
  leitura de `SPECS` (`providers.py:44-52`, 7 backends) e das 8 chaves reais de modelo
  (`config_registry.py:308,325,331,338,342,346,349,357`): `GATEKEEPER_MODEL`→`ollama`,
  `GATEKEEPER_GEMINI_MODEL`→`gemini`, `GATEKEEPER_CEREBRAS_MODEL`→`cerebras`,
  `GATEKEEPER_CUSTOM_MODEL`→`custom`, `GATEKEEPER_OPENAI_MODEL`→`openai`,
  `GATEKEEPER_OPENROUTER_MODEL`→`openrouter`, `GATEKEEPER_CLAUDE_MODEL` e
  `GATEKEEPER_CLAUDE_HEADLESS_MODEL`→`claude` (mesmo backend, chaves de modelo diferentes — o
  headless usa a mesma API Anthropic, só um modelo mais barato de fallback).
- Front-end: os 8 campos hoje caem no branch `text`/`path` de `attachEditor()`
  (`screens_read.js:283+`, diálogo `<dialog>` com chip + input). Precisa do MESMO mapeamento
  chave→backend espelhado em JS (não tem módulo compartilhado entre Python e JS) — mapa pequeno,
  8 entradas, duplicação aceitável.
- CSP (`connect-src https:`) já cobre o `fetch()` da Mini App pro seu próprio backend — o browser
  NUNCA fala direto com Gemini/OpenAI/etc, é a rota Python quem faz essa chamada (por isso existe a
  rota em vez de só liberar mais `connect-src`: evita CORS e nunca expõe credencial ao JS do
  navegador). Nenhuma mudança de CSP necessária.
- "Nunca bloqueia a edição" na prática: o diálogo abre IMEDIATAMENTE com o `<input>` de texto de
  sempre (comportamento inalterado por padrão); a busca da rota roda em paralelo. Se responder a
  tempo com `reachable && models.length`, troca o input por um `<select>` (adiciona o valor atual
  como opção extra se ele não estiver na lista real, pra nunca descartar silenciosamente algo que o
  dono já tinha configurado). Se falhar ou demorar, o `<input>` de texto continua do jeito que
  sempre foi, só ganha um aviso pequeno embaixo.

## Task 1: Rota `GET /v1/miniapp/providers/<backend>`

**Files:** `suite_core/miniapp/routes_read.py`, `tests/test_miniapp_routes_read.py`

- [x] Handler novo (`providers_models(verified, body, backend)`): valida `backend` contra o
  conjunto de backends conhecidos (`providers.SPECS`) — desconhecido devolve 404
  `{"ok": false, "code": "unknown_backend"}` (mesmo padrão de `unknown_key` em `make_config_set`).
  Monta `env` (replica `_settings_env()` do CLI, local, sem importar `suite_cli`), chama
  `probe_provider(backend, env)`, devolve `200, {"ok": True, **probe.to_dict()}`.
- [x] Registro: `ROUTE_PROVIDERS_PREFIX = ROUTE_PREFIX + "providers/"`,
  `servidor.add_prefix_route("GET", ROUTE_PROVIDERS_PREFIX, providers_models)` dentro do
  `register()` já existente do módulo.
- [x] Testes (TDD, RED confirmado antes da implementação): backend conhecido devolve `200` com o
  formato certo (mock de `probe_provider` pra não bater rede de verdade); backend desconhecido
  devolve `404`; registro da rota prefixada confirmado.
- [x] Suíte completa verde.
- [x] Commit.

## Task 2: Diálogo dos 8 campos de modelo busca modelos reais

**Files:** `miniapp/web/screens_read.js`

- [x] Mapa `MODELO_CHAVE_BACKEND` (as 8 chaves → backend, espelhando o mapa da Task 1).
- [x] No branch `text`/`path` de `attachEditor()`: quando `item.key` está no mapa, dispara
  `h.api(ctx, 'GET', 'providers/' + backend)` (`buscaSelectDeModelos()`) em paralelo à abertura do
  diálogo (que continua abrindo imediatamente com o `<input>` de sempre — nunca espera a rede pra
  abrir).
- [x] Se a resposta chegar com `reachable && models.length`: troca o `<input>` por um `<select>`
  com os modelos (mais o valor atual/pendente como opção extra se não estiver na lista), mantendo o
  mesmo fluxo de Salvar/Cancelar do diálogo (Fase 14/15) sem duplicar lógica — `salvar.onclick` lê
  `inp.value` na hora de gravar, funciona igual pro `<select>` que reaproveitou a mesma variável.
- [x] Se falhar, der timeout, ou vier `reachable: false`: mantém o `<input>` de texto, acrescenta um
  aviso pequeno (`muted`) explicando que não deu pra confirmar a lista real (rede ou credencial
  ausente) — edição continua liberada.
- [x] Guardas de CSP verdes; `node -c`; detector `impeccable` (mesmos 5 achados advisories já
  aceitos, nada novo); suíte completa verde.
- [x] Commit.

## Task 3: Gate manual da Fase 16 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-20-validacao-modelo-ia.md`
- Modify: `docs/context/INDEX.md`

- [x] Publicar `miniapp/web/` (branch `gh-pages`, `git subtree split`, bump cache-busting pra
  v=19, depois v=20 após o fix do achado abaixo).
- [x] Gate manual com o dono no Telegram real:
  1. Campo de modelo com provedor configurado e alcançável: diálogo mostra `<select>` com modelos
     reais.
  2. Campo de modelo sem credencial configurada (ou provedor inalcançável): diálogo cai pro
     `<input>` de texto de sempre, com aviso — edição continua funcionando.
  3. Selecionar um modelo da lista e salvar funciona pelo mesmo caminho de sempre.
  4. Nenhuma regressão nos fluxos já aprovados (Rodadas 1-2 + Fases 13-15).
- [x] **Achado durante o gate (bug real)**: nenhum sinal visível aparecia enquanto a busca da rota
  ainda rodava — investigado com teste de socket real (initData assinado de verdade) e simulação de
  DOM em Node rodando o `screens_read.js` real; os dois passaram limpo, revelando que o problema
  era só a AUSÊNCIA de feedback durante a espera, não uma falha de lógica. Corrigido: indicador
  "Buscando modelos reais do provedor..." visível desde o início, troca pro `<select>` ou pro
  aviso de falha — nunca fica sem nenhum sinal. Publicado como v=20.
- [x] **Achado durante o gate (decisão nova)**: dono perguntou por que `GATEKEEPER_BACKEND_CHAIN`
  continua travado — vira Fase 17 nova (reordenar + validar contra allowlist); a antiga Fase 17
  (gate final consolidado) virou Fase 18. Registrado no plano estratégico.
- [x] Registrar gate (`GATE-20260916-20`); atualizar `docs/context/INDEX.md`.
- [x] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 16 fechada: escrever
`docs/superpowers/plans/2026-09-1X-miniapp-ux-17-gate-final-rodada-3.md` (Fase 17 — gate final
consolidado da Rodada 3, `/impeccable document` de novo).
