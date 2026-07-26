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
  'scripts/harden_gatekeeper.py',
  'uninstall.py',
  'requirements.txt',
  'requirements-ui.txt',
  'gatekeeper/gatekeeper.py',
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
