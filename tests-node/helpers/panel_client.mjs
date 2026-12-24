// Cliente de verdade do painel contra o servidor de verdade (tests/test_local_api_r12.py).
// argv[2]: pasta de config. argv[3]: chave. stdin: [{ method, name, body }]. stdout: as respostas.
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { callPanel } from '../../mods/gatekeeper-session/hooks/local_api.mjs'
import { hmacHex, randomHex } from '../../mods/gatekeeper-session/hooks/suite.mjs'

const [, , base, key] = process.argv
const $ = {
  fs: { read: async (p) => readFileSync(p, 'utf8') },
  http: { fetch: async (url, init) => {
    const r = await fetch(url, init)
    return { status: r.status, ok: r.ok, headers: Object.fromEntries(r.headers), text: await r.text() }
  } },
}
const out = []
for (const { method, name, body } of JSON.parse(readFileSync(0, 'utf8'))) {
  const ctx = { base, key, now: Date.now(), hmacHex, randomHex,
    sha256Hex: async (bytes) => createHash('sha256').update(bytes).digest('hex') }
  out.push(await callPanel($, ctx, method, name, body))
}
process.stdout.write(JSON.stringify(out))
