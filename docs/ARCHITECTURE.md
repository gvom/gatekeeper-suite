# Architecture

## Runtime chain

The suite installs two independent Claude Code hook layers:

```text
PreToolUse -> Governor barrier -> Gatekeeper -> tool execution
PostToolUse -------------------------------> in-flight completion
SessionStart ------------------------------> Governor monitor daemon
Stop --------------------------------------> completion verifier
PreToolUse | ExitPlanMode -----------------> plan gate
```

The Governor barrier is registered first. It performs no network request: it reads the
atomic Governor state and either releases the tool immediately or holds the same pending
call until positive reset/capacity evidence is observed. Gatekeeper runs only after the
barrier releases the call.

## Completion verifier

`Stop` fires at the end of every turn, so the verifier is built around that frequency: with no
run manifest for the session it reads one absent file and returns, adding roughly the same cost
as the existing `PostToolUse` hook, which runs far more often. Work is only verified when a
manifest exists.

The verdict never comes from a model asserting that it finished. It comes from confronting two
sources:

- `suite_core/run_manifest.py` — the declared scope, recorded while the work happens: phases with
  status and evidence, planned tests with exit codes, acceptance criteria, suggestions, and a
  notification ledger. The run identity is the session id from the `Stop` payload;
- `suite_core/completion_check.py` — `verify()`, a pure function with no network and no model
  call. A phase claiming `done` whose declared file is absent is `BLOCKED`, never `COMPLETED`.
  Cancellation, a Governor pause, a live subagent, a background task, and a pending permission
  all outrank any conclusion, because none of them means the work is over.

A manifest exists because one opens itself. `manifest_bootstrap.py` runs on
`PostToolUse|ExitPlanMode` — measured to fire for both native and programmatic approval, carrying
the *approved* plan plus `isAgent` — and opens the run there, before the first implementation tool.
Identity is `SHA-256(session_id + prompt_id + approved plan hash)`, so a duplicate event recognises
what exists and writes nothing. Phases come from explicit phase headings, falling back to a single
`implementacao`; no model is called, because opening the manifest cannot depend on the thing it
exists to watch. This replaced the previous arrangement, in which the manifest depended on the agent
remembering to call `open_run()` — and the sessions where it forgot were exactly the ones with
half-finished work.

`WAITING_USER` is derived from structured state only. Every question that can interrupt a run is
recorded on the manifest as an `Interaction` — type (`ASK_USER_QUESTION`, `PERMISSION_REQUEST`,
`ELICITATION`, `PLAN_APPROVAL`, `SCOPE_DECISION`), status, redacted description, options, channel and
timestamps — bound when the question opens and released on every exit path, including the one where
the process dies mid-question. `DELEGATED_TERMINAL` deliberately does **not** count as open: the
native prompt resolves inside the tool call and `Stop` cannot run while it is in flight, so nobody
would ever mark it resolved, and counting it would make the verifier refuse to finish forever over a
question already answered. The `waiting_user` phase status counts as open work alongside it. The last assistant message is not consulted. Searching it for "?" would
turn any interrogative sentence into a block and any question without one into a false completion, so
the suite injects a standing instruction at `SessionStart` instead: ask with `AskUserQuestion`, which
records state, rather than in prose, which does not.

