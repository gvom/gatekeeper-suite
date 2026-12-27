# Security

## Security model

gatekeeper-suite is a workflow guard and continuity layer, not an operating-system security boundary.
Use containers, VMs, least-privilege credentials, and filesystem/network restrictions when strong
containment is required.

## Failure behavior

The [table in the README](../README.md#what-happens-when-something-fails) says what each failure does. In short,
Gatekeeper asks or denies when it cannot judge a risky action, and the Governor releases:

- unreadable or unknown Governor state releases execution;
- a fatal monitor state releases execution;
- when no model answers, Gatekeeper allows only up to `GATEKEEPER_FAILOPEN_MAX_RISK` (default `medium`); above it,
  manual mode asks, `balanced` denies and `open` allows;
- a Gatekeeper that does not load asks in the terminal;
- the Governor can release after the explicit prolonged-metrics-failure timeout;
- the barrier releases when its hook wait cap is reached and records assisted recovery.

These choices should be evaluated against the sensitivity of the environment.

## Autonomous mode and the `open` floor

The autonomous resolver operates under a per-session floor: `balanced` (Autonomous) or `open` (Full
autonomous). The former `strict` floor was removed on 2026-11-04 and reads as `balanced`. On
`balanced`, resolver exhaustion keeps the conservative decision (deny with an alternative). The
`open` floor is different **by explicit owner decision (2026-08-18)**: categories that the former
`strict` floor blocked deterministically (exfiltration, destruction outside the project, privilege
escalation, secrets) are submitted to exhaustive multi-backend analysis — the configured chain
plus a final `claude -p` headless step — and, only if every method is inconclusive, the action
is **allowed** with the reason `[OPEN] analise exaustiva inconclusiva`. Two safeguards remain
non-negotiable on every floor, including `open`: `guard_state` (the session cannot modify the
guard's own files/state) is a hard stop, and every bypassed category is recorded with an
`[OPEN-OVERRIDE]` audit line in `gatekeeper.log` — including actions approved by the low-risk
fast path. Treat the `open` floor as equivalent to running unattended with no deterministic
brake, and prefer `balanced` in sensitive environments.

## Secrets

The guided installer separates secrets from normal Claude Code settings:

```text
<CLAUDE_CONFIG_DIR>/gatekeeper-suite/secrets.json
```

Restrictive permissions are applied where supported. `settings.json`, profiles, drafts, manifests,
diffs, status output, telemetry, and default support bundles do not contain secret values. Migration
moves recognized legacy credentials out of `settings.json`.

For higher-assurance deployments, prefer externally managed environment variables or a system keyring.
The JSON secret store is local protection against accidental disclosure, not encryption against a user
or process with access to the same account.

## Provider privacy

Local Ollama and owner-controlled custom endpoints may receive the full context needed for a decision.
By default (`GATEKEEPER_THIRD_PARTY_MINIMAL=true`) the risk analysis sends third-party providers metadata
and the lines that matched a risk pattern, not whole files. Three flows need the text itself and send it with
known secret formats masked: the command being judged, the autonomous resolver (up to 8,000 characters of an
edit) and plan review (the plan and its project excerpts). To keep all of it on the machine, use only local
backends (`gatekeeper-suite configure --preset private`). Provider validation uses model-list
or metadata endpoints and intentionally does not submit source code, commands, or inference prompts.

## Runtime dependency safety

The installed Gatekeeper never invokes `pip`. Missing optional dependencies cause a standard-library
fallback or an actionable doctor result. Package installation is confined to the explicit setup flow.

## Project policy

A `.gatekeeper-suite.json` may define project-specific floor, autonomy, or profile behavior. Files in parent folders
also count, and the nearest one that sets a field wins.
The installed Gatekeeper classifies this file as sensitive so a normal agent tool action cannot silently
weaken the policy.

The policy travels with the repository, so whoever wrote it may not own the computer. It can always restrict the
session mode. It loosens it only with the owner's consent, stored as a signed record bound to the file path and to the
SHA-256 of its content. A record whose signature does not match is ignored, and no CLI command writes one. Lasting
consent comes only from Telegram or the Mini App, which check the owner's account. Consent typed in the chat is valid
only in that session: the agent uses the same computer account as you, so a typed command could be forged, and this way
it gives nothing beyond what `gk auto on` already does. Shell commands that feed an event to the hook, or call these
modules, count as a change to the Gatekeeper state. This does not protect against a program that already runs with your
user account outside Claude Code.

## Telegram

Remote decisions require:

- the configured chat ID;
- a one-shot nonce;
- a matching callback;
- serialized polling so concurrent sessions do not consume one another's updates.

Buttons are cleared after handling where possible. Telegram is an external service; command summaries
should not be treated as confidential transport.

## Recovery data

Recovery records contain session ID, transcript path, repository path/branch/commit metadata, tool name,
and timestamps. They do not contain tool input or source contents. Dismiss or prune old records when no
longer needed.

## Logs, telemetry, and support bundles

Local telemetry records operational labels, timings, and outcomes only. It excludes prompts, commands,
source code, file contents, and credentials.

Default support bundles include summarized diagnostic counters rather than raw logs. Full redacted logs
require `--include-logs` because operational text may still reveal project context even after secret
redaction.

### Redaction is deliberately blunt, and incomplete

`redact()` feeds the log, the prompt sent to third-party providers, the headless fallback and the
Telegram message. It errs toward destroying text.

**Known issue — long paths are redacted.** Any run of 60+ characters from `[A-Za-z0-9+/]` becomes
`[BASE64_LIKE_REDACTED]`, and a deep source path such as
`src/main/java/com/example/application/service/PaymentApplicationService.java` matches. The path
therefore reaches the reviewing model unreadable. Two attempts to exempt paths were measured against
the live function and both made the guard *less* safe, so the blunt rule stays:

- A path whitelist (known extension + at least two slashes + identifier-shaped segments) gave a
  **100% deterministic bypass**: any secret re-encoded in base62, sliced into short segments, joined
  with `/` and suffixed `.java` passed through in clear (500/500, including an AWS secret key, an RSA
  body and a database URI). Worse, **3.56%** of ordinary `b64encode(urandom(48))` values satisfied
  the three conditions by chance, with no attacker involved — and the exemption still destroyed
  63.7% of the legitimate paths that match, so it did not even solve the problem.
- A PEM rule placed before the base64 rule regressed the anchored rules: an `-----END-----` footer
  positioned between an anchor and its value made the match consume `password=` / `Bearer` /
  `://user:`, leaving the value in clear (200/200). Ending the match at end-of-string also turned
  into an **evasion channel** — a single comment line containing `-----BEGIN` erased the rest of a
  command (86.5% of the text on average), hiding `rm -rf` from both the guard and the approval
  request sent to the owner.

Three regression tests lock those two shapes out. They assert the **absence of the secret**, not the
presence of a redaction marker, because `"REDACTED" in output` passes trivially when the output is
`[PEM_REDACTED]`.

### Provider formats are matched by prefix, after the generic rules

Prefix-anchored rules cover the common provider formats — AWS (`AKIA` and the short-term
`ASIA`/`AROA` STS credentials), Slack, Google, Anthropic, OpenAI, Stripe keys and the `whsec_`
webhook signing secret, GitHub, GitLab, npm, HuggingFace, Doppler, SendGrid, Twilio, JWTs, and the
Telegram bot token in both its bare and `https://api.telegram.org/bot<TOKEN>/…` forms. These cover
the range the entropy rule cannot reach by construction: a 32-byte key in base64 is 43-44
characters, and the `base64url` alphabet breaks a contiguous run on `-`/`_`.

Two ordering constraints are load-bearing, both learned from measured failures:

- **Every prefix-anchored rule runs before the entropy rule, and a tail sweep runs last.** The
  order was measured in both directions. With entropy first, it consumes the *head* of a secret
  and the anchor then finds a marker where it expected the body: for a real RS256 JWT that erased
  the header and payload and left the **signature** — the only secret part — verbatim in 60.7% of
  samples, and left 38-95 character tails of `sk-proj-` keys in 13%. With anchors first, both drop
  to 0%. The reverse case, a prefix followed by a *standard-base64* body that makes an anchor stop
  at the first `+` or `/`, is covered by the final sweep, which only matches text glued directly to
  an already-inserted marker — that adjacency requirement is what keeps it at zero false positives.
  No real provider format has that shape; the fixture that originally motivated a different
  ordering was synthetic.
- **No anchor may consume a kebab-case tail.** The prefix is chosen by whoever writes the command,
  so a generic `sk-` rule redacted `https://sk-<attacker-host>` and hid the destination of a
  `git remote add` from the guard and from the approval request. An AWS account id is exactly 12
  digits, so the Telegram rule erased the target of 93% of realistic `aws sqs purge-queue`
  commands. Both are the guard-blindness failure mode, not cosmetic.

False positives after those constraints: 0 in 923,279 lines of real code across 30 repositories.

**Known issue — what still escapes.** A secret with no provider prefix and no textual anchor
escapes when it is shorter than the 60-character floor — a 32-byte base64 key (43-44 chars), or an
Azure DevOps PAT (52 lowercase alphanumerics, nothing to anchor on). A word character immediately
before a prefix defeats every anchor, and a secret split across lines cannot be matched at all,
which is routine for the 164-character `sk-proj-` and the 350-character `AWS_SESSION_TOKEN` through
editor wrap or a `\` continuation in a `.env`. The 32-hex rule also matches standardized non-secret
fields (W3C trace ids, Gravatar URLs, ETags, MD5 sidecars); that is near-zero in source code but
common in header and log text. Treat logs, support bundles and provider payloads as potentially
containing credentials.

## Protecting the guard's own state

No execution floor resolves a change to the guard's own state, so autonomous mode cannot
disable its own brake. The classification covers the state files (`gatekeeper_*.json`,
`gatekeeper_secret.key`, `gatekeeper.log`), the installed hooks, `settings*.json` under the
configuration directory, and `.gatekeeper-suite.json` at any level. The request is kept as
`ask`/`deny` and escalates to the owner — it is not a hard block.

For a stronger, code-free layer, Claude Code's own `permissions.deny` takes precedence over
`allow`:

```json
"deny": [
  "Edit(~/.claude/gatekeeper_*)",
  "Edit(~/.claude/hooks/gatekeeper.py)",
  "Edit(~/.claude/hooks/governor_*.py)",
  "Edit(~/.claude/hooks/governor/**)",
  "Edit(~/.claude/hooks/suite_core/**)",
  "Read(~/.claude/gatekeeper_secret.key)"
]
```

Only `Edit(path)` and `Read(path)` rules are matched for file operations; `Write(path)` is
accepted but never matched. Rules apply from the next session start. The installer keeps
working because it writes those files in-process rather than through a tool.

**Declared residuals.** An agent with shell access as the same operating-system user is not
contained by any of this: `Bash` reading a protected file is only scored, not blocked; the
`env` block of a project's `.claude/settings.json` can disable the hook entirely; and a
rollback that restores an older `settings.json` silently drops the `deny` entries. Treat these
layers as speed bumps with an audit trail, not as a security boundary.

## Internal usage endpoint

Governor reads Claude account usage through an internal, undocumented OAuth endpoint. It may change,
return incomplete data, or stop working. Missing metrics are never interpreted as positive reset evidence;
behavior is controlled by `GOVERNOR_METRICS_FAILOPEN_AFTER_MS`.

## Reporting

Do not publish real tokens, `.credentials.json`, `secrets.json`, `settings.json`, raw transcripts, or
support bundles without reviewing their contents. Report vulnerabilities privately to the maintainer.


## Plan review: threat model and its limits

The plan gate blocks `ExitPlanMode` until a decision exists, and the mutation gate blocks writes
while a review is pending. What that protects against depends entirely on where the hook lives, and
the health check reports which of these you actually have.

| Level | Where the hook lives | Can the agent remove it | Reported as |
|---|---|---|---|
| `standard` | `~/.claude/settings.json` | yes — it is a file the agent can edit | `ADVISORY` |
| `hardened` | managed settings under the OS policy root | no, when the directory is system-owned | `ENFORCED` |
| `hardened`, unprivileged install | managed settings the user can still write | yes | `ADVISORY` |

`ADVISORY` is never reported as mechanical enforcement. In that mode the guarantee is that
subverting the gate takes a deliberate, visible action — not that it is impossible.

Measured properties behind the design:

- the Claude Code hook collector reads policy settings as a **separate source** from
  `settings.json`, and that source runs regardless of `allowManagedHooksOnly`. Putting the gate
  there is enough to make it un-removable by editing user settings;
- `allowManagedHooksOnly` is therefore **not** enabled. It would drop every hook from
  `settings.json`, including third-party ones, for a protection the gate does not need;
- a user setting `disableAllHooks: true` disables their own hooks and leaves policy hooks running;
  only a policy-level `disableAllHooks` reaches them;
- a hook that **crashes** makes Claude Code release the tool. Every gate therefore exits 0 and
  prints an explicit `deny` on any failure.

### Panel autonomy follows the floor you already set

The automatic panel may only approve a plan on its own when `gk auto` is active **and** the
execution floor allows it. Both remaining floors, `balanced` and `open`, do; Manual never does. The
floor is the **session's**, read the same way the Gatekeeper reads it (project policy, then the
session, then the environment) — it used to be the global setting, so a floor changed from the card
or the Mini App did not reach the panel. Any reading that fails falls to the restrictive side: an
unreadable floor is not a real floor, and the panel becomes advisory: it reviews, reports its
findings, and returns the decision to you.

This closes an inconsistency: the panel used to approve plans without consulting anything, so
someone on `strict` with autonomous mode off would see plan review deciding on its own while the
Gatekeeper stopped at anything sensitive. The floor was designed for tool risk categories rather
than plans, so the fit is not perfect — what justifies it is that the floor is where you declare
appetite for decisions taken without you, and a second disconnected switch would be worse.

### Residual holes, stated rather than omitted

- `claude --bare` skips all hooks, including policy ones. An agent that can run it escapes the
  gate. The mutation gate covers the Bash call that would launch it, which is a circular
  dependency and not a proof;
- the plan review has no privileged service, so nothing survives the user killing a process — there
  is no process to kill, but also no isolation boundary;
- `--managed-settings <file>` is accepted by the CLI but its hooks did not load in a controlled
  experiment, so **policy enforcement could not be verified without an elevated install**. The
  content and the paths are tested; the enforcement is not.
