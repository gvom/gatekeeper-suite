// Histórico de sessões na Mini App (GATE-20261223-21).
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const item = (n, state, extra = {}) => ({ sessionId: 's' + n, title: 'Tarefa ' + n, project: 'proj', cwd: 'C:/proj',
  startedAt: 1, lastAt: 2, state, pending: [], canReopen: false, ...extra })
async function abrir(responde, screen = 'history') {
  const app = abrirMiniApp({ hash: '#screen=' + screen + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'), rota: async (url, opts) => {
    const rota = url.split('/v1/miniapp/')[1]
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    return responde(rota, opts) || { status: 200, json: { ok: true } }
  } })
  await app.iniciar()
  return app
}
const pagina = (items, extra = {}) => ({ status: 200, json: { ok: true, enabled: true, items, next: null, version: 'v1', ...extra } })

test('só a não concluída oferece Retomar, e o pedido não leva a pasta', async () => {
  const app = await abrir((r) => /sessions-history/.test(r) && pagina([
    item(1, 'completed'), item(2, 'interrupted', { canReopen: true, pending: ['Fase 2'] }), item(3, 'open')]))
  assert.match(app.texto(), /Concluída[\s\S]*Interrompida no meio[\s\S]*Falta: Fase 2[\s\S]*Aberta agora/)
  assert.equal(app.botoes().filter((b) => b === 'Retomar').length, 1)
  await app.botao(/Retomar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /sessions-reopen\/s2$/)
  assert.deepEqual({ ...envio.body }, {})
})

test('recusa do PC aparece com o motivo', async () => {
  const app = await abrir((r) => (/sessions-reopen/.test(r) ? { status: 409, json: { code: 'no_folder' } }
    : /sessions-history/.test(r) && pagina([item(2, 'interrupted', { canReopen: true })])))
  await app.botao(/Retomar/).onclick(); await app.esperar()
  assert.match(app.doc.body.textContent, /pasta desta sessão não existe mais/)
})

test('filtro e mais páginas', async () => {
  const app = await abrir((r) => {
    if (r === 'sessions-history/all-0') return pagina([item(1, 'open')], { next: 20 })
    if (r === 'sessions-history/all-20') return pagina([item(2, 'completed')])
    if (r === 'sessions-history/completed-0') return pagina([])
  })
  await app.botao(/Mostrar mais/).onclick(); await app.esperar()
  assert.match(app.texto(), /Tarefa 1[\s\S]*Tarefa 2/)
  assert.equal(app.botao(/Mostrar mais/), undefined)
  await app.botao(/^Concluídas$/).onclick(); await app.esperar()
  assert.match(app.texto(), /Nenhuma sessão aqui/)
})

test('retomada desligada mostra como ligar, e PC antigo pede reinstalar', async () => {
  const app = await abrir((r) => /sessions-history/.test(r) && pagina([item(1, 'incomplete', { canReopen: true })], { enabled: false }))
  assert.equal(app.botao(/Retomar/), undefined)
  assert.match(app.texto(), /GATEKEEPER_MINIAPP_SPAWN=true/)
  const velho = await abrir((r) => /sessions-history/.test(r) && { status: 404, json: {} })
  assert.match(velho.texto(), /Reinstale a suíte/)
})

test('a tela inicial leva ao histórico', async () => {
  const app = await abrir((r) => (r === 'dashboard' ? { status: 200, json: { ok: true, sessions: [], usage: {} } }
    : /sessions-history/.test(r) && pagina([item(1, 'completed')])), 'home')
  await app.botao(/Histórico/).onclick(); await app.esperar()
  assert.match(app.texto(), /Tarefa 1/)
})
