# Installation

## Prerequisites

The installer checks these items before modifying Claude Code configuration.

### Required

- Python 3.9 or newer.
- Claude Code installed and the `claude` command available on `PATH`.
- Write access to `CLAUDE_CONFIG_DIR` or `~/.claude`.
- Gatekeeper: `pip`, unless `httpx`, `bashlex`, and `json-repair` are already installed.
- Governor: an authenticated Claude Code session that has created `.credentials.json` in the config dir.

A missing Governor credential file is a warning rather than a hard failure: install can finish, and the
monitor starts working after the user signs in. Missing Python, Claude Code, `pip` for Gatekeeper, or
config-directory write access is reported as an error. Interactive setup can continue explicitly;
automation must use `--force` to override required failures.

### Optional

- Node.js 18+ and npm only when using the optional `npx` launcher.
- Git for cloning when not using npm.
- Ollama and a pulled model for local Gatekeeper decisions.
- Provider API keys for cloud backends.
- Telegram bot token and chat ID for remote interaction.
- InquirerPy and Rich for the modern TUI; setup can install them from `requirements-ui.txt`.
- Network access for dependency installation, cloud backends, Telegram, and Governor polling.

## Install with npm

For the shortest setup command, use the thin npm launcher:

```bash
npx @gvom/gatekeeper-suite install
```

The launcher requires Node.js 18+ only for startup and still requires Python 3.9+. It bundles and
executes the same `install.py`, so npm and source-based installations have identical prompts, hooks,
configuration semantics, and safety checks.

```bash
npx @gvom/gatekeeper-suite check
npx @gvom/gatekeeper-suite configure
npx @gvom/gatekeeper-suite uninstall
```

Arguments after the command are passed directly to the Python installer. Set
`GATEKEEPER_SUITE_PYTHON` when the desired interpreter is not the first compatible `python3`,
`python`, or Windows `py -3` found on `PATH`.

## Guided setup

```bash
git clone https://github.com/gvom/gatekeeper-suite.git
cd gatekeeper-suite
python install.py
```

When stdin and stdout are interactive terminals, `install.py` opens the InquirerPy + Rich wizard.
If those optional dependencies cannot be loaded, automatic mode falls back to the dependency-free
numbered-menu wizard without changing the installation semantics.

### 1. Component selection

Choose one of:

- Gatekeeper + Governor;
- Gatekeeper only;
- Governor only.

The installer reconciles its own hook blocks. Switching to one component removes only the disabled
suite component's hook blocks; unrelated user hooks remain untouched.

### 2. Preflight

The report distinguishes:

- `OK`: usable;
- `WARN`: optional capability is unavailable;
- `ERROR`: a required item is missing.

Run the same report without installing:

```bash
python install.py --check
python install.py --check --components governor
```

### 3. Gatekeeper backend chain

Select one or more backends in priority order:

- Ollama;
- Gemini;
- Cerebras;
- OpenRouter;
- OpenAI;
- Anthropic Claude API;
- custom OpenAI-compatible endpoint.

The first backend that has credentials/reachability and returns a valid decision wins. Secret prompts
use `getpass`, so keys are not echoed. Existing stored secrets can be retained by pressing Enter.

For Ollama, the installer checks whether the command exists and whether `ollama list` succeeds. It does
not install Ollama or download a model automatically. Follow the remediation command printed by setup,
for example:

```bash
ollama pull qwen2.5
```

### 4. Gatekeeper policy preset

- **Balanced**: `balanced` floor (Autonomous), smart review, fail-open through medium risk.
- **Conservative**: `balanced` floor, smart review, fail-open through low risk.
- **Custom**: choose floor, fail-open ceiling, and smart review individually.

The wizard also asks whether to redact source-code bodies sent to third-party backends and whether to
allow headless `claude -p` as a last fallback. Headless Claude consumes the same account limit observed
by Governor.

### 5. Governor preset

- **Recommended**: pause at 92% of the 5-hour window or 97% of the weekly one, 120-second predictive margin, poll every 30 seconds.
- **Conservative**: pause at 85% or 90%, 300-second margin, poll every 20 seconds.
- **Relaxed**: pause at 97% or 98%, 60-second margin, poll every 30 seconds.
- **Custom**: choose one threshold for both windows, free capacity required to resume, safety margin, and polling interval.

### 6. Telegram

Telegram is shared by Gatekeeper and Governor. The wizard collects:

- bot token;
- one authorized chat ID;
- approval timeout.

