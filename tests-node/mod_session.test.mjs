// Mod gatekeeper-session (Rodada 10, Fase 6): verificação do inbox assinado e entrega.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  configDir, inboxDir, macMessage, hmacHex, verifyEntry, linkEnvelope, register, MAX_AGE_MS,
  sendOnLink, linksFor, relayMacMessage, cleanText, SEND_PER_MIN,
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
    session: { id: async () => sessionId, cwd: async () => 'C:/proj/api', send: async () => ({ isDelivered: true }) },
    tool: { register: async () => {} },
    env: { get: async (name) => (name === 'CLAUDE_CONFIG_DIR' ? 'C:/cfg' : undefined) },
    fs: {
      exists: async (p) => p === 'C:/cfg/gatekeeper-suite/inbox/' + sessionId,
      list: async () => Object.keys(files).map((name) => ({ name, kind: 'file' })),
      read: async (p) => (p.endsWith('gatekeeper_secret.key') ? key : files[p.split('/').pop()]),
      write: async () => {},
      remove: async (p) => { delete files[p.split('/').pop()] },
    },
    clock: { now: async () => 1000000, every: (_ms, fn) => { tick = fn } },
    store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v } },
    prompt: { submit: (p) => { submitted.push(p); return Promise.resolve() } },
    ui: { toast: () => {}, log: () => {} },
  }
  const handlers = {}
  // `on` real devolve o registro com `.catch` (doc: mods reference, "The hook function").
  register((name, matcher, fn) => {
    handlers[typeof matcher === 'function' ? name : name + ':' + JSON.stringify(matcher)] = fn || matcher
    return { catch: () => {} }
  })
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

// ─── link_send (Fase 8) ──────────────────────────────────────────────────────────

function linkApi({ links, sessionId = SID, delivered = true, httpOk = true }) {
  const sent = [], posts = [], store = {}
  const files = {}
  links.forEach((l, i) => { files['l' + i + '.json'] = JSON.stringify(l) })
  files['invites.json'] = '{}'
  const $ = {
    session: { id: async () => sessionId, cwd: async () => 'C:/proj/api',
      send: async (msg) => { sent.push(msg); return delivered ? { isDelivered: true } : { isDelivered: false, reason: 'refused' } } },
    env: { get: async (n) => ({ CLAUDE_CONFIG_DIR: 'C:/cfg', GATEKEEPER_UI_LANGUAGE: 'pt' })[n] },
    fs: { exists: async (p) => !p.includes('link-state'), write: async () => {}, list: async () => Object.keys(files).map((name) => ({ name, kind: 'file' })),
      read: async (p) => (p.endsWith('gatekeeper_secret.key') ? KEY : files[p.split('/').pop()]) },
    clock: { now: async () => 5000000 },
    store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v } },
    http: { fetch: async (url, init) => { posts.push({ url, body: JSON.parse(init.body) }); return { ok: httpOk, status: httpOk ? 200 : 404 } } },
  }
  return { $, sent, posts }
}

test('linksFor só devolve links ativos desta sessão', () => {
  const ls = [{ id: 'a', kind: 'local', a: SID, b: 'x', active: true },
    { id: 'b', kind: 'local', a: 'y', b: 'z', active: true },
    { id: 'c', kind: 'remote', local_sid: SID, active: false }]
  assert.deepEqual(linksFor(ls, SID).map((l) => l.id), ['a'])
})

test('link local entrega pela mensageria nativa com envelope', async () => {
  const f = linkApi({ links: [{ id: 'l1', kind: 'local', a: SID, b: 'outra', active: true }] })
  const r = await sendOnLink(f.$, { text: 'API pronta' })
  assert.match(r, /Entregue/)
  assert.equal(f.sent[0].to.sessionId, 'outra')
  assert.match(f.sent[0].text, /Não é um pedido do dono/)
  assert.match(f.sent[0].text, /API pronta$/)
})

test('link remoto assina e posta no relay do outro host', async () => {
  const secret = 'b'.repeat(64)
  const f = linkApi({ links: [{ id: 'r1', kind: 'remote', local_sid: SID, peer_sid: 'p', peer_url: 'https://peer.example', secret, active: true }] })
  await sendOnLink(f.$, { text: 'oi' })
  const { url, body } = f.posts[0]
  assert.equal(url, 'https://peer.example/v1/relay/message')
  assert.equal(body.mac, await hmacHex(secret, relayMacMessage('r1', body.ts, body.nonce, SID, 'oi')))
  assert.ok(!('secret' in body))
})

test('sem link, com dois links ou texto inválido não envia', async () => {
  assert.match(await sendOnLink(linkApi({ links: [] }).$, { text: 'x' }), /Nenhum link/)
  const dois = linkApi({ links: [{ id: 'l1', kind: 'local', a: SID, b: 'o1', active: true },
    { id: 'l2', kind: 'local', a: SID, b: 'o2', active: true }] })
  assert.match(await sendOnLink(dois.$, { text: 'x' }), /l1, l2/)
  assert.equal(dois.sent.length, 0)
  assert.equal(cleanText('x'.repeat(9000)), '')
  assert.match(await sendOnLink(dois.$, { text: ' ' }), /Nada enviado/)
})

