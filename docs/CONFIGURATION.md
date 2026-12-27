# Configuration

> Every key, with default, values and where to change it: [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) (generated).
> To choose by goal: [MANUAL.md](MANUAL.md).

All runtime configuration is exposed to the hooks as environment variables. The guided installer writes non-secret values into Claude Code's `settings.json` `env` block and keeps credentials in `<config>/gatekeeper-suite/secrets.json`, loaded before runtime configuration is evaluated. Manual alternatives are shell exports or another mechanism that places variables in the hook process environment.

> A `.env` file in the repository is an example only. The copied hooks do not automatically load it.

## Gatekeeper backend selection

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_BACKEND` | `ollama` | Primary backend when no explicit chain is supplied. |
| `GATEKEEPER_BACKEND_CHAIN` | — | Ordered CSV chain, for example `ollama,gemini`. |
| `GATEKEEPER_FALLBACK_BACKEND` | — | Legacy fallback backend when no explicit chain is set. |
| `GATEKEEPER_FALLBACK_ENABLED` | `false` in code | Enables the legacy fallback backend. The wizard uses an explicit chain. |
| `GATEKEEPER_PER_BACKEND_TIMEOUT` | `20` | Maximum seconds spent on each backend before trying the next one. |

Backends without the minimum credential are skipped. Ollama remains in the chain without a key and is
checked for reachability when used.

## Provider variables

| Backend | Variables | Wizard defaults |
|---------|-----------|-----------------|
| Ollama | `GATEKEEPER_OLLAMA_URL`, `GATEKEEPER_MODEL` | `http://localhost:11434/api/chat`, `qwen2.5` |
| Gemini | `GATEKEEPER_GEMINI_API_KEY`, `GATEKEEPER_GEMINI_MODEL`, optional `GATEKEEPER_GEMINI_URL` | `gemini-flash-latest` |
| Cerebras | `GATEKEEPER_CEREBRAS_API_KEY`, `GATEKEEPER_CEREBRAS_MODEL`, optional `GATEKEEPER_CEREBRAS_URL` | `gpt-oss-120b` |
| OpenRouter | `OPENROUTER_API_KEY`, `GATEKEEPER_OPENROUTER_MODEL` | `openai/gpt-oss-120b:free` |
| OpenAI | `OPENAI_API_KEY`, `GATEKEEPER_OPENAI_MODEL`, `GATEKEEPER_OPENAI_BASE_URL` | `gpt-4o-mini`, `https://api.openai.com/v1` |
| Anthropic API | `ANTHROPIC_API_KEY`, `GATEKEEPER_CLAUDE_MODEL` | `claude-haiku-4-5-20251001` |
| Custom | `GATEKEEPER_CUSTOM_URL`, `GATEKEEPER_CUSTOM_API_KEY`, `GATEKEEPER_CUSTOM_MODEL` | no default endpoint/model |

