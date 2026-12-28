# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- **End a session from the Mini App** (home screen, under More). It asks first, and the conversation stays in History.
- **Connect the phone step by step:** `telegram setup` and `miniapp setup`, also offered by the installer. The Mini App
  uses the official page by default; `miniapp export` gives you the files to host your own.
- **The installer says when no analysis model is available** and offers ways out, instead of assuming Ollama.
- **Recent decisions** (`decisions --recent` and a Mini App screen): what was stopped and why, with a way to mark a
  mistake. **`eval`** compares your models on cases with a known answer, your marked mistakes included.
- **Remembered permissions** (`rules`): one exact command, in one folder, with a deadline.
- **One quiet period for everything:** what waits for you arrives without sound; the rest comes in one summary.
- **Installs on systems that block system `pip`** (own virtual environment), and reads the macOS credential.
- **Manual and configuration reference in English,** and a table of what each failure does.
- **The approval card shows what an edit changes,** in the chat and, in colour, in the Mini App.
- **The Actions tab shows how many requests wait for you.**
- **Deny sits next to Allow** and needs no confirmation; after a decision the Mini App shows the next requests.
- **Installation backups, logs and telemetry have a size limit.**
- **`explain` says what each autonomous mode does;** `decisions` works without `GATEKEEPER_TRACE`.
- **Governor presets set the 5-hour and weekly limits,** which the old presets did not change.
- **Secrets are masked in every call to an external model;** an invalid setting or a failed load no longer lets a
  call through unanalysed; the governor no longer runs `claude update`.
- **Side panel in Claude Code (`/gatekeeper`).** Home and Settings, native elements, minimized to one line above
  the prompt. It talks to a local API on its own port, signed with the suite key, and changes only notification,
  language and mirroring settings. The reason for a permission also shows above the terminal prompt.
- **Warning when two sessions edit the same file** within 30 minutes, in the terminal and on Telegram.
- **Linked sessions work together:** peers, roles, requests with a deadline, replies and files. A production action
  influenced by a peer always needs the owner, in every mode.
- **Session history** for 30 days, and reopening of unfinished sessions from the Mini App.
- **Plan editing** in the Mini App: edit, annotate, approve with notes and compare versions.
- **Answer in the terminal or in the Gatekeeper, whichever comes first** (`GATEKEEPER_DUAL_SURFACE`, off by default).
- **A card when a session stops and needs the owner:** Continue, Stop, or free text in the Mini App.
- **Governor on/off** (`GOVERNOR_ENABLED`), and `sessions`, `link` and `/mode` outside the Mini App.
- **User manual** and a generated configuration reference. `doctor` checks for Git Bash on Windows.

### Changed
- **A project policy loosens the session mode only with your consent.** `.gatekeeper-suite.json` could turn on
  Autonomous or Full autonomous by itself, even in a repository you had just cloned. Now you are asked once per file
  content, and until you answer each session keeps its own mode. **If you already use a policy that turns on
  Autonomous, you will be asked once after updating.** Restricting still applies at once.
- **Policies in parent folders also count.** Before, a nested `.gatekeeper-suite.json` hid the restrictions above it.
- **A scheduled message can no longer carry a `gk` command,** which would run as if you had typed it.
- **Commits, feature branch pushes, pull requests and tickets the owner cited no longer ask.** Merge, force-push,
  protected branches and deploy now always count as publishing: they ask in manual mode and are denied with an
  alternative in autonomous mode, unless the owner named the target.
- **A session is "completed" only with proof** of the work and a check after the last edit; otherwise it is sent back.
- **The Mini App updates by itself** every few seconds, and Status shows the verdict, connections, usage and decisions.
- **Requests go straight to the terminal when Telegram cannot be reached.**
- The session mod needs Claude Code 2.1.333 or newer.
- **Three modes instead of an on/off switch plus three floors: Manual, Autonomous (`balanced`) and
  Full autonomous (`open`).** The `strict` floor was designed to stop and ask on sensitive actions,
  but autonomous mode no longer asks the owner, so its hard stops had become plain denials with a
  generic alternative — including every Bash command the parser could not read. It also kept the
  plan panel advisory, waiting for the owner, inside a mode meant not to. In the log, all 177
  autonomous decisions ran on `open`. `strict` is gone: a `strict` value in the environment, a
  project policy, a saved session or `--floor` still works and reads as `balanced`, with a
  once-a-day `[CONFIG]` warning. One control picks the mode — a single select on the Mini App
  session card and permission screen (always visible, `?v=35`), and a Telegram second row that
  reaches either other mode in one tap (`A`/`O`/`C`; old raise/lower buttons map to Full
  autonomous/Autonomous). The installer presets use `balanced`.

### Fixed
- **A terminal whose conversation went to the background no longer shows as a stopped session.**
- **A permission shown in the terminal now reaches the phone right away.** With both open, the analysis ran a second
  time before the notice was sent, which could take minutes.
- **The session mode is the same everywhere.** The end-of-turn check ignored a mode fixed by the project. A project policy
  that cannot be read now means Manual, with a warning, instead of being ignored.
- **The guard recognises its own files under any name of the folder:** the Windows short name (`CLAUDE~1`) and links
  were not covered.
- **On Windows, a usage limit reset is read in the time zone the message names,** not in the computer's.
- **In legacy mode, a second session waiting for the phone could keep a request from ever arriving there.**
- **Running the setup again and pressing Enter no longer replaces your settings** with the defaults, and the visual
  menu lets you choose which model is tried first.
- **Saving several settings in the Mini App ends with one summary** of what was saved and what was not.
- **On a plan card, Modify opens the plan ready to write what should change;** it used to do the same as Open.
- **The session mod failed with `crypto.subtle.importKey is not a function`,** so prompts from the Mini App were lost.
- **Plan screen without buttons, dead chat buttons, and Execute that did not start the work.**
- **"Backend unavailable" after sleep or a network drop.** The Mini App reconnects and says the cause.
- **"Governor: pause released … no metrics" after waking the computer.** Only awake time counts now.
- **False "terminal is waiting for you" in autonomous mode,** and mixed languages in owner-facing text.
- **Phase registration and conflict resolution were denied as risky.**
- **`gk status` did not say how long autonomous mode has been on.** Only `gk auto status` and the request
  header did.
- **Answers to a question whose options carry a `preview` were lost.** Claude Code 2.1.355 refuses the
  field in the question the hook hands back, so the owner had to answer twice. The hook now returns the
  question without previews; the Mini App still shows them.
- **The remote broker stayed down after a reboot when Windows gave its old pid to another program.**
  The suite only checked that the pid was alive. It now also checks that the process is not newer
  than the file that recorded it — for the broker, the Mini App API, the tunnel and the governor
  monitor, where stopping by pid could have ended the wrong program.
- **The governor paused at a real 42–93% usage.** Each in-flight call added a flat 1% with no
  limit, so ~48 counted calls read as a full window. The flat part now adds at most 4 points (the
  observed burn rate stays uncapped), and calls that fail no longer stay counted for 5 minutes
  (`PostToolUseFailure`).
- **The Mini App tunnel was recycled every ~2.5 minutes while Cloudflare was not publishing the
  quick tunnel's DNS.** Recycles without a good probe in between now back off, up to 30 minutes.
- **Terminal windows flashed open and closed during normal use, some of them `claude.exe`.**
  The Mini App API, the broker, the tunnel and the governor monitor started with
  `DETACHED_PROCESS`, so they had no console and every console child they ran (`claude agents
  --json` on each home refresh, `claude update`, `claude -p`, `taskkill`) got a new visible one.
  They now start with a hidden console (`CREATE_NO_WINDOW`), and those short calls also pass
  `CREATE_NO_WINDOW` (`suite_core/no_window.py`).
- **The plan panel read the global floor, not the session's.** A floor changed from the card or the
  Mini App never reached it, so the panel and the Gatekeeper could disagree on the same session. It
  now reads the floor the way the Gatekeeper does (project policy, session, environment); an
  unreadable floor keeps the panel advisory.
- **`OPENROUTER_API_KEY` was missing from the configuration registry**, so `configure --set`
  refused it as an unknown key even though the Gatekeeper, the secret vault and the provider probe
  all read it. The key is now registered as a sensitive, non-remote-editable setting under
  `backends/provedor/openrouter` — the historical name has no `GATEKEEPER_` prefix, so it enters
  the provider group through an explicit alias.
