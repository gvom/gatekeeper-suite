"""English help texts, mirroring config_help.HELP key by key (plan 2026-08-20, phase 4).

Same contract as the Portuguese source: the help explains what CHANGES when you move
the key, not just what the key is. Coverage is enforced by test — a key with pt help
and no en help fails loudly. `config_help.help_for(key, lang="en")` resolves here.
"""
from __future__ import annotations

from typing import Dict

HELP_EN: Dict[str, str] = {
    "GATEKEEPER_ASYNC_MAX_QUIET_S":
        "How long a background task with no sign of life still blocks the completion "
        "notice and automatic resume. Claude Code sometimes leaves an already-finished "
        "task on the list, and without this ceiling it silences the verifier forever: "
        "on this machine one dead task silenced 24 consecutive finishes over two days. "
        "A task still writing output is never discarded, however long it takes. Raising "
        "tolerates long quiet tasks; lowering recovers the notice sooner.",
    "GATEKEEPER_AUTO_FLOOR":
        "How much the guardian resolves on its own in autonomous mode. `balanced` "
        "(Autonomous) stops at exfiltration and destruction outside the project and denies when "
        "the analysis fails; `open` (Full autonomous) resolves almost everything except touching "
        "the guardian itself and allows when the analysis is exhausted. `strict` is legacy and "
        "reads as `balanced`.",
    "GATEKEEPER_BACKEND":
        "Primary backend, used when no chain is configured. Changing it changes who "
        "decides — and with that cost, latency and analysis quality.",
    "GATEKEEPER_BACKEND_CHAIN":
        "Ordered chain of backends, comma-separated. The order is tried top-down — put "
        "the cheapest and fastest first. One invalid name drops every decision to `ask`.",
    "GATEKEEPER_BACKEND_DISABLED":
        "Disabled backends, comma-separated. A backend listed here is skipped in every "
        "decision, even if it appears in the chain or is requested explicitly.",
    "GATEKEEPER_CACHE_TTL":
        "Decision cache lifetime. The same command in the same directory reuses the "
        "decision for this period. Raising saves inference and delays how fast a "
        "configuration change is reflected.",
    "GATEKEEPER_CB_PERMANENT_COOLDOWN":
        "Cooldown for permanent errors, like exhausted quota or an invalid credential. "
        "Long on purpose: retrying a wrong credential burns deadline to reach the same "
        "place.",
    "GATEKEEPER_CB_RESET":
        "How long a backend stays out after its circuit opens. Higher protects the "
        "budget of the following decisions; lower retries sooner.",
    "GATEKEEPER_CB_THRESHOLD":
        "Consecutive failures that open a backend's circuit. Lowering isolates an "
        "unstable backend faster; raising insists on it longer before giving up.",
    "GATEKEEPER_CEREBRAS_API_KEY":
        "Cerebras credential. Kept in the vault, never transmitted and never editable "
        "from Telegram.",
    "GATEKEEPER_CEREBRAS_MODEL":
        "Cerebras model. The platform is fast; the model determines how well it "
        "understands complex shell commands.",
    "GATEKEEPER_CEREBRAS_URL":
        "Cerebras endpoint. Change only for a proxy.",
    "GATEKEEPER_CHAIN_MIN_ATTEMPT":
        "Minimum remaining time for trying one more backend to be worth it. Avoids "
        "starting a call that will die at the deadline — a cut attempt costs and does "
        "not decide.",
    "GATEKEEPER_CLAUDE_CLI":
        "Claude Code binary used by the headless fallback. Change it if it is not on "
        "PATH.",
    "GATEKEEPER_CLAUDE_HEADLESS":
        "Uses `claude -p` as the last attempt at a real decision, before the fixed "
        "fallback. It is the most expensive option in the chain; disabling lets total "
        "failure fall straight to the fallback.",
    "GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET":
        "Minimum remaining budget for the headless attempt to be worth it. Below that "
        "it is skipped — starting an expensive call that will be cut spends without "
        "deciding.",
    "GATEKEEPER_CLAUDE_HEADLESS_MODEL":
        "Model of the headless fallback. `haiku` is the cheap one; a bigger model "
        "decides better and costs more on a path that only runs when everything else "
        "failed.",
    "GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT":
        "Deadline of the headless fallback. It must fit in what is left of the hook's "
        "budget, otherwise the attempt starts with no chance of finishing.",
    "GATEKEEPER_CLAUDE_MODEL":
        "Anthropic API model used as a backend. Changes cost and analysis depth.",
    "GATEKEEPER_DUAL_SURFACE":
        "Opens the question, permission or plan in the terminal at once and sends the same request "
        "to Telegram and the Mini App. The first answer wins and the other places close by "
        "themselves. There is no practical deadline (up to 96 hours). Needs hybrid mode and applies "
        "to sessions opened after the change. When off, the suite waits for the phone first and only "
        "then opens the terminal.",
    "GATEKEEPER_CLOSE_ON_LOCAL":
        "Legacy mode only (hybrid already does this by default): when you decide in the "
        "terminal and the tool runs, the message left on Telegram is closed right away, "
        "instead of waiting for the deadline with buttons that no longer unlock "
        "anything. Off by default so legacy stays exactly as it always was.",
    "GATEKEEPER_CONFIDENCE_MIN":
        "Minimum confidence to accept the LLM's decision. Below it the answer is "
        "discarded and the flow continues. Raising produces more questions and less "
        "doubtful automatic decision.",
    "GATEKEEPER_CONFIDENCE_MIN_DENY":
        "Minimum confidence for an automatic `deny` — higher than the approval one, on "
        "purpose: denying by mistake costs the work. Lowering increases wrongful "
        "blocking.",
    "GATEKEEPER_CONNECT_TIMEOUT":
        "Connection ceiling of the non-`httpx` path. Applies when "
        "`GATEKEEPER_USE_HTTPX` is off or the library is not installed.",
    "GATEKEEPER_CONTENT_ANALYSIS":
        "Analyses the content of inline scripts and project files to judge what the "
        "code DOES. `off` disables; `local` (default) uses only a local backend; `all` "
        "uses any backend, redacting first. `all` makes project code leave the machine.",
    "GATEKEEPER_CONTENT_CHUNKING":
        "Content larger than the backend's budget is analysed in parts (semantic chunks "
        "with overlap + worst part wins) instead of returning 'inconclusive analysis' "
        "without a single call. Disabling restores the old 6-slice cap.",
    "GATEKEEPER_CONTENT_CHUNK_BUDGET":
        "Token budget per part in large-content analysis, for the local backend (remote "
        "backends use 4x). Higher = fewer calls and more context per part; lower = more "
        "calls within the same time ceiling.",
    "GATEKEEPER_CONTENT_OVERLAP_LINES":
        "How many lines from the end of one part repeat at the start of the next. It is "
        "what guarantees a heredoc or string crossing the boundary appears whole in at "
        "least one reading window.",
    "GATEKEEPER_CONTENT_TIMEOUT":
        "Deadline per content-analysis call. Large content is sliced into several "
        "calls, so the total cost is this value multiplied by the number of slices.",
    "GATEKEEPER_CUSTOM_API_KEY":
        "Self-hosted backend credential. Kept in the vault and never editable from "
        "Telegram.",
    "GATEKEEPER_CUSTOM_MODEL":
        "Model name on the self-hosted backend, as the backend itself publishes it.",
    "GATEKEEPER_OLLAMA_MANAGE":
        "With Ollama in the chain, the governor monitor starts it while a session is running and "
        "stops it when none is (or all are paused/waiting for limits). It only stops what it started.",
    "GATEKEEPER_OMNIROUTE_MANAGE":
        "With OmniRoute in the chain, the governor monitor starts it while a session is running "
        "and stops it when none is. An OmniRoute started by another program is never stopped.",
    "GATEKEEPER_LOCAL_SERVICE_IDLE_S":
        "How long with no running session before stopping an Ollama/OmniRoute the suite started. "
        "Avoids tearing down and restarting between short pauses.",
    "GATEKEEPER_OMNIROUTE_URL":
        "Local OmniRoute endpoint (`omniroute serve`). The default points at port 20128 on this "
        "machine; the governor monitor starts and stops the service as sessions come and go.",
    "GATEKEEPER_OMNIROUTE_API_KEY":
        "OmniRoute key (OMNIROUTE_API_KEY in ~/.omniroute/.env). Needed when OmniRoute requires "
        "a key; without it calls come back 401.",
    "GATEKEEPER_OMNIROUTE_MODEL":
        "Model requested from OmniRoute. `auto` lets OmniRoute pick and switch providers when "
        "one fails.",
    "GATEKEEPER_CUSTOM_URL":
        "Self-hosted backend endpoint, OpenAI API compatible. It is the path to using "
        "your own model without code leaving your network.",
    "GATEKEEPER_DEEP_INSPECTION":
        "Analyses the content of an edit, not just the file path. Disabling speeds the "
        "decision up and lets dangerous patterns written inside the file through.",
    "GATEKEEPER_DENY_AUTO":
        "Allows an automatic deny when there is an actionable alternative to offer. "
        "Disabled, those cases become questions — more interruption, less automatic "
        "blocking.",
    "GATEKEEPER_EDIT_TIMEOUT":
        "Deadline for deciding an edit inside the project. Separate from the general "
        "deadline because project edits are the most common case and deserve a fast "
        "answer.",
    "GATEKEEPER_EXTRACT_CONTEXT":
        "Lines shown around a risky snippet when the guardian extracts the evidence. "
        "More lines help understanding, and increase what travels to the backend.",
    "GATEKEEPER_EXTRACT_HEAD_TAIL":
        "Lines from the start and the end of the file included in the extraction. It is "
        "what gives the model a sense of the file as a whole without sending the whole "
        "file.",
    "GATEKEEPER_FAILOPEN_ALARM":
        "How many accumulated fail-opens raise an alarm. Changes no decision at all: it "
        "changes when you are told the guardian has been releasing by failure instead "
        "of by analysis.",
    "GATEKEEPER_FAILOPEN_MAX_RISK":
        "Maximum risk that may be auto-approved when infrastructure fails. Above it, a "
        "backend failure never releases. Raising trades safety for continuity.",
    "GATEKEEPER_FALLBACK":
        "Last-resort decision when nothing else decides. `ask` asks, `deny` blocks. "
        "`deny` is safer and blocks more legitimate work when the backends are down.",
    "GATEKEEPER_FALLBACK_BACKEND":
        "Backend tried when there is no chain and the primary fails. Without it, a "
        "primary failure goes straight to the fixed fallback.",
    "GATEKEEPER_FALLBACK_ENABLED":
        "Enables the reserve backend at the end of the chain. Enabled, a whole chain "
        "being down still produces a real decision instead of the fixed fallback.",
    "GATEKEEPER_GEMINI_API_KEY":
        "Gemini credential. Kept in the vault, never transmitted and never editable "
        "from Telegram.",
    "GATEKEEPER_GEMINI_MODEL":
        "Gemini model. Changing it changes per-call cost and quality — the `flash` "
        "model is cheap and fast; the bigger one analyses ambiguous commands better.",
    "GATEKEEPER_GEMINI_URL":
        "Gemini's OpenAI-compatible endpoint. Change only for a proxy or a specific "
        "region.",
    "GATEKEEPER_HF_URL":
        "HuggingFace inference endpoint. Empty disables this backend.",
    "GATEKEEPER_HOOK_BUDGET":
        "Total budget of the hook invocation, including network and remote wait. It is "
        "the ceiling that keeps Claude Code from killing the process midway — and a "
        "killed process releases the tool.",
    "GATEKEEPER_HTTP_BACKOFF_BASE":
        "Base of the wait between attempts, growing on each failure. Higher eases the "
        "service on the other side and consumes more of the decision's deadline.",
    "GATEKEEPER_HTTP_BACKOFF_JITTER":
        "Randomness added to the backoff. It exists so several sessions do not retry at "
        "the same instant and knock the backend down together.",
    "GATEKEEPER_HTTP_CONNECT_TIMEOUT":
        "Ceiling for opening the connection. Low discards an unreachable backend "
        "quickly; too high spends the deadline waiting on a server that will not "
        "answer.",
    "GATEKEEPER_HTTP_MAX_RETRIES":
        "Extra attempts per request. More attempts work around instability and consume "
        "the decision's budget; the circuit still applies on top of this.",
    "GATEKEEPER_HTTP_POOL_TIMEOUT":
        "Ceiling for waiting on a free pool connection. Blowing it here indicates more "
        "concurrent calls than the pool supports.",
    "GATEKEEPER_HTTP_READ_TIMEOUT":
        "Ceiling for reading the response. This is the one that must be generous with a "
        "local model on CPU, which takes long to generate.",
    "GATEKEEPER_HTTP_STREAMING":
        "Consumes the response as a stream instead of waiting for the whole body. "
        "Disabling simplifies diagnosis and increases the time to the decision's first "
        "word.",
    "GATEKEEPER_HTTP_WRITE_TIMEOUT":
        "Ceiling for sending the request. Only matters with a large prompt on a slow "
        "network.",
    "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT":
        "How long to wait for the broker to come up before declaring hybrid degraded. "
        "Higher tolerates a slow machine and delays the first request; lower returns "
        "control to the terminal sooner.",
    "GATEKEEPER_HYBRID_CONTEXT_TTL":
        "How long the context registered by the hook stays eligible to be linked to a "
        "relay request. Too short makes the permission arrive without the guardian's "
        "reason; too long raises the chance of linking another tool's context.",
    "GATEKEEPER_HYBRID_DEGRADED_POLICY":
        "What to do when hybrid is active and the broker does not answer. `local` logs "
        "the notice and leaves the decision to the terminal; `abort` fails loudly. "
        "There is no falling back to legacy: that would start fishing Telegram while "
        "the broker may still hold the token, and the two would fight over 409. "
        "Approving is never an option.",
    "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION":
        "Minimum Claude Code version accepted by the hybrid preflight. Below it the "
        "interrupted-decision semantics differ and the losing dialog does not close "
        "properly. Lowering this value does not fix the problem, it only hides the "
        "warning.",
    "GATEKEEPER_HYBRID_UPDATE_RETENTION":
        "How long the broker keeps a Telegram update for consumers that have not read "
        "it yet. Too short makes a slow flow lose its own callback; too long only "
        "occupies memory, because Telegram already discards after 24h.",
    "GATEKEEPER_INSIDE":
        "Internal marker: 1 when the process runs inside the guardian itself. It is the "
        "anti-recursion guard. Do not edit.",
    "GATEKEEPER_REVIEW_CHILD":
        "Internal marker: 1 in the process that plan review starts, so it is not treated as one of "
        "your sessions. Do not edit.",
    "GATEKEEPER_JSON_FORMAT":
        "Asks the backend for a structured JSON answer. Disabling accepts free text, "
        "which increases unreadable answers and discarded decisions.",
    "GATEKEEPER_LIVE":
        "Terminal mirror on Telegram: each session keeps ONE message with the latest "
        "text (tool calls collapsed), edited in-place and created silently (no "
        "sound/vibration). Also toggled from the chat with `gk live on|off`. GLOBAL "
        "SCOPE: enabled, EVERY project/session of this user emits to the same chat — "
        "including sensitive projects open in parallel.",
    "GATEKEEPER_LIVE_THROTTLE":
        "Minimum interval between edits of one session's live message. Lower = fresher "
        "mirror and more Bot API calls; the Telegram rate is shared with remote "
        "permissions.",
    "GATEKEEPER_MINIAPP_ENABLED":
        "Turns on the Telegram Mini App as a SECOND way to use the suite. Removes nothing from "
        "chat: buttons, commands and messages stay the same; the Mini App only adds an 'Open in "
        "Mini App' button where the preferred surface is miniapp. Without "
        "GATEKEEPER_MINIAPP_STATIC_URL set, enabling this changes nothing. Requires a governor "
        "daemon restart.",
    "GATEKEEPER_MINIAPP_STATIC_URL":
        "HTTPS address of the Mini App page (static hosting). It is the target of every web_app "
        "button, which is why only the local CLI can set it — changing it from the phone would be "
        "the cheapest phishing vector. Empty keeps the Mini App off even with the switch on.",
    "GATEKEEPER_MINIAPP_SURFACE":
        "Global surface preference. `chat` is today's behaviour; `miniapp` adds the web_app button "
        "to the enabled flows; `auto` uses miniapp only while the Mini App API is heartbeating "
        "(up to 90s) and falls back to chat by itself when the tunnel dies. No value removes a "
        "chat button.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY":
        "Surface for governor notifications (pause, resume, heartbeat, completion) and the "
        "plan-ready notice. `inherit` follows GATEKEEPER_MINIAPP_SURFACE; other values override "
        "this flow only. The notification text does not change; only whether a web_app button "
        "appears below it.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS":
        "Surface for /status. With miniapp the chat reply gains a button opening the status "
        "screen in the Mini App; the chat text stays complete. `inherit` follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG":
        "Surface for /config. With miniapp the paged chat screen stays and gains an 'Open in app' "
        "button; the Mini App shows the same editable keys. `inherit` follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_PLAN":
        "Surface for the plan: full reading (chat truncates at 3000 chars) and, from Phase 6 of "
        "the arc, the decision. Chat's Execute/Modify buttons stay; first answer wins. `inherit` "
        "follows the global.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION":
        "Surface for the question form (AskUserQuestion). With miniapp the first question gains a "
        "button opening the full form; answering in chat remains possible. `inherit` follows the "
        "global.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION":
        "Surface for the remote permission request. With miniapp the message gains a button to "
        "see details and decide in the app; chat's Allow/Deny/Local stay and the first decision "
        "wins. Timeout still falls back to the terminal, never to deny. `inherit` follows the "
        "global.",
    "GATEKEEPER_MINIAPP_API_PORT":
        "Port on 127.0.0.1 where the Mini App API listens. Fixed because the tunnel client needs "
        "a stable target. Changing it requires a governor daemon restart and tunnel reconfiguration.",
    "GATEKEEPER_MINIAPP_API_URL":
        "Public address of the API when the tunnel has a stable hostname (cloudflared named "
        "tunnel). Empty makes the daemon use whatever URL the tunnel client announces — which "
        "changes on every quick-tunnel start and kills buttons in old messages.",
    "GATEKEEPER_MINIAPP_TUNNEL":
        "Which tunnel client the governor daemon starts alongside the API. `none` means you manage "
        "the tunnel yourself (or run a named tunnel as a service). Daemon restart.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE":
        "How long a Telegram-signed initData stays accepted. Shorter forces reopening the app more "
        "often; longer widens the replay window of a leaked initData. CLI only.",
    "GATEKEEPER_MINIAPP_SPAWN":
        "Turns on the Mini App + button, which opens a Windows Terminal window with a new Claude "
        "Code session running the typed request. It is command execution from the phone, so it "
        "only changes through the CLI. The new session starts in manual mode.",
    "GATEKEEPER_MINIAPP_SPAWN_DIRS":
        "Semicolon-separated folders the + button accepts besides the folders of sessions already "
        "seen on this machine. A folder outside the list is refused. CLI only.",
    "GATEKEEPER_MINIAPP_HIDE_CWD":
        "Sessions whose folder contains one of these semicolon-separated fragments stay out of the "
        "Mini App. The default hides the claude-mem observer sessions.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S":
        "While a Mini App card is waiting for an answer, the hook loop polls Telegram at this "
        "interval (instead of ~25s) to honour the app's decision sooner. Lower = more responsive "
        "and more Bot API calls during the wait.",
    "GATEKEEPER_LOG_ENABLED":
        "Writes the guardian's log. Disabling saves disk and removes the only trail for "
        "diagnosing why a decision came out the way it did.",
    "GATEKEEPER_MODEL":
        "Local Ollama model. A bigger model decides better and takes longer on CPU; the "
        "small one answers in seconds and errs more on ambiguous commands.",
    "GATEKEEPER_NOTIFY_COMPLETION":
        "Notifies when the verifier confirms the work finished. Its own preference, "
        "separate from the recovery notice: turning off 'session can be resumed' should "
        "not silence completion.",
    "GATEKEEPER_NOTIFY_HEARTBEAT":
        "Periodically notifies that the pause is still active. Disabling reduces "
        "messages during a long pause and removes the signal that it was not "
        "forgotten.",
    "GATEKEEPER_NOTIFY_PAUSE":
        "Notifies on Telegram when the governor pauses. Disabling leaves the pause "
        "silent — the work stops and you find out later.",
    "GATEKEEPER_NOTIFY_PLAN_READY":
        "Notifies on Telegram when a plan is ready waiting for approval in the terminal "
        "(ExitPlanMode). Disabling leaves the plan sitting in silence — you only find "
        "out by returning to the terminal. A skill that merely writes the plan file "
        "emits no event: use /plan to guarantee the notice.",
    "GATEKEEPER_NOTIFY_QUIET_END":
        "Hour (0-23) when quiet hours end and the summary of what was held arrives. Same as the "
        "start hour means quiet all day: everything arrives right away, without sound. Empty "
        "disables it.",
    "GATEKEEPER_NOTIFY_QUIET_START":
        "Hour (0-23) when quiet hours start. During them, whatever waits for your answer "
        "(permission, question, plan) arrives without sound, and other notices and suggestions are "
        "held for a summary at the end hour. Empty disables it.",
    "GATEKEEPER_NOTIFY_RECOVERY":
        "Notifies when an interrupted session can be resumed. Disabling does not lose "
        "the recovery record, only the reminder.",
    "GATEKEEPER_NOTIFY_RESUME":
        "Notifies when execution resumes. It is the pause notice's pair: without it you "
        "know it stopped and not that it came back.",
    "GATEKEEPER_OLLAMA_COMPACT_PROMPT":
        "Uses the compact version of the rules on the local model, which has a small "
        "window. Measured: shrinks the prompt from ~4,000 to ~970 tokens. Disabling "
        "gives full rules and risks truncation.",
    "GATEKEEPER_OLLAMA_HEALTH_TTL":
        "How long an Ollama health check is considered valid. Higher avoids probing on "
        "every decision; lower finds out faster that the server went down.",
    "GATEKEEPER_OLLAMA_NUM_CTX":
        "Ollama context window. Too low makes the server TRUNCATE the prompt silently, "
        "and the decision comes out of a mutilated prompt. Raising consumes memory.",
    "GATEKEEPER_OLLAMA_NUM_PREDICT":
        "Maximum generated tokens. The decision fits in a few dozen; a high value only "
        "makes the model spend time writing after it has already decided.",
    "GATEKEEPER_OLLAMA_STREAM_READ_TIMEOUT":
        "Read ceiling of the Ollama stream. Protects against a model that starts "
        "answering and stalls midway. Too low cuts the answer of a slow CPU model.",
    "GATEKEEPER_OLLAMA_URL":
        "Ollama address. Point it at another machine to take inference off your "
        "computer — network latency enters the decision's budget.",
    "GATEKEEPER_OPENAI_BASE_URL":
        "OpenAI endpoint. Change for a proxy or a compatible service.",
    "GATEKEEPER_OPENAI_MODEL":
        "OpenAI model. Changes per-decision cost and analysis quality.",
    "OPENROUTER_API_KEY":
        "OpenRouter credential. Kept in the vault, never transmitted and never editable "
        "from Telegram.",
    "GATEKEEPER_OPENROUTER_MODEL":
        "Model on OpenRouter, in `provider/model` format. It is the route to trying "
        "different models without creating an account at each provider.",
    "GATEKEEPER_PARANOID":
        "Raises classification strictness: what would be medium becomes high. More "
        "questions, less auto-approval. Useful on a machine with sensitive data.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA":
        "Ollama's own ceiling; it runs last, with a deadline outside the chain budget. Too high "
        "holds the hook waiting for a local model that will not answer.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE":
        "OmniRoute's own ceiling. It already switches providers internally; a short ceiling "
        "avoids waiting on the whole router when all of its providers are slow.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT":
        "Ceiling of each backend in the chain. Lowering makes a slow backend get "
        "skipped and the decision move to the next; raising can consume the total "
        "budget before the chain ends.",
    "GATEKEEPER_PROJECT_CWD":
        "Project directory, recorded on every event by the guardian. It is what lets "
        "the per-project policy be read from the right place. Do not edit by hand.",
    "GATEKEEPER_QUESTION_CONTEXT_CHARS":
        "How many characters of the text PRECEDING a multiple-choice question travel "
        "with it to Telegram (expandable quote). 0 disables; the question and options "
        "are never cut because of the context.",
    "GATEKEEPER_QUICK_SCORE_HIGH":
        "Pre-filter score from which the risk is high, before any LLM. Lowering makes "
        "more commands be treated as high risk at no inference cost.",
    "GATEKEEPER_REMOTE":
        "Remote approval channel. With `telegram`, decisions go to your phone; empty "
        "keeps everything in the terminal.",
    "GATEKEEPER_REMOTE_CHAT_ID":
        "The only chat authorized to decide. Changing it here would lock you out of the "
        "channel, which is why remote editing is blocked.",
    "GATEKEEPER_REMOTE_MODE":
        "Remote permission flow. `legacy` is the usual behavior: the suite sends the "
        "buttons and waits for your answer before releasing the terminal. `hybrid` "
        "has a single Telegram reader for every session, so simultaneous requests do not "
        "get in each other's way. To answer in the terminal and on the phone at the same "
        "time, turn on `GATEKEEPER_DUAL_SURFACE` too; it requires the broker, the channel and a recent Claude Code, "
        "and is still experimental. The switch applies from the next tool call; a "
        "process already running keeps the mode it started with, so the channel does "
        "not change mid-operation. Switching does not erase the other mode's "
        "configuration.",
    "GATEKEEPER_REMOTE_TIMEOUT":
        "How long to wait for your answer before handing the decision back to the "
        "terminal. Higher gives you more time to answer and holds the tool waiting. "
        "Applies to permission, question and elicitation, in both modes.",
    "GATEKEEPER_REMOTE_TOKEN":
        "Bot token. Kept in the vault, never transmitted and never editable from "
        "Telegram.",
    "GATEKEEPER_SESSION_HISTORY":
        "How many decisions stay in the session history, used as context. More history "
        "gives the backend more context and enlarges the prompt.",
    "GATEKEEPER_SMART_REVIEW":
        "Extra LLM review for suspicious edits. Enabling costs one more call per "
        "suspicious edit and improves the distinction between refactoring and "
        "sabotage.",
    "GATEKEEPER_SMART_REVIEW_FILE_CHARS":
        "Characters read from each file in Smart Review. Too low shows only the start "
        "and the review opines on a fragment; too high blows the model's window.",
    "GATEKEEPER_SMART_REVIEW_MAX_FILES":
        "How many files Smart Review reads per decision. More files give more context "
        "and more tokens; the cap exists so a broad edit does not become a read of the "
        "whole project.",
    "GATEKEEPER_SMART_REVIEW_TIERS":
        "Which risk tiers trigger Smart Review. Including lower tiers covers more cases "
        "and multiplies LLM calls on routine edits.",
    "GATEKEEPER_SMART_REVIEW_TIMEOUT":
        "Smart Review deadline. Blown, the edit follows the normal path. Too low makes "
        "the extra review never finish and become cost without benefit.",
    "GATEKEEPER_SUITE_DISABLED":
        "Master switch of the suite: with true, EVERY hook (guardian, governor, plan "
        "gates, verifier) returns an immediate passthrough — nothing is analysed, "
        "nothing is blocked. Only editable from the local CLI (suite_cli "
        "disable/enable); never from Telegram, so the protected channel cannot switch "
        "off its protector.",
    "GATEKEEPER_SUITE_LAUNCHED_BY":
        "How the suite was started (python, npm). Used in diagnostics and telemetry. "
        "Does not change decision behavior.",
    "GATEKEEPER_SUSPICIOUS_TIMEOUT":
        "Deadline for deciding an edit classified as suspicious. Higher than the normal "
        "edit one, because here it is worth spending more time before deciding.",
    "GATEKEEPER_THIRD_PARTY_MINIMAL":
        "In the risk analysis, sends third-party backends only metadata and suspicious "
        "lines, not the whole file. The autonomous resolver and plan review still send "
        "the text being judged, with secrets masked. Disabling improves the analysis and "
        "sends more code out.",
    "GATEKEEPER_TIMEOUT":
        "Total time the guardian may spend deciding one call. Blown, it falls to the "
        "fallback. Raising gives the backend chain more chance to answer; lowering "
        "returns control faster, with more decisions coming from the fallback.",
    "GATEKEEPER_UI_LANGUAGE":
        "Interface language: the configuration screen, permission requests, governor "
        "notices and the status report. Takes effect immediately.",
    "GATEKEEPER_USE_HTTPX":
        "Uses `httpx` when available, which supports HTTP/2 and connection pooling. "
        "Disabling falls back to the standard-library client — it works, with more "
        "latency per call.",
    "GOVERNOR_BURN_RATE_WINDOW_MS":
        "Sliding window of the consumption trend. Short reacts fast to bursts; long is "
        "steadier and slower to notice acceleration.",
    "GOVERNOR_CHECKPOINT_PATH":
        "Checkpoint of the paused session. It is what allows saying what was "
        "interrupted after a long pause.",
    "GOVERNOR_HEARTBEAT_INTERVAL_MS":
        "Interval of the 'still paused' notice. Lower reminds more; higher avoids "
        "flooding Telegram during a long pause.",
    "GOVERNOR_HOOK_WAIT_TIMEOUT_MS":
        "How long the barrier waits before giving up and releasing the call. This is "
        "the ceiling that decides between 'wait for the reset' and 'release on time'.",
    "GOVERNOR_INFLIGHT_DIR_PATH":
        "Directory of in-flight call markers, used to estimate consumption not yet "
        "measured.",
    "GOVERNOR_INFLIGHT_TTL_MS":
        "Lifetime of an in-flight call marker. It is the cleanup so a dead process does "
        "not leave an eternal marker inflating the consumption estimate.",
    "GOVERNOR_LOCK_FILE_PATH":
        "Single-instance lock of the daemon. Prevents two monitors competing for the "
        "same reading.",
    "GOVERNOR_LOG_FILE_PATH":
        "Governor log. It is where the pause and resume decisions live, with the reason "
        "for each.",
    "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE":
        "Overall usage ceiling for windows without their own. Reaching it pauses "
        "execution. Raising uses more of the quota and shrinks the slack for in-flight "
        "consumption.",
    "GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST":
        "Floor of the estimated cost of each in-flight call. It is what keeps the math "
        "from ignoring work that already left and has not shown up in the metric yet.",
    "GOVERNOR_MAX_USAGE_FIVE_HOUR":
        "Ceiling of the 5-hour window — the one that produces 'session limit'. It is "
        "the limit that shows up most day to day; lower pauses earlier and protects the "
        "session.",
    "GOVERNOR_MAX_USAGE_SEVEN_DAY":
        "Ceiling of the weekly window, which takes DAYS to reset. Keep it conservative: "
        "blowing this one stops the work for far longer than the 5h window.",
    "GOVERNOR_METRICS_CACHE_TTL_MS":
        "Lifetime of the cached usage reading. Higher reduces API queries; lower "
        "decides with a fresher number.",
    "GOVERNOR_METRICS_FAILOPEN_AFTER_MS":
        "Time without metrics after which a pause is released. Without it, a usage API "
        "outage would keep the suite paused indefinitely. Lower releases faster, with "
        "less protection.",
    "GOVERNOR_METRICS_HTTP_TIMEOUT_MS":
        "Ceiling of the usage probe. Blowing it repeatedly counts as metrics "
        "unavailable.",
    "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME":
        "Free capacity considered sufficient to resume. Higher demands comfortable "
        "slack and keeps the pause longer.",
    "GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION":
        "Minimum samples before projecting consumption. Few samples produce a jumpy "
        "forecast; many delay the first useful one.",
    "GOVERNOR_ENABLED":
        "On, the suite pauses sessions before the usage limit is hit and resumes at the reset. "
        "Off, nothing pauses because of usage and Claude Code may stop in the middle of a task; "
        "the pause you set per session, Telegram and the Mini App keep working. Applies right away.",
    "GOVERNOR_MONITORING_INTERVAL_MS":
        "Interval between usage readings. Lower detects the approach to the limit "
        "earlier and queries more; the daemon must restart for the new value to "
        "apply.",
    "GOVERNOR_PAUSE_MIN_DWELL_MS":
        "Minimum time a pause holds, even if usage drops — except on a confirmed "
        "reset. Prevents an oscillating reading from releasing the pause the very next "
        "instant.",
    "GOVERNOR_RECOVERY_DIR_PATH":
        "Directory of the recovery journal. Every call held by the barrier gets a "
        "record here, and it is how the interrupted session can be resumed.",
    "GOVERNOR_RESET_CHECK_INTERVAL_MS":
        "How often the barrier re-checks the state while waiting. Lower resumes faster "
        "after the reset and reads the disk more.",
    "GOVERNOR_RESET_MIN_ADVANCE_MS":
        "How much `resets_at` must advance to count as a real reset. Below that the "
        "change is treated as API noise, not a new window.",
    "GOVERNOR_RESET_MIN_UTILIZATION_DROP":
        "Usage drop that characterizes a reset. Together with the timestamp advance, it "
        "is what distinguishes a real reset from reading fluctuation.",
    "GOVERNOR_RESUME_HORIZON_FACTOR":
        "Multiple of the margin required to release a PREDICTIVE pause. Higher demands "
        "clearer slack before returning; lower resumes earlier and risks pausing "
        "again.",
    "GOVERNOR_SAFETY_MARGIN_MS":
        "Floor of the safety margin before the limit. It is what turns 'about to blow' "
        "into a pause before the blowout. Higher pauses earlier and wastes capacity.",
    "GOVERNOR_STATE_FILE_PATH":
        "File where the governor state is written. Moving it requires the barrier and "
        "the daemon to agree on the path, otherwise one pauses and the other does not "
        "see it.",
    "GOVERNOR_USAGE_HYSTERESIS":
        "How far usage must fall below the ceiling to resume. Exists so it does not "
        "keep pausing and resuming around the limit. Higher waits longer to come "
        "back.",
}
