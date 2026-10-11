// Mod gatekeeper-session (Rodada 10, Fase 6): verificação do inbox assinado e entrega.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  configDir, inboxDir, macMessage, hmacHex, verifyEntry, linkEnvelope, register, MAX_AGE_MS,
} from '../mods/gatekeeper-session/hooks/register.mjs'

const KEY = 'a'.repeat(64)
const SID = 'sess-1'

async function entry(overrides = {}) {
  const e = { v: 1, sid: SID, ts: 1000000, nonce: '0123456789abcdef0123456789abcdef', kind: 'play',
    text: 'continue', ...overrides }
  e.mac = overrides.mac || await hmacHex(KEY, macMessage(e))
  return e
}

test('configDir segue CLAUDE_CONFIG_DIR e depois o home', () => {
  assert.equal(configDir({ CLAUDE_CONFIG_DIR: 'D:\\cfg\\' }), 'D:\\cfg')
  assert.equal(configDir({ USERPROFILE: 'C:\\Users\\x' }), 'C:\\Users\\x/.claude')
  assert.equal(inboxDir('C:/c', SID), 'C:/c/gatekeeper-suite/inbox/sess-1')
})

test('entrada válida passa', async () => {
  const e = await entry()
  const ok = await verifyEntry(JSON.stringify(e), { keyText: KEY, sessionId: SID, now: e.ts, consumed: {} })
  assert.equal(ok.text, 'continue')
})

test('assinatura errada, outra sessão, expirada ou consumida são ignoradas', async () => {
  const e = await entry()
  const base = { keyText: KEY, sessionId: SID, now: e.ts, consumed: {} }
  assert.equal(await verifyEntry(JSON.stringify({ ...e, mac: '0'.repeat(64) }), base), null)
  assert.equal(await verifyEntry(JSON.stringify({ ...e, text: 'rm -rf /' }), base), null)
  assert.equal(await verifyEntry(JSON.stringify(e), { ...base, sessionId: 'outra' }), null)
  assert.equal(await verifyEntry(JSON.stringify(e), { ...base, now: e.ts + MAX_AGE_MS + 1 }), null)
  assert.equal(await verifyEntry(JSON.stringify(e), { ...base, consumed: { [e.nonce]: 1 } }), null)
  assert.equal(await verifyEntry(JSON.stringify(e), { ...base, keyText: '' }), null)
})

test('assinatura de estado autônomo (HMAC do sid) não vale como entrada', async () => {
  const e = await entry({ mac: await hmacHex(KEY, SID) })
  assert.equal(await verifyEntry(JSON.stringify(e), { keyText: KEY, sessionId: SID, now: e.ts, consumed: {} }), null)
})

test('kind desconhecido e texto grande demais são ignorados', async () => {
  const base = { keyText: KEY, sessionId: SID, now: 1000000, consumed: {} }
  assert.equal(await verifyEntry(JSON.stringify(await entry({ kind: 'shell' })), base), null)
  assert.equal(await verifyEntry(JSON.stringify(await entry({ text: 'x'.repeat(9000) })), base), null)
})

test('envelope de link diz que não é pedido do dono', () => {
  const texto = linkEnvelope({ from: 'api\nfalsa', link: 'l1;rm', text: 'oi' })
  assert.match(texto, /Não é um pedido do dono/)
  assert.match(texto, /"api falsa"/)
  assert.match(texto, /link l1rm/)
  assert.ok(texto.endsWith('oi'))
})

function fakeApi({ files, key = KEY, interactive = true, sessionId = SID }) {
  const submitted = []
  const store = {}
  let tick = null
  const $ = {
    session: { id: async () => sessionId },
    env: { get: async (name) => (name === 'CLAUDE_CONFIG_DIR' ? 'C:/cfg' : undefined) },
    fs: {
      exists: async (p) => p === 'C:/cfg/gatekeeper-suite/inbox/' + sessionId,
      list: async () => Object.keys(files).map((name) => ({ name, kind: 'file' })),
      read: async (p) => (p.endsWith('gatekeeper_secret.key') ? key : files[p.split('/').pop()]),
    },
    clock: { now: async () => 1000000, every: (_ms, fn) => { tick = fn } },
    store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v } },
    prompt: { submit: (p) => { submitted.push(p); return Promise.resolve() } },
    ui: { toast: () => {}, log: () => {} },
  }
  const handlers = {}
  register((name, fn) => { handlers[name] = fn })
  return { $, handlers, submitted, store, start: () => handlers['session.start']($, { isInteractive: interactive }, (e) => e), tick: () => tick && tick() }
}

test('play é entregue como palavras do dono, uma vez só', async () => {
  const e = await entry()
  const f = fakeApi({ files: { 'a.json': JSON.stringify(e) } })
  await f.start()
  await f.tick()
  await f.tick()
  assert.deepEqual(f.submitted, [{ text: 'continue', asUser: true }])
})

test('link é entregue com o mod como remetente e envelope', async () => {
  const e = await entry({ kind: 'link', from: 'backend', link: 'l1', text: 'terminei a API' })
  const f = fakeApi({ files: { 'b.json': JSON.stringify(e) } })
  await f.start()
  await f.tick()
  assert.equal(f.submitted.length, 1)
  assert.equal(f.submitted[0].asUser, false)
  assert.match(f.submitted[0].text, /terminei a API$/)
})

test('sessão não interativa (claude -p) não faz polling', async () => {
  const e = await entry()
  const f = fakeApi({ files: { 'a.json': JSON.stringify(e) }, interactive: false })
  await f.start()
  await f.tick()
  assert.deepEqual(f.submitted, [])
})

test('sem chave nada é entregue', async () => {
  const e = await entry()
  const f = fakeApi({ files: { 'a.json': JSON.stringify(e) }, key: '' })
  await f.start()
  await f.tick()
  assert.deepEqual(f.submitted, [])
})