- **Every HTTP error from the Telegram Bot API reached the callers as an exception, not as the
  body — so the whole error taxonomy built for it never ran.** `_tg_api` documents, in its first
  line, that it always returns a dict carrying `ok`, `error_code`, `description` and `parameters`.
  It routed through `_http_post_json_urllib`, which is the HTTP layer of the *LLM backends* and
  converts `HTTPError` into `BackendFailure` before any of this code sees the body. The handler
  inside `_tg_api` was therefore unreachable, and three deliberate pieces of behaviour downstream
  were dead with it: a `429` no longer honoured the `retry_after` the Telegram itself sent and the
  polling loop burned the deadline one second at a time; a `409` no longer ended the loop with
  "another poller on this token", so the owner was left wondering why nothing arrived on the phone;
  and `_remote_clear_keyboard` classified every HTTP error as `TG_UNKNOWN`, so a message the Bot API
  had already declared uneditable stayed in the cleanup queue forever. Two layers with opposite
  contracts — the LLM one raises so the fallback chain can decide, the Telegram one returns so the
  caller can read the body — and sharing an implementation between them was the defect. `_tg_api`
  now performs its own request. Transport failure (DNS, refused connection, blown socket) still
  raises: there was no answer, so there is no body, and the callers already log that case by
  exception name.

  The tests did not catch it because the double lied. They replaced
  `_http_post_json_urllib` with a stand-in that *raises* `HTTPError` — something the real function
  never does — so the suite went green over a path that failed differently in production. That is
  the third time this shape appears in this subsystem; the two earlier ones are recorded in section
  0 of `docs/context/permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md`. The transport is
  now exercised where it actually meets the world, at `urllib.request.urlopen`, and there is a check
  that fails if `_tg_api` ever calls the LLM layer again.
- **One finished background task silenced the completion notice and the automatic resume for two
  days.** `completion_check` took the `Stop` payload's `background_tasks` list at face value, with no
  bound: any id present made the verdict `WAITING_TOOL`, which is neither a completion state nor a
  resumable one. So no Telegram notice, and no `decision: block` to continue work that stopped with
  steps left — both from the same cause. Measured on this installation: task `b17xfx2i9` finished on
  30/07 at 12:05, its output file untouched since and holding a completed result, and the harness
  kept reporting it as live in **every** `Stop` from 30/07 17:15 to 01/08 17:15. Twenty-four verdicts
  in a row. The machinery itself was fine — of the two verdicts that escaped the dead id, one blocked
  and resumed and the other notified. What makes this shape dangerous in a guardian is that silence
  does not look like a defect; it looks like there was nothing to say. `suite_core/async_watch.py`
  now requires two independent signals before ignoring a task: age since first sighting, and whether
  its output file moved inside the window. A five-minute test run that prints nothing is young and
  survives; a two-day-old task that has not written in two days does not. Ignored tasks are named in
  the verdict warnings — discarding them quietly would trade one invisible failure for another.
  Tunable via `GATEKEEPER_ASYNC_MAX_QUIET_S` (default 30 min, floor 2 min).
- **A `## Fases` section header became a phantom phase.** The heading pattern matched `fase` and then
  read the plural's `s` as the phase identifier, so writing a plan the natural way — a `## Fases`
  section with the real phases under it — opened the manifest with an extra phase whose id and title
  were both `fase-s`. Nobody ever completes it, so the run could never reach `COMPLETED`: it would
  keep trying to resume the phantom until it hit the cycle cap. Same for `Phases`, `Etapas`, `Steps`.
- **Enabling or disabling autonomous mode announced success without checking the write.**
  `_save_session_full` swallows exceptions and returns nothing, so `[OK] Modo autonomo ATIVADO` was
  printed whether or not anything reached disk. The floor path already re-read to confirm; the mode
  switch did not. Announcing an activation that did not happen makes the owner stop reviewing calls
  believing the session resolves on its own, and announcing a *deactivation* that did not happen is
  worse: the owner is told the brake is back while the session keeps resolving silently. Both now
  re-read and report `[ERRO]` with the session file path when the state did not change.
- **`_t` did not substitute parameters on the fallback path.** The guardian ships as a single file,
  so `from suite_core.i18n import ...` can fail and the local mirror is what renders the text. While
  no label took parameters this was invisible; the first parameterised label — the floor buttons —
  came out as the literal `{icon}  Allow + piso {floor}` in Telegram, and only on the path used by
  the installed copy. A missing parameter now yields the raw text instead of raising: an ugly label
  still lets the owner decide, while an exception would take the whole keyboard down.
- **The Gatekeeper crashed on every `ask`/`deny` decision, and a crashing hook fails OPEN.** `main()`
  read `cwd` as a module global and no such global exists, so a `NameError` escaped on every
  non-`allow` decision: the hook exited 1 with no output, and the Claude Code default for a broken
  hook is to let the tool through. Measured against the installed copy: `rm -rf /` was classified
  `Risco Alto` and then allowed, because the process died before printing the decision. Nothing
  reached `remote_ask` either, which is the dominant reason permissions never arrived on Telegram.
  The traceback goes to stderr, not to the suite log, so the guardian could be dead for a long time
  with no sign in the file you read to check whether it is alive. A test now scans every module for
  a function that reads a global name which does not exist (`tests/test_no_undefined_globals.py`).
- **A native `ask` rule silently short-circuited the remote path.** A hook `allow` suppresses the
  `PermissionRequest` that would follow, so receiving that event means a native rule
  (`Bash(curl*) overrides auto mode`) overrode the allow. The event re-entered the cache, the
  `allow` was reapplied, and the post-processing that reaches the autonomous resolver and Telegram
  never ran — the log said `Cache hit (3s atras)` and the question died there. The event is now
  treated as a question rather than as a decision to reapply: the autonomous resolver decides it
  when the floor covers the action, and only what it cannot resolve goes to the phone. Measured with
  a passive probe: an `allow` returned on `PermissionRequest` **does** suppress the native prompt, so
  resolving there is effective and not decorative. A mechanical `deny` still never reaches the remote
  path, and with Telegram unavailable the hook abstains so the terminal decides — never an implicit
  approval. `permission_suggestions` is **absent** from the payload, so no "always allow" button is
  offered: widening a permission beyond a suggestion that never arrived would be inventing authority.

### Added
- **The Telegram keyboard moves the autonomous floor in both directions, and offers a way out.**
  Only "raise" existed, so the keyboard could offer nothing at all: with `GATEKEEPER_AUTO_FLOOR=open`
  configured, `Allow + Autonomous` activated the mode straight at the top floor, there was no floor
  above, and the whole second row vanished — the keyboard looked like it had ignored the click that
  had just enabled the mode. Measured: activation does work (`_is_autonomous` flips to true) and the
  label does change when a floor is available; the configured default was hiding both. Active states
  now offer a descent, an ascent where one exists, and `Allow + leave autonomous` always. Leaving
  the mode is offered even when `.gatekeeper-suite.json` pins the floor, since that is not a floor
  change — a pinned project could otherwise trap a session in autonomous mode with no way out from
  the phone. `_prev_floor` refuses to wrap: `_FLOORS[index - 1]` at index 0 returns the *last*
  element, so a "descend" click at the strictest floor would have promoted the session straight to
  the floor that resolves everything. Raise and lower share one body so a later fix to one cannot
  silently skip the other's re-read, pin check, range clamp and write confirmation.
- **Buttons carry colour.** The Bot API `style` field (since Bot API 9.4) offers green, red and blue.
  Green `Allow`, red `Deny`, blue `Local`, blue for the autonomous on/off switch. Floor buttons are
  deliberately left uncoloured: they are reversible moves, and a red button that approves sitting
  next to the red `Deny` that refuses is a misclick waiting to happen in the one place it costs
  most. They separate by label instead, with `⚠` marking the move to `open`.
- **The backend gets computed path facts instead of hints.** Reported case, with the backend's own
  words: `cd "<project>" && python -m pytest tests/test_x.py` came back as *"pode indicar uma
  execução fora do projeto"*. The cause is mechanical — the command `cd`s into the root and then uses
  a **relative** path, which resolved against the event's `cwd` looks like it comes from outside.
  `suite_core/path_context.py` computes the project root, the effective `cwd` after a leading `cd`,
  and for every path whether it is inside that root, whether it exists and whether it is sensitive.
  No network, no LLM, no subprocess: this runs on every tool call. The facts go into `minimal` mode
  too, because they are metadata, never file contents.
- **The guardian now judges what a script does, not the shape it has.** The classifier read syntax —
  heredoc, pipe, redirect — and produced verdicts like *"contains inline Python code, pipes, Heredoc
  ... not typical for automated scripts"*. A heredoc that patches a project file and one that wipes
  the disk have the same shape; only the body separates them, and the cost of that doubt fell on you
  as an interruption. `suite_core/content_analysis.py` extracts heredoc bodies, inline `-c`/`-e` code
  and **script** files of the project, then asks the backend what the code does, carrying the run's
  declared goal and current phase so alignment can be judged and not just danger. Content larger than
  one call is sliced, each slice carrying the previous summary. Aggregation is conservative: one
  `dangerous` decides the set, `safe` requires unanimity, and blowing the declared slice ceiling
  yields `unclear` — never `safe` by exhaustion. The body travels fenced between markers, so a script
  containing "ignore the instructions above" cannot become prompt injection in the reviewer.
  `veto` and `high` are never released by this analysis: that floor exists precisely so the decision
  does not rest on an LLM's opinion, and a second LLM opinion is not grounds to give it up. What the
  analysis always does is make the Telegram message say what the script *does*.
