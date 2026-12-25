#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { spawn, spawnSync } = require('node:child_process');

const PACKAGE_ROOT = path.resolve(__dirname, '..');
const MINIMUM_PYTHON = Object.freeze([3, 9, 0]);

const COMMANDS = Object.freeze({
  install: Object.freeze({ script: 'install.py', prefixArgs: [] }),
  configure: Object.freeze({ script: 'install.py', prefixArgs: ['--configure-only'] }),
  check: Object.freeze({ script: 'install.py', prefixArgs: ['--check'] }),
  uninstall: Object.freeze({ script: 'uninstall.py', prefixArgs: [] }),
  status: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['status'] }),
  doctor: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['doctor'] }),
  repair: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['repair'] }),
  rollback: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['rollback'] }),
  profile: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['profile'] }),
  recovery: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['recovery'] }),
  logs: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['logs'] }),
  'support-bundle': Object.freeze({ script: 'suite_cli.py', prefixArgs: ['support-bundle'] }),
  explain: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['explain'] }),
  migrate: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['migrate'] }),
  update: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['update'] }),
  policy: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['policy'] }),
  notifications: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['notifications'] }),
  secrets: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['secrets'] }),
  metrics: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['metrics'] }),
  providers: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['providers'] }),
  decisions: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['decisions'] }),
  rules: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['rules'] }),
  eval: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['eval'] }),
  governor: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['governor'] }),
  remote: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['remote'] }),
  sessions: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['sessions'] }),
  link: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['link'] }),
  broker: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['broker'] }),
  telegram: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['telegram'] }),
  miniapp: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['miniapp'] }),
  manifest: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['manifest'] }),
  enable: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['enable'] }),
  disable: Object.freeze({ script: 'suite_cli.py', prefixArgs: ['disable'] }),
});

// `configure` opens the wizard; with only these options it changes keys directly, as the manual shows.
const DIRECT_CONFIGURE = Object.freeze({ script: 'suite_cli.py', prefixArgs: ['configure'] });
const DIRECT_CONFIGURE_FLAGS = Object.freeze([
  '--set', '--unset', '--list', '--all', '--find', '--group', '--advanced', '--preset', '--dry-run',
]);

function commandSpec(commandName, args) {
  const flags = args.filter((arg) => arg.startsWith('--')).map((arg) => arg.split('=')[0]);
  const direct = commandName === 'configure'
    && flags.some((flag) => flag !== '--dry-run')
    && flags.every((flag) => DIRECT_CONFIGURE_FLAGS.includes(flag));
  return direct ? DIRECT_CONFIGURE : COMMANDS[commandName];
}

function packageMetadata(root = PACKAGE_ROOT) {
  const packagePath = path.join(root, 'package.json');
  return JSON.parse(fs.readFileSync(packagePath, 'utf8'));
}

