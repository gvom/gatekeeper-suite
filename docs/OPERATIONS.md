# Operations guide

The suite now exposes one administrative surface through either the npm launcher or
`python suite_cli.py`.

## Daily status

```bash
gatekeeper-suite status
gatekeeper-suite status --json
gatekeeper-suite doctor
gatekeeper-suite doctor --repair
```

The report reconciles the installation manifest, registered hooks, runtime files,
Governor daemon and state, provider chain, per-provider circuit breakers, fail-open
counter, in-flight calls, recovery journal, and Telegram configuration.

A quiet Telegram channel is usually a chat ID problem rather than a transport problem.
`telegram: chat ID is not numeric` means the value holds a bot `@username`; run
`gatekeeper-suite configure` and accept the automatic detection. To validate delivery
end to end, re-run the installer and accept *Send a Telegram test message now?*.

## Recovery

Every blocked execution has its own record. Concurrent Claude Code sessions therefore
cannot overwrite one another.

```bash
gatekeeper-suite recovery list
gatekeeper-suite recovery show <record-id>
gatekeeper-suite recovery resume <record-id>
gatekeeper-suite recovery dismiss <record-id>
```

## Rollback and repair

Every installation writes a transaction journal before changing the filesystem.

```bash
gatekeeper-suite rollback
gatekeeper-suite rollback --transaction <directory> --yes
gatekeeper-suite repair
```

Repair reconciles only the components already enabled. It does not silently enable a
component that the user previously disabled.

## Profiles and project policies

Profiles intentionally exclude credentials:

```bash
gatekeeper-suite profile save work
gatekeeper-suite profile list
gatekeeper-suite profile apply work
gatekeeper-suite profile export work work-profile.json
gatekeeper-suite profile import work-profile.json
```

A repository may define a protected `.gatekeeper-suite.json`:

```bash
gatekeeper-suite policy set --directory . --floor balanced --autonomous
gatekeeper-suite policy show --directory .
gatekeeper-suite policy clear --directory .
```

Every policy file from the working directory up to the root counts, field by field: the nearest file that sets a field
wins. A nested folder cannot hide a restriction set above it, unless it loosens that field with your consent. The installed Gatekeeper treats this file as sensitive so
an agent cannot silently weaken it through normal Write/Edit/Bash flows.

A policy can always restrict: Manual or the `balanced` floor apply at once. To loosen the mode (turn on Autonomous or
open the floor) it needs your consent on this computer, tied to that file and its content:

- You are asked once, in the terminal, on Telegram and in the Mini App. The session does not wait: until you answer,
  each session keeps its own mode.
- On Telegram and in the Mini App, the consent lasts until the file changes. In the chat, `gk policy allow` is valid
  only in that session, because a command typed on the computer can be forged. `gk policy` shows what the file asks for.
- If the file changes, the consent ends and you are asked again. A refusal is not asked again until then.
- To withdraw it, use `gk policy deny`, the Telegram button, or the session card in the Mini App.
- `policy set` does not count as consent. `policy show` says whether you gave it.

A policy file that exists but cannot be read, or that holds an unknown value, puts the sessions of that project in
Manual until you fix it. You are told when the session starts.

## Secrets

Provider and Telegram credentials are stored in
`<CLAUDE_CONFIG_DIR>/gatekeeper-suite/secrets.json` with restrictive permissions, not in
`settings.json`.

```bash
gatekeeper-suite secrets list
gatekeeper-suite secrets remove OPENAI_API_KEY
```

Secret values are never printed.

## Explainability and metrics

```bash
gatekeeper-suite explain "rm -rf build" --floor balanced
gatekeeper-suite metrics
gatekeeper-suite metrics --json
```

Metrics remain local and contain no prompts, commands, source code, file contents, or
credentials. They record operational event types and decision labels only.

## Logs and support

```bash
gatekeeper-suite logs gatekeeper --lines 200
gatekeeper-suite logs governor --follow
gatekeeper-suite support-bundle
```

The support bundle redacts settings and logs before creating the archive.

## Notification preferences

```bash
gatekeeper-suite notifications show
gatekeeper-suite notifications set --no-heartbeat --quiet-start 22 --quiet-end 7
gatekeeper-suite notifications reset
```

## The usage governor

```bash
gatekeeper-suite governor status                     # per-window usage, trend, projection
gatekeeper-suite governor restart                    # recycle the daemon after an update
gatekeeper-suite governor override --until 90m --reason "hotfix"
gatekeeper-suite governor override --clear
```

`status` is the first thing to run when the suite is or is not pausing as expected:

```
five_hour   uso=6.0%  teto=92%  taxa=+0.00%/min  ate 100%=nunca  reset=28/07 17:59 UTC-03:00
seven_day   uso=1.0%  teto=97%  taxa=+0.00%/min  ate 100%=nunca  reset=04/08 12:59 UTC-03:00
Monitor: versao no state=003c441f8f84 instalada=003c441f8f84 pid=472680
```

The two windows are independent constraints with independent resets. `five_hour` is the one
that produces `You've hit your session limit`, so it carries the tighter ceiling; `seven_day`
costs days to clear. A pause requires one window over its own ceiling, or a projection inside
the safety margin. A resume requires **every** window to clear.

**The daemon loads its code once.** If `status` reports a build different from the installed
one, or no live heartbeat, the fix on disk is not running — `governor restart` fixes it, and
`SessionStart` recycles it automatically on a version mismatch.

**Override** suspends enforcement without discarding the pause: the state keeps recording that
usage is critical, only the barrier stops blocking, and the reason is written to the state and
the log. Expiry is derived at read time, so it takes effect even if the daemon is dead. Use it
when a window near its ceiling would otherwise block for hours.

Tuning, all via environment:

| Variable | Default | What it does |
|---|---|---|
| `GOVERNOR_MAX_USAGE_FIVE_HOUR` | 92 | ceiling for the session window |
| `GOVERNOR_MAX_USAGE_SEVEN_DAY` | 97 | ceiling for the weekly window |
| `GOVERNOR_SAFETY_MARGIN_MS` | 120000 | floor of the margin; the poll interval and the reading's age are added on top |
| `GOVERNOR_USAGE_HYSTERESIS` | 5 | how far below a ceiling usage must fall to resume |
| `GOVERNOR_RESUME_HORIZON_FACTOR` | 3 | a predictive pause lifts at this multiple of the margin |
| `GOVERNOR_PAUSE_MIN_DWELL_MS` | 120000 | minimum time a pause holds, except on a confirmed reset |
| `GOVERNOR_RESET_MIN_ADVANCE_MS` | 60000 | how far `resets_at` must move to count as a reset |

That last one is not cosmetic. The API's `resets_at` jitters by fractions of a second between
polls while naming the same instant, and comparing it with a strict `>` reported a reset on
roughly half of all cycles — which is how a governor can pause 1736 times in five days and
still let the session hit its limit.

## Run manifests

A run manifest is what a plan approval leaves behind: the goal, the phases, the tests that were
supposed to run, and the interaction that is currently holding the run. It opens by itself — a
`PostToolUse|ExitPlanMode` hook opens it at the moment a plan is approved, so nothing depends on the
agent remembering. Sessions with no approved plan have no manifest, and that is not an error.

```bash
gatekeeper-suite manifest list          # one line per manifest, why it cannot be removed,
                                        # and any interaction still awaiting resolution
gatekeeper-suite manifest sweep         # SIMULATES closing runs idle too long
gatekeeper-suite manifest sweep --apply --idle-days 3
gatekeeper-suite manifest prune         # SIMULATES; nothing is deleted
gatekeeper-suite manifest prune --apply --older-than 30 --include-completed
```

Closing is what makes pruning possible, and it happens in two places. The closure verifier closes a
run as `COMPLETED` (or `CANCELLED`) when its verdict is terminal — a run that *failed* is not closed,
because failure means there is work. The Governor daemon sweeps once an hour and marks runs idle for
more than three days as `ABANDONED`; without that sweep, any interrupted run would stay `ACTIVE`
forever, `prune` would keep refusing to remove it, and the directory would only grow. `manifest
sweep` runs the same pass by hand, simulating unless given `--apply`.

`prune` simulates unless you pass `--apply`. That default is deliberate: a manifest is the only
record of what a run had left to do, and a cleanup that deletes by omission is exactly how live work
disappears. Even with `--apply`, it refuses to remove:

| Refuses when | Reason |
|---|---|
| lifecycle is `ACTIVE` | no logical close was recorded, so the run may still be going |
| `closed_at` is absent | same thing, seen from the field that authorises removal |
| it belongs to the current session | `CLAUDE_SESSION_ID`; removing it would erase your own run |
| an interaction is pending | a question is open; the answer still has somewhere to land |
| phases are still open | there is declared work that never reached a terminal state |
| the file does not parse as a manifest | cleanup does not decide about data it cannot read |

`COMPLETED` and `CANCELLED` additionally need `--include-completed` / `--include-cancelled`: a run
that finished is the one you are most likely to want to read afterwards.

## Session status from Telegram

Send `/status` to the bot. It reports whether the session is moving and what it is doing, read-only —
no buttons and no state to keep, so it stays out of the settings screen's session machinery.

```
▶️ Executando
Sessao: b9c93864-ddf
Ferramentas em voo: 1 (7s)
Subagentes: 3 — indicativo
Fase: fase-d-status-telegram: comando /status
Ultima atividade (ha 12s): <expandable quote>
```

Two labels there are deliberate and should not be read away:

- **`indicativo` on the subagent count.** That number comes from a heuristic whose `isSidechain`
  probe never confirmed on this machine, and `completion_check` already carries the caveat. A count
  presented as fact would be worse than no count, because you would decide on it.
- **"última atividade", not "thinking".** What can be read is the last recorded entry and the calls in
  flight. There is no access to reasoning, and calling the last message the current thought would be
  selling inference as observation.

The state is ordered so `running` requires an active signal rather than the absence of a problem: a
governor pause and a pending interaction both outrank it, because they explain why nothing moves.

## Verifying the Telegram approval path

Two checks, because they prove different things.

```bash
gatekeeper-suite remote check       # unattended, ~4s
gatekeeper-suite remote confirm     # one tap, 5 minute window
```

`remote check` creates a real message in your chat, edits it, then deletes it. Passing means
the token authenticates, the chat id is the right one, the bot is not blocked, the message
actually materialises, and `editMessageText` works — the call the expiry path needs to
retract a keyboard. It runs unattended, so put it in a health routine. Exit code is 0 only
when delivery and polling are both fine; `--json` gives per-step latency.

What it cannot prove is the click. Telegram offers no way to synthesise a `callback_query`,
so the leg that carries your answer back is out of reach of any unattended check.
`remote confirm` covers exactly that: one message, one button, and it reports the
round-trip time. It takes the `telegram-poll` lease first, so it will not race the hooks.

Reading a failure:

| Symptom | Meaning |
|---|---|
| `getMe` fails with 401 in under a second | token revoked or wrong — reissue in @BotFather |
| `getMe` succeeds, later calls hang then return 502 | authentication passed and the bot's backend is wedged; a Telegram-side fault specific to that bot, and a fresh token gets a different backend |
| message created in a different chat id | `GATEKEEPER_REMOTE_CHAT_ID` is wrong |
| `getUpdates` returns 409 | another process is long-polling the same bot |
| `editMessageText` fails | expiry will not be able to retract keyboards |