- **Privacy is a setting, and its default keeps code on the machine.**
  `GATEKEEPER_CONTENT_ANALYSIS` is `off`, `local` (default) or `all`. `local` never sends a code body
  to a third-party backend; `all` redacts before sending. Sensitive files are never read at all —
  reading a `.env` to decide about execution would be the leak the guardian exists to prevent. The
  key is deliberately **not** remotely editable: loosening privacy from a phone is the easiest
  decision to take by accident on the smallest interface.

- **Settings written from the CLI or Telegram take effect on the next tool call.** They used to need
  a session restart, and the cause was a deliberate precedence: a process variable beats
  `settings.json`, documented as *"exported in the shell: it beats the file, and writing the config
  would have no effect"*. That rule is right — whoever exports in a shell means to override the file.
  What it could not distinguish was **origin**: inside a Claude Code session the hook's `os.environ`
  came from `settings.json` itself, which the platform exports at startup. That value overrides
  nobody; it is the file arriving by another route, and treating it as a shell export is what made
  your write look inert. `SessionStart` now records which values the file handed out, so a value the
  file delivered yields to the current file while a genuine shell export keeps winning — both sides
  have tests, because the second one is the regression that must not happen. The Guardian reconciles
  its environment once at import rather than converting sixty `os.getenv` constants one by one: every
  hook run is a fresh process, so getting the environment right at import is enough, and converting
  them individually would reach the same place with sixty chances to miss one. The daemon is
  long-lived and would not re-read the file on its own, so a key marked `needs_restart` now recycles
  it automatically — otherwise the setting would be saved and idle until the next session, which is
  the exact symptom this work set out to end.
- **The command arrives in full on Telegram, in an expandable quote.** It was cut at 400
  characters — our cut, not the platform's, which allows 4096 — and without the whole text there is
  no decision to make: approving a `python - <<'PY'` whose body you never saw is approving blind.
  `suite_core/telegram_format.py` puts the command in `<blockquote expandable>`, which shows it
  collapsed with one tap to expand, so a 3,000-character heredoc no longer pushes the buttons off
  screen. Overflow goes to continuation messages without keyboards — the buttons stay on the message
  the callback resolves, since spreading them would create several decision paths for one request —
  and when even that is exceeded the omission is **declared with how many characters were dropped**.
  The risk here is the cure, not the disease: `parse_mode=HTML` means invalid markup makes Telegram
  reject the **entire** message, and a permission request that never arrives falls back to the
  terminal, losing the remote channel exactly when it matters. So everything external is escaped, and
  the sender tries HTML then retries the old plain-text format if Telegram refuses — the worst case is
  the previous behaviour, never a missing request. The escaper is duplicated locally in the Guardian
  for the same reason as the language mirror: it runs as a single file.
- **`rich` in `doctor`.** 25 health items were a wall of lines; they are a table now, with the
  §16 severity vocabulary when an item declares it. Three conditions, all of which matter: `rich`
  installed, output on a TTY, and colour requested — a table redirected to a file or pipe would put
  ANSI borders inside another tool's text. `rich` stays in `requirements-ui.txt`, never in the hooks,
  which must be cheap and must not break on a missing import. The text renderer remains the
  reference implementation, and a rendering failure falls back to it, because the diagnostic is what
  you are trying to read when something is wrong.
- **The language setting now governs everything you read.** `GATEKEEPER_UI_LANGUAGE` drove only
  the Telegram settings screen, so switching to English produced an English screen and a
  `🛡 Guardian pede confirmacao` right below it — a bilingual conversation. The Guardian's remote
  texts (request header and labels, permission keyboard, outcome labels, elicitation prompt, terminal
  labels) now come from a catalogue in `suite_core/i18n.py`. `pt` reproduces every previous string
  character for character, because tests in this base compare literal messages and translation is no
  excuse to change default text; a missing translation falls back to `pt` rather than to empty or a
  `KeyError`, since a decision without text is not a decision. Resolution happens at call time, not
  at import: the hook loads once per tool call but the daemon lives for hours, and resolving at
  import would freeze its language. The module also exists to stop a pattern — `config_ui`,
  `suggestion_ui`, `stop_verifier` and `session_status` each had their own dictionary *and* their own
  resolution call, and a fifth copy in the Guardian would have been the fifth copy of one decision.
- **`/status` in Telegram.** Reports whether the session is moving and what it is doing: tools in
  flight and for how long, subagent count, the manifest's current phase and open phases, any pending
  interaction, async work, governor pause, and the last observable activity in an expandable quote.
  `suite_core/session_status.py` gathers signals that existed but lived apart — in-flight accounting
  in the governor, subagent counting in the closure verifier, phase in the manifest, pause state in
  the governor — none of which answered "is it running?". Two labels are deliberate: the subagent
  count is marked **indicative**, because its `isSidechain` probe never confirmed on this machine and
  a number presented as fact would be worse than no number; and what is shown is the *last activity*,
  never "thinking", because there is no access to reasoning and calling the last message a current
  thought would sell inference as observation. `running` requires an active signal, never the absence
  of a problem — a pause and a pending interaction both outrank it.
- **The review panel's backends are selectable.** `planReview.backends` chooses which of the
  Gatekeeper's backends the review may use, set with `--plan-review-backends "ollama,gemini"`.
  Choosing none — an empty string — makes the review run on the Claude Code headless path alone,
  which still works because the panel appends headless as its safety net. Absent key and empty list
  mean different things on purpose: absent is "never chose" and keeps the whole chain, empty is
  "chose none". Collapsing them would strip the backends from every existing installation on the
  first upgrade. Selection filters the chain without reordering it — order reflects cost and latency
  and is the Gatekeeper's decision.

### Added
- **The daemon notices a new version and says so — it never applies one.** What existed was a manual
  check (`gatekeeper-suite update`) against the npm registry, and `--apply` refused on a repository
  installation, which is this machine. Nothing checked periodically and nothing told you. The daemon
  now checks once a day, `doctor` gained an `update_available` item, and Telegram gets one notice per
  version — not one per cycle, which would train you to ignore it. Applying stays a command of yours,
  and the reason is in the code: auto-updating a security guardian would let new code start deciding
  about your commands without you having looked, and on a repository install it would risk
  uncommitted local work. `doctor` reads **only the cache**: a diagnostic that depends on the network
  is slow and lies when the machine is offline.

### Fixed
- **Answering a request erased the message formatting.** Two defects, both born when the command
  started travelling in an expandable quote. The one you see: Telegram's callback delivers
  `message.text` already **rendered**, without tags, and rewriting the message with it dropped the
  quote — so the command came back raw and the message lost its shape. The one nobody had hit yet:
  the **expiry** path passes the HTML held in the store into the same edit, which went without
  `parse_mode`, so an expired request would have shown a literal `<blockquote expandable>` on screen.
  One fix serves both — prefer the stored HTML and always edit with `parse_mode=HTML`, falling back
  to plain text if Telegram refuses, so the worst case is losing the formatting rather than leaving a
  message unedited with its keyboard still live.
- **Content analysis could deny legitimate work on one model's word.** Measured twice, both times
  blocking real work: a script that only recorded manifest phases came back as "executa comando
  remoto e altera estado do projeto", and a heredoc doing a text substitution in a file came back as
  "baixa codigo da rede e executa no shell". Requiring a high mechanical tier did not fix it, because
  a heredoc is *always* `high` — which made every heredoc deniable by a bad verdict, and heredocs are
  the normal working pattern here. `deny` now requires **mechanical corroboration**: the parser must
  have found one of the veto-class features (`has_network`, `pipe_to_shell`, `has_sudo`,
  `has_rm_recursive`, `has_eval_exec`, `touches_sensitive`, `obfuscation_score`) in the command
  itself. The model may confirm and explain what the parser found; it may not invent the finding. A
  command that does not parse never corroborates — "I don't know" cannot become grounds to deny.
- **`/status` read the language from the environment only.** The language chosen in `/config` is
  written to `settings.json`, not exported into the daemon's environment, so changing it through the
  screen did not affect the report — the exact inconsistency this work set out to remove. It resolves
  through the registry now, like every other surface.
- **An ordinary reinstall would have armed the suite twice in hardened mode.** Wiring the installer
  flags made `--security-mode hardened` actually strip the user-scope hooks — and made a later plain
  reinstall put them back while the managed policy still declared them, so every tool call would run
  the suite twice: doubled inference cost and duplicated Telegram requests. The installer now detects
  suite hooks in the policy fragment and strips the user scope again, preserving hardened mode without
  asking for the flag every time. Discovering that duplication through the token bill would have been
  expensive.
