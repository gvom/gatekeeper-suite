#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const required = [
  'bin/gatekeeper-suite.js',
  'install.py',
  'installer_wizard.py',
  'suite_cli.py',
  'suite_core/health.py',
  'suite_core/transaction.py',
  // Primeiro subpacote de `suite_core`. Este script confere a ARVORE, nao o tarball — quem
  // protege o glob `suite_core/**/*.py` do `files` e o teste de manifesto em
  // `tests-node/launcher.test.js`. As tres entradas aqui pegam o outro erro: o arquivo sumir do
  // repositorio.
  'suite_core/remote/__init__.py',
  'suite_core/remote/mode.py',
  'suite_core/remote/hybrid_config.py',
  'suite_core/remote/consumer.py',
  'suite_core/remote/telegram_direct.py',
  'suite_core/remote/telegram_transport.py',
  'suite_core/remote/broker_protocol.py',
  'suite_core/remote/broker_state.py',
  'suite_core/remote/broker_server.py',
  'suite_core/remote/broker_client.py',
  'suite_core/remote/broker_process.py',
  'suite_core/miniapp/__init__.py',
  'suite_core/miniapp/flags.py',
  'suite_core/miniapp/initdata.py',
  'suite_core/miniapp/api_server.py',
  'suite_core/miniapp/api_process.py',
  'suite_core/miniapp/tunnel.py',
  'suite_core/miniapp/health_probe.py',
  'suite_core/miniapp/deeplink.py',
  'suite_core/miniapp/routes_read.py',
  'suite_core/miniapp/plan_reader.py',
  'suite_core/miniapp/routes.py',
  'suite_core/miniapp/decision_inbox.py',
  'suite_core/miniapp/poll_cap.py',
  'scripts/harden_gatekeeper.py',
  'uninstall.py',
  'requirements.txt',
  'requirements-ui.txt',
  'gatekeeper/gatekeeper.py',
  'gatekeeper/run_gatekeeper.py',
  'plan_gate.py',
  'plan_mutation_gate.py',
  'plan_review/__init__.py',
  'stop_verifier.py',
  'manifest_bootstrap.py',
  'governor/__init__.py',
  'governor_barrier.py',
  'governor_monitor_start.py',
  'governor_inflight_end.py',
  'README.md',
  'LICENSE',
  'NOTICE',
];

const missing = required.filter((entry) => !fs.existsSync(path.join(root, entry)));
if (missing.length) {
  console.error('npm package verification failed. Missing runtime files:');
  for (const entry of missing) console.error(`  - ${entry}`);
  process.exit(1);
}

const packageJson = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
if (!packageJson.bin || packageJson.bin['gatekeeper-suite'] !== 'bin/gatekeeper-suite.js') {
  console.error('npm package verification failed: gatekeeper-suite bin mapping is missing.');
  process.exit(1);
}

console.error(`npm package verification passed for ${packageJson.name}@${packageJson.version}.`);
