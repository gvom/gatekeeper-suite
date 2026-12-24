// Cliente da API local do painel (suite_core/miniapp/local_api.py). Assina cada pedido com a chave da
// suíte e confere a assinatura da resposta: outro programa pode ocupar a porta anunciada.

const DOMAIN = 'panel-v1'
const DOMAIN_REPLY = 'panel-reply-v1'
export const PREFIX = '/v1/panel/'

const sha = (ctx, text) => ctx.sha256Hex(new TextEncoder().encode(text))

// `{ status, data }`, ou `{ error }`: 'no_key', 'off' (serviço parado) ou 'bad_reply'.
export async function callPanel($, ctx, method, name, body) {
  if (!ctx.key) return { error: 'no_key' }
  let port
  try { port = JSON.parse(await $.fs.read(ctx.base + '/gatekeeper-suite/local-api.json')).port } catch (e) { port = 0 }
  if (!Number.isInteger(port) || port < 1 || port > 65535) return { error: 'off' }
  const path = PREFIX + name
  const text = body === undefined ? '' : JSON.stringify(body)
  const ts = String(Math.round(ctx.now))
  const nonce = ctx.randomHex(16)
  const mac = await ctx.hmacHex(ctx.key, [DOMAIN, String(port), method, path, ts, nonce, await sha(ctx, text)].join('|'))
  const init = { method, headers: { 'X-Gatekeeper-Ts': ts, 'X-Gatekeeper-Nonce': nonce, 'X-Gatekeeper-Mac': mac } }
  if (text) init.body = text
  let reply
  try { reply = await $.http.fetch('http://127.0.0.1:' + port + path, init) } catch (e) { return { error: 'off' } }
  const expected = await ctx.hmacHex(ctx.key,
    [DOMAIN_REPLY, nonce, String(reply.status), await sha(ctx, reply.text)].join('|'))
  if (String(reply.headers['x-gatekeeper-mac'] || '') !== expected) return { error: 'bad_reply' }
  try { return { status: reply.status, data: JSON.parse(reply.text) } } catch (e) { return { error: 'bad_reply' } }
}
