// Decisões recentes: marcar erro, lembrar permissão e desfazer.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const item = (id, extra = {}) => ({ id, ts: 1700000000, tool: 'Bash', command: 'npm test ' + id, decision: 'deny', source: 'x',
  reason: 'risco', project: 'loja', session: 's', marked: false, canRemember: false, ...extra })
const pagina = (items, rules = []) => ({ status: 200, json: { ok: true, items, rules, days: 7, version: 'v1' } })

async function abrir(responde) {
  const app = abrirMiniApp({ hash: '#screen=decisions&api=' + encodeURIComponent('https://x-y.trycloudflare.com'), rota: async (url, opts) => {
    const rota = url.split('/v1/miniapp/')[1]
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    return responde(rota, opts) || { status: 200, json: { ok: true } }
  } })
  await app.iniciar()
  return app
}
const posts = (app) => app.chamadas.filter((c) => c.method === 'POST')

test('só oferece lembrar quando o computador diz que pode', async () => {
  const app = await abrir((r) => r === 'decisions' && pagina([item('a', { canRemember: true }), item('b')]))
  assert.match(app.texto(), /npm test a[\s\S]*risco[\s\S]*npm test b/)
  assert.equal(app.botoes().filter((b) => /Permitir neste projeto por 7 dias/.test(b)).length, 1)
  await app.botao(/Permitir neste projeto/).onclick(); await app.esperar()
  assert.match(posts(app)[0].url, /decisions-allow\/a$/)
})

test('marca bloqueio errado e liberação errada com nomes diferentes', async () => {
  const app = await abrir((r) => r === 'decisions' && pagina([item('a'), item('b', { decision: 'allow' }), item('c', { marked: true })]))
  assert.deepEqual(app.botoes().filter((b) => /errado|liberado|Desfazer/.test(b)), ['Bloqueio errado', 'Não devia ter liberado', 'Desfazer marcação'])
  await app.botao(/Bloqueio errado/).onclick(); await app.esperar()
  assert.equal(posts(app)[0].body.wrong, true)
  await app.botao(/Desfazer/).onclick(); await app.esperar()
  assert.equal(posts(app)[1].body.wrong, false)
})

test('permissão lembrada mostra o prazo e pode ser desfeita; recusa explica', async () => {
  const app = await abrir((r) => (r === 'decisions' ? pagina([], [{ id: 'r1', project: 'loja', command: 'npm test', expires: 1700600000 }])
    : /rules-revoke/.test(r) && { status: 404, json: { code: 'no_rule' } }))
  assert.match(app.texto(), /Permissões lembradas[\s\S]*npm test[\s\S]*até /)
  await app.botao(/Voltar a perguntar/).onclick(); await app.esperar()
  assert.match(posts(app)[0].url, /rules-revoke\/r1$/)
  assert.match(app.doc.body.textContent, /já tinha acabado/)
})

test('filtro pede todas as decisões, e PC antigo pede reinstalar', async () => {
  const app = await abrir((r) => (r === 'decisions' ? pagina([]) : r === 'decisions?all=1' && pagina([item('z', { decision: 'allow' })])))
  assert.match(app.texto(), /Nada interrompeu/)
  await app.botao(/^Todas$/).onclick(); await app.esperar()
  assert.match(app.texto(), /npm test z/)
  const antigo = await abrir((r) => /decisions/.test(r) && { status: 404, json: null })
  assert.match(antigo.texto(), /Reinstale a suíte/)
})