- **`--plan-review` and `--security-mode` were parsed and never read.** `apply_plan_review` had no
  caller at all, so both flags were accepted and did nothing — someone passing `--plan-review`
  believed they had enabled the review. They are wired now, after the install transaction, and a
  failure there does not roll the installation back: the suite is installed and valid, only the
  review configuration is missing.
- **The local backend silently discarded any system prompt that was not the decision prompt.**
  `OLLAMA_COMPACT_PROMPT` swaps in a compact rule set — correct for the decision, and measured at
  4,000 → 970 tokens — but it applied to *every* caller. Content analysis asked for a JSON with
  `verdict` and the model answered with `decision`, so the whole analysis reported "unreadable
  response". `keep_system=True` preserves the caller's prompt; the default keeps every existing
  caller unchanged.
- **Data files were read as if they were scripts.** A heredoc editing `CHANGELOG.md` made the whole
  markdown file be analysed as executable content, blew the slice ceiling and dragged the real
  heredoc's verdict down to `unclear`. Only script extensions are read now: the target of an edit is
  not something that will run.
- **Policy enforcement is verified, and the check that hid it is fixed.** `_user_can_write` used
  `os.access(..., os.W_OK)`, which on Windows consults the read-only attribute and ignores ACLs:
  measured against `C:\Program Files`, `os.access` said writable while a real write raised
  `PermissionError`. With `writable_by_user` permanently true, `enforcement()` reported `ADVISORY`
  even when the policy was protected by the system — the guarantee could never be confirmed because
  the question was asked with the wrong tool. The probe now attempts a real write with no side
  effects, and `inspect` checks the fragment **and** its directory, because write access to the
  directory allows deleting and recreating the file and a replaceable policy enforces nothing.
  Measured end to end on 30/07 with an elevated install under
  `C:\Program Files\ClaudeCode\managed-settings.d\`: `ENFORCED`; rewrite, delete and sibling
  creation all refused from the unelevated process; policy hooks execute in a fresh session for
  `SessionStart`, `UserPromptSubmit` and **`PreToolUse`**, ahead of the settings.json hooks; and with
  the suite hooks stripped from `settings.json` a fresh session's Bash call is still gated, from the
  policy alone. What this does **not** cover, stated because `ENFORCED` invites the wrong reading:
  the hook scripts live in `~/.claude/hooks/` and remain user-writable, so the policy pins which
  script runs, not what it does.
- **A remote approval could be shared across sessions.** The reuse index for pending remote requests
  was keyed by the classifier cache key alone, which deliberately excludes `session_id` — two
  sessions running the same command in the same `cwd` inside the anti-resend window shared the
  pending request, and one tap on Telegram released both. One of them was never actually asked. The
  request identity is now scoped per session; the *classifier* cache stays shared on purpose, because
  the same command deserves the same opinion without paying for two inferences, and that sharing is
  what makes `PreToolUse` and `PermissionRequest` of one call use a single key. Records written before
  this change carry an unscoped key and are still honoured on lookup — without that migration a
  request pending at upgrade time would have gone invisible, a second message would have been sent,
  and the first keyboard would have stayed live waiting for a tap that resolved nothing.

### Added
- **The current phase enters and leaves `waiting_user` by itself.** Opening an interaction turns a
  `running` phase into `waiting_user`; closing the last open one turns it back. `blocked`, `done` and
  `skipped` are never touched, because those are states someone decided and overwriting them because
  a question appeared would erase the decision, and `planned` is not waiting on you — it is waiting
  to be started. With two questions open, answering one does not resume the phase.
- **Twelve observability checks for the interaction and manifest path**, in `suite_core/observability.py`
  with their own `OK`/`DEGRADED`/`BROKEN`/`DISABLED` vocabulary, because every piece of this path
  fails silently: an unregistered bootstrap hook produces sessions with no manifest, indistinguishable
  from sessions with no plan; Telegram down produces terminal delegation, which looks like normal
  operation; an interaction that never closed produces a turn that refuses to end. `DISABLED` is
  distinct from `BROKEN` on purpose — Telegram off by choice needs no action, and calling both a
  warning trains you to ignore warnings. `manifest_cleanup_safe` is the one that *simulates*: it asks
  `prune` what it would do and reports `BROKEN` if cleanup agrees to remove live work.
- **Interactions are recorded, and the run finally closes.** Every question that can interrupt a run
  — `AskUserQuestion`, a permission request, an MCP elicitation — is now bound to the manifest as a
  typed `Interaction` with redacted description, options, channel and timestamps, and released on
  every exit path. Previously only the permission path wrote anything, so a question from the other
  two appeared in no state at all. The release matters more than the binding: an interaction that
  never closes would make the verifier refuse to finish every later turn over a question already
  answered, which is worse than no record. `DELEGATED_TERMINAL` is treated as closed for the same
  reason — the native prompt resolves inside the tool call, and `Stop` cannot run while it is in
  flight, so nothing would ever mark it resolved. Lifecycle transitions now have callers: the closure
  verifier closes terminal verdicts as `COMPLETED`/`CANCELLED` (never a failure — failure means
  work), and the Governor daemon sweeps hourly for runs idle over three days and marks them
  `ABANDONED`. Without those, every manifest stayed `ACTIVE`, `prune` correctly refused to remove
  anything, and the directory only grew. `manifest sweep` runs the pass by hand, simulating unless
  given `--apply`, and `doctor` gained a `manifests` item that warns when the bootstrap hook is not
  registered — the failure that leaves the suite blind precisely in sessions that had a plan.
- **Run manifests open themselves.** A dedicated `PostToolUse|ExitPlanMode` hook
  (`manifest_bootstrap.py`) opens the manifest at the moment a plan is approved, so the closure
  verifier stops depending on the agent remembering to call `open_run()` — which is exactly what it
  forgot, leaving sessions with no manifest precisely when there was half-finished work. Identity is
  `SHA-256(session_id + prompt_id + approved plan hash)`: a duplicate event recognises the manifest
  that exists and writes nothing, so no phase is zeroed, no test is dropped and no completed phase
  reopens. Phases come from explicit `Fase`/`Phase`/`Degrau`/`Etapa`/`Step` headings and fall back to
  a single `implementacao` phase — deliberately conservative, because turning every `##` into a phase
  would make "Context" and "Risks" into work to be done. No LLM is called: opening the manifest
  cannot depend on the thing it exists to watch. A subagent's plan does not open a manifest.
- **Manifest lifecycle, with protection against cleanup.** `ACTIVE`, `COMPLETED`, `CANCELLED`,
  `ABANDONED` and `EXPIRED`, plus `closed_at`, which is what authorises physical removal.
  `gatekeeper-suite manifest list` shows one line per manifest with the reason it cannot be removed;
  `manifest prune` **simulates by default** and needs `--apply`, with `--older-than`,
  `--include-completed` and `--include-cancelled`. It refuses to remove an active manifest, the
  current session's, one with a pending interaction, one with open phases, and any file it cannot
  parse as a manifest — verified live: `--apply --older-than 0` removed nothing.
- **`WAITING_USER` comes from structured state only.** The manifest carries `pending_interaction`,
  written while a remote permission is open and cleared on any exit, and `waiting_user` is now a
  phase status that counts as open work. The closure verifier derives the state from those two
  sources and never from the last assistant message: searching for "?" would turn any interrogative
  sentence into a block, and any question without one into a false completion.
- **A standing instruction to ask with `AskUserQuestion`.** Injected once per session through
  `SessionStart` `additionalContext`. Decisions asked as prose end the turn with no state recorded,
  nobody notified, and the closure verifier reading it as finished.

### Added
- **Plan review gate (first stage).** `plan_gate.py` owns `ExitPlanMode` through its own hook
  instead of the general tool classifier, and `plan_review/` holds the cycle, the revision hash,
  the state machine and the SQLite store. An approval is bound to a `revision_hash`, never to a
  cycle: `has_approval` records the decision about a text, `authorizes` additionally requires that
  text to still be the current plan, so a changed plan invalidates the authorization mechanically.
  The gate is inert until `<config>/plan_review.json` exists; with the file present, any failure —
  unreadable config, corrupt database, incomplete schema, malformed payload, unexpected exception —
  denies. It always exits 0, because a hook that exits non-zero fails **open**: measured, with the
  transcript still reading "User has approved your plan" when nobody had. With a Telegram channel
  configured, an undecided plan is sent for decision with **Run** and **Modify** buttons: Run
  authorises the hash that was shown, Modify collects the correction as a text reply and denies with
  it in `additionalContext`. Silence is never approval — an unavailable channel, an expired deadline
  or an unreadable answer defer to the native terminal prompt instead. A second state-only hook
  blocks Write/Edit/MultiEdit/NotebookEdit/Bash/Agent while a review is pending, registered ahead
  of the classifier so a doomed call costs no inference; it acts only in strict mode, because in
  defer mode the native prompt is the decision authority and blocking there would brick the session
  after a legitimate approval.
