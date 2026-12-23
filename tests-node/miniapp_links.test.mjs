// Papéis das sessões vinculadas na Mini App (GATE-20261223-24).
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const link = { id: 'l1', kind: 'local', a: 's1', b: 's2', active: true, roles: { s1: 'planner', s2: 'executor' }, goal: 'API', open: 2,
  proposal: { at: 7, roles: { s1: 'backend', s2: 'frontend' } } }
async function abrir(l = link) {
  const app = abrirMiniApp({ hash: '#screen=home&api=' + encodeURIComponent('https://x-y.trycloudflare.com'), rota: async (url) => {
    const rota = url.split('/v1/miniapp/')[1]
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    if (rota === 'dashboard') return { status: 200, json: { ok: true, usage: {}, sessions: [{ sessionId: 's1', cwd: 'C:/p', status: 'active', links: [l] }] } }
    return { status: 200, json: { ok: true } }
  } })
  await app.iniciar()
  return app
}
const noCorpo = (app, re) => app.doc.body.querySelectorAll('button').find((b) => re.test(b.textContent))
const envio = (app) => app.chamadas.find((c) => c.method === 'POST' && /links-roles/.test(c.url))

test('card diz o papel do par e os pedidos em aberto', async () => {
  const app = await abrir()
  assert.match(app.texto(), /Vinculada a s2 \(executor\) · 2 pedido\(s\) em aberto/)
})

test('papéis vão com a sessão certa de cada lado', async () => {
  const app = await abrir()
  app.botao(/Papéis/).onclick()
  const escolha = app.doc.body.querySelectorAll('select').pop()
  assert.equal(escolha.value, 'planner/executor')
  escolha.value = 'frontend/backend'
  noCorpo(app, /^Salvar$/).onclick(); await app.esperar()
  assert.deepEqual(JSON.parse(JSON.stringify(envio(app).body)), { roles: { s1: 'frontend', s2: 'backend' }, goal: 'API' })
})

test('produção pede confirmação antes', async () => {
  const app = await abrir()
  app.botao(/Papéis/).onclick()
  app.doc.body.querySelectorAll('select').pop().value = 'local/production'
  noCorpo(app, /^Salvar$/).onclick()
  assert.equal(envio(app), undefined)
})

test('sugestão de uma sessão só vale quando aceita', async () => {
  const app = await abrir()
  app.botao(/Papéis/).onclick()
  assert.match(app.doc.body.textContent, /Esta: backend · Outra: frontend/)
  noCorpo(app, /Aceitar sugestão/).onclick(); await app.esperar()
  assert.deepEqual(JSON.parse(JSON.stringify(envio(app).body)), { accept: 7 })
})

test('PC antigo, sem papéis, só mostra o vínculo', async () => {
  const app = await abrir({ id: 'l1', kind: 'local', a: 's1', b: 's2', active: true })
  assert.equal(app.botao(/Papéis/), undefined)
  assert.match(app.texto(), /Vinculada a s2/)
})

test('objetivo que veio do outro computador é mostrado, mas não é salvo como do dono', async () => {
  const app = await abrir({ ...link, goalFromPeer: true })
  app.botao(/Papéis/).onclick()
  assert.match(app.doc.body.textContent, /Informado pelo outro computador: API/)
  app.doc.body.querySelectorAll('select').pop().value = 'frontend/backend'
  noCorpo(app, /^Salvar$/).onclick(); await app.esperar()
  assert.equal(envio(app).body.goal, '')
})
