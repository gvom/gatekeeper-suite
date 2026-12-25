'use strict';

// Lists the test files itself: npm on Windows does not expand `*.test.js`. An argument filters by name.
const { readdirSync } = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const filter = process.argv[2] || '';
const files = readdirSync(__dirname)
  .filter((name) => /\.test\.m?js$/.test(name) && name.includes(filter))
  .map((name) => path.join(__dirname, name));
if (!files.length) throw new Error(`no test file matches "${filter}"`);
process.exitCode = spawnSync(process.execPath, ['--test', ...files], { stdio: 'inherit' }).status ?? 1;