## Gatekeeper policy

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_SMART_REVIEW` | `false` in code | Enables deeper static+LLM review. Wizard presets enable it. |
| `GATEKEEPER_FAILOPEN_MAX_RISK` | `medium` | Highest risk tier automatically allowed when all guard backends fail: `off`, `zero`, `low`, `medium`. |
| `GATEKEEPER_AUTO_FLOOR` | `balanced` | Autonomous floor: `balanced` (Autonomous) or `open` (Full autonomous). The removed `strict` is still accepted and reads as `balanced`, with a once-a-day `[CONFIG]` warning. |
| `GATEKEEPER_ASYNC_MAX_QUIET_S` | `1800` | How long a background task with no sign of life may keep suppressing the completion notice and the automatic resume. A task still writing output is never discarded, however long it runs. |
| `GATEKEEPER_THIRD_PARTY_MINIMAL` | `true` | Sends a minimal/redacted payload to non-local providers. |
| `GATEKEEPER_CLAUDE_HEADLESS` | `true` | Allows isolated `claude -p` fallback; consumes the Claude account limit. |
| `GATEKEEPER_CLAUDE_HEADLESS_MODEL` | `haiku` | Model alias for the headless fallback. |
| `GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT` | `60` | Headless fallback timeout in seconds. The child runs with `--setting-sources project,local`, so user plugins and their hooks no longer start in it: a measured call dropped from 62 s to 18 s (API 1-2 s). |
| `GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET` | `45` | Minimum remaining chain budget before the headless fallback is attempted at all. Below it the call cannot finish, so it is skipped instead of burning the rest of the deadline. |
| `GATEKEEPER_CLAUDE_CLI` | resolved | Explicit path to the Claude Code binary. When unset it is resolved through `PATH` and then `%APPDATA%\npm\claude.cmd\|.exe`, because Windows `CreateProcess` only appends `.exe` and never finds the npm shim from the bare name. |

### Wizard presets

| Preset | Floor | Smart review | Fail-open ceiling |
|--------|-------|--------------|-------------------|
| Balanced | `balanced` | on | `medium` |
| Conservative | `balanced` | on | `low` |

Presets configure policy defaults; they do not automatically enable autonomous mode for a session. Use `gk auto on` in Claude Code or a protected per-project `.gatekeeper-suite.json` policy.

## Remote Telegram channel

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_REMOTE` | — | Set to `telegram` to enable remote approval/notification. |
| `GATEKEEPER_REMOTE_TOKEN` | — | Bot token. Entered with hidden terminal input by the wizard. |
| `GATEKEEPER_REMOTE_CHAT_ID` | — | The only chat ID authorized to answer. Numeric, e.g. `1234567890`; negative for groups. |
| `GATEKEEPER_REMOTE_TIMEOUT` | `200` | Seconds the owner has to answer, counted from when the message is sent. A re-ask of the same tool call within `max(60, 2x timeout)` (400s at the default) is suppressed instead of re-sent. Bounds permissions, questions and elicitations in both modes. |
| `GATEKEEPER_REMOTE_MODE` | `legacy` | Permission flow. See below. Missing or unrecognised value means `legacy`. |
| `GATEKEEPER_CLOSE_ON_LOCAL` | `false` | Legacy opt-in: answering in the terminal closes the pending remote message instead of letting it expire. Hybrid does this by default; the flag is not consulted there. |

### Permission flow: `legacy` and `hybrid`