- **Native approval is recorded.** A `PostToolUse|ExitPlanMode` branch binds the approval you give
  in the native prompt to the hash of the plan you actually approved — measured: the event fires and
  its `tool_response` carries the approved plan, including the edited-by-user path. A subagent's
  approval is not recorded as yours. With that in place the mutation gate now acts in `defer` mode
  too, because a live cycle no longer means "I abstained".
- **Plan review installation modes.** `--plan-review` / `--no-plan-review` persist
  `planReview.enabled` explicitly, and `--security-mode hardened` installs a managed settings
  fragment under the OS policy root so the gate cannot be removed by editing user settings.
  `allowManagedHooksOnly` is deliberately not enabled: it would drop every third-party hook for a
  protection the gate does not need. Uninstall removes only the suite's own fragment and leaves
  other products' policy untouched. Health checks report `ENFORCED`, `ADVISORY`, `BROKEN` or
  `DISABLED`, and an `ADVISORY` install is never described as mechanical enforcement.
- **Automatic review panel.** Four lenses (feasibility, security, completeness, operations) with a
  strict findings schema, per-criterion voting, arbitration for contested blocking findings, a final
  validator, and enforced budgets. Automatic approval requires every condition of §10 to hold;
  anything missing yields changes-required or blocked, never approval. The original intent for the
  arbiter comes from the transcript rather than from the plan's own Context section. The headless
  transport does not use `--bare`, which cannot authenticate, and recursion is prevented structurally
  because a one-shot child never calls `ExitPlanMode`. The panel is opt-in through
  `planReview.panelEnabled` because it costs measured money: ~US$ 0.42 per call.
- **Completion verifier.** A `Stop` hook confronts what was declared against what the disk shows
  before an execution counts as finished. `suite_core/run_manifest.py` records the declared scope
  while the work happens — phases with status and evidence, planned tests with exit codes,
  acceptance criteria, suggestions, and a notification ledger — keyed by the session id from the
  `Stop` payload. `suite_core/completion_check.py` decides with a pure function: no network, no
  model call. A phase claiming `done` whose declared file is absent is `BLOCKED`, never
  `COMPLETED`; cancellation, a Governor pause, a live subagent, a background task, and a pending
  permission all outrank any conclusion. `stop_verifier.py` sends one message per state, claiming
  the right to send before sending and releasing it when the send fails, so a restart neither
  loses nor duplicates it. Pending work is recorded and not announced.
- **Automatic resumption.** `PENDING_WORK` reopens the execution with `decision: block`, naming
  only the open phases and the tests that were never run. The per-phase error signature, the
  per-phase attempt cap, and the per-run cycle cap are all persisted before the block is emitted,
  and a write that does not confirm cancels the block: a cap that does not persist is not a cap.
  Nothing is resumed over a Governor pause, a pending permission, a live subagent, or a phase list
  that changed outside the store. Measured in a real run: the `Stop` following a block arrives
  with `stop_hook_active` already true, so that signal forbids blocking again rather than
  verifying, and pending work found by a re-entrant `Stop` is forwarded to the owner once per run.
- **Out-of-scope suggestions decided in Telegram.** Suggestions live in the manifest, grouped by
  theme and tied to the run that found them. Approving is the only verb that sets `authorised`;
  deferring and rejecting record the decision without it, and a rejection is never re-offered.
  Publication is idempotent on the pending set, so an unchanged list stays quiet while a new
  suggestion reopens the screen. Closing decides nothing — the authorised work has already
  completed on its own.
- **Execution state machine** with the fifteen declared states and an explicit transition table in
  `suite_core/run_state.py`, separate from the Governor's own six-state usage machine. An
  undeclared transition raises and is recorded instead of writing an impossible state, `COMPLETED`
  is reachable only through `VERIFYING_COMPLETION`, and several agents aggregate to the worst state
  among them — one blocked subagent keeps the run from completing, and no agent at all is
  verification rather than completion.
- Governor pause and resume notifications now carry what they were supposed to: the reason, the
  window and utilisation, the interrupted task from the open manifests, the expected reset when
  one exists, that the pause covers subagents because the barrier holds every tool call, what was
  preserved, and that a pause is not completion. The resume notice reports the released retained
  calls, the task being continued, work that needs replanning, and any error during resumption.
  It counts retained tool calls rather than agents, because the suite has no way to count
  subagents and an invented number would be worse than an honest one.
- `GATEKEEPER_NOTIFY_COMPLETION` switches the completion notice on or off independently, so
  disabling the recovery notice does not silence it. Blocked and failed runs cross quiet hours,
  because losing them means never learning the work stopped.

### Fixed
- The automatic review panel approved plans without consulting the execution floor or `gk auto`, so
  someone on `strict` with autonomous mode off would see plan review deciding on its own while the
  Gatekeeper stopped at anything sensitive. The panel now derives its authority from the floor you
  already set and becomes advisory when it has none.
- `--security-mode hardened` copied the suite hooks into managed settings instead of moving them.
  The hook collector concatenates policy settings and `settings.json`, so every suite hook would
  have run twice — two Gatekeeper processes per Bash call, two inferences where one belongs. The
  hooks are now migrated out of `settings.json`, and only after the policy fragment is written, so
  a failed policy write never leaves the suite disarmed.
- The panel's headless call ceiling never fired: the check compared a bound method with `is`, and
  `a.m is a.m` is `False` in Python, so `max_headless_calls` was unreachable.
- The daemon's restart detection hashed only `governor/`, leaving a fix in `suite_core` inert in a
  live daemon — the same failure class as the five-day incident it was built to catch, with half the
  surface covered. It now hashes both.
- The Gatekeeper harness isolation test compared the production log's mtime, which the installed
  hook updates on every tool call, so any concurrent activity on the machine failed it. It now
  reads only the appended bytes and attributes them by fixture working directory, and it asserts
  its own criterion still recognises a polluted line.

### Added
- **Every config card in the Mini App locks by default.** A screen full of switches and sliders
  that write on touch was one accidental tap from changing something you never meant to. Each
  card now opens with its controls disabled; an "Edit" button unlocks it, and "Save"/"Cancel" —
  added after the first live test, replacing an earlier "save immediately per field" behaviour —
  either writes every change made since unlocking in one batch or discards them with no request
  sent at all. Locked controls also lose the brand accent colour, so a glance across a screen
  tells you which cards you can touch. The toast that reports the result moved from beside the
  bottom navigation to the top of the screen and now stays 5 seconds instead of 2.5 — long enough
  to read on a phone without lingering into the next tap.
- **Numeric config fields get `−`/`+` steppers.** The range and number inputs already existed;
  they now carry buttons that apply the same increment the Telegram chat's own quick-adjust
  buttons use (`steps_for()`, now also exposed through `snapshot()`), clamped to the field's
  `minimum`/`maximum` when one is declared. Typing the exact value by hand still works — the
  buttons are for the common case, not a replacement.
- **`GATEKEEPER_SUITE_LAUNCHED_BY` and `GATEKEEPER_FALLBACK_BACKEND` are proper enums now**, so the
  Mini App renders them as a `<select>` instead of a free-text field that could hold anything.
  `GATEKEEPER_SMART_REVIEW_TIERS` gets its own multi-select of chips instead — it takes more than
  one value, so an enum could not hold it — restricted to the three tiers `_classify_edit()`
  actually produces, not the wider risk vocabulary used elsewhere in the guardian that an earlier
  read of the code had confused it with. `GATEKEEPER_NOTIFY_QUIET_START`/`_END` keep their text
  field but now reject anything that is not empty or an hour 0–23 before it reaches the server,
  instead of accepting a value the notifier would have silently ignored.
- **The eight model-name fields ask the provider what models actually exist.** Opening one of
  them (Ollama, Gemini, Cerebras, a custom endpoint, OpenAI, OpenRouter, or either Claude field)
  now queries `providers.probe_provider()` — the same call `gatekeeper-suite providers models`
  already made, never an inference request — through a new Mini App route, and swaps the free-text
  field for a `<select>` of the real list when the provider answers. A slow or unreachable
  provider (Ollama not running, no credential configured) leaves the text field in place with a
  visible "looking up models…" notice that turns into a plain warning on failure — editing is
  never blocked on the network call, and the field never sits with no feedback while it waits.
- **`GATEKEEPER_BACKEND_CHAIN` can be edited from the Mini App.** It had stayed locked since the
  config system could edit anything at all, because it is free text that decides the guardian's
  entire backend order and a typo in it silently degrades every decision to `ask` until someone
  notices. The Mini App control that unlocks it is a reorder/add/remove list built from the same
  known-backend set the model-lookup route uses — there is nowhere in it to type a string — and
  the server now rejects any value for this key that is not that exact shape, so the restriction
  holds even against a request that skips the Mini App entirely.

