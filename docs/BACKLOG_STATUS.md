# Backlog implementation status

This document maps the UX/technical audit backlog to version 2.0.0.

| ID | Item | Status | Implementation |
|---|---|---|---|
| US-01 | Complete pre-apply review | Complete | `InstallationDiff`, masked secret summary, `--dry-run` |
| US-02 | Back/edit/resume setup | Complete with section navigation | non-secret `SetupDraft`, `--resume-draft`, editable review sections |
| US-03 | Policy naming and Git semantics | Complete | preset renamed; `git add` removed from read-only classification |
| UX-01 | Unified status and doctor | Complete | `status`, `doctor`, `repair`, JSON health model |
| UX-02 | Pause/recovery feedback | Complete within hook limits | barrier `statusMessage`, local/Telegram events, recovery commands |
| FL-01 | One-step recommended setup | Complete | recommended/private/custom modes and environment reuse |
| FL-02 | Provider discovery/validation | Complete | credential validation and model-list probes without inference |
| FL-03 | One-screen backend ordering | Complete | ordered checkbox result used as fallback priority |
| AT-01 | Transactional installation | Complete | journaled writes, automatic rollback, manual rollback command |
| AT-02 | Manifest/update/migration | Complete | manifest, drift, repair, migrate, update check/apply for npm |
| AT-03 | Guided Telegram setup | Complete | token check, `/start` chat discovery, test delivery |
| AT-04 | Support bundle/log lifecycle | Complete | rotation, tail/follow, private-by-default diagnostic ZIP |
| RI-01 | Saved profiles | Complete | save/list/show/apply/import/export without credentials |
| AC-01 | Accessible terminal operation | Complete for terminal mechanics | plain/ASCII/no-color/no-spinner/`NO_COLOR`; message catalog localization remains future work |
| PE-01 | No package install in hook | Complete | installed Gatekeeper uses import-only `httpx` detection |
| PE-02 | Per-backend circuit breaker | Complete | isolated persisted state and health reporting |
| PS-01 | Project-scoped policy | Complete | nearest protected `.gatekeeper-suite.json` |
| PS-02 | Notification preferences | Complete | event toggles, heartbeat control, quiet hours |
| OB-01 | Contextual onboarding guidance | Substantially complete | risk/cost/privacy descriptions and detected recommendations; richer localized help remains future work |
| NF-01 | Policy simulator/explainer | Complete | `explain` command reusing policy classifications |
| AR-01 | Governor resume integrity | Complete | persisted pressure window, positive evidence, explicit unknown-data timeout |
| AR-02 | Concurrent recovery | Complete | per-execution journal plus legacy mirror |
| AR-03 | Unified paths/config/secrets | Complete | `suite_core.paths`, secret store, migration, `CLAUDE_CONFIG_DIR` hardening |
| AR-04 | Gatekeeper modularization | Compatibility-oriented implementation | shared concerns extracted to `suite_core`; single hook file retained and hardened during install |
| AR-05 | End-to-end/release testing | Implemented for offline/package flows | cross-platform CI, Python 3.9 syntax, npm tarball install, rollback and compatibility tests; live credential tests remain manual |

## Explicit remaining boundaries

- Real Claude Code hook behavior, the internal OAuth endpoint, paid provider credentials, and a live
  Telegram bot require integration environments not available to offline CI.
- Full source decomposition of `gatekeeper.py` is intentionally deferred to avoid changing the portable
  hook entry point in one release. Operational responsibilities already delegate to tested modules.
- A complete translated message catalog is not included; accessible rendering and fallback are included.
