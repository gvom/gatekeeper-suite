# Gatekeeper Suite manual

[Em português](MANUAL.md)

What it does, how to set it up for your goal, and what changes when you touch each thing. Every setting, with its default and accepted values, is in the [Configuration reference](CONFIG_REFERENCE.en.md). To install, see [INSTALL.md](INSTALL.md).

## What it is for

| You want to | Gatekeeper |
|---|---|
| Stop approving command by command | Analyzes each action and releases what is safe and part of the task |
| Not lose files or leak secrets | Stops destruction outside the project, data exfiltration and changes to the guard itself |
| Step away from the computer | Sends permissions, questions and plans to Telegram and the Mini App |
| Not hit the usage limit mid-task | The governor pauses before the limit and resumes when it renews |
| Know whether the work is really done | The verifier checks each item before accepting the end |
| Have sessions work together | Links between sessions, with roles, requests and replies |

## The three modes

Each session has a mode. A new session starts in **Manual**.

| Situation | Manual | Autonomous | Full autonomous |
|---|---|---|---|
| Safe action, or part of what you asked for | passes | passes | passes |
| Action in doubt, low or medium risk | asks you | passes | passes |
| Action in doubt, high risk | asks you | analysis decides; if denied, the agent gets an alternative | same, with one more analysis |
| The analysis failed, high risk | asks you | denies | allows and logs |
| Sending data out, destruction outside the project | denies or asks | denies | analysis decides and logs |
| Change to the guard itself | denies or asks | denies | denies |
| Merge, force-push or deploy you did not ask for | asks you | denies | denies |
| Question from the agent (`AskUserQuestion`) | goes to you | answered on its own | answered on its own |
| Plan ready | goes to you | goes to you | runs and tells you; with plan review on, the review decides |
| MCP server asks for confirmation or data | goes to you | goes to you | declines and tells you |
| Session ended with a question | card with buttons | goes on alone; if it insists, card with buttons | goes on alone; if it insists, only a notice |
| Production, in a link you marked as production | asks you | **asks you** | **asks you** |

How to switch:

| Where | How |
|---|---|
| Claude Code chat | `gk auto on`, `gk auto total`, `gk auto off` |
| Terminal | `gatekeeper-suite sessions mode manual\|auto\|total [id]` |
| Telegram bot | `/mode`, or the buttons on the request itself |
| Mini App | on the session card |

A project can fix the mode in its `.gatekeeper-suite.json` file (`gatekeeper-suite policy set`). In that case the screens cannot change it. A file in a parent folder also applies, for whatever the nearest one leaves out.

Restricting applies at once. To turn on Autonomous or Full autonomous, the project needs your consent, because the file comes with the repository. You are asked once, in the terminal, on Telegram and in the Mini App, and the session keeps its own mode until you answer. On Telegram and in the Mini App, the consent lasts until the file changes. In the chat, `gk policy allow` is valid only in that session. To refuse or withdraw, use `gk policy deny` or the button on the session card. If the file changes, the consent ends and you are asked again.

If the file cannot be read, the sessions of that project stay in Manual, with a warning at the start.

## Choose by goal

Each block starts from a default install. Run the commands in your own terminal: the agent cannot change the configuration for you.

If the terminal does not know `gatekeeper-suite`, use `npx @gvom/gatekeeper-suite` instead, or `python suite_cli.py` from inside the repository folder.

### I want safety and I am at the computer

Stay in Manual mode. Nothing to configure. To be stricter when the analysis fails:

```bash
gatekeeper-suite configure --advanced --set GATEKEEPER_FAILOPEN_MAX_RISK=low
```

### I want it to work alone

Use `gk auto on` in the session. Choose `gk auto total` only in a project with a copy in git, because what stays in doubt passes. To receive only the final notice, keep `GATEKEEPER_NOTIFY_COMPLETION=true` (default).

### I want to decide from my phone

```bash
gatekeeper-suite telegram setup
gatekeeper-suite miniapp setup
```

The first command connects the bot and ends with a test permission for you to tap. You need a bot of your own:

1. In Telegram, open [BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a name, and a username ending in `bot`.
3. Copy the token it returns and paste it when the command asks. It goes to the local secret store, never to `settings.json`.
4. Open the chat with your bot and send `/start`. The command finds the chat on its own.

The second turns the Mini App on. It asks where the page comes from (the official one works for everybody) and how the phone reaches the computer. The free Cloudflare tunnel needs the `cloudflared` program; the command says how to install it. Then open the chat with the bot and tap the menu button.

If the computer loses its connection, the request goes straight to the terminal.

### Host the Mini App page yourself

```bash
gatekeeper-suite miniapp export ./my-page
gatekeeper-suite miniapp setup --page-url https://example.com/gatekeeper/
```

These are static files: publish the folder on any https host. The page is only the screen; the data goes from the phone straight to the computer. If you already have a fixed address for the computer, add `--api-url https://your-address`. When you update the suite, export and publish again.

### I want silence at night

```bash
gatekeeper-suite configure --set GATEKEEPER_NOTIFY_QUIET_START=22 --set GATEKEEPER_NOTIFY_QUIET_END=7
```

What waits for your answer arrives without sound. The rest is kept and arrives in one summary, at 7 a.m.

### I want to stop approving the same command

```bash
gatekeeper-suite decisions --recent
gatekeeper-suite rules allow <id> --days 7
```

It holds for that exact command, in that folder, until the deadline (30 days at most). Only a simple test or task command of the project can be remembered, such as `npm test` or `python script.py`: no chaining, redirection, variables or leaving the folder. If the script it names or the file that defines the task (`package.json`, `Makefile`) changes, it asks again. `rules list` shows the active ones and `rules revoke <id>` undoes one. In the Mini App: Status, then the decisions and remembered permissions button.

### I want to know which model decides best

```bash
gatekeeper-suite eval --mark <id>
gatekeeper-suite eval
```

The second command tests each model in your chain on cases with a known answer and shows hits and time. The first adds to the cases a wrong decision you saw in `decisions --recent`. The test makes real calls: it spends provider quota.

### I want to answer anywhere

```bash
gatekeeper-suite configure --set GATEKEEPER_DUAL_SURFACE=true
```

The question opens in the terminal and on Telegram at the same time, and the first answer wins. It needs `hybrid` mode and is off by default. If the suite was installed with `hardened` security, reinstall after turning it on, as administrator: `python install.py --security-mode hardened`. Without that, the wait on the phone lasts only a few minutes and the question goes on in the terminal.

### I want to open and resume sessions from my phone

```bash
gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true
```

Turns on the **+** button and **Reopen** in History. This is command execution from the phone, so it can only be changed on the computer.

### I want nothing to leave my machine

```bash
gatekeeper-suite configure --preset private
```

Uses only the local Ollama. Claude Code itself still talks to Anthropic; this is about Gatekeeper's analyses.

### I do not want to be paused by the usage limit

```bash
gatekeeper-suite governor off
```

Usage pauses end right away. The risk: Claude Code may stop mid-task when the limit arrives. A pause you make on one session still counts. `governor on` turns it back on.

### I want two sessions working together

Link them in the Mini App (session card, **More**, **Link**) or in the terminal:

```bash
gatekeeper-suite sessions
gatekeeper-suite link add <id-a> <id-b>
gatekeeper-suite link roles <link> frontend backend --goal "payment screen"
```

Role pairs: `planner`/`executor`, `frontend`/`backend`, `project`/`gatekeeper`, `local`/`production`, or `free`/`free` (default). A role guides; it grants nothing. Only a link with `production` counts as production: there, every write the other session asks for depends on you. A session never marks itself as production; you do. Between two computers: `link invite` on one, `link accept <code>` on the other.

## Presets

`gatekeeper-suite configure --preset <name>`; add `--dry-run` to look before saving.

| | `recommended` | `private` |
|---|---|---|
| Who analyzes | services found on the machine | local Ollama only |
| Mode when autonomous is turned on | Autonomous | Autonomous |
| Released alone if the analysis fails | up to medium risk | up to low risk |
| `claude -p` as a last resort | yes (uses your limit) | no |
| Governor pauses at (5-hour / weekly window) | 92% / 97% used | 85% / 90% used |
| Resumes with | 50% free | 60% free |
| Margin: pauses if 100% is predicted in less than | 120 s | 300 s |

The full installer also offers, for the governor, **relaxed**: pauses at 97% / 98%, resumes with 30% free, 60 s margin.

## Settings worth knowing

| Setting | Default | If you change it |
|---|---|---|
| `GATEKEEPER_UI_LANGUAGE` | `en` | `pt` shows screens, requests and notices in Portuguese |
| `GATEKEEPER_AUTO_FLOOR` | `balanced` | `open` makes `gk auto on` start Full autonomous |
| `GATEKEEPER_FAILOPEN_MAX_RISK` | `medium` | Lower = more questions when the models are down; `off` never releases then |
| `GATEKEEPER_SMART_REVIEW` | `false` (presets turn it on) | On, it errs less on suspicious edits and costs one more call |
| `GATEKEEPER_CONTENT_ANALYSIS` | `local` | `all` sends code, with secrets masked, to external providers; `off` does not read what a script does |
| `GATEKEEPER_BACKEND_CHAIN` | empty (Ollama only) | Model order: put the fastest first; a wrong name turns everything into a question |
| `GATEKEEPER_MODEL` | `qwen2.5` | A larger model decides better and takes longer |
| `GATEKEEPER_REMOTE_TIMEOUT` | `200` | Seconds to wait for the phone before going back to the terminal |
| `GATEKEEPER_REMOTE_MODE` | `legacy` | `hybrid` serves several sessions at once and is required by `GATEKEEPER_DUAL_SURFACE` |
| `GATEKEEPER_DUAL_SURFACE` | `false` | Asks in the terminal and on Telegram at the same time, with no practical deadline |
| `GATEKEEPER_MINIAPP_ENABLED` | `false` | Turns the Mini App on |
| `GATEKEEPER_MINIAPP_SURFACE` | `chat` | `auto` uses the Mini App when it is up |
| `GATEKEEPER_MINIAPP_SPAWN` | `false` | Lets you open and resume sessions from the phone |
| `GATEKEEPER_LIVE` | `false` | Mirrors the terminal on Telegram; per session: `gk live on --aqui` |
| `GATEKEEPER_NOTIFY_COMPLETION` | `true` | Off, you are not told when work ends |
| `GATEKEEPER_NOTIFY_PLAN_READY` | `true` | Off, a waiting plan sends no notice |
| `GOVERNOR_ENABLED` | `true` | Off, nothing pauses because of usage |

Where to change: `gatekeeper-suite configure --set KEY=VALUE`, `/config` in the bot, or **Settings** in the Mini App. Some can only be changed on the computer; the reference says which. `configure --list` shows current values, and `configure --find term` searches.

### Follow along without leaving Claude Code

Type `/gatekeeper`. It opens the panel beside the conversation, on Home: usage, open sessions and pending requests. The **Settings** button shows the main ones. `/gatekeeper` again, or **Minimize**, closes the panel and leaves only the strip above the prompt. `/gatekeeper faixa` hides or shows the strip.

- The panel changes only notices, language and mirroring. Other settings appear with their current value and are changed in the Mini App or with `configure`.
- It needs the Mini App service (`GATEKEEPER_MINIAPP_ENABLED`). In a narrow terminal it appears above the prompt.
- When a permission request is also on Telegram, Gatekeeper's reason appears above the request in the terminal.
- Two sessions editing the same file within 30 minutes cause a notice in the terminal and on Telegram. Different worktrees do not count.

### Suggestions and tests at the end of the work

When Claude sees an improvement outside what you asked, it writes it down instead of doing it. At the end of the turn the list arrives on Telegram and stays in the **Actions** tab of the Mini App. **Run** sends the suggestion to the session, which must be open. **Later** keeps it in Actions. **Decline** removes it. In Full autonomous nothing goes to the chat: the list stays only in Actions.

In work with a plan or a list of items, the completion notice shows the tests that ran, for example "Tests: pytest passed". If the last test failed, the session goes back to fix it instead of finishing.

## Where to do each thing

| Function | Terminal | Claude Code chat | Bot | Mini App |
|---|---|---|---|---|
| Answer requests and plans | in the window itself | in the window itself | yes | yes, with plan editing |
| Decide suggestions | — | ask the session | yes | Actions |
| See sessions | `sessions` | `gk status`, `/gatekeeper` | `/sessions` | home screen |
| Pause and resume | `sessions pause`, `sessions resume` | — | `/sessions` | home screen |
| End | `claude stop` (background) | `/exit` | — | home screen, under More |
| Change the mode | `sessions mode` | `gk auto` | `/mode` | home screen |
| Give or withdraw consent to the project | — | `gk policy` | request buttons | Actions and home screen |
| Send a request to the session | in the window itself | in the window itself | — | home screen |
| History and resuming | `claude --resume` | — | — | History |
| Link sessions | `link` | the session suggests roles | — | home screen |
| Configure | `configure` | `/gatekeeper` (notices, language, mirroring) | `/config` | Settings |
| See decisions and remembered permissions | `decisions --recent`, `rules` | — | — | Status |
| Connect the phone | `telegram setup`, `miniapp setup` | — | — | — |
| Diagnose and repair | `doctor`, `repair`, `rollback` | — | — | Status (read only) |
| Turn everything off | `disable`, `enable` | — | — | — |

Turning everything off, secrets and repair stay out of the phone on purpose.

## When something fails

| What failed | Manual | Autonomous | Full autonomous |
|---|---|---|---|
| No model answers, risk up to `GATEKEEPER_FAILOPEN_MAX_RISK` (default: medium) | allows and logs | allows and logs | allows and logs |
| No model answers, higher risk | **asks you** | **denies**, with an alternative for the agent | allows and logs |
| Gatekeeper itself does not load | **asks in the terminal** | **asks in the terminal** | **asks in the terminal** |
| Telegram cannot be reached | asks in the terminal | — | — |
| Plan review is on and cannot decide | **denies** the plan | **denies** the plan | **denies** the plan |
| Governor state is missing or unreadable | does not pause | does not pause | does not pause |

A change to the guard's own files is never released by a failure.

## Why was it blocked?

```bash
gatekeeper-suite decisions --recent
gatekeeper-suite explain "the command"
```

| Message or symptom | Reason | What to do |
|---|---|---|
| "change to the guard itself" | The agent tried to change the mode, the configuration or the suite's state | Do it yourself, in the terminal or the Mini App |
| Publishing denied in autonomous mode | A merge, force-push or deploy you did not ask for explicitly | Ask naming the target: "merge PR 12" |
| Commit, branch push, PR or a ticket you named asked for confirmation | The request was not clear to the analysis | Name the ticket or the PR in your request |
| Everything became a question | No model answered | `gatekeeper-suite providers check` |
| Production card, even in Full autonomous | The link is marked as production and the other session influenced this turn | Approve, type a new request yourself, or change the roles of the link |

## Common problems

| Symptom | Likely cause | How to fix it |
|---|---|---|
| The Mini App says the PC is off or offline | Computer asleep, without internet, or the tunnel is down | It reconnects by itself; meanwhile, use `/sessions` if the bot answers |
| An old button does nothing | The request expired or was already answered | Open the Actions tab in the Mini App |
| Nothing arrives on Telegram | Bot without a token, without internet, or stopped | `gatekeeper-suite remote check` |
| Session stopped as "not verified" | Nothing proved that the work ended | Tap Continue, or say it is done |
| Session paused without you asking | The governor saw the limit coming | `gatekeeper-suite governor status` shows when it returns |
| You changed a setting and nothing happened | It needs a restart, or an environment variable overrides it | `configure --set` warns in both cases |
| Strange behavior after an update | Old hooks in open sessions | `/reload-plugins` or reopen the session; then `gatekeeper-suite doctor` |
| `/gatekeeper` says the service is stopped | The Mini App API is not up | `gatekeeper-suite miniapp status` |

## Limits

- Gatekeeper reduces risk; it does not remove it. Use git and backups.
- `claude -p` and SDK agents do not appear as sessions, have no links and do not answer from the phone.
- History starts at installation and keeps 30 days: folder, dates and a short title with secrets masked.
- Plan texts stay for 30 days on this computer, with secrets masked, to compare versions.