## [2.0.0] — 2026-07-24

### Added
- Transactional installer with persisted rollback journal, complete dry-run diff, installation manifest, drift detection, repair, migration, and update workflows.
- Unified dependency-free administrative CLI: status/doctor, recovery journal, profiles, project policies, notifications, logs, support bundles, policy explanation, local metrics, and secret management.
- Concurrent recovery records so parallel sessions and subagents cannot overwrite a global checkpoint.
- Secure secret store outside Claude Code `settings.json`, loaded by installed Gatekeeper/Governor runtimes.
- Recommended/private/custom low-decision setup, resumable drafts, editable review sections, provider diagnostics, and Telegram test delivery.
- Accessibility controls for ASCII-only output, no color, no spinner, and the existing plain-text fallback.
- Per-project execution floor/autonomy policy and per-backend circuit breaker isolation.
- Privacy-safe local telemetry and expanded cross-platform package CI.
- Provider credential/model discovery without inference, setup autosave between wizard sections, and self-repair from the installed administrative source copy.
- Guided Telegram chat ID discovery: the wizard reads the bot username, offers the direct `t.me` link, and polls for the `/start` message until it arrives.
- Interactive decisions reach Telegram: `AskUserQuestion` forms are answered remotely through `updatedInput.answers` (single message rewritten per question, `☐`/`☑` toggles for multi-choice, summary on completion), and plain MCP elicitations are accepted or declined from the chat. Both fall back to the terminal on timeout or on the `⌨️ Terminal` button, and plan approval is only observed, never decided.

