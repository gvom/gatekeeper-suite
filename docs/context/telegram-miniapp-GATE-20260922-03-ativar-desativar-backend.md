# GATE-20260922-03 — Ativar/desativar backend individualmente (Rodada 6)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (6 fases, aprovado via
`ExitPlanMode`).

**Pedido do dono:** poder ligar/desligar cada backend configurado individualmente — desativado,
fica indisponível pra uso, mesmo que apareça em `GATEKEEPER_BACKEND_CHAIN` (é pulado). Nas três
superfícies: Mini App, `/config` no Telegram, e o CLI.

## O que não existia

Investigação prévia confirmou: nenhuma chave por-backend existia (`GATEKEEPER_<BACKEND>_ENABLED`
ou similar). O terreno já estava preparado — allowlist canônica de 8 backends, validação CSV já
usada por `GATEKEEPER_BACKEND_CHAIN`, pipeline de escrita genérico (Telegram/Mini App/CLI já
funcionam pra qualquer chave nova só de registrá-la).

## As 6 fases

1. `GATEKEEPER_BACKEND_DISABLED` (CSV, crítica, validada contra a allowlist de
   `GATEKEEPER_BACKEND`) + `config_registry.disabled_backends()`, ponto único de leitura —
   commit `56d6283`.
2. Filtro aplicado nos 3 consumidores reais: `gatekeeper.py::_build_backend_chain_verbose()`
   (decisão real), `providers.py::configured_chain()` (health/probe/CLI),
   `plan_review/backends.py::build_callers(backends=[...])` explícito (painel de auto-revisão,
   único caminho que bypassa `active_backends()`) — commit `4669593`.
3. `suite_cli.py providers enable|disable <backend>` (sob o `providers` já existente, não um
   comando novo — mesmo domínio de `providers list/check/models`); `providers list` ganha uma
   segunda seção com os 8 backends e estado — commit `3779054`.
4. Telegram `/config`: verificado que o caminho genérico já cobre (sem código novo) — a chave
   aparece na categoria "backends", renderiza com ajuda/valor/origem, aciona o fluxo de
   confirmação de chave crítica, tudo herdado de `GATEKEEPER_BACKEND_CHAIN`.
5. Mini App: chips de ativar/desativar reaproveitando o componente da Fase 15
   (`.chip-group`/`.tier-chip`), semântica invertida (chip = ativado, valor gravado = CSV dos
   desativados) — commit `98fda1c`.
6. Gate ao vivo (este documento) — commit `dc44f66` (achado real, ver abaixo).

## Gate ao vivo (Fase 6)

Script real (não mock), ambiente isolado, exercitando os 3 consumidores E o CLI de ponta a ponta:

1. `suite_cli.py providers disable openrouter` (CLI real) → `disabled_backends()` reflete.
2. `gatekeeper.py::_build_backend_chain_verbose()` real: `openrouter` some da cadeia mesmo
   listado em `GATEKEEPER_BACKEND_CHAIN`, motivo logado corretamente.
3. `providers.py::configured_chain()` real: mesmo resultado.
4. `plan_review/backends.py::build_callers(backends=["openrouter","ollama"])` real: `openrouter`
   pulado mesmo passado explicitamente.
5. `suite_cli.py providers enable openrouter` reverte; cadeia volta ao normal (motivo volta a
   ser "sem credencial", já que esta máquina não tem `OPENROUTER_API_KEY` configurada — correto).

**Achado real durante o gate:** a ordem das checagens em `_build_backend_chain_verbose()` fazia
um backend desativado E sem credencial ser relatado como "sem credencial" — verdade incompleta,
escondia a decisão real do dono no log. Corrigido: "desativado pelo dono" agora é checado ANTES
de credencial, e vence o motivo relatado (o resultado — fora da cadeia — sempre esteve certo).

Publicado no `gh-pages` (`688ee19`).

## Verificação end-to-end

`python -m pytest tests/ -q` verde (2003 passed) após cada fase.