The file has a lifecycle separate from the run's state — `ACTIVE`, `COMPLETED`, `CANCELLED`,
`ABANDONED`, `EXPIRED` — because cleanup asks a question about the file ("does this still belong to
anyone?") and answering it from the run state would force cleanup to understand the whole state
machine to avoid deleting live work. `closed_at` is what authorises physical removal, and `prune`
simulates by default.

The request identity for a remote approval is scoped per session. The classifier cache is not, and
that asymmetry is the point: the same command deserves the same opinion without paying for two
inferences, which is what lets `PreToolUse` and `PermissionRequest` of one call share a key — but an
approval is yours and belongs to the session that asked, and a shared reuse index meant one tap
released two sessions, only one of which had been asked.

`stop_verifier.py` notifies once per state, claiming the right to send before sending and
releasing it when the send fails, so a restart neither loses nor duplicates the message.

Pending work reopens the execution with `decision: block`, and the reason names only the open
phases and the tests that were never run — listing finished work would invite redoing it. Three
guards stand against the `run -> verify -> resume -> same failure` loop, and all three are
persisted before the block is emitted: the per-phase error signature (an identical failure twice
is blocked immediately, without waiting for a cap), the per-phase attempt cap, and the per-run
cycle cap. If the write does not confirm, the block is not emitted: a cap that does not persist
is not a cap. Nothing is resumed over a Governor pause, a pending permission, a live subagent, or
a phase list that changed outside the store.

Measured in a real run: the `Stop` that follows a block arrives with `stop_hook_active` already
true. That signal forbids blocking again, not verifying — returning immediately would silence the
completion of the very work the resumption asked for. When such a re-entrant `Stop` still finds
pending work, it is forwarded to the owner once per run instead of the session ending in
silence.

### Execution state machine

`suite_core/run_state.py` holds the fifteen lifecycle states with an explicit transition table.
This is about the life of the *work*; the Governor keeps its own six-state machine for usage
pauses in `state_store.py`. Merging them would conflate "I stopped because the work is done" with
"I stopped because the quota is gone", which is the distinction the verifier exists to preserve.

An undeclared transition raises and is recorded as `run_state_invalid_transition` rather than
writing an impossible state that only surfaces screens later. `COMPLETED` is reachable only
through `VERIFYING_COMPLETION` — completing without verifying is the original defect, and the
table is where that is enforced. `path_to()` fills in intermediate steps for an observer that
sees a result without having seen each hop, so the table stays strict instead of gaining shortcut
edges.

Several agents aggregate to the worst state among them: one blocked subagent keeps the run from
completing even with the main agent finished, an unreadable state counts as the worst, and no
agent at all is `VERIFYING_COMPLETION` rather than `COMPLETED` — "nobody is running" was the
original defect.

### Automatic review panel

`plan_review/engine.py` encodes §10 as code: automatic approval happens only when all four lenses
answered validly, no abstention is pending, every contested blocking finding was arbitrated and
dismissed, the final validator approved, the reviewed hash is still current, and the budget held.
Anything missing yields `CHANGES_REQUIRED` or `BLOCKED_INFRA` — never approval. "Do not read absence
of an answer as approval" is only real when written as a condition.

`findings.py` enforces the structured schema. A blocking finding needs criterion, evidence, affected
section, consequence and objective correction; a response carrying only `approved` is invalid. A
malformed blocking finding raises rather than being dropped or accepted: dropping would let a real
problem pass in silence, accepting would block without grounds, and raising turns it into a
technical abstention that forbids automatic approval.

Blocking findings are **not** decided by vote count. Simple majority would let a real security
finding lose 1–3 to reviewers who were not looking at security — an error in the direction of
approval, which is the direction that cannot be wrong here. Contested blocking findings go to the
arbiter; majority decides only what does not block.

The arbiter receives the original intent separately from the plan, because §12 forbids using the
plan's own `Context` section as the source of intent — a plan that misdescribes its own goal would
otherwise look coherent. An unavailable arbiter, an off-schema verdict, or an uphold without an
objective correction all **keep** the finding.

The transport was reshaped by three measurements. `claude --bare -p` answers
`"Not logged in · Please run /login"` — `--bare` was attractive because skipping hooks would be the
recursion guard, but it does not carry credentials; without it the same call works. So the guard is
**structural** instead: the panel only runs from the `ExitPlanMode` gate, and a one-shot `-p` child
never calls `ExitPlanMode`. The mutation gate does run in the child, but it looks the cycle up by
`(session_id, prompt_id)` and the child has its own identity, so there is no cycle to block on.
Recursion is impossible by construction rather than by a marker variable.

`--json-schema` works and returns `result` as a **string** holding the JSON, so it needs a second
parse. And a call costs about **US$ 0.42**, dominated by ~43k cache-creation tokens because the child
loads the whole environment — six calls for a full panel come to roughly US$ 2.50, which is why the
cost ceiling defaults to a figure that lets a panel finish. A decorative ceiling is worse than none,
because it looks like protection.

The original intent comes from the transcript, whose shape was measured on a real 9439-record
session: of the `type: "user"` records, 1279 are tool results, 11 are meta, and 81 are human
messages carrying `promptId` — the same identifier the hook receives — plus `promptSource` that
separates what you typed from text injected by a hook. A matched message can be literally "sim", so a
continuation walks back to the last substantive request; treating "sim" as the intent would be
useless exactly where §12 needs it most.

`budget.py` charges before spending rather than after, so the last excess cannot slip through, and
every ceiling — rounds, calls, calls per reviewer, headless calls, cost, global and per-backend
deadlines — raises into a block. A panel that approves because the money ran out would be worse
than no panel, because it would look like review.

### Out-of-scope suggestions

Suggestions found during the work are never executed automatically. `governor/suggestion_ui.py`
publishes them grouped by theme and tied to the run that found them, and approving is the only
verb that sets `authorised`. Publication is idempotent on the pending *set*, so an unchanged list
stays quiet while a newly discovered suggestion reopens the screen. Closing the screen decides
nothing: the authorised work has already completed on its own.

## Plan review gate

`plan_gate.py` owns `ExitPlanMode` through its own hook rather than through the general tool
classifier, and `plan_review/` holds the cycle, the revision hash and the state machine. The whole
design follows from one measurement: **a hook that crashes fails open.** A gate that exited 1 with
no output let the tool through, and the transcript still read "User has approved your plan" when
nobody had. So the gate always exits 0, every error path prints an explicit `deny`, and there is an
ASCII-only fallback for the case where the accented `reason` cannot reach a cp1252 console.

An approval is bound to a `revision_hash`, never to a cycle. `has_approval` records your decision
about a text; `authorizes` additionally requires that text to still be the current plan, which is
what makes "the plan changed, so the approval no longer applies" mechanical rather than remembered.
Normalization is deliberately conservative — line endings, trailing whitespace, trailing blank
lines and Unicode form, nothing else — because normalizing too little only causes friction while
normalizing too much would let an edited plan keep an approved hash.

Cycle identity is `SHA-256(session_id + prompt_id)`: the `ExitPlanMode` payload carries no agent
id, and `prompt_id` is what separates one request from the next inside a session. Deduplication
keys on `(session_id, prompt_id, revision_hash)` because `tool_use_id` is present on `PreToolUse`
but absent from the `PermissionRequest` that follows it two seconds later — and a hook decision
suppresses that second event entirely, so the pair only appears when the gate abstains.

The gate is inert until `<config>/plan_review.json` exists: blocking plans for a feature nobody
installed would be damage, not safety. With the file present, any failure — unreadable config,
corrupt database, incomplete schema, malformed payload, unexpected exception — denies.

When the plan has no decision yet and a Telegram channel is configured, the gate asks: **Run**,
**Modify**, and — once the automatic panel exists — **Auto review**. Run authorises the hash that
was shown in the message, not "the plan", so a plan that changes between question and answer is not
covered by the answer. Modify collects the correction as a text reply, persists it, and denies with
the text in `additionalContext`, which keeps the model in plan mode with the correction in hand.

Silence is never approval. An unavailable channel, an expired deadline or an unreadable answer all
end in `defer` — the native terminal prompt decides — or in `deny`. The decision deadline is capped
below the hook's own timeout, because a hook killed for exceeding it would fail open.

A `PostToolUse|ExitPlanMode` branch of the same script records the approval you gave in the native
prompt. Measured: the event fires and its `tool_response` carries `['filePath', 'isAgent', 'plan']` —
the **approved** plan, which can differ from the proposed one because Claude Code has an
"Approved Plan (edited by user)" path. So the hash is bound to the text you actually approved.
`isAgent` is honoured: a subagent's plan approval is not your decision, and recording it as yours
would turn a choice you never made into an authorisation. Fail-closed does not apply on this event —
the tool has already run, so there is nothing to deny and a recorder that broke the turn would be
pure damage.

`plan_mutation_gate.py` blocks mutation while a review is pending. It only queries state — no
model call, no network — and is registered ahead of the general classifier so a call that is going
to be refused does not cost an inference first. Matchers are the six declared tools; MCP tools
enter by explicit list rather than a generic `mcp__.*`.

It acts in both modes. It used to act only in strict mode, because a live cycle in `defer` could
mean "I abstained and you approved in the native prompt" — and blocking then would brick the session
after a legitimate approval. The native-approval recorder removed that ambiguity: your terminal
approval is now recorded, the cycle reaches `EXECUTION_AUTHORIZED`, and a live cycle means what it
says. The consequence is stated rather than hidden: if the recorder fails, the cycle stays live and
writes are blocked *after* an approval of yours. That is the fail-closed direction, the reason
appears in the refusal, and the exit is switching the feature off. The cycle is looked up by
`(session_id, prompt_id)`, so a plan abandoned under an earlier prompt cannot imprison the work of
the next one.

The Telegram queue is shared with the Gatekeeper's permission requests and the Governor's `/config`
screen, so the plan channel takes the same `telegram-poll` lease. That is not the review's state —
which lives in SQLite — but the mutual exclusion for one external queue: polling without it would
consume the callback belonging to a pending approval.

## Shared operational core

Version 2 adds dependency-free `suite_core` modules shared by the installer, administrative
CLI, Governor, and the installed Gatekeeper compatibility entry point:

- `paths`: canonical `CLAUDE_CONFIG_DIR` paths and atomic JSON writes;
- `secrets`: restricted credential store outside `settings.json`;
- `transaction`: installation journal and rollback;
- `manifest`: version, component, origin, file hash, and drift metadata;
- `health`: unified doctor/status model;
- `recovery_journal`: one recovery record per blocked execution;
- `backend_health`: circuit breaker state isolated by provider;
- `providers`: model-list based provider validation without inference requests;
- `profiles`, `drafts`, and `project_policy`: reusable non-secret configuration;
- `notifications`, `locks`, `telemetry`, and `support`: operational services;
- `run_manifest`, `completion_check`, and `run_state`: declared scope, deterministic verdict, and
  the execution lifecycle.

The source Gatekeeper remains a single-file hook for upstream portability. During installation,
`scripts/harden_gatekeeper.py` transforms the installed copy so it delegates operational concerns
to `suite_core` without changing the hook protocol.

## Governor state machine

```text
RUNNING
  -> PAUSE_REQUESTED
  -> PAUSED_WAITING_FOR_RESET
  -> RESUMING
  -> RUNNING

FAILED -> execution allowed (fail-open)
```

The persisted state contains the pressure window that triggered the pause. A missing usage window
or temporarily unavailable metrics is treated as **unknown**, not as available capacity. The pause
is retained until one of these occurs:

1. reset time advances;
2. utilization drops enough and reaches the configured available-capacity threshold;
3. the explicit metrics-unavailable fail-open timeout is reached.

The third rule is an availability escape hatch, not reset evidence. Set
`GOVERNOR_METRICS_FAILOPEN_AFTER_MS=0` to preserve the pause indefinitely when metrics are unavailable.

## Concurrent recovery

Every blocked execution receives a unique recovery record. Records are stored independently and
transition through `waiting`, `abandoned`, `notified`, `resumed`, or `dismissed`. This prevents one
Claude session or subagent from replacing another session's checkpoint.

`checkpoint.json` remains as a latest-record compatibility mirror for existing integrations. New
administrative flows use the recovery journal:

```bash
gatekeeper-suite recovery list
gatekeeper-suite recovery commands
gatekeeper-suite recovery resume <record-id>
```

## In-flight accounting

PreToolUse does not expose a stable identifier that can be paired with PostToolUse on every supported
Claude Code version. Governor therefore creates unique marker files at release and removes the oldest
marker at completion. TTL pruning prevents orphaned markers from growing indefinitely. The count is a
conservative estimate included in effective utilization.

## Gatekeeper decision path

```text
static classification
  -> cached decision, when valid
  -> ordered provider chain
  -> optional isolated claude -p fallback
  -> calibrated fail-open / local confirmation
  -> optional autonomous approve, rewrite, or stop
  -> optional authenticated Telegram decision
```

Provider circuit breakers are isolated. A failing Gemini backend does not disable a healthy Ollama or
OpenRouter backend. Project policy may override the execution floor and autonomous flag through the
nearest protected `.gatekeeper-suite.json`.

`suite_core/session_mode.py` is the only place that answers which mode a session is in (Manual, Autonomous or Fully
autonomous). The guard, the Stop hook, the Mini App and the plan review ask it. A read that fails answers Manual.
`suite_core/policy_consent.py` holds the owner's consent, without which the project policy only restricts.

## Installation architecture

Installation is staged through `InstallationTransaction`:

1. compute a complete diff;
2. save a non-secret draft, when interactive;
3. validate source layout and selected providers;
4. journal every target before modification;
5. copy runtime and administrative self-repair sources;
6. reconcile managed hooks and non-secret environment values;
7. store credentials separately;
8. harden the installed Gatekeeper;
9. validate runtime;
10. write the installation manifest in the same transaction;
11. commit, or roll back all changed targets on failure.

The npm package is only a launcher. Node locates Python 3.9+ and delegates every command to the same
Python implementation.