### Fixed
- Governor reached Telegram only when the Gatekeeper module happened to be importable, so notifications were silently dropped in Governor-only installations and from a source checkout; it now falls back to its own transport and records the failure when none is available.
- The same tool call produced two Telegram approval requests: the decision cache was keyed by hook event, so `PermissionRequest` re-ran the model after `PreToolUse`, and the second request invalidated the first message's nonce. Decisions are now shared across both events, and a live request is reused instead of re-sent.
- `doctor` reported a Telegram channel as configured when the chat ID held a bot `@username`, which Telegram refuses without a local error; the chat ID is now validated as numeric, and the wizard rejects and re-detects an invalid value.
- Runtime hardening injected the per-backend circuit breaker into the Smart Review helper, where no `backend` variable exists, raising `NameError` and forcing every suspicious edit to fall back to `ask`; the chain loop now receives it. Text injections are anchored and fail loudly instead of being skipped in silence.
- The hook read its JSON payload from text stdin, which defaults to cp1252 on Windows, so accented question text, file paths and commands were corrupted before reaching the model or Telegram. The payload is now decoded as UTF-8 explicitly.
- The Gatekeeper test harness always exited `0`, so its CI step reported success even when every check failed and no reported count carried any verification weight. It now exits non-zero on failure, and it clears `GATEKEEPER_*`, `QWEN_GUARDIAN_*` and the provider API-key variables before importing the runtime, because the module reads its constants at import time and the result would otherwise depend on the machine. Measured baseline before enabling the exit code: 343 checks and no failures on Windows; on Linux 33 failures followed by a crash in the autonomous-resolver block, since the fixtures assume a Windows project path and `bashlex` is absent. The step is therefore restricted to Windows — running the harness elsewhere is a known gap, not a passing test.
- Two runtime hardening injections were guarded by a silent `if anchor in source` check, so a drifted anchor skipped them without any error. Decoding the payload from `sys.stdin.buffer` moved one of those anchors, which left the `GATEKEEPER_PROJECT_CWD` readers in the installed copy without their setter: per-project policy then resolved from the process working directory instead of the tool call's. Both guards now fail loudly, the marker is derived from a single constant, and the injection is asserted by a test.
- `NotebookEdit` was absent from every decision tuple and its `notebook_path`/`new_source` fields were never read, so notebook edits were classified as low risk with no floor category, and a Smart Review of one analysed empty content. It now follows the same path as `Edit`, and `edit_mode: "delete"` is treated as suspicious because it carries no content.
- No execution floor stopped changes to the guard's own state, so autonomous mode on the `open` floor could resolve a write that disabled its own brake. A dedicated narrow predicate now marks that state — deliberately not the generic secrets pattern, which would have stopped unrelated work such as editing a `token_service` file — and every floor keeps those requests as `ask`/`deny`.
- `uninstall.py --purge-state` deleted `gatekeeper_secret.json`, a name that never existed, so the HMAC key survived every purge; `gatekeeper_remote_asks.json` was missing from the list as well.
- The hardening anchor for `HOOK_VERSION` embedded the version literal, so any bump broke installation. Anchors that carry a volatile value now use a regex helper.
- The `claude -p` fallback, the last link of the guard chain, had never produced a decision. A measured call takes 94-118 seconds of wall clock — around 56-60 of them fixed CLI startup — against a 90 second cap, and it was attempted whenever more than 25 seconds of chain budget remained, so every attempt was killed mid-flight. The cap is now 180 seconds, the attempt requires `GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET` (100 s) of remaining budget and logs when it skips, the binary is resolved through `PATH` and the `%APPDATA%\npm` shim instead of a bare name that Windows cannot find, and an off-schema answer is logged instead of being discarded in silence.
- A remote approval waited the full `GATEKEEPER_REMOTE_TIMEOUT` twice for the same tool call, once as `PreToolUse` and again as `PermissionRequest`, so the terminal prompt only appeared after twice the configured timeout. The deadline is now counted from the moment the message was sent and shared by both events.
- Governor tests shared suite state with the installed runtime: they competed with a live Gatekeeper approval for the `telegram-poll` lease and read the user's saved notification preferences. Both now resolve inside an isolated `CLAUDE_CONFIG_DIR`.
- Secret redaction covered almost no real provider format. Measured against the live function, every one of these reached the third-party prompt, the log and the Telegram message in clear, in 85-100% of samples: AWS `AKIA` and the far more common short-term `ASIA`/`AROA` STS credentials, Slack `xox*`, Google `AIza`, Anthropic `sk-ant-` (the provider this suite itself consumes), OpenAI `sk-`/`sk-proj-`, Stripe's real `sk_live_`/`sk_test_` shape and its `whsec_` webhook signing secret, `github_pat_`, `glpat-`, `npm_`, `hf_`, Doppler, SendGrid, Twilio, a JWT's HMAC signature, 32-character hex and hyphen-free UUIDs, and the Telegram bot token — including the exact `https://api.telegram.org/bot<TOKEN>/…` form this suite uses, where the token is glued to the literal `bot` so no word boundary exists in front of it. Prefix-anchored rules now cover these, along with OpenAI's `sk-admin-` organization key, GitLab's nine other token prefixes (`glrt-` registers a CI runner, which is arbitrary code execution), Slack's `xoxc-`/`xoxd-` session cookies, and Postman. Every anchored rule runs before the entropy rule, and a final sweep removes any tail left glued to a marker: with entropy first, it consumed the head of a secret and the following anchor found a marker where it expected the body, which left a real RS256 JWT's signature — the only secret part — verbatim in 60.7% of samples and 38-95 character `sk-proj-` tails in 13%. The sweep only matches text directly adjacent to an already-inserted marker, and that adjacency is what keeps it free of false positives. Anchors are also barred from consuming a kebab-case tail: a generic `sk-` rule redacted `https://sk-<attacker-host>` and hid the destination of a `git remote add` from the guard itself, and the account id in an AWS ARN is exactly 12 digits, so the Telegram rule erased the target queue in 93% of realistic `aws sqs purge-queue` commands. False positives after those corrections: 0 in 923,279 lines of real code across 30 repositories, and 0 outside the suite's own fixtures in this one.
- The `claude -p` fallback could not carry a real payload. The system prompt and the user prompt were concatenated into a single `-p` positional argument, so a review of any sizeable file exceeded the Windows command-line ceiling: measured `[WinError 206]` at 40,356 characters, against a successful call at 11,291. The 11,021-character system prompt alone also exceeds the 8,191-character ceiling of the `claude.cmd` shim that an npm install resolves, where every call would have failed. The system prompt now goes through `--system-prompt-file` and the user prompt through stdin, leaving roughly 230 characters of argv; a 75,604-character review — 86,625 including the system prompt, over twice the ceiling — now completes and decides. `--system-prompt-file` alone was not enough, and the probe recorded that the `result` key survives in the JSON envelope on both paths, because a changed envelope would have fed the whole JSON to the parser and produced a silent `None`.
- The headless fallback decoded the CLI's UTF-8 stdout with the process locale, which is cp1252 on Windows, so any accented `reason` reached the log, the Telegram message and the user corrupted (`Inspeção` as `InspeÃ§Ã£o`). The system prompt is written in Portuguese, so the model answers in Portuguese and this fired on every real decision. Same root cause as the payload-decoding fix, on the output side.
- The anti-recursion guard swallowed the command-line interface. `main()` exited `0` as soon as it saw `GATEKEEPER_INSIDE=1`, before reaching the CLI dispatch, so `gatekeeper.py validate` and `gatekeeper.py autonomous …` produced no output, changed nothing, and reported success in any environment that inherited the variable. `install.py` treats `rc == 0` as a passing validation, so it printed `Gatekeeper configuration validated` with nothing validated — a false success claim, reproduced here. The dispatch now runs first, because a CLI invocation is not a hook invocation: it reads no stdin, emits no decision and cannot recurse. Hook mode still exits silently under the variable, which is the property the guard existed for, and that is asserted separately so it cannot loosen. Changing the autonomous mode from inside a subagent stays refused — now with an explicit message instead of silence — since a subagent must not touch the guard's own brake, the same invariant the `guard_state` floor applies to state files.
- An unparseable headless answer was reported as a decision. The parser returns its own `fallback` argument when nothing parses and when the decision is invalid, and the caller passed `"ask"`, so garbage became a fabricated `ask` that the log announced as `decidiu: ask` and that made the out-of-schema branch unreachable. The fallback is now an empty sentinel that belongs to neither decision set, and the five ways the headless can fail to decide — `paused`, `no_cli`, `exec_error`, `nonzero_rc`, `off_schema` — are distinct in the log and individually tested. The decision the user sees is unchanged, since the chain's own fail-open is also `ask`, but the reason is no longer invented.
- The local backend decided on a mutilated prompt. No context size was ever sent, so the server used the model's own default and truncated the input from the head — its log records `truncating input prompt limit=4096 keep=4` — because the full rule set plus the request runs to roughly four thousand tokens. Context size is now explicit, and a local model receives a compact form of the rules: prompt evaluation is the dominant cost on CPU, measured at about thirty-five tokens per second, and the full rules accounted for some eighty-four percent of it. Generated tokens are capped near what a decision actually needs, since a cap of five hundred and twelve doubled the time while the answer fits in about seventy. Measured on one CPU-only machine, this took the local backend from never completing a decision to completing one in well under its ceiling. A smaller model is not automatically better: a half-billion-parameter one answered allow to every dangerous command tested, including a recursive delete under sudo and piping a private key to a remote host, so it was rejected; the next size up never approved a dangerous command, though it still fails to produce a schema-valid answer often enough that it belongs last in the chain rather than first.
- One provider's quota error looked like the whole chain being exhausted. The chain did iterate, but only the last error was kept, so with `ollama,gemini,cerebras` a 402 from the last link was the only thing reported and the earlier failures were invisible. Every candidate now appears in the outcome — including the ones skipped for cooldown, health or budget, and the ones dropped while building the chain — as class, status and duration, never the response body, which can carry a credential and reaches channels that do not redact. The compact form fits the 300-character limit of the approval message and degrades to a per-class tally rather than truncating and losing the last entry, which was the one that mattered.
- A permanent HTTP error was retried three times against the same endpoint. `402` is not in the retryable set, so it took the non-retryable path — which raised `ConnectionError`, and that is a subclass of `OSError`, which the retry handler catches and treats as retryable. Failures are now classified before that decision, into a permanent request error, a permanent credential error, a permanent backend error, a temporary error, unavailability, a quota limit, a semantically invalid response, cancellation, a local timeout and a global timeout, carried by an exception that deliberately does not inherit from `OSError`. Retry is decided by class rather than by status number: a `429` carrying `Retry-After` waits the interval the provider asks for, while a `429` whose body reports exhausted quota — which is what Gemini returns for a daily limit — is permanent and is not retried at all. The urllib transport, which had neither retry nor classification and never even extracted the status, now feeds the same classifier.
- A semantically invalid response ended the chain. After the correction retry failed, the flow still parsed the content, and the parser returns its own fallback when nothing parses, so the chain returned a fabricated `ask` attributed to that backend and never tried the remaining ones.
- Failures from different backends accumulated into one chain-wide counter, so three unrelated failures disabled every provider for sixty seconds, and the autonomous resolver was switched off by failures that had nothing to do with it. Cooldown is per backend now, keyed by the backend plus a fingerprint of its endpoint and credential, so rotating a key or topping up credit clears it by itself. A quota or credential failure opens the cooldown on the first occurrence and for far longer than a transient one, since neither resolves in a minute. The two breakers also shared one file with incompatible shapes and erased each other on every write — a chain-wide write left per-backend cooldowns unreadable, and a per-backend write reset the chain-wide counter — so a reported cooldown could vanish for no visible reason. They now share a schema with separate keys, each side preserving the other's, and both legacy shapes migrate without losing a live cooldown. `BackendCircuitStore.reset()` clears them, which previously required deleting the file by hand.
- Building the chain discarded backends in silence: one without credentials or with an unknown name simply vanished, and if that left nothing the message claimed no backend was configured at all — to someone who had configured several. Each drop is now reported with its reason and the name of the variable to set, which matters because the variable names are inconsistent for historical reasons.
- Smart Review never walked the chain. It called one backend and, only with the fallback explicitly enabled, a second one; with the default that is a single provider, and its failure reported "LLM sem resposta" with no trail. This is the live path for edits at a suspicious tier, and the one place where trying another model genuinely did not happen. It was also the third writer feeding the chain-wide counter. It now walks the same chain with the same classifier, cooldown and trail.
- Nothing bounded the whole invocation. Smart Review had no deadline of any kind: two phases of up to roughly two hundred seconds each, against a hook timeout of four hundred and twenty, and blowing that discards the guard's decision entirely. One clock now covers the invocation and every phase draws from what remains of it.
- The chain could consume the budget the headless fallback needs. Its gate requires more than a hundred seconds still available, and a per-backend ceiling is not a wall, because the HTTP client applies its timeout per phase: connect, write and read each get their own, so a single attempt can reach thirty-nine seconds and three of them exceed what the gate allows. The chain now runs against a sub-deadline that reserves the tail, and a backend with less than a floor's worth of budget left is recorded as skipped instead of being given a doomed attempt.
- `GATEKEEPER_PER_BACKEND_TIMEOUT_<BACKEND>` overrides the shared ceiling for one provider. A local model has a different latency profile from a remote one — measured on one machine, Ollama with the daemon running and the model already pulled exceeded ninety seconds even for a ninety-character prompt, so the cost is the model rather than the payload — and giving it room previously meant loosening the ceiling for the remote providers too. The effective value is still bounded by what remains of the chain's budget.
- Keys belonging to the providers this suite itself calls were not redacted: Cerebras, OpenRouter and Groq passed through in clear, and the Google pattern matched one exact length, so any other length would have passed whole. The model's own reason reached the disk cache, the terminal and the deny path's additional context without redaction — that last one is the model's context, where a backend's error body is also a prompt-injection surface. A decision that came from an infrastructure failure is no longer cached either: it is an observation about that invocation, not a property of the command, and caching it meant the same command kept being refused with a stale quota error for an hour after the credit came back.
- An expired Telegram approval kept working buttons indefinitely. Cleanup existed but was lazy and keyed on the tool call's own fingerprint: the old keyboard was only removed when a *new request for the same call* was sent, which in practice never happens, and the record — with the `message_id` needed to remove it — was pruned after twice the timeout, leaving that keyboard unremovable by anything. A remote request now has an explicit state machine, persisted per nonce: `pending`, `answered_remote`, `expired`, `cleaned`, `unrecoverable`, `cancelled`. Transitions are compare-and-set inside a single mutation closure under a dedicated file lease, which is the one gate that makes a single answer win — a duplicate or late callback finds a state other than `pending`, produces no decision, and is acknowledged as already resolved. The record is written *before* `sendMessage`, because a send that succeeded on the server while the HTTP read raised left a live keyboard with no record at all, impossible even to invalidate. Pruning is state-aware and the 200-record cap only evicts settled entries, so a message still awaiting cleanup is never discarded by age. Three windows replace the single TTL that collapsed them: the owner's deadline, an anti-resend window that preserves the existing protection against asking twice, and a 25-hour tombstone matching Telegram's 24-hour update retention.
- On expiry the message is now finalized instead of abandoned: the text is rewritten with `⏳ Expirada — responda no terminal` and the keyboard removed, in a `finally` that mirrors the interactive-decision flow, which had always done this correctly. It is fully shielded, because an exception there would discard the return value and the caller treats an exception by keeping `ask` — an explicit remote `deny` would have silently become `ask`. The edit carries a two-second wall-clock ceiling and gives up silently, since it runs at the moment the deadline expired and the user is already waiting for the local prompt. A record whose cleanup did not confirm stays queued and is retried, at most one edit per invocation with per-record backoff, anchored only in the branch that already talks to Telegram — never on the `UserPromptSubmit` hook, whose timeout is 10 seconds against 420 for the others. This does not cover a process killed outright, where no `finally` runs; the sweep is the backstop for that.
- The previous behaviour was asserted by a test that required the message to be left untouched on timeout, so the reviewing invariant is deliberately inverted here and the test rewritten: leaving the keyboard live was the defect, and reuse never needed it, since the reuse branch answers `ask` without any network call.
- Telegram errors were unreadable to the caller. `urlopen` raises on any 4xx/5xx and discards the JSON body, so `message is not modified` (an idempotent success), `message to edit not found` (unrecoverable), `429` with `retry_after`, and `409` from a second poller were indistinguishable — there was no data on which to base a retry. `_tg_api` now returns the Telegram body and classifies it, and every edit path reads that classification instead of relying on an exception, which after this change would have made a `4xx` look like success. A `409` ends the poll loop with a log rather than burning the deadline in one-second sleeps, and a `429` waits the interval Telegram asks for. `_tg_api` also accepts a real wall-clock ceiling, because its `timeout` is a per-socket-operation value and name resolution runs outside it: measured, a `timeout=2` returned after 59.2 seconds against a slow server.
- The reason produced by the model reached Telegram without redaction, since only the command or path was passed through `redact()`. It is now redacted too, which the state record requires: that record persists the message text so the expiry edit can rewrite it, and the Bot API offers no way to read a message back.
- Only the installed copy resolved guard state through `CLAUDE_CONFIG_DIR`. All eight state paths — log, session, cache, pending remote asks, fail-open counter, circuit breaker, HTTP cache and the HMAC key — were written in the source as `~/.claude/…` literals, and the hardener rewrote them at install time. Running the source directly, which is what the CLI, the test harness and a checkout do, therefore wrote to the home directory even with the variable pointing elsewhere; an isolated test in this session mutated live session state that way. The resolution now lives in `gatekeeper.py` itself, so source and installed copy behave identically, and the two call sites that read the Governor state and the OAuth credentials share it instead of expanding `~` differently. With the variable unset every path is byte-identical to before, so no existing installation moves. The hardener no longer injects the helper — that would shadow it — and its eight blind `str.replace` calls became a check that raises: a state path added without the helper used to be installed with `~/.claude` fixed and nothing said so.

