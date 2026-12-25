'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const launcher = require('../bin/gatekeeper-suite.js');

function result(stdout, status = 0, stderr = '') {
  return { stdout, stderr, status, error: null };
}

test('compares Python versions against 3.9', () => {
  assert.equal(launcher.compareVersion([3, 9, 0]), 0);
  assert.equal(launcher.compareVersion([3, 12, 1]), 1);
  assert.equal(launcher.compareVersion([3, 8, 19]), -1);
});

test('prefers configured Python and de-duplicates candidates', () => {
  const candidates = launcher.commandCandidates(
    { GATEKEEPER_SUITE_PYTHON: '/opt/python', PYTHON: '/ignored' },
    'linux',
  );
  assert.equal(candidates[0].command, '/opt/python');
  assert.deepEqual(candidates.slice(1).map((item) => item.command), ['python3', 'python']);
});

test('uses py -3 first on Windows', () => {
  const candidates = launcher.commandCandidates({}, 'win32');
  assert.deepEqual(candidates[0], { command: 'py', prefixArgs: ['-3'], source: 'PATH' });
});

test('rejects old Python and accepts the next compatible interpreter', () => {
  const candidates = [
    { command: 'python-old', prefixArgs: [], source: 'test' },
    { command: 'python-new', prefixArgs: [], source: 'test' },
  ];
  const calls = [];
  const detected = launcher.findPython({
    candidates,
    spawnSyncFn(command) {
      calls.push(command);
      if (command === 'python-old') {
        return result('{"version":[3,8,18],"executable":"/old"}\n');
      }
      return result('{"version":[3,11,9],"executable":"/new"}\n');
    },
  });
  assert.deepEqual(calls, ['python-old', 'python-new']);
  assert.equal(detected.match.executable, '/new');
  assert.deepEqual(detected.match.version, [3, 11, 9]);
});

test('maps commands to the existing Python installer', () => {
  assert.deepEqual(launcher.parseInvocation([]), { command: 'install', args: [] });
  assert.deepEqual(
    launcher.parseInvocation(['configure', '--ui', 'plain']),
    { command: 'configure', args: ['--ui', 'plain'] },
  );
  assert.deepEqual(
    launcher.parseInvocation(['--non-interactive']),
    { command: 'install', args: ['--non-interactive'] },
  );
});

test('builds configure invocation and forwards arguments unchanged', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'gk-suite-node-'));
  fs.writeFileSync(path.join(root, 'install.py'), '# fixture\n');
  const pythonMatch = {
    candidate: { command: 'py', prefixArgs: ['-3'] },
  };
  const invocation = launcher.buildPythonInvocation(
    'configure',
    ['--ui', 'visual'],
    pythonMatch,
    root,
  );
  assert.equal(invocation.command, 'py');
  assert.deepEqual(invocation.args, [
    '-3',
    path.join(root, 'install.py'),
    '--configure-only',
    '--ui',
    'visual',
  ]);
});

test('main reports missing Python without running the installer', async () => {
  const messages = [];
  const output = {
    log: (value) => messages.push(String(value)),
    error: (value) => messages.push(String(value)),
  };
  const code = await launcher.main(['check'], {
    output,
    metadata: { version: '1.2.0' },
    root: process.cwd(),
    candidates: [{ command: 'missing-python', prefixArgs: [], source: 'test' }],
    spawnSyncFn() {
      return { status: null, stdout: '', stderr: '', error: new Error('not found') };
    },
  });
  assert.equal(code, 2);
  assert.match(messages.join('\n'), /Python 3\.9 or newer is required/);
});

test('main delegates check to install.py --check', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'gk-suite-node-'));
  fs.writeFileSync(path.join(root, 'package.json'), '{"version":"1.2.0"}');
  fs.writeFileSync(path.join(root, 'install.py'), '# fixture\n');
  let captured;
  const code = await launcher.main(['check'], {
    root,
    metadata: { version: '1.2.0' },
    candidates: [{ command: 'python3', prefixArgs: [], source: 'test' }],
    spawnSyncFn() {
      return result('{"version":[3,12,0],"executable":"/usr/bin/python3"}\n');
    },
    runChildFn(invocation) {
      captured = invocation;
      return 7;
    },
    output: { log() {}, error() {} },
  });
  assert.equal(code, 7);
  assert.equal(captured.command, 'python3');
  assert.deepEqual(captured.args, [path.join(root, 'install.py'), '--check']);
});


