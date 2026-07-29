# Architecture

## Runtime chain

The suite installs two independent Claude Code hook layers:

```text
PreToolUse -> Governor barrier -> Gatekeeper -> tool execution
PostToolUse -------------------------------> in-flight completion
SessionStart ------------------------------> Governor monitor daemon
Stop --------------------------------------> completion verifier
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

### Out-of-scope suggestions

Suggestions found during the work are never executed automatically. `governor/suggestion_ui.py`
publishes them grouped by theme and tied to the run that found them, and approving is the only
verb that sets `authorised`. Publication is idempotent on the pending *set*, so an unchanged list
stays quiet while a newly discovered suggestion reopens the screen. Closing the screen decides
nothing: the authorised work has already completed on its own.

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