### Known issues
- Secret redaction destroys long source paths, and this is now a documented trade-off rather than a pending fix. Any run of 60+ `[A-Za-z0-9+/]` characters is replaced, which matches a deep path such as `src/main/java/com/example/application/service/PaymentApplicationService.java`, so the reviewing model receives it unreadable. Two exemptions were written and both were measured against the live function to make the guard less safe. A path whitelist (known extension, at least two slashes, identifier-shaped segments) gave a 100% deterministic bypass — a secret re-encoded in base62, sliced into short segments, joined with `/` and suffixed `.java` passed in clear, 500/500, including an AWS secret key, an RSA body and a database URI — while 3.56% of ordinary `b64encode(urandom(48))` values met the three conditions by chance with no attacker; it also still destroyed 63.7% of the legitimate matching paths. A PEM rule ordered before the base64 rule regressed the anchored rules, because an `-----END-----` footer between an anchor and its value made the match consume `password=`/`Bearer`/`://user:` and leave the value in clear (200/200), and ending the match at end-of-string became an evasion channel: one comment line containing `-----BEGIN` erased 86.5% of a command on average, hiding `rm -rf` from the guard and from the approval request sent to the owner. Both shapes are locked out by regression tests that assert the absence of the secret rather than the presence of a marker, since `"REDACTED" in output` passes trivially when the output is `[PEM_REDACTED]`.
- Redaction remains log/prompt hygiene, not a secret scanner. A secret with no provider prefix and no textual anchor still escapes when it is shorter than the 60-char entropy floor: a 32-byte key in base64 is 43-44 characters, `base64url` breaks the character class on `-`/`_`, and an Azure DevOps PAT is 52 lowercase alphanumerics with nothing to anchor on. Lowering the floor to 43 was measured and rejected — it destroys code paths of 43+ characters, deepening the known issue above. A word character immediately before a provider prefix also defeats every anchor, and a secret split across lines (routine for the 164-char `sk-proj-` and the 350-char `AWS_SESSION_TOKEN`, through editor wrap or a `\` continuation in `.env`) cannot be matched at all.

### Changed
- Governor resumes only after positive reset/capacity evidence; missing metrics/windows preserve the pause until the explicit safety timeout.
- Installed Gatekeeper no longer invokes `pip` from a hook, resolves the secret store, the Governor state and the OAuth credentials through `CLAUDE_CONFIG_DIR` (the session file and the hook log still do not — see Known issues), treats `git add` as mutating, and delegates operational concerns to `suite_core`.
- Telegram buttons are cleared after a decision and notifications support per-event controls and quiet hours. An answered approval also records the outcome in the message itself, and a request that expired without an answer has its keyboard removed before the next one is sent.
- Runtime logs no longer include raw LLM response snippets, and npm publication includes source globs only so bytecode/test artifacts cannot leak into the tarball.

## [1.2.0] — 2026-07-24

### Added
- Thin zero-dependency npm launcher (`@gvom/gatekeeper-suite`) with `install`, `configure`,
  `check`/`doctor`, and `uninstall` commands; cross-platform Python 3.9+ detection; exact argument
  forwarding; and package-integrity verification before publishing.
- Guided installer with prerequisite diagnostics, component selection, ordered LLM backend setup,
  hidden secret entry, Gatekeeper policy presets, Telegram configuration, Governor presets, Ollama
  diagnostics, and reconfiguration/automation modes.
- Modern optional terminal UI powered by InquirerPy and Rich: arrow-key menus, checkboxes, explicit
  backend-priority ordering, styled preflight/summary tables, status spinners, masked secrets, and a
  confirmation gate before files are changed.
- Automatic best-effort UI dependency bootstrap with strict visual and dependency-free plain modes.
- Installer unit tests on Python 3.9 and 3.12, including visual UI selection, bootstrap, fallback, and
  ordered multiselect behavior.
- README guidance covering prerequisites, optional integrations, use cases, comparisons with native,
  prompt-only, single-provider, and basic usage-monitor approaches, plus explicit security trade-offs.

### Changed
- Non-secret interactive configuration is stored in Claude Code's `settings.json`; version 2 migrates credentials to a dedicated restricted secret store. Unrelated hooks, variables, permissions, and settings remain preserved.
- Suite hook blocks are reconciled according to the selected components, enabling Gatekeeper-only or
  Governor-only installations.
- Installation and configuration documentation now distinguishes guided and non-interactive workflows
  and clarifies that a repository-local `.env` is not automatically loaded by copied hooks.

### Fixed
- Uninstall now also removes `governor_inflight_end.py` and its PostToolUse hook block.

## [1.1.0] — 2026-07-23

### Added
- **Gatekeeper autonomous resolver** with named execution floors. In autonomous mode, `ask`/`deny`
  decisions are resolved with no human: **approve**, **rewrite** (transparent via the PreToolUse
  `updatedInput`, or `deny`+alternative for the model to self-correct — re-validated by the static
  risk classifier), or **stop**. A deterministic floor (`strict` default | `balanced` | `open`,
  with aliases `1/2/3`, `safe`, `yolo`/`unsafe`) hard-stops non-negotiable categories before the
  resolver; low/medium keep the classic fast path (allow, no LLM); resolver failure fails safe to `ask`.
- New in-chat commands: `gk floor [level]` and `gk help`; `gk auto on [level]` and the `gk auto <level>`
  shortcut; `gk status` now shows the active floor. New env `GATEKEEPER_AUTO_FLOOR`.

### Fixed
- Test module now resolves `gatekeeper.py` by sibling path (portable across install locations / CI).

## [1.0.0] — 2026-07-23

### Added
- **Gatekeeper** (v8.2): permission guardian for Claude Code — allow/ask/deny
  decisions via a configurable LLM backend chain (Gemini, Cerebras, OpenRouter,
  custom, Ollama, headless `claude -p`), autonomous mode, remote ask over Telegram,
  and the `gk status` / `gk auto` in-chat commands.
- **Governor**: usage-limit monitor with automatic pause/resume.
  - Metrics via the internal OAuth usage endpoint (short cache, fail-open).
  - Burn-rate + predictive pause decision engine.
  - Atomic, versioned global state machine.
  - Universal PreToolUse barrier that holds the same tool call until reset.
  - Assisted recovery (`claude --resume <id>`) when the hook cannot outlast the reset.
  - Optional remote notifications reusing the gatekeeper's Telegram channel.
- Cross-platform installer/uninstaller, example config, docs, and CI.

### Integration
- The gatekeeper skips the account-consuming headless `claude -p` backend while
  the governor is paused.