test('uninstall arguments are delegated to uninstall.py', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'gk-suite-uninstall-'));
  fs.writeFileSync(path.join(root, 'uninstall.py'), '# fixture\n');
  const invocation = launcher.buildPythonInvocation(
    'uninstall', ['--purge-state', '--yes'],
    { candidate: { command: 'python3', prefixArgs: [] } }, root,
  );
  assert.deepEqual(invocation.args, [
    path.join(root, 'uninstall.py'), '--purge-state', '--yes',
  ]);
});

test('admin commands delegate to suite_cli.py', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'gk-suite-admin-'));
  fs.writeFileSync(path.join(root, 'suite_cli.py'), '# fixture\n');
  const invocation = launcher.buildPythonInvocation(
    'policy', ['show', '--directory', '/project'],
    { candidate: { command: 'python3', prefixArgs: [] } }, root,
  );
  assert.deepEqual(invocation.args, [
    path.join(root, 'suite_cli.py'), 'policy', 'show', '--directory', '/project',
  ]);
});

test('help and version do not require Python', async () => {
  const output = [];
  const consoleStub = {
    log: (value) => output.push(String(value)),
    error: (value) => output.push(String(value)),
  };
  assert.equal(await launcher.main(['--version'], {
    metadata: { version: '1.2.0' },
    output: consoleStub,
  }), 0);
  assert.equal(output[0], '1.2.0');
  assert.equal(await launcher.main(['help'], {
    metadata: { version: '1.2.0' },
    output: consoleStub,
  }), 0);
  assert.match(output[1], /gatekeeper-suite doctor/);
});

test('package manifest includes source globs instead of cache-prone directories', () => {
  const metadata = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'));
  // `**` e obrigatorio, nao cosmetico: um `*` nao atravessa `/`, e `suite_core/remote/` e o
  // primeiro subpacote que `suite_core` teve. Com o glob de um nivel o tarball saia sem ele, e
  // nada aqui nem no `prepack` detectava — `verify-npm-package.js` olha a arvore do repositorio,
  // nao o tarball.
  assert.ok(metadata.files.includes('suite_core/**/*.py'));
  assert.ok(!metadata.files.includes('suite_core/*.py'));
  assert.ok(metadata.files.includes('scripts/*.py'));
  assert.ok(metadata.files.includes('scripts/*.js'));
  // Diretorio nu arrastaria `__pycache__`, que era o defeito original.
  assert.ok(!metadata.files.includes('suite_core/'));
  assert.ok(!metadata.files.includes('scripts/'));
  // Notas internas (docs/context, docs/plans) nao vao no pacote; todo guia citado no README vai.
  assert.ok(!metadata.files.includes('docs/'));
  const readme = fs.readFileSync(path.join(__dirname, '..', 'README.md'), 'utf8');
  const guides = [...readme.matchAll(/\]\((docs\/[\w./-]+\.md)/g)].map((match) => match[1]);
  assert.deepEqual(guides.filter((guide) => !metadata.files.includes(guide)), []);
});

test('every suite_cli command is reachable from the launcher', () => {
  const cli = fs.readFileSync(path.join(__dirname, '..', 'suite_cli.py'), 'utf8').replace(/\r/g, '');
  const names = [...cli.matchAll(/^    \w+ = sub\.add_parser\(\s*"([a-z-]+)"/gm)].map((match) => match[1]);
  assert.ok(names.length >= 20, names.join());
  assert.deepEqual(names.filter((name) => !launcher.COMMANDS[name]), []);
});

test('configure opens the wizard or changes keys directly', () => {
  const match = { candidate: { command: 'python', prefixArgs: [] } };
  const script = (...args) => path.basename(launcher.buildPythonInvocation('configure', args, match).script);
  assert.equal(script(), 'install.py');
  assert.equal(script('--preset', 'private', '--non-interactive'), 'install.py');
  assert.equal(script('--set', 'A=B', '--advanced'), 'suite_cli.py');
  assert.equal(script('--preset', 'private', '--dry-run'), 'suite_cli.py');
});