Disabling Telegram removes only the suite-managed Telegram variables during a full interactive
reconfiguration.

### 7. Files and settings

The installer copies runtime code to `<config>/hooks/`, installs Gatekeeper dependencies when enabled,
and reconciles hook blocks in `<config>/settings.json`.

Non-secret interactive configuration is stored in the `env` object of `settings.json`. Credentials are stored separately in `<config>/gatekeeper-suite/secrets.json`. The installer:

- preserves unrelated hooks, environment variables, permissions, and other settings;
- replaces only hook blocks whose commands reference suite-managed scripts;
- replaces only suite-managed non-secret `GATEKEEPER_*` and `GOVERNOR_*` values;
- migrates provider keys and Telegram tokens out of `settings.json` into the restricted secret store;
- writes atomically;
- creates `settings.json.bak` when an existing file is replaced;
- applies mode `0600` where the platform supports POSIX permissions.

A `.env` file in the cloned repository is not automatically loaded by copied hooks. For manual setup,
export variables in the process environment. Non-secret values may also be placed in Claude Code `settings.json`; use the guided installer for persistent credentials. See [CONFIGURATION.md](CONFIGURATION.md).

## Terminal UI modes

### Automatic (default)

```bash
python install.py
```

When running in a TTY, setup checks whether `InquirerPy` and `rich` can be imported. If not, it runs:

```bash
python -m pip install -r requirements-ui.txt
```

Failure is non-fatal in `auto` mode: the installer prints the reason and continues with numbered menus.

### Require the visual UI

```bash
python install.py --ui visual
```

This mode exits with an actionable error when the UI dependencies cannot be loaded. Use it when a
consistent visual experience is required.

### Force the portable UI

```bash
python install.py --ui plain
```

The portable UI uses only `input()` and `getpass`; it is useful on restricted hosts, legacy terminals,
offline machines, or environments where installing optional packages is undesirable. API keys and bot
tokens remain hidden in both modes.

To prevent automatic package installation while still using the visual UI when it is already available:

```bash
python install.py --skip-ui-bootstrap
```

## Automation and non-interactive setup

```bash
python install.py --non-interactive
```

Non-interactive mode enables both components by default, copies code, installs dependencies, and
reconciles hooks. It intentionally preserves current environment configuration and does not invent API
keys or backend choices.

Examples:

```bash
python install.py --non-interactive --components governor
python install.py --non-interactive --components gatekeeper --skip-deps
python install.py --non-interactive --components both --force
```

Options:

- `--interactive`: force menus even when terminal detection fails;
- `--non-interactive`: never prompt;
- `--components both|gatekeeper|governor`;
- `--check`: preflight only;
- `--configure-only`: update hook selection and settings without copying runtime files or running pip;
- `--skip-deps`: skip `pip install`;
- `--no-config`: preserve environment variables and skip configuration menus;
- `--force`: continue after required preflight failures;
- `--ui auto|visual|plain`: select the interface (`auto` is the default);
- `--skip-ui-bootstrap`: do not automatically install InquirerPy/Rich;
- `-y` / `--yes`: skip only the final interactive confirmation after the plan is displayed.

## Reconfigure or upgrade

Pull/download the new version, then run:

```bash
python install.py
```

To rerun the menus without reinstalling files:

```bash
python install.py --configure-only
```

The operation is idempotent at the configuration level: old suite hook blocks are replaced by the
current canonical blocks, while user-owned blocks remain.

## Verify

Gatekeeper validation runs automatically after an interactive or non-interactive install when its
dependencies install successfully. It can also be run manually:

```bash
python "<config>/hooks/gatekeeper.py" validate
```

Start a new Claude Code session and run:

```text
gk status
```

The Governor monitor starts through `SessionStart`. Its universal barrier is registered as soon as
`settings.json` is updated.

## Uninstall

```bash
python uninstall.py
# or
npx @gvom/gatekeeper-suite uninstall
```

By default, uninstall removes managed hook/runtime files and preserves profiles, credentials, recovery
history, telemetry, and transaction journals for a later reinstall. Optional cleanup is explicit:

```bash
python uninstall.py --purge-config --yes
python uninstall.py --purge-state --yes
python uninstall.py --everything --yes          # leave nothing behind
```

`--everything` is `--purge-config` and `--purge-state` together, saved credentials included.

`--purge-config` removes suite-managed non-secret environment values from `settings.json`.
`--purge-state` removes the administrative data directory, including secrets and profiles. Review the
flags carefully before use.
