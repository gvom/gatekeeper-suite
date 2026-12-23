// Duas sessões com o mod de verdade e arquivos reais num CLAUDE_CONFIG_DIR temporário.
// Sem rede: `http.fetch` é do teste, e `session.send` entrega na fila da outra sessão deste host.
import { createHash } from 'node:crypto'
import { promises as fs } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { register } from '../../mods/gatekeeper-session/hooks/register.mjs'

const PLUGIN = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../mods/gatekeeper-session')

const fsApi = {
  exists: async (p) => fs.access(p).then(() => true, () => false),
  read: async (p, o) => (o && o.as === 'bytes' ? { base64: (await fs.readFile(p)).toString('base64') } : fs.readFile(p, 'utf8')),
  write: async (p, data) => { await fs.mkdir(path.dirname(p), { recursive: true }); await fs.writeFile(p, data) },
  list: async (p) => (await fs.readdir(p, { withFileTypes: true })).map((d) => ({ name: d.name, kind: d.isFile() ? 'file' : 'dir' })),
  stat: async (p) => {
    const s = await fs.stat(p)
    return { kind: s.isFile() ? 'file' : 'dir', size: s.size, realPath: await fs.realpath(p) }
  },
}

export function host(base, { lang = 'pt', fetch = null } = {}) {
  const sessions = {}
  const clock = { now: Date.now() }

  function open(sid, cwd = base) {
    const session = { sid, received: [], submitted: [], hooks: {}, tools: [], posts: [] }
    const store = {}
    session.$ = {
      plugin: { root: PLUGIN },
      session: { id: async () => sid, cwd: async () => cwd,
        send: async ({ to, text }) => {
          const alvo = sessions[to.sessionId]
          if (!alvo) return { isDelivered: false, reason: 'nobody by that name' }
          await alvo.fire('session.receive', { origin: { kind: 'peer', plugin: 'gatekeeper-session' }, text })
          alvo.received.push(text)
          return { isDelivered: true }
        } },
      env: { get: async (n) => ({ CLAUDE_CONFIG_DIR: base, GATEKEEPER_UI_LANGUAGE: lang })[n] },
      fs: fsApi,
      clock: { now: async () => clock.now, every: (_ms, fn) => { session.tick = fn } },
      store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v } },
      prompt: { submit: async (p) => { session.submitted.push(p) } },
      ui: { toast: () => {}, log: (m) => { session.logs = [...(session.logs || []), m] } },
      tool: { register: async (t) => { session.tools.push(t.name) } },
      http: { fetch: async (url, init) => { session.posts.push({ url, body: JSON.parse(init.body) }); return fetch(url, init) } },
    }
    register((name, matcher, fn) => {
      session.hooks[typeof matcher === 'function' ? name : name + ':' + matcher.tool] = fn || matcher
      return { catch: () => {} }
    })
    session.fire = (name, e) => session.hooks[name](session.$, e, async (x) => x)
    session.call = async (tool, input = {}) => (
      await session.hooks['tool.call:mcp__gatekeeper-session__' + tool](session.$, input)).result
    sessions[sid] = session
    return session
  }

  return { clock, open, close: (sid) => { delete sessions[sid] } }
}

export const sha256 = (data) => createHash('sha256').update(data).digest('hex')

export async function writeLink(base, link) {
  await fsApi.write(base + '/gatekeeper-suite/links/' + link.id + '.json', JSON.stringify(link))
}

export async function readBody(base, name) {
  return JSON.parse(JSON.parse(await fs.readFile(base + '/gatekeeper-suite/link-state/' + name + '.json', 'utf8')).body)
}
