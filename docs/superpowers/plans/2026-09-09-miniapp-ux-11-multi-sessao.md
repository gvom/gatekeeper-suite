# Fase 11 do redesign de UX da Mini App (Rodada 2) — multi-sessão

**Plano estratégico:** `C:\Users\gvome\.claude\plans\pure-hatching-cloud.md` (Fase 11, Rodada 2)
**Fase anterior:** Fase 10 (`GATE-20260909-14`, feedback nativo), aprovada.

## Goal

Home hoje só mostra a decisão pendente mais recente (colapsa `list_open()` pra um item); Status só
mostra a sessão "melhor" entre as execuções abertas (colapsa `ManifestStore.open_runs()` pra uma).
Os dois dados já existem completos — a Fase 11 troca "escolher um" por "listar todos", nos dois
lugares, e resolve a lacuna real que isso expõe: `Card` não carrega identidade de sessão/origem
nenhuma, então uma lista de múltiplos cards seria indistinguível pro dono.

## Architecture (estado atual confirmado por leitura direta)

**Decision Inbox — sem identidade de sessão, confirmado nos 3 emissores de card:**
- `Card` (`suite_core/miniapp/decision_inbox.py:31-39`) tem `id, kind, payload, options, state,
  ts, ttl` — nenhum campo de sessão/origem.
- `list_open()` (`decision_inbox.py:80-99`) devolve `{id, kind, ts}` por item — nem repassa
  `payload` (por design, é leitura rasa) nem teria de onde tirar sessão mesmo se repassasse.
- Permissão (`gatekeeper.py:8044-8065`, `_miniapp_permission_card`) JÁ recebe `session_id` como
  parâmetro (usa em `_is_autonomous(session_id)`/`_auto_floor(session_id)`) — só não repassa pro
  `post_card()`. Caso trivial.
- Pergunta (`gatekeeper.py:7355`, `_miniapp_question_card(questions, context)`) NÃO recebe
  `session_id` — precisa subir até `_question_ask_remote` (`gatekeeper.py:7540`) e daí até o
  chamador (`gatekeeper.py:7992`), onde `event` (com `event["session_id"]`) já está em escopo
  (usado em `_question_transcript_context(event)`, linha 7987). Precisa de threading por 2
  funções.
- Plano (`plan_review/telegram.py:137-159`, `_miniapp_card(self, context, options)`) — a classe
  `PlanDecisionChannel` (linha 70-79) não guarda `session_id`; precisa verificar no momento de
  implementar de onde `ask_decision`/`_miniapp_card` são chamadas (código do governor) se
  `session_id` já está disponível ali ou se precisa vir de `os.environ.get("CLAUDE_SESSION_ID")`
  como fallback (mesmo padrão usado em `session_status.collect()`,
  `suite_core/session_status.py:147`). Grep de verificação das linhas reais IMEDIATAMENTE antes
  de editar (protocolo já estabelecido pra `gatekeeper.py`/módulos do fluxo de permissão/pergunta).

**`routes.py`'s `pending()` — colapso confirmado:**
- `pending()` (`suite_core/miniapp/routes.py:173-179`): `abertos = inbox.list_open(); primeiro =
  abertos[0]` — devolve só o primeiro item de uma lista que já tem todos.

**`session_status.default_payload()` — colapso confirmado, MESMO padrão:**
- `default_payload()` (`suite_core/session_status.py:220-235`): itera `ManifestStore().open_runs()`
  (já devolve TODAS as execuções abertas, mais recente primeiro) e escolhe UMA — a de transcript
  mais fresco. Nenhuma mudança de storage necessária — `open_runs()` já é a lista completa,
  `RunManifest.to_dict()` (linha 350-367) já expõe `sessionId`, `goal`, `state`,
  `pendingInteraction`, `phases` etc.

## Task 1: `session_id` no Card do Decision Inbox

**Files:** `suite_core/miniapp/decision_inbox.py`, `gatekeeper/gatekeeper.py`,
`plan_review/telegram.py`

- [x] `Card` ganha campo `session_id: str = ""`; `post_card()` ganha parâmetro
  `session_id: str = ""`, persiste no JSON do card; `list_open()` inclui `"sessionId":
  dados.get("session_id") or ""` no dict devolvido por item.
- [x] Permissão: `_miniapp_permission_card` repassa o `session_id` que já recebe pro
  `post_card(..., session_id=session_id)` — chamador (`gatekeeper.py:8431-8432`) já passava
  `event.get("session_id", "")` de verdade.
- [x] Pergunta: `session_id` sobe de `event.get("session_id")` (linha ~7993) → parâmetro novo em
  `_question_ask_remote` → parâmetro novo em `_miniapp_question_card` → `post_card(...,
  session_id=session_id)`.
- [x] Plano: confirmado por leitura que `resolve_manual`/`ask_decision`/`_miniapp_card`
  (`plan_review/manual.py`, `plan_review/telegram.py`) NÃO recebem `event`/`session_id` em nenhum
  ponto da cadeia — usado o fallback já previsto no plano: `os.environ.get("CLAUDE_SESSION_ID",
  "")` (mesmo padrão de `session_status.collect`, `suite_core/session_status.py:147`).
- [x] Cards antigos (persistidos antes desta task, sem o campo) continuam lendo — `dados.get(...)`
  com default `""`, nunca `KeyError`.