function commandCandidates(env = process.env, platform = process.platform) {
  const candidates = [];
  const preferred = env.GATEKEEPER_SUITE_PYTHON || env.PYTHON;
  if (preferred && preferred.trim()) {
    candidates.push({ command: preferred.trim(), prefixArgs: [], source: 'environment' });
  }

  if (platform === 'win32') {
    candidates.push(
      { command: 'py', prefixArgs: ['-3'], source: 'PATH' },
      { command: 'python', prefixArgs: [], source: 'PATH' },
      { command: 'python3', prefixArgs: [], source: 'PATH' },
    );
  } else {
    candidates.push(
      { command: 'python3', prefixArgs: [], source: 'PATH' },
      { command: 'python', prefixArgs: [], source: 'PATH' },
    );
  }

  const seen = new Set();
  return candidates.filter((candidate) => {
    const key = JSON.stringify([candidate.command, candidate.prefixArgs]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function compareVersion(actual, minimum = MINIMUM_PYTHON) {
  for (let index = 0; index < minimum.length; index += 1) {
    const left = Number(actual[index] || 0);
    const right = Number(minimum[index] || 0);
    if (left > right) return 1;
    if (left < right) return -1;
  }
  return 0;
}

function probePythonCandidate(candidate, spawnSyncFn = spawnSync) {
  const probe = [
    ...candidate.prefixArgs,
    '-I', // a json.py in the current folder must not run
    '-c',
    'import json,sys; print(json.dumps({"version":[sys.version_info.major,sys.version_info.minor,sys.version_info.micro],"executable":sys.executable}))',
  ];
  const result = spawnSyncFn(candidate.command, probe, {
    encoding: 'utf8',
    windowsHide: true,
    shell: false,
  });

  if (result.error) {
    return { ok: false, candidate, detail: result.error.message };
  }
  if (result.status !== 0) {
    const detail = String(result.stderr || result.stdout || `exit code ${result.status}`).trim();
    return { ok: false, candidate, detail };
  }

  try {
    const lines = String(result.stdout || '').trim().split(/\r?\n/).filter(Boolean);
    const payload = JSON.parse(lines[lines.length - 1]);
    const version = payload.version.map(Number);
    if (compareVersion(version) < 0) {
      return {
        ok: false,
        candidate,
        version,
        executable: payload.executable,
        detail: `Python ${version.join('.')} is older than the required 3.9`,
      };
    }
    return {
      ok: true,
      candidate,
      version,
      executable: payload.executable,
      detail: `Python ${version.join('.')}`,
    };
  } catch (error) {
    return { ok: false, candidate, detail: `could not parse Python version: ${error.message}` };
  }
}

function findPython(options = {}) {
  const candidates = options.candidates || commandCandidates(options.env, options.platform);
  const spawnSyncFn = options.spawnSyncFn || spawnSync;
  const attempts = candidates.map((candidate) => probePythonCandidate(candidate, spawnSyncFn));
  const match = attempts.find((attempt) => attempt.ok);
  return { match: match || null, attempts };
}

function parseInvocation(argv) {
  const args = [...argv];
  if (args.length === 0) return { command: 'install', args: [] };

  const first = args[0];
  if (first === '--help' || first === '-h' || first === 'help') {
    return { command: 'help', args: args.slice(1) };
  }
  if (first === '--version' || first === '-V' || first === 'version') {
    return { command: 'version', args: args.slice(1) };
  }
  if (first.startsWith('-')) {
    return { command: 'install', args };
  }
  if (!Object.prototype.hasOwnProperty.call(COMMANDS, first)) {
    return { command: 'unknown', args: args.slice(1), unknown: first };
  }
  return { command: first, args: args.slice(1) };
}

function helpText(metadata = packageMetadata()) {
  return `gatekeeper-suite ${metadata.version}\n\n` +
    'Install, operate, diagnose, and recover gatekeeper-suite.\n\n' +
    'Setup:\n' +
    '  gatekeeper-suite install [options]\n' +
    '  gatekeeper-suite configure [options]\n' +
    '  gatekeeper-suite configure --set KEY=VALUE | --list | --find <term>\n' +
    '  gatekeeper-suite check\n' +
    '  gatekeeper-suite uninstall\n\n' +
    'Operations:\n' +
    '  gatekeeper-suite status [--json]\n' +
    '  gatekeeper-suite doctor [--repair]\n' +
    '  gatekeeper-suite repair | rollback\n' +
    '  gatekeeper-suite recovery list|show|resume\n' +
    '  gatekeeper-suite profile list|save|apply|export|import\n' +
    '  gatekeeper-suite explain "<command>"\n' +
    '  gatekeeper-suite logs gatekeeper|governor [--follow]\n' +
    '  gatekeeper-suite support-bundle\n' +
    '  gatekeeper-suite policy show|set|clear\n' +
    '  gatekeeper-suite notifications show|set|reset\n' +
    '  gatekeeper-suite secrets list|remove\n' +
    '  gatekeeper-suite metrics [--json]\n' +
    '  gatekeeper-suite providers list|check|models\n' +
    '  gatekeeper-suite decisions [--tail N]\n' +
    '  gatekeeper-suite governor | remote | sessions | link | miniapp | broker | manifest\n' +
    '  gatekeeper-suite disable | enable\n' +
    '  gatekeeper-suite migrate | update\n\n' +
    'Python 3.9+ is required. Set GATEKEEPER_SUITE_PYTHON to choose an interpreter.\n' +
    'Run any command with --help for detailed options.';
}

function pythonFailureMessage(attempts) {
  const details = attempts.length
    ? attempts.map((attempt) => {
        const rendered = [attempt.candidate.command, ...attempt.candidate.prefixArgs].join(' ');
        return `  - ${rendered}: ${attempt.detail}`;
      }).join('\n')
    : '  - no Python candidates were configured';
  return 'Python 3.9 or newer is required, but no compatible interpreter was found.\n' +
    `${details}\n\n` +
    'Install Python 3.9+ and ensure python3/python (or py -3 on Windows) is on PATH.\n' +
    'You can also set GATEKEEPER_SUITE_PYTHON to the full Python executable path.';
}

function buildPythonInvocation(commandName, forwardedArgs, pythonMatch, root = PACKAGE_ROOT) {
  const spec = commandSpec(commandName, forwardedArgs);
  if (!spec) throw new Error(`unsupported command: ${commandName}`);
  const script = path.join(root, spec.script);
  if (!fs.existsSync(script)) {
    throw new Error(
      `The npm package is incomplete: ${spec.script} is missing. ` +
      'Reinstall @gvom/gatekeeper-suite or report the packaging error.'
    );
  }
  return {
    command: pythonMatch.candidate.command,
    args: [...pythonMatch.candidate.prefixArgs, script, ...spec.prefixArgs, ...forwardedArgs],
    script,
  };
}

function runChild(invocation, options = {}) {
  const spawnFn = options.spawnFn || spawn;
  const child = spawnFn(invocation.command, invocation.args, {
    cwd: options.cwd || PACKAGE_ROOT,
    env: {
      ...process.env,
      GATEKEEPER_SUITE_LAUNCHED_BY: 'npm',
      ...(options.env || {}),
    },
    stdio: 'inherit',
    shell: false,
    windowsHide: false,
  });

  const forwardedSignals = ['SIGINT', 'SIGTERM'];
  const handlers = new Map();
  for (const signal of forwardedSignals) {
    const handler = () => {
      if (!child.killed) child.kill(signal);
    };
    handlers.set(signal, handler);
    process.once(signal, handler);
  }

  return new Promise((resolve, reject) => {
    const cleanup = () => {
      for (const [name, handler] of handlers) process.removeListener(name, handler);
    };
    child.once('error', (error) => {
      cleanup();
      reject(error);
    });
    child.once('exit', (code, signal) => {
      cleanup();
      if (signal) {
        resolve(128 + (signal === 'SIGINT' ? 2 : 15));
      } else {
        resolve(code == null ? 1 : code);
      }
    });
  });
}

async function main(argv = process.argv.slice(2), options = {}) {
  const output = options.output || console;
  const parsed = parseInvocation(argv);
  const metadata = options.metadata || packageMetadata(options.root || PACKAGE_ROOT);

  if (parsed.command === 'help') {
    output.log(helpText(metadata));
    return 0;
  }
  if (parsed.command === 'version') {
    output.log(metadata.version);
    return 0;
  }
  if (parsed.command === 'unknown') {
    output.error(`Unknown command: ${parsed.unknown}\n`);
    output.error(helpText(metadata));
    return 2;
  }
  const detected = findPython({
    env: options.env || process.env,
    platform: options.platform || process.platform,
    spawnSyncFn: options.spawnSyncFn,
    candidates: options.candidates,
  });
  if (!detected.match) {
    output.error(pythonFailureMessage(detected.attempts));
    return 2;
  }

  let invocation;
  try {
    invocation = buildPythonInvocation(
      parsed.command,
      parsed.args,
      detected.match,
      options.root || PACKAGE_ROOT,
    );
  } catch (error) {
    output.error(error.message);
    return 1;
  }

  if (options.runChildFn) return options.runChildFn(invocation);
  // The user's folder: relative paths such as `profile export file.json` belong there.
  return runChild(invocation, { cwd: process.cwd() });
}

module.exports = {
  COMMANDS,
  MINIMUM_PYTHON,
  buildPythonInvocation,
  commandCandidates,
  compareVersion,
  findPython,
  helpText,
  main,
  packageMetadata,
  parseInvocation,
  probePythonCandidate,
  pythonFailureMessage,
  runChild,
};

if (require.main === module) {
  main().then((code) => {
    process.exitCode = code;
  }).catch((error) => {
    console.error(`[gatekeeper-suite] ${error.stack || error.message}`);
    process.exitCode = 1;
  });
}
