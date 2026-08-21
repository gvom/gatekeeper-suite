# Fluxo de decisão de plano por modo/piso — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Após `ExitPlanMode`, a decisão do plano segue uma matriz modo×piso: no modo
não-autônomo você decide pelo Telegram; no autônomo o painel aprova por unanimidade e, sem
unanimidade, a política do piso decide — `strict` pergunta, `balanced` corrige e re-valida
sozinho e só pergunta ao esgotar rodadas, `open` nunca pergunta.

**Architecture:** O ciclo continua identificado por `session_id + prompt_id` e governado pela
state machine de 11 estados. A novidade é um laço de rodadas (revisão → correção via LLM →
recaptura → nova revisão) por cima do `engine.review()` atual, mais uma pergunta de impasse no
`PlanDecisionChannel` e um decisor autônomo para o piso `open`. `allow` continua saindo com
`updatedInput` — agora carregando o plano **final** (revisado, quando houve correção).

**Tech Stack:** Python 3.12+, pytest; backends via cadeia existente (`plan_review/reviewers.py`
transport); Telegram via `RemoteInteractionBridge`.

**Spec:** este arquivo (o pedido do dono está na seção "Matriz de decisão"; decisões do
consenso do painel de 3 revisores de 2026-08-20 estão em "Decisões fixadas").

## Global Constraints

- Fail-closed em tudo: falha de infra/parse/orçamento nunca vira aprovação (§10/§11/§12).
- `strict` **nunca** auto-aprova, nem com unanimidade (invariante de `autonomy.py`).
- Transições só pela tabela de `state_machine.py`; revisão de plano nova exige recaptura
  (`CHANGES_REQUIRED → PLAN_CAPTURED → REVIEWING`) com novo `revision_hash`.
- Orçamento **único por ciclo** atravessa as rodadas: `Limits` atuais
  (`max_rounds=3`, `max_calls=24`, `max_cost_usd=1.0`, `global_deadline_s=240.0`) — sem chave
  de config nova.
- `allow` sempre com `updatedInput` contendo o plano validado (§6.1) — o **revisado**, se houve.
- Suíte verde: `pytest tests/ governor/tests/` + harness `gatekeeper/test_gatekeeper.py`;
  `python install.py` ao tocar hook. Commits convencionais, um por task.

## Matriz de decisão (o contrato desta feature)

| Modo | Piso | Painel unânime | Sem unanimidade |
|---|---|---|---|
| não-autônomo | qualquer | (painel só roda se você pedir "Revisar") | decisão sua no Telegram: Aprovar / Modificar / Rejeitar / Revisar; sem resposta no prazo → defer para o prompt nativo no terminal |
| autônomo | strict | painel consultivo: relata e **pergunta** (nunca aprova sozinho) | **pergunta** de impasse: Revisar e corrigir / Aprovar assim mesmo / Rejeitar / Modificar |
| autônomo | balanced | `APPROVED` automático | laço de correção automático até unanimidade ou esgotar rodadas/orçamento; **esgotou → pergunta** de impasse |
| autônomo | open | `APPROVED` automático | mesmo laço; esgotou → **decide sozinho**: só achados não-bloqueantes → aprova com warnings; bloqueante mantido → `DENY` com as correções (Claude refaz o plano). Nunca pergunta. |

**Rodadas:** `Limits.max_rounds = 3` = 1 revisão inicial + até 2 rodadas de correção. Rodada
nova só inicia se ainda há orçamento (custo, chamadas, deadline); sem orçamento = "esgotado".

**Arbitragem (inalterada):** achado bloqueante contestado vai ao árbitro; árbitro indisponível
ou fora do schema **mantém** o achado (`arbiter.unavailable`). Maioria só decide o que não
bloqueia.

## Decisões fixadas (consenso do painel, 2026-08-20)

1. Correção automática **reescreve o plano via LLM** e recaptura — nunca edita a revisão em
   vigor; o hash apresentado é sempre conferido antes de autorizar (`APPROVED →
   EXECUTION_AUTHORIZED` preservado).
2. Piso `open` sem veto humano, mas **não** é "aprova qualquer coisa": bloqueante mantido após
   as rodadas devolve `CHANGES_REQUIRED`/`DENY` com correções — autônomo, porém restritivo.
   Toda decisão sozinha gera `record_choice` + `notify` informativo no Telegram (auditoria,
   decisão do dono em P01: "open decide tudo, com log").
3. Orçamento compartilhado entre rodadas para impedir explosão de custo; nenhum limite novo.
4. `CANCELLED` continua terminal; o laço de correção fica **no mesmo ciclo** (recaptura), não
   abre ciclo novo.
5. Pergunta de impasse expira no `decision_timeout_s` vigente (default 300s, teto
   `MAX_DECISION_TIMEOUT_S=330`) e cai no fallback do terminal — mesmo prazo do fluxo manual.

---

### Task 1: Política de impasse por piso (`plan_review/autonomy.py`)

**Files:**
- Modify: `plan_review/autonomy.py`
- Test: `tests/test_plan_review_autonomy.py`