Revised by ETAPA-B-20260814-01: the old hybrid design (own channel + OpenTelemetry, "ask returns
immediately") was retired after the organisation policy disabled channel notifications for every
MCP server. The hybrid that exists is a **multiplexer**: same UX as legacy, one broker process
owning `getUpdates`, one cursor per flow.

| | `legacy` | `hybrid` |
|---|---|---|
| Answer from Telegram | yes | yes |
| Waits `GATEKEEPER_REMOTE_TIMEOUT` | yes | yes |
| Poller | the hook itself, under a lease | a singleton broker |
| Two sessions at once | second defers to the terminal | each gets its own message |
| Local answer closes the remote message | opt-in (`GATEKEEPER_CLOSE_ON_LOCAL`) | yes |
| Research preview | no | yes |

`legacy` is the default and stays the default while `hybrid` is experimental. An existing
installation never changes behaviour on upgrade: the variable is absent, and absent means
`legacy`. Switching modes never deletes the other mode's configuration, and there is no
automatic fallback from `hybrid` to `legacy` — falling back would start polling `getUpdates`
while the broker may still hold the token, and the two would fight over `409`.

A switch takes effect on the next session. The Claude Code session exports the `env` block once
at start, and `GATEKEEPER_REMOTE_MODE` is deliberately not editable from Telegram — switching the
mode through the very channel the mode governs would be the worst possible origin for the switch.
Within a running process the mode is resolved once and kept, so a long-lived one never changes
channel mid-operation.

`AskUserQuestion` and MCP elicitation do not go through the permission relay in either mode. In
`hybrid` they still reach Telegram, but through the broker rather than the relay.

These are read only while `GATEKEEPER_REMOTE_MODE=hybrid`:

| Variable | Default | Range | Description |
|----------|---------|-------|-------------|
| `GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION` | `2.1.216` | — | Minimum Claude Code version the hybrid preflight accepts. Below it, interrupted-decision semantics differ and the losing dialog does not close cleanly. |
| `GATEKEEPER_HYBRID_BROKER_START_TIMEOUT` | `5` | 1–60 s | How long to wait for the broker before declaring the hybrid degraded. |
| `GATEKEEPER_HYBRID_CONTEXT_TTL` | `120` | 30–900 s | How long a registered context stays eligible to be attached to a relay request. |
| `GATEKEEPER_HYBRID_UPDATE_RETENTION` | `600` | 60–3600 s | How long the broker keeps an update for consumers that have not read it yet. |
| `GATEKEEPER_HYBRID_DEGRADED_POLICY` | `local` | `local`, `abort` | What to do when the hybrid is on and the broker does not answer. `local` leaves the decision to the terminal; `abort` fails loudly. Approving is never an option. |

A value outside the range is clamped to the nearest limit; an unreadable one falls back to the
default. Both cases produce a diagnostic, which the doctor starts surfacing in a later phase.


Governor reuses these variables for pause, heartbeat, resume, recovery, and completion
notifications. Each class has its own switch, so turning one off does not silence the others:

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_NOTIFY_PAUSE` | `true` | Governor paused the execution. |
| `GATEKEEPER_NOTIFY_RESUME` | `true` | Execution was resumed. |
| `GATEKEEPER_NOTIFY_RECOVERY` | `true` | An interrupted session can be resumed. |
| `GATEKEEPER_NOTIFY_HEARTBEAT` | `true` | The pause is still in effect. |
| `GATEKEEPER_NOTIFY_COMPLETION` | `true` | The verifier confirmed the work finished, is blocked, or failed. |
| `GATEKEEPER_NOTIFY_QUIET_START` | — | Hour (0–23) when quiet hours begin. What waits for your answer arrives without sound; other notices and suggestions wait for the summary. |
| `GATEKEEPER_NOTIFY_QUIET_END` | — | Hour (0–23) when quiet hours end and the summary arrives. Same as the start hour: quiet all day, everything arrives right away without sound. |

During quiet hours nothing is lost. What waits for you, or means the work stopped, arrives without sound; the rest
is kept and arrives in one summary when quiet hours end.

The chat ID is **not** the bot `@username`: Telegram refuses delivery for a non-numeric value
without returning a local error, so the channel goes quiet. `doctor` reports
`telegram: chat ID is not numeric` in that case.

To let the wizard discover it, answer yes to *Detect the chat ID from the Telegram /start
message?*. It reads the bot username, prints the `t.me` link, and polls until you send
`/start` (up to 90 seconds). The poll deliberately sends no `offset`, because confirming
updates would delete the approval callbacks Gatekeeper reads from the same queue. A bot
cannot open a conversation, so `/start` is required for delivery regardless of how the ID
is obtained.

Pending remote approvals are tracked in `<config>/gatekeeper_remote_asks.json` for
`GATEKEEPER_REMOTE_TIMEOUT × 2` seconds. A tool call evaluated twice (as `PreToolUse` and
then as `PermissionRequest`) reuses the message already sent instead of asking again, and
the answer deadline is shared: it counts from the moment the message was sent, so the wait
happens once per tool call rather than once per hook event.

### Interactive decisions

Besides tool permissions, the channel also carries the decisions Claude raises for you:

| Kind | Hook | Answerable from Telegram |
|------|------|--------------------------|
| `AskUserQuestion` (option lists) | `PreToolUse` matcher `AskUserQuestion` | Yes — the answer is returned through `updatedInput.answers`, so the terminal prompt never appears |
| MCP elicitation (a server asking for confirmation) | `Elicitation` | Yes for plain confirmations; a form with a field schema stays in the terminal |
| Plan approval (`ExitPlanMode`) | `PreToolUse` matcher `ExitPlanMode` | No — the hook only records the payload shape and returns no decision, because approving a plan is your call |

One message conducts the whole form: it is rewritten for each question, keeps answered
ones marked with `✓` at the top, and ends as a summary without buttons. Single-choice
questions resolve on the first tap; multi-choice ones accumulate `☐`/`☑` toggles until you
tap **Confirmar**. The red **⌨️ Terminal** button hands the decision back to the terminal
immediately, and the same happens when `GATEKEEPER_REMOTE_TIMEOUT` expires.

`AskUserQuestion` never changes anything on the system, so it skips risk analysis entirely
and costs no model call.

### Relationship with the terminal prompt

The hook must return its decision before Claude Code can render the interactive prompt, so
the two channels are sequential, not simultaneous:

- Answer in Telegram within `GATEKEEPER_REMOTE_TIMEOUT` and the decision is applied
  directly — the terminal prompt never appears.
- Let the deadline pass and the guard falls back to a local `ask`, so the prompt appears in
  the terminal. From that moment the request must be answered in the terminal: Claude Code
  exposes no mechanism for any external process to answer or dismiss a prompt that is
  already on screen, so a later tap in Telegram cannot resolve it.

Raising `GATEKEEPER_REMOTE_TIMEOUT` widens the window for answering from the phone and
delays the terminal prompt by the same amount; lowering it does the opposite.

### Telegram Mini App (Arc C)

The Mini App is a **second** surface. With every key below at its default, the chat bot sends
exactly the same messages and keyboards it sent before; enabling the Mini App only adds one
`web_app` button row where the preferred surface is `miniapp`. Chat remains the permanent fallback.

| Variable | Default | Description |
|----------|---------|-------------|
| `GATEKEEPER_MINIAPP_ENABLED` | `false` | Master switch. Editable from `/config`. Requires a governor daemon restart (publishes/removes the Menu Button). |
| `GATEKEEPER_MINIAPP_STATIC_URL` | — | HTTPS URL of the static page. **CLI only** (critical): the button target must not be changeable from the phone. Empty keeps the Mini App off. |
| `GATEKEEPER_MINIAPP_SURFACE` | `chat` | Global preference: `chat`, `miniapp`, `auto` (miniapp only while the API is reachable). |
| `GATEKEEPER_MINIAPP_FLOW_NOTIFY` / `_STATUS` / `_CONFIG` / `_PLAN` / `_QUESTION` / `_PERMISSION` | `inherit` | Per-flow override of the global preference. |
| `GATEKEEPER_MINIAPP_API_PORT` | `47831` | Loopback port of the API (fixed tunnel target). CLI only; daemon restart. |
| `GATEKEEPER_MINIAPP_API_URL` | — | Stable public HTTPS URL of the API (named tunnel). Empty uses the URL announced by the tunnel client. CLI only. |
| `GATEKEEPER_MINIAPP_TUNNEL` | `none` | `cloudflared` makes the governor daemon start `cloudflared tunnel --url http://127.0.0.1:<port>`; `none` means you run the tunnel yourself. |
| `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE` | `3600` | Max age (s) of an accepted `initData`. CLI only. |
| `GATEKEEPER_MINIAPP_SPAWN` | `false` | Allows the Mini App + button to open a new Claude Code session in Windows Terminal. CLI only. |
| `GATEKEEPER_MINIAPP_SPAWN_DIRS` | _(empty)_ | Extra folders (`;`-separated) the + button accepts, besides folders of sessions already seen. CLI only. |
| `GATEKEEPER_MINIAPP_HIDE_CWD` | `.claude-mem` | Folder fragments (`;`-separated) whose sessions stay out of the Mini App. |
| `GATEKEEPER_MINIAPP_POLL_CAP_S` | `5` | `getUpdates` interval while a Mini App card is open (Phase 6). CLI only. |

The API process (`python -m suite_core.miniapp.api_server`) binds `127.0.0.1` only, never
talks to the Bot API, and authenticates every request with the Telegram `initData` HMAC
(`X-Telegram-Init-Data` header). Any authentication failure is an empty `404`. `gatekeeper-suite
doctor` reports `miniapp`, `miniapp_api` and `miniapp_tunnel`; `gatekeeper-suite miniapp status`
shows the process and public URL.

Resolution order (`suite_core.miniapp.surface_for`): unknown flow → chat; switch off → chat;
URL empty or not `https://` → chat; per-flow value (or global when `inherit`); `auto` → miniapp
only while the API heartbeat (`miniapp-status.json`, written every 30s, valid for 90s) is fresh,
carries an `https://` public URL and its writer pid is alive — otherwise chat. Any error → chat.
When the tunnel dies, the next message goes out without the button; when it is back, the button
returns on its own. `gatekeeper-suite doctor` shows the probe as `miniapp_probe`.

## Governor

| Variable | Default | Description |
|----------|---------|-------------|
| `GOVERNOR_MONITORING_INTERVAL_MS` | `30000` | Daemon polling interval. |
| `GOVERNOR_MAXIMUM_USAGE_PERCENTAGE` | `95` | Pause threshold for any window without its own limit. |
| `GOVERNOR_MAX_USAGE_FIVE_HOUR` | `92` | Pause threshold of the 5-hour window. |
| `GOVERNOR_MAX_USAGE_SEVEN_DAY` | `97` | Pause threshold of the weekly window. |
| `GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME` | `50` | Minimum free capacity before resume, unless a real reset is detected. |
| `GOVERNOR_SAFETY_MARGIN_MS` | `120000` | Predictive time-to-100% margin. |
| `GOVERNOR_BURN_RATE_WINDOW_MS` | `600000` | Moving burn-rate window. |
| `GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION` | `3` | Minimum samples before predictive pausing. |
| `GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST` | `1.0` | Conservative percentage estimate per active tool call. All active calls together add at most 4 points, or this value if it is higher. |
| `GOVERNOR_RESET_MIN_UTILIZATION_DROP` | `20.0` | Minimum utilization drop considered as reset evidence. |
| `GOVERNOR_HEARTBEAT_INTERVAL_MS` | `900000` | Minimum interval between remote "still paused" messages. |
| `GOVERNOR_INFLIGHT_DIR_PATH` | `<config>/governor/inflight` | In-flight marker directory. |
| `GOVERNOR_INFLIGHT_TTL_MS` | `300000` | Orphan marker age limit. |
| `GOVERNOR_HOOK_WAIT_TIMEOUT_MS` | `21000000` | Barrier safe cap; must remain below the hook timeout. |
| `GOVERNOR_RESET_CHECK_INTERVAL_MS` | `15000` | Barrier state recheck interval while paused. |
| `GOVERNOR_METRICS_CACHE_TTL_MS` | `15000` | Usage snapshot cache TTL. |
| `GOVERNOR_METRICS_HTTP_TIMEOUT_MS` | `12000` | Usage endpoint timeout. |
| `GOVERNOR_METRICS_FAILOPEN_AFTER_MS` | `1800000` | Explicit maximum time to preserve a pause while metrics remain unavailable; `0` disables timeout release. |
| `GOVERNOR_STATE_FILE_PATH` | `<config>/governor/state.json` | State path. |
| `GOVERNOR_CHECKPOINT_PATH` | legacy | Legacy single-checkpoint path; new installations use a per-execution recovery journal. |
| `GOVERNOR_LOCK_FILE_PATH` | `<config>/governor/monitor.lock` | Single-instance lock path. |
| `GOVERNOR_LOG_FILE_PATH` | `<config>/governor/governor.log` | Log path. |

### Wizard presets

| Preset | Pause (5 h / weekly) | Resume free capacity | Safety margin | Polling |
|--------|------:|---------------------:|--------------:|--------:|
| Recommended | 92% / 97% | 50% | 120 s | 30 s |
| Conservative | 85% / 90% | 60% | 300 s | 20 s |
| Relaxed | 97% / 98% | 30% | 60 s | 30 s |

The `settings.json` hook timeout is 21,600 seconds. Keep
`GOVERNOR_HOOK_WAIT_TIMEOUT_MS / 1000` below that value so Governor releases fail-open before Claude
Code can terminate the hook.

## In-chat commands

- `gk help` — commands and floor legend.
- `gk status` — backend chain, 5h/7d usage, reset times, autonomous state, active floor.
- `gk auto on [balanced|open]` — enable Autonomous (or the given floor).
- `gk auto total` — enable Full autonomous (same as `gk auto on open`).
- `gk auto off|status` — back to Manual, or show the current mode.
- `gk floor [balanced|open|up]` — display or change the floor.
- `gk policy [allow|deny]` — show the project policy, consent to it in this session only, or refuse/withdraw.

## Telegram approval buttons

The first row is always the decision itself (`Allow` · `Deny` · `Local`). The second row offers the
two other modes, so one tap reaches any of them:

| Current mode | Buttons on the second row |
| --- | --- |
| Manual | `🤖 Autonomous` · `⚠ Full autonomous` |
| Autonomous | `⚠ Full autonomous` · `🚫 Manual` |
| Full autonomous | `🤖 Autonomous` · `🚫 Manual` |
| Floor pinned by `.gatekeeper-suite.json` | `🤖 Autonomous` (from Manual) or `🚫 Manual` (when on) |

Mode buttons change state only — they never decide the pending call, which still waits for
`Allow`/`Deny`/`Local`. Each hook run is a new process that re-reads the session state, so the next
tool call already sees the new mode. The change is confirmed by reading it back; a mode that did not
persist is never announced as applied. Buttons from messages sent before this change keep working:
the old "raise floor" goes to Full autonomous and "lower floor" to Autonomous.

Going back to Manual does not reset the floor. It is offered even when the project pins the floor,
because leaving the mode is not a floor change — otherwise a pinned project could trap a session in
autonomous mode with no way out from the phone.

Button colour uses the Bot API `style` field (available since Bot API 9.4), which offers only
green, red and blue. It is reserved for terminal decisions — green `Allow`, red `Deny`, blue
`Local`. Mode buttons carry no colour on purpose: they are reversible moves, and a coloured button
next to `Deny` is a misclick waiting to happen. `⚠` marks Full autonomous.

## Manual `settings.json` example

```json
{
  "env": {
    "GATEKEEPER_BACKEND_CHAIN": "ollama,gemini",
    "GATEKEEPER_MODEL": "qwen2.5",
    "GATEKEEPER_AUTO_FLOOR": "balanced",
    "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "95"
  }
}
```

Store API keys and Telegram tokens with the guided secret store, a system keyring/environment manager, or another restricted external mechanism. Never commit a real `settings.json`, `secrets.json`, token, or Claude credential file.

## Plan review backends

The review panel uses the Gatekeeper's backend chain. Which of those backends it may use is a
separate choice, kept in `<config>/gatekeeper-suite/plan_review.json` under `planReview.backends`:

```bash
gatekeeper-suite install --plan-review --plan-review-backends "ollama,gemini"
gatekeeper-suite install --plan-review --plan-review-backends ""   # none: headless only
```

Three states, and they mean different things:

| `planReview.backends` | Meaning |
|---|---|
| key absent | never chosen — the whole healthy chain is used, as before |
| `[]` | chosen none — the review runs on the Claude Code headless path only |
| `["ollama", ...]` | exactly those, when healthy |

The distinction between *absent* and *empty* is deliberate. Collapsing them would make every
existing installation lose its backends on the first upgrade — the review would keep working, just
poorer, which is the kind of regression nobody notices.

Selection filters the chain; it does not reorder it. The order reflects cost and latency and belongs
to the Gatekeeper. A selected backend whose circuit is open simply does not enter, and if none of the
selected ones is available the review falls back to headless — the same as choosing none.

`planReview.model` sets the model of the Claude Code headless review, for example `"opus"`. Empty, the
default, uses the Claude Code default model, which can change with a new version and so can the cost.

## Known limitations

- Gatekeeper session state is shared across Claude Code windows under the same config directory.
- Governor in-flight pairing is FIFO/best-effort because PreToolUse does not expose a stable tool-use ID.
- Live hold/resume relies on long hook timeouts supported by the installed Claude Code version.
- Governor reads an internal, undocumented OAuth usage endpoint and therefore must remain fail-open.
