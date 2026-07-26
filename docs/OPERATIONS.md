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
gatekeeper-suite policy set --directory . --floor strict --autonomous
gatekeeper-suite policy show --directory .
gatekeeper-suite policy clear --directory .
```

The nearest policy file wins. The installed Gatekeeper treats this file as sensitive so
an agent cannot silently weaken it through normal Write/Edit/Bash flows.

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
gatekeeper-suite explain "rm -rf build" --floor strict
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