**Interfaces:**
- Produces: `ASK = "ask"`, `FIX_THEN_ASK = "fix_then_ask"`, `FIX_THEN_DECIDE = "fix_then_decide"`;
  `def stalemate_policy(authority: Authority) -> str` — mapeia
  (autonomous, floor): não-autônomo→`ASK`; strict→`ASK`; balanced→`FIX_THEN_ASK`;
  open→`FIX_THEN_DECIDE`. Leitura ilegível já vira strict em `read_floor` (mantém).

- [ ] **Step 1: Testes primeiro** — casos: cada piso ×autônomo on/off; floor alias
      (`rigido`,`yolo`, `1/2/3`); falha de leitura → `ASK`.
      Run: `python -m pytest tests/test_plan_review_autonomy.py -q` → FAIL.
- [ ] **Step 2:** Implementar `stalemate_policy` (função pura, ~15 linhas, sem I/O).
- [ ] **Step 3:** `python -m pytest tests/test_plan_review_autonomy.py -q` → PASS.
- [ ] **Step 4: Commit** `feat: politica de impasse por piso no plan review`

### Task 2: Gerador de revisão do plano (`plan_review/revision.py` — novo)

**Files:**
- Create: `plan_review/revision.py`
- Test: `tests/test_plan_review_revision.py`

**Interfaces:**
- Consumes: `Outcome` (mantidos/corrections), `PanelInput.plan`, `original_intent`,
  transporte injetável no padrão de `reviewers.py` (callable que recebe prompt+schema e
  devolve dict; contabiliza no `Budget` via `orcamento.check/charge` como as lentes).
- Produces: `class RevisionError(ValueError)`;
  `def revise(plan: str, outcome, *, original_intent: str, run_reviser: Callable,
  budget: Budget) -> str` — devolve o texto do plano revisado.
- Guardas: resposta deve ser `{"plan": str}` não-vazio, `len ≤ Limits.max_plan_chars`,
  diferente do plano de entrada; qualquer desvio → `RevisionError` (tratado como
  "rodadas esgotadas", nunca como aprovação).

- [x] **Step 1: Testes primeiro** — happy path; resposta fora do schema; plano vazio;
      plano idêntico; estouro de `max_plan_chars`; `BudgetExceeded` propaga. → FAIL.
- [x] **Step 2:** Implementar prompt de correção: plano + achados mantidos (criterion,
      evidence, correction) + intenção original **do transcript** (mesma regra do árbitro:
      nunca só a seção Context do próprio plano) + instrução "devolva o plano completo
      corrigido em JSON `{plan}`".
- [x] **Step 3:** PASS; commit `feat: gerador de revisao de plano via llm`

### Task 3: Laço de rodadas (`plan_review/rounds.py` — novo)

**Files:**
- Create: `plan_review/rounds.py`
- Test: `tests/test_plan_review_rounds.py`

**Interfaces:**
- Consumes: `engine.review`, `revision.revise`, `PlanReviewStore`
  (`set_state`, `capture`, `record_choice`), `Budget` único.
- Produces: `@dataclass RoundsResult(outcome: Outcome, plan: str, revision_hash: str,
  rounds_used: int, exhausted: bool, trail: tuple)`;
  `def review_with_autofix(panel: PanelInput, *, policy: str, store, ciclo, run_lens,
  run_arbiter, run_validator, run_reviser, budget) -> RoundsResult`.
- Loop: `review()` → aprovado? retorna. Senão, se `policy` em
  {FIX_THEN_ASK, FIX_THEN_DECIDE} e `budget.start_round()` ainda cabe e rodada <
  `max_rounds`: `revise()` → `store.set_state(CHANGES_REQUIRED)` →
  `store.capture(...)` da revisão nova (novo hash) → `set_state(REVIEWING)` → repete.
  `RevisionError`/`BudgetExceeded` → `exhausted=True` com o último `Outcome`.
  `policy == ASK` nunca corrige: devolve na primeira não-unanimidade.

- [ ] **Step 1: Testes primeiro** — aprova na 1ª; corrige e aprova na 2ª; esgota as 3;
      `ASK` não corrige; orçamento estoura no meio → fail-closed; transições gravadas na
      ordem certa (usar store real em tmp, como `test_plan_review_store.py` faz). → FAIL.
- [ ] **Step 2:** Implementar (~120 linhas), cada rodada em `trail` com
      hash/estado/motivos para o transcript.
- [ ] **Step 3:** PASS; commit `feat: laco de correcao multi-rodada no painel de plano`

### Task 4: Pergunta de impasse no Telegram (`plan_review/telegram.py`)

**Files:**
- Modify: `plan_review/telegram.py` (novo método em `PlanDecisionChannel`)
- Test: `tests/test_plan_review_telegram.py`

**Interfaces:**
- Produces: `def ask_stalemate(self, prompt: str, *, allow_retry: bool) -> Answer` —
  botões: `🔁 Revisar e corrigir` (kind novo `RETRY_REVIEW`) / `✅ Aprovar assim mesmo`
  (EXECUTE) / `❌ Rejeitar` / `✏ Modificar` (MODIFY → `ask_text`). `allow_retry=False`
  quando as rodadas já esgotaram (balanced pós-laço não oferece "Revisar" de novo além
  do teto — oferece só quando ainda há rodada no orçamento).