- [x] Testes: `tests/test_miniapp_inbox.py` ganha cobertura de `session_id` em `post_card`/
  `list_open` (aceita omitido = `""`, aceita presente = repassado) — 3 testes novos, TDD (RED
  confirmado antes da implementação).
- [x] **Regressão encontrada e corrigida durante a suíte completa:** o fixture `_falso` do harness
  próprio de `gatekeeper.py` (`gatekeeper/test_gatekeeper.py:3911`, usado por 8 checks da seção
  "AskUserQuestion: answers, acentos, manifesto") faz `qg._question_ask_remote = _falso` com a
  assinatura antiga (`_qs, _deadline, _context=""`) — a chamada real agora sempre passa
  `session_id=...` por keyword, e o mock não aceitava, gerando `TypeError` engolido em algum ponto
  da cadeia (efeito observado: `chosen` virava `None`/vazio em cascata nos 8 checks). Corrigido
  acrescentando `session_id=""` na assinatura do fixture — `793 OK | 0 FAIL` no harness próprio
  depois.
- [x] Guardas de CSP não se aplicam (backend puro); suíte completa verde (1907 passed, 6 skipped).
- [x] Commit.

## Task 2: `routes.py` expõe listas inteiras (pending + sessões)

**Files:** `suite_core/miniapp/routes.py`

- [x] `pending()`: devolve `{"ok": True, "cards": [{"id", "kind", "sessionId"} para cada item de
  `list_open()`]}` em vez de `{"card": <primeiro ou None>}` — MUDANÇA DE CONTRATO da resposta.
  Frontend (Task 3) atualiza em commit separado antes do próximo publish/gate, não quebra nada em
  produção porque backend/frontend só valem juntos depois de publicados + daemon reiniciado.
- [x] Nova rota `GET /v1/miniapp/sessions` devolvendo `ManifestStore().open_runs()` mapeado pra
  `{"sessionId", "goal", "state", "pendingInteraction", "currentPhase"}` por item — `currentPhase`
  reusa a mesma lógica de seleção (fase `running`, senão a primeira pendente) já usada em
  `session_status.py:165-169`, sem precisar importar/estender aquele módulo.
- [x] Testes novos em `tests/test_miniapp_routes.py` (`PendingRouteTests` ampliado +
  `SessionsRouteTests` nova) cobrindo lista vazia, um card/sessão, vários, e registro da rota —
  TDD, RED confirmado antes da implementação.
- [x] Suíte completa verde (1911 passed, 6 skipped).
- [x] Commit.

## Task 3: Home lista várias decisões pendentes

**Files:** `miniapp/web/app.js`

- [x] `SCREENS.home` (`app.js:534-561`): troca `GET pending` de "um card ou null" pra "lista de
  cards" — um `<div class="card">` por item (mesmo padrão do card único atual), cada um com seu
  próprio botão "Continuar — <kind>" levando pra tela certa com o `card.id` daquele item
  especificamente. Lista vazia = nenhum card (comportamento atual preservado pro caso comum).
- [x] Guardas de CSP verdes; `node -c app.js`; detector `impeccable` (zero achados novos); suíte
  completa verde (1911 passed, 6 skipped).
- [x] Commit.

## Task 4: Status lista todas as sessões ativas

**Files:** `miniapp/web/screens_read.js`

- [x] `S.status` (`screens_read.js:33-76`): preserva o card de status "desta" sessão (topo,
  inalterado) e, numa busca independente (falha aqui não invalida o card principal), acrescenta
  uma seção "Sessões ativas" com um `<div class="card">` por item de `GET sessions` — `sessionId`,
  `state`, `goal`, `currentPhase`, `pendingInteraction` quando presentes, mesmo layout de linha
  (`row`/`k`/`v`) já usado. Lista vazia = seção não aparece (comportamento atual preservado pro
  caso comum de uma sessão só).
- [x] Guardas de CSP verdes; detector `impeccable` (zero achados novos); suíte completa verde
  (1911 passed, 6 skipped).
- [x] Commit.

## Task 5: Gate manual da Fase 11 e registro

**Files:**
- Create: `docs/context/telegram-miniapp-GATE-<AAAAMMDD>-15-multi-sessao.md`
- Modify: `docs/context/INDEX.md`

- [ ] Publicar `miniapp/web/` atualizado (branch `gh-pages`, `git subtree split` — ver
  `miniapp-host-github-pages` na memória; não é mais Netlify).
- [ ] Reinstalar + reiniciar o daemon (mudança de backend nesta fase).
- [ ] Gate manual com o dono no Telegram real:
  1. Abrir dois cards pendentes ao mesmo tempo (dois scripts sintéticos de gate em paralelo, ou um
     card sintético + uma pergunta real, se houver) — Home lista os dois, não só o mais recente.
  2. Status lista mais de uma sessão ativa, se houver mais de uma rodando.
  3. Nenhuma regressão nos fluxos já aprovados (Rodada 1 + Fases 6-10) — inclusive o caso comum de
     UM card só continua funcionando igual.
- [ ] Registrar gate; atualizar `docs/context/INDEX.md`.
- [ ] Suíte completa verde; commit final.

---

## Próximo passo

Com a Fase 11 fechada: escrever
`docs/superpowers/plans/2026-09-0X-miniapp-ux-12-texto-livre-e-destrava.md` (Fase 12 — texto
livre em `permission`, destravar config, gate final consolidado).
