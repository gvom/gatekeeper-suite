// Executa passos com o mod de verdade para o teste em Python (tests/test_link_e2e_r12.py).
// argv[2]: pasta de config temporária. stdin: [{ sid, tool, input }]. stdout: { results, received, posts }.
import { readFileSync } from 'node:fs'
import { host } from './link_host.mjs'

const steps = JSON.parse(readFileSync(0, 'utf8'))
const h = host(process.argv[2], { fetch: async () => ({ ok: true, status: 200, text: '{"ok":true}' }) })
const open = Object.fromEntries(['s1', 's2'].map((sid) => [sid, h.open(sid)]))
const results = []
for (const { sid, tool, input } of steps) results.push(await open[sid].call(tool, input))
const pick = (field) => Object.fromEntries(Object.entries(open).map(([sid, s]) => [sid, s[field]]))
process.stdout.write(JSON.stringify({ results, received: pick('received'), posts: pick('posts') }))