test('sem idioma configurado, a resposta sai em inglês', async () => {
  const f = linkApi({ links: [] })
  f.$.env.get = async (n) => (n === 'CLAUDE_CONFIG_DIR' ? 'C:/cfg' : undefined)
  assert.match(await sendOnLink(f.$, { text: 'x' }), /No active link/)
})

test('limite por minuto no link', async () => {
  const f = linkApi({ links: [{ id: 'l1', kind: 'local', a: SID, b: 'o', active: true }] })
  for (let i = 0; i < SEND_PER_MIN; i += 1) await sendOnLink(f.$, { text: 'm' + i })
  assert.match(await sendOnLink(f.$, { text: 'demais' }), /Limite/)
  assert.equal(f.sent.length, SEND_PER_MIN)
})

// ─── uso para o governor (GATE-20261013-01, C) ──────────────────────────────────
import { usagePayload, usagePath } from '../mods/gatekeeper-session/hooks/register.mjs'

test('usagePayload grava so as janelas da conta, com resetsAt', () => {
  const p = JSON.parse(usagePayload([
    { kind: 'seven_day', percentUsed: 98.5, resetsAt: '2026-10-13T16:00:00Z' },
    { kind: 'spend_limit', percentUsed: 3 },
    { kind: 'five_hour', percentUsed: 'x' }], 123))
  assert.equal(p.at, 123)
  assert.deepEqual(p.rateLimits, [{ kind: 'seven_day', percentUsed: 98.5, resetsAt: '2026-10-13T16:00:00Z' }])
  assert.equal(usagePayload([], 1), null)
  assert.equal(usagePath('C:/c'), 'C:/c/gatekeeper-suite/usage/mod.json')
})

// ─── HMAC sobre `digest` (GATE-20261223-19) ─────────────────────────────────
// O runtime de mods só tem `crypto.subtle.digest`; no Node a API é completa e esconde o defeito.
async function comSubtleReduzido(fn) {
  const real = globalThis.crypto
  const reduzido = { subtle: { digest: real.subtle.digest.bind(real.subtle) }, randomUUID: real.randomUUID.bind(real), getRandomValues: real.getRandomValues.bind(real) }
  Object.defineProperty(globalThis, 'crypto', { value: reduzido, configurable: true, writable: true })
  try { return await fn() } finally { Object.defineProperty(globalThis, 'crypto', { value: real, configurable: true, writable: true }) }
}

test('hmacHex funciona no runtime de mods e bate com os vetores da RFC 4231', async () => {
  await comSubtleReduzido(async () => {
    assert.equal(await hmacHex('Jefe', 'what do ya want for nothing?'),
      '5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843')
    assert.equal(await hmacHex('\x0b'.repeat(20), 'Hi There'),
      'b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7')
  })
})

test('hmacHex é igual ao node:crypto, inclusive com chave acima de 64 bytes e acento', async () => {
  const { createHmac } = await import('node:crypto')
  await comSubtleReduzido(async () => {
    for (const chave of ['a', 'k'.repeat(64), 'k'.repeat(65), 'ção'.repeat(40)]) {
      for (const msg of ['', 'olá, mundo', 'x'.repeat(200)]) {
        assert.equal(await hmacHex(chave, msg), createHmac('sha256', chave).update(msg).digest('hex'))
      }
    }
  })
})

test('session.start repetido: só o ciclo novo lê o inbox', async () => {
  const f = fakeApi({ files: {} })
  const ciclos = []; let leituras = 0
  f.$.clock.every = (_ms, fn) => { ciclos.push(fn) }
  f.$.fs.exists = async () => { leituras += 1; return false }
  await f.start(); await f.start()
  await ciclos[0](); assert.equal(leituras, 0, 'o ciclo velho ainda lê')
  await ciclos[1](); assert.ok(leituras > 0, 'o ciclo novo não lê')
})

test('play com o turno em andamento entra nele; parado, abre um turno do dono', async () => {
  const f = fakeApi({ files: { 'a.json': JSON.stringify(await entry()) } })
  await f.start()
  f.handlers['session.state'](f.$, { status: 'busy' }, (e) => e)
  await f.tick()
  assert.deepEqual(f.submitted[0], { text: 'continue', asUser: true, wait: false })
  const g = fakeApi({ files: { 'a.json': JSON.stringify(await entry()) } })
  await g.start(); await g.tick()
  assert.deepEqual(g.submitted[0], { text: 'continue', asUser: true })
})

test('entrada entregue ou vencida sai do inbox; a inválida recente fica', async () => {
  const files = { 'a.json': JSON.stringify(await entry()), 'b.json': JSON.stringify(await entry({ ts: 1, nonce: 'b'.repeat(32) })),
    'c.json': JSON.stringify(await entry({ mac: '0'.repeat(64), nonce: 'c'.repeat(32) })) }
  const f = fakeApi({ files })
  await f.start(); await f.tick()
  assert.deepEqual(Object.keys(files), ['c.json'])
})
