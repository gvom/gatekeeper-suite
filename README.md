# gatekeeper-suite

> Two independent guards for [Claude Code](https://code.claude.com): one decides **whether** a tool
> should run, the other decides **when** — pausing before you hit your usage limit and resuming after reset.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://github.com/gvom/gatekeeper-suite/actions/workflows/tests.yml/badge.svg)](https://github.com/gvom/gatekeeper-suite/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)

## What is it

A suite of two hook-based guards for Claude Code, usable together or separately:

- **Gatekeeper** — a permission guardian. It intercepts tool calls and returns *allow / ask / deny*
  through static analysis plus an ordered LLM backend chain. It supports local Ollama, cloud providers,
  custom OpenAI-compatible endpoints, autonomous execution floors, and authenticated Telegram approval.
  Permissions, questions and plans can be answered from your phone, in the chat or in the Mini App.
- **Governor** — a usage-limit monitor. It watches the account's rolling usage window and, before the
  limit is exhausted, holds pending tool calls and resumes them after reset — without a new prompt,
  model-generated summary, `/compact`, or intentionally discarding the active context.

When something fails, the two behave differently on purpose. The Governor **releases** the tool, so a
monitoring problem never traps a session. Gatekeeper **asks you or denies** when it cannot judge a risky
action; see [what happens when something fails](#what-happens-when-something-fails).

## Why use this suite

Claude Code already provides permission rules, automatic permission modes, and command/prompt/agent
hooks. gatekeeper-suite packages a coordinated, ready-to-install policy and usage-management layer on
top of those primitives:

- **One installation covers safety and continuity.** Permission decisions and limit-aware pausing share
  the same hook chain and remote notification channel.
- **It protects the current execution, not only future prompts.** The Governor holds the same pending
  call and releases it after reset; the agent does not need to reconstruct the task from a summary.
- **It handles main agents and subagents.** The universal Governor matcher runs before every tool call.
- **It is predictive, not only reactive.** Burn rate and in-flight estimates can pause before the raw
  percentage reaches the configured ceiling.
- **It avoids a single model dependency.** Gatekeeper can use an ordered local/cloud backend chain and
  skip unavailable or unconfigured providers.
- **It can keep source code local.** Ollama and custom self-hosted endpoints receive full context;
  third-party providers get a reduced, secret-masked payload by default (see [what is sent](docs/SECURITY.md#provider-privacy)).
- **It remains operable when integrations fail.** Atomic state, a single-instance monitor, defined
  failure behavior, and assisted `claude --resume` recovery reduce the chance of a stuck session.

## How it compares

| Approach | Where gatekeeper-suite is stronger | Important trade-off |
|---|---|---|
| Native rules, auto mode, and generic hooks | Provides a maintained static classifier, ordered multi-provider/self-hosted backend chain, named execution floors, authenticated Telegram workflow, and Governor coordination in one installer. | Claude Code's native primitives are simpler and may be preferable for a small fixed policy; the suite still depends on their hook semantics. |
| Prompt or instruction-only guardrails | Runs outside the agent's normal reasoning turn, before tools execute, so the policy is not merely a suggestion in the prompt. | The suite is not a hardened security boundary. |
| Basic usage meters or status bars | Predicts exhaustion, blocks new tool calls across agents, holds the pending call, detects reset, and resumes automatically. | Governor uses an internal, undocumented usage endpoint that may change. |
| A single cloud moderation model | Supports Ollama, Gemini, Cerebras, OpenRouter, OpenAI, Anthropic, custom endpoints, and fallback ordering. | External backends may add latency and may receive redacted metadata; use Ollama/self-hosting for maximum locality. |
| Containers, VMs, OS sandboxes | Adds workflow-aware approvals and account-limit continuity that isolation tools do not provide. | It does **not** replace OS-level isolation. Use a container/VM when you need a real containment boundary. |

The suite is therefore most useful when you want **adaptive agent policy plus automatic limit continuity**.
For a small fixed allow/deny list, native permissions may be enough. For adversarial workloads, combine
this suite with least-privilege credentials and OS/container isolation.

## Prerequisites

### Required

- **Python 3.9 or newer** available as `python`/`python3`.
- **Claude Code** installed with the `claude` CLI on `PATH` and hook support enabled.
- Write access to `CLAUDE_CONFIG_DIR` or `~/.claude`.
- For **Gatekeeper**: `pip`, or the packages from `requirements.txt` already installed.
- For **Governor**: a Claude Code login that has created `~/.claude/.credentials.json`
  (or the equivalent under `CLAUDE_CONFIG_DIR`).

### Optional

- **Node.js 18+ and npm** only when using the optional `npx` launcher. The Python installer itself does not require Node.js.
- **Git** to clone the repository when not using npm; a downloaded source archive works too.
- **InquirerPy + Rich** for the modern arrow-key/checkbox terminal UI. In an interactive terminal,
  `install.py` installs these from `requirements-ui.txt` automatically. If installation is unavailable,
  it falls back to the dependency-free numbered-menu wizard.
- **Ollama** plus a local model for a no-key, local Gatekeeper backend.
- API keys for Gemini, Cerebras, OpenRouter, OpenAI, Anthropic, or a custom endpoint.
- A Telegram bot token and authorized chat ID for remote approvals and pause/resume notifications.
- Internet access for cloud LLM backends, Telegram, dependency installation, and Governor usage polling.
- `pre-commit` and `gitleaks` only for contributors/development.

Governor itself uses only the Python standard library. Gatekeeper's optional parsing and HTTP packages
are installed by the setup script.

### Platforms

| Platform | Automated tests in CI | Used day to day | Notes |
|---|:---:|:---:|---|
| Windows 10/11 | yes | yes | Needs Git Bash, as Claude Code does |
| Linux | yes, Python 3.9 and 3.12 | not yet | On distributions that block system `pip` (PEP 668), the installer creates its own virtual environment |
| macOS | yes | not yet | The first read of the Claude credential from the Keychain may ask for your authorization |

"Used day to day" means exercised by hand in real sessions. If something fails on Linux or macOS, please open an
issue with the output of `gatekeeper-suite support-bundle`.

## Simplest installation with npm

The npm package is a **thin launcher**: it bundles the same Python installer and runtime files, locates
a compatible Python 3.9+ interpreter, and delegates to `install.py`. It does not reimplement the
configuration logic in JavaScript and has no npm runtime dependencies.

```bash
npx @gvom/gatekeeper-suite install
```

The launcher supports the main lifecycle commands:

```bash
npx @gvom/gatekeeper-suite check
npx @gvom/gatekeeper-suite configure
npx @gvom/gatekeeper-suite uninstall
npx @gvom/gatekeeper-suite status
npx @gvom/gatekeeper-suite doctor --repair
```

All installer arguments are forwarded unchanged:

```bash
npx @gvom/gatekeeper-suite install --ui plain
npx @gvom/gatekeeper-suite install --non-interactive --components governor
npx @gvom/gatekeeper-suite configure --ui visual
```

It searches for `python3`, `python`, and—on Windows—`py -3`, and rejects interpreters older than
Python 3.9. To select an exact interpreter, set `GATEKEEPER_SUITE_PYTHON`:

```bash
GATEKEEPER_SUITE_PYTHON=/opt/python3.12 npx @gvom/gatekeeper-suite install
```

A global installation is optional:

```bash
npm install --global @gvom/gatekeeper-suite
gatekeeper-suite install
gatekeeper-suite configure
```

The npm launcher simplifies distribution, but **Python 3.9+ and Claude Code remain required**.

## Guided installation

```bash
git clone https://github.com/gvom/gatekeeper-suite.git
cd gatekeeper-suite
python install.py
```

In an interactive terminal, the installer first bootstraps a modern **InquirerPy + Rich** UI and then:

1. displays a styled preflight table for Python, Claude Code, `pip`, config-directory access, and
   Governor credentials;
2. lets you enable Gatekeeper, Governor, or both;
3. configures an ordered backend chain (Ollama, Gemini, Cerebras, OpenRouter, OpenAI, Anthropic, custom);
4. offers Gatekeeper policy presets and advanced guard choices;
5. configures Telegram without echoing the token;
6. offers recommended, conservative, relaxed, or custom Governor thresholds;
7. shows a final review table with secrets masked and asks for confirmation before changing files;
8. shows a complete diff of hooks, files, dependencies, variables added/changed/removed, and keeps secrets masked;
9. applies changes transactionally with rollback, stores credentials outside `settings.json`, and writes an installation manifest;
10. validates the selected backends and optionally sends a Telegram test message.

Useful setup commands:

```bash
python install.py --check                         # prerequisite report only
python install.py --configure-only                # rerun menus without reinstalling files
python install.py --ui visual                     # require the modern TUI
python install.py --ui plain                      # force portable numbered menus
python install.py --skip-ui-bootstrap             # do not auto-install optional UI packages
python install.py --non-interactive               # automation; preserve current env configuration
python install.py --preset recommended --dry-run        # show the exact diff only
python install.py --resume-draft                       # continue a cancelled setup
python install.py --accessibility                    # assistive/plain terminal mode
python install.py --ascii --no-color --no-spinner      # individually control terminal effects
python install.py --non-interactive --components governor
python install.py --non-interactive --components gatekeeper --skip-deps
```

The default `--ui auto` mode uses the visual UI when available, attempts a best-effort install of
`requirements-ui.txt` when it is missing, and falls back to the portable standard-library wizard if
the terminal is unsupported or dependency installation fails. `--ui visual` is strict and reports an
error instead of falling back.

Run `python install.py --help` for all options. Manual environment-variable configuration remains
available through [`.env.example`](.env.example) and [docs/CONFIGURATION.md](docs/CONFIGURATION.md),
but a repository-local `.env` is **not loaded automatically** by copied hooks. Export the variables or
place non-secret values in Claude Code's `settings.json` `env` block. The guided installer stores credentials in `<config>/gatekeeper-suite/secrets.json` with restrictive permissions.

After installation, start a new Claude Code session and run:

```text
gk status
```

## Answer from your phone

```bash
gatekeeper-suite telegram setup   # your own bot, step by step, ending with a test permission
gatekeeper-suite miniapp setup    # optional: the full screen inside Telegram
```

The first command explains how to create the bot, finds your chat and stores the token in the local secret store.
Without a global install, use `npx @gvom/gatekeeper-suite` in place of `gatekeeper-suite`.

The Mini App shows sessions, pending requests with the diff of each edit, plans you can edit, recent decisions and
settings. Its page is static and public; the data goes from your phone straight to your computer through a tunnel,
never through a server of this project. You can also
[host the page yourself](docs/MANUAL.en.md#host-the-mini-app-page-yourself).

## Operate, diagnose, and recover

```bash
gatekeeper-suite status
gatekeeper-suite doctor --repair
gatekeeper-suite recovery list
gatekeeper-suite rollback
gatekeeper-suite explain "rm -rf build"
gatekeeper-suite decisions --recent      # what was stopped lately, and why
gatekeeper-suite rules allow <id>        # remember that exact command in that project for 7 days
gatekeeper-suite eval                    # compare your models on cases with a known answer
gatekeeper-suite support-bundle
```

Additional commands manage profiles, project policies, notification preferences, local
privacy-safe metrics, logs, secrets, migration, and updates. See
[docs/OPERATIONS.md](docs/OPERATIONS.md).

## Features

### Governor

- Pause by configured threshold **or** predicted time-to-100% from burn rate.
- In-flight tool-call estimate to avoid crossing the limit while requests are already running.
- Universal barrier covering the main agent and subagents.
- Same-call hold/resume with no model turn or generated summary.
- Atomic, versioned state machine and single-instance background monitor.
- Real-reset detection rather than resuming on a small utilization fluctuation.
- Assisted `claude --resume <session-id>` fallback if a long hook cannot survive until reset.
- Optional Telegram pause, heartbeat, resume, and recovery notifications.

### Gatekeeper

- Static risk analysis before invoking an LLM.
- Ordered backend chain with credential/reachability skipping.
- Local Ollama, cloud providers, custom endpoints, and optional headless `claude -p` fallback.
- Minimal/redacted third-party payload by default.
- Autonomous resolver with `approve`, `rewrite`, and `stop` outcomes.
- Three modes: Manual, Autonomous (`balanced` floor) and Full autonomous (`open` floor).
- Authenticated Telegram approval using a chat allowlist and one-shot nonce.

### Phone, completion and linked sessions

- **Phone:** permissions, questions, plans and "the session stopped" cards, with quiet hours and a morning summary.
- **Completion check:** a session only counts as finished with evidence for each item and a check after the last edit;
  otherwise it goes back to work.
- **Linked sessions:** sessions with roles exchange requests, replies and files. Nothing a peer asks for counts as your
  approval.
- **Remembered permissions:** one exact test or task command, in one project, with a deadline. It asks again if the
  script changes.

### Integration

During a Governor pause, Gatekeeper skips the account-consuming headless `claude -p` fallback. The
Governor barrier is registered first, so a paused call does not spend additional guard-model tokens.

## Architecture

```mermaid
flowchart TD
    A[Claude Code tool call] --> B[PreToolUse hooks]
    B --> C{Governor barrier\nstate.json?}
    C -- paused --> D[hold same call\nuntil reset]
    C -- running / state unreadable --> E{Gatekeeper\nallow / ask / deny}
    E -- allow --> F[Tool runs]
    E -- ask --> G[Local prompt or Telegram]
    D -- reset detected --> E

    subgraph daemon [Governor monitor daemon]
      M[Poll OAuth usage] --> N[Burn rate + decision]
      N --> O[Atomic state update]
      O -.-> C
    end
```

The barrier performs no network I/O; it reads a local state file. The daemon is the only Governor
component that polls usage. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the state machine,
recovery path, and backend integration.

## Modes: Manual, Autonomous and Full autonomous

Each session runs in one of three modes, chosen with one control (Mini App, Telegram buttons or
`gk auto on|total|off`):

- **Manual** — anything the guard does not allow on its own asks you (terminal or Telegram).
- **Autonomous** (`balanced` floor) — never waits for you; hard-stops exfiltration and destruction
  outside the project, sends the rest to the resolver, and **denies** when the resolver fails.
- **Full autonomous** (`open` floor) — never waits for you; only the guard's own state is a hard
  stop, the resolver gets one more step (headless `claude -p`), and an exhausted analysis
  **allows**.

The resolver answers with:

- **approve** — the action is sufficiently safe and aligned;
- **rewrite** — a safer equivalent is emitted through `updatedInput`, or returned as a deny alternative;
- **steer** — the action does not run; the agent gets an alternative to follow on its own.

| Category | Autonomous (`balanced`) | Full autonomous (`open`) |
|---|:---:|:---:|
| Changes to the guard's own state | stop | stop |
| Exfiltration | stop | resolver |
| Destruction outside the project | stop | resolver |
| `sudo`, system changes, dangerous PowerShell | resolver | resolver |
| Secrets and credentials | resolver | resolver |
| Non-parseable command | resolver | resolver |
| Obfuscation, `eval`/`exec`, pipe-to-shell | resolver | resolver |
| Destructive operations inside the project | resolver | resolver |
| Resolver unavailable or inconclusive | deny | allow |

The former `strict` floor was removed on 2026-11-04: since autonomous mode stopped asking the owner,
it only denied more, without analysis. A `strict` value in the configuration, a project policy or a
saved session still works and reads as `balanced`, with a once-a-day `[CONFIG]` warning.

No floor resolves a change to the guard's own state — its state files, the installed hooks, the
configuration directory's `settings*.json`, or a `.gatekeeper-suite.json` policy — otherwise
autonomous mode could disable its own brake. The request is kept as `ask`/`deny`, so it
escalates to you (including through Telegram); it is not a hard block.

Use `gk help`, `gk status`, `gk floor <name>`, and `gk auto on|total|off|status` inside Claude Code.

## What happens when something fails

| What failed | Manual | Autonomous | Full autonomous |
|---|---|---|---|
| No model answers, risk up to `GATEKEEPER_FAILOPEN_MAX_RISK` (default: medium) | allows and logs | allows and logs | allows and logs |
| No model answers, higher risk | **asks you** | **denies**, with an alternative for the agent | allows and logs |
| Gatekeeper itself does not load | **asks in the terminal** | **asks in the terminal** | **asks in the terminal** |
| Telegram cannot be reached | asks in the terminal | — | — |
| Plan review is on and cannot decide | **denies** the plan | **denies** the plan | **denies** the plan |
| Governor state is missing or unreadable | does not pause | does not pause | does not pause |

A change to the guard's own files is never released by a failure. To be stricter, set
`GATEKEEPER_FAILOPEN_MAX_RISK` to `low`, `zero` or `off`.

## Security and limitations

- The suite is a workflow guard, not a mandatory-access-control system: some failures release the action, as the
  table above says.
- API keys and Telegram tokens configured by the wizard are stored in `<config>/gatekeeper-suite/secrets.json`, not in Claude Code `settings.json`. Restrictive permissions are applied where supported; never commit or share this file.
- The Governor calls an internal, undocumented Claude Code OAuth usage endpoint. Endpoint changes,
  authorization failures, or rate limits cause monitoring to continue fail-open rather than pause.
- Long call holding depends on Claude Code honoring the configured hook timeout. Assisted recovery is
  the fallback if that behavior changes.
- Telegram protects decisions with an authorized chat ID and nonce, but Telegram remains an external
  service and should not be used for highly sensitive command contents.

Read [docs/SECURITY.md](docs/SECURITY.md) before using the suite with privileged credentials.

## Documentation

- [docs/INSTALL.md](docs/INSTALL.md) — wizard, automation, verification, upgrade, uninstall
- [docs/NPM.md](docs/NPM.md) — npm launcher, local package verification, and publishing
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md) — all environment variables and presets
- [docs/MANUAL.en.md](docs/MANUAL.en.md) — user manual: goals, modes, presets and troubleshooting ([em português](docs/MANUAL.md))
- [docs/CONFIG_REFERENCE.en.md](docs/CONFIG_REFERENCE.en.md) — every key with default, accepted values and effect ([em português](docs/CONFIG_REFERENCE.md))
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — decision chain and barrier internals
- [docs/SECURITY.md](docs/SECURITY.md) — threat model, failure behavior, endpoint disclaimer

## License and credits

MIT © 2026 Gabriel Meneses. The Governor's OAuth usage-reading method is adapted from
[jens-duttke/usage-monitor-for-claude](https://github.com/jens-duttke/usage-monitor-for-claude) (MIT) —
see [NOTICE](NOTICE).
