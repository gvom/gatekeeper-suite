# Backlog implementation plan

The UX and architecture backlog is delivered in dependency-ordered waves. The waves are
ordered by user risk, then operability, then interaction reduction, and finally internal
maintainability.

## Wave 1 — Runtime correctness and recoverability

- Persist the Governor pressure window and require positive reset/capacity evidence.
- Preserve a pause during temporary metrics/window disappearance.
- Add an explicit configurable fail-open timeout for prolonged metrics failure.
- Replace the single checkpoint with a concurrent recovery journal.
- Add transactional installation and rollback.
- Remove runtime `pip install` from the Gatekeeper hook.

## Wave 2 — Unified configuration and security

- Introduce canonical suite paths respecting `CLAUDE_CONFIG_DIR`.
- Move credentials out of `settings.json` into a permission-restricted secret store.
- Add an installation manifest, drift detection, repair, migration, and update commands.
- Add per-backend circuit breaker state.
- Correct mutating Git command classification.

## Wave 3 — Onboarding and interaction reduction

- Add recommended/private/custom setup modes.
- Add complete pre-apply diff and dry-run.
- Add resumable non-secret setup drafts and post-configuration section editing.
- Add one-screen backend selection, provider checks, Ollama diagnostics, and Telegram test delivery.
- Add ASCII, no-color, no-spinner, strict visual, and dependency-free plain modes.
- Add reusable non-secret profiles.

## Wave 4 — Operations and explainability

- Add unified status/doctor/repair.
- Add per-execution recovery commands.
- Add log rotation, log follow, and redacted support bundles.
- Add policy explanation/simulation.
- Add local privacy-safe reliability metrics.
- Add configurable notification events and quiet hours.
- Add per-project floor/autonomy overrides.

## Wave 5 — Modularization and release engineering

The operational responsibilities formerly embedded in a single hook are extracted into
`suite_core` modules: paths, secrets, profiles, manifest, transactions, recovery,
health, support, notifications, telemetry, backend health, and project policy. The
existing single-file Gatekeeper remains the hook compatibility entry point, but its
installed copy delegates these concerns to the modules.

CI validates Python 3.9/3.12, Linux/Windows/macOS, Node 18/20, package contents, tarball
installation, and existing Gatekeeper/Governor tests when present.
