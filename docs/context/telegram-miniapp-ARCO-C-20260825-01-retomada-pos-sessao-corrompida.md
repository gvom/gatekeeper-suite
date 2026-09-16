# ARCO-C-20260825-01 — Retomada da fase de design (sessão anterior corrompida)

## Por que este registro existe

A sessão de Claude Code que estava conduzindo a fase de **design** deste arco
(`plan-decision-flow-modes`, id `2d73e7ea-8f47-4316-b0a3-a7b815a2e87d`) ficou
irrecuperável: bug conhecido e sem correção do Claude Code
([anthropics/claude-code#58427](https://github.com/anthropics/claude-code/issues/58427),
fechado `not_planned`) — em resumos com hiato longo, o `previous_message_id`
de diagnóstico de cache que a CLI manda pra API fica obsoleto e a API rejeita
com 400, sem nenhum jeito de reparar localmente (nenhum id `msg_...` restante
no transcript é recente o bastante pra ser aceito). Detalhe completo, se
precisar, no histórico da conversa que gerou este arquivo.

Este documento existe pra retomar o trabalho numa sessão nova sem perder o
que já foi decidido/produzido.

## Estado do arco (ver também `INDEX.md`)

- **ARCO-C-20260822-01** (pesquisa de capacidades Mini App) e
  **ARCO-C-20260822-02** (mapeamento da superfície Telegram atual) —
  **concluídos**, docs em `telegram-miniapp-research.md` e
  `telegram-superficie-atual.md`. Leia os dois integralmente antes de
  continuar — todo o design depende deles.
- **Fase de design** (este registro) — **interrompida antes de terminar**.
  Três subagentes `Plan` foram disparados em paralelo e todos os três foram
  interrompidos no meio do trabalho (`[Request interrupted by user for tool
  use]`, 2026-08-23 17:46) — nenhum produziu plano final. **Precisam ser
  refeitos, não só retomados** (não há output parcial reaproveitável).

## Requisito inviolável do dono (verbatim, vale pra qualquer subagente novo)

> "IMPORTANTE: NÃO MIGRAR O BOT PARA A MINI APP." A solução deve ser híbrida
> e coexistente, mantendo integralmente a interface atual baseada em chat do
> bot e adicionando uma Telegram Mini App como uma segunda forma de
> interação. A interface de bot atual não deve ser removida, desativada nem
> substituída por padrão — e também serve como fallback permanente.

## As três frentes de design pendentes

Relance como três subagentes `Plan` em paralelo (mesmo padrão da sessão
anterior). Prompts completos abaixo — **use exatamente estes**, já validados
como escopo correto:

### 1. Divisão bot/Mini App e arquitetura de API única

Foco: classificar cada fluxo inventariado em `telegram-superficie-atual.md`
em uma de 4 categorias (só chat / ambas superfícies / preferência Mini App
com fallback chat / depende de recurso não confirmado); desenhar a camada de
Application Services compartilhada (menor refactor possível, projeto
valoriza mudança cirúrgica); decidir a relação entre a API HTTP do Mini App
e o broker loopback existente (`suite_core/remote/broker_server.py`).

Arquivos a ler: `suite_core/remote/`, `governor/remote.py`,
`governor/config_ui.py`, `plan_review/telegram.py`, `gatekeeper.py`,
`suite_core/config_registry.py`.

### 2. Hospedagem e segurança

Foco: o projeto é 100% local (só loopback 127.0.0.1 + polling pra API do
Telegram), mas Mini App exige `WebAppInfo.url` HTTPS público. Enumerar
opções reais de hospedagem (túnel reverso, página estática + túnel só pra
API, VPS, ou não fazer Mini App pra fluxos que exigem backend local) com
prós/contras honestos; desenhar autenticação via `initData` HMAC-SHA256
(nunca confiar em `initDataUnsafe`); revalidação de estado no servidor
preservando os invariantes de nonce anti-replay e fail-closed já existentes;
deep linking via `startapp=<id_opaco>` sem dado sensível no parâmetro.

**Decisão do dono já tomada pra esta frente** (pendente de detalhamento
seguro): "Opção 1 — página estática pública + túnel só para a API
(recomendada)", com isolamento estrito por usuário — cada usuário só pode
ver e interagir com as próprias informações, idealmente numa única hospedagem
(facilita atualização do Mini App) sem vazamento de dados entre usuários.
**Este requisito deve entrar no prompt do subagente ao relançar.**

Arquivos a ler: `suite_core/remote/broker_server.py`,
`suite_core/remote/__init__.py`, `suite_core/config_registry.py`,
`suite_core/settings_writer.py`, `governor/config_trigger.py`.

### 3. Fases e feature flags

Foco: config de preferência de superfície (Chat/Mini App/Automático) como
chaves `GATEKEEPER_*` novas em `suite_core/config_registry.py`, default
preservando comportamento atual (chat, opt-in); granularidade de feature
flags por fluxo reaproveitando `config_registry.effective()`; plano de
migração incremental em fases (dono sugeriu 7, mas subagente pode propor
outro número se justificar) — cada fase testável isoladamente, não quebra
nada, é abandonável; critério de aceitação por fase
(`python -m pytest tests/ -q` + gates manuais); escopo negativo explícito.

Arquivos a ler: `suite_core/config_registry.py`,
`suite_core/settings_writer.py`, `governor/config_ui.py`,
`suite_core/i18n.py`, `docs/context/INDEX.md`.

## Depois que as três frentes voltarem

Sintetizar os três designs num plano único, confrontar com o Gap Analysis
do arco, e seguir o fluxo normal (`/gap-analysis` → implementação por fase →
`docs/context/` atualizado → `python -m pytest tests/ -q`).