- `build_stalemate_prompt(outcome, round_number, ...)` resume os achados mantidos
  (criterion + correction, truncado em `PLAN_EXCERPT_CHARS`, mensagem ≤ `TELEGRAM_LIMIT`).
- Textos no mesmo padrão/idioma dos existentes do canal; um rótulo por fluxo
  (restrição documentada no próprio arquivo).

- [ ] **Step 1: Testes primeiro** — bridge fake: cada botão vira o kind certo; timeout →
      `Answer` vazio (defer); `allow_retry=False` omite o botão; truncagem. → FAIL.
- [ ] **Step 2:** Implementar. **Step 3:** PASS;
      commit `feat: pergunta de impasse do plano no telegram`

### Task 5: Decisor autônomo do piso open (`plan_review/rounds.py`)

**Files:**
- Modify: `plan_review/rounds.py`
- Test: `tests/test_plan_review_rounds.py`

**Interfaces:**
- Produces: `def decide_alone(result: RoundsResult) -> str` — devolve `"approve"` se não
  resta bloqueante mantido nem abstenção (só major/minor/info viram warnings), senão
  `"changes"`. Sempre acompanha `store.record_choice(..., choice=f"auto:{decisao}",
  actor="panel:open")` e `channel.notify()` informativo (decisão + motivos, sem pergunta).

- [ ] **Step 1: Testes primeiro** — só não-bloqueantes → approve com warnings; bloqueante
      mantido → changes; abstenção pendente → changes (§10); choice+notify gravados. → FAIL.
- [ ] **Step 2:** Implementar. **Step 3:** PASS;
      commit `feat: decisao autonoma do piso open pos-rodadas`

### Task 6: Roteamento no gate (`plan_gate.py` + `plan_review/manual.py`)

**Files:**
- Modify: `plan_gate.py`, `plan_review/manual.py` (`build_panel_runner`/`resolve_manual`)
- Test: `tests/test_plan_gate.py`, `tests/test_plan_gate_fail_closed.py`,
  `tests/test_plan_review_manual.py` (se não existir, criar seções nos de gate)

**Interfaces:**
- `build_panel_runner` passa a montar `review_with_autofix` com
  `policy = stalemate_policy(panel_authority(session_id, cwd=...))` e `run_reviser`.
- Fluxo autônomo: unânime+`may_auto_approve` → `ALLOW` com `updatedInput.plan` = plano
  **final** do `RoundsResult`; impasse+`ASK`/esgotado em `FIX_THEN_ASK` →
  `ask_stalemate` (RETRY_REVIEW roda mais um `review_with_autofix` de 1 rodada se o
  orçamento permitir); `FIX_THEN_DECIDE` → `decide_alone` → `ALLOW` (com warnings no
  `additionalContext`) ou `DENY` com correções.
- Fluxo não-autônomo: inalterado (manual via Telegram, defer p/ terminal).
- Toda exceção → caminho `on_undecided` atual (fail-closed intacto:
  `test_plan_gate_fail_closed.py` continua verde sem alteração de expectativa).

- [ ] **Step 1: Testes primeiro** — matriz completa (8 células) com authority/floor
      injetados; `updatedInput` carrega o plano revisado; hash autorizado = hash da última
      recaptura; RETRY_REVIEW respeita orçamento. → FAIL.
- [ ] **Step 2:** Implementar roteamento.
- [ ] **Step 3:** `python -m pytest tests/ -q` (módulo inteiro) → PASS.
- [ ] **Step 4:** `python install.py` (tocou hook) e harness
      `python -m pytest gatekeeper/test_gatekeeper.py -q` → PASS.
- [ ] **Step 5: Commit** `feat: roteamento de decisao de plano por modo e piso`

### Task 7: Docs + auditoria

**Files:**
- Create: `docs/context/plan-review-fluxo-modo-piso-20260820.md` (matriz, rodadas=3,
  invariantes, exemplos de transcript)
- Modify: `docs/context/INDEX.md`, `README.md` (seção plan review: 1 parágrafo + matriz)

- [ ] **Step 1:** Escrever doc com a matriz desta spec e o racional das decisões fixadas.
- [ ] **Step 2:** Atualizar INDEX/README.
- [ ] **Step 3: Commit** `docs: fluxo de decisao de plano por modo e piso`

### Task 8: Verificação final

- [ ] **Step 1:** `python -m pytest tests/ governor/tests/ -q` → verde.
- [ ] **Step 2:** Harness `gatekeeper/test_gatekeeper.py` → verde; `python install.py`.
- [ ] **Step 3:** Smoke manual: sessão com `gk auto` on, piso `balanced`, plano com falha
      proposital → observar rodada de correção no transcript e mensagem Telegram só no
      esgotamento.
- [ ] **Step 4: Commit final** e atualização do Registro de Execução deste arquivo.

## Registro de Execução

| Data | Task | Resultado |
|---|---|---|
| — | — | — |
