// Aba Ações: resumo e prazo do pedido, motivo real da recusa e recibo de entrega.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const agora = () => Date.now() / 1000
const texto = (app) => app.doc.getElementById('screen').textContent

async function abrir(tela, extra) {
  const app = abrirMiniApp({
    hash: `#${tela}&api=https%3A%2F%2Fx-y.trycloudflare.com`,
    rota: (url, opts) => {
      if (/whoami/.test(url)) return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
      return extra(url, opts) || { status: 200, json: { ok: true, sessions: [] } }
    },
  })
  app.tg.showConfirm = (_t, cb) => cb(true)
  await app.iniciar()
  return app
}

test('cada pedido mostra ferramenta, risco, comando, idade e prazo', async () => {
  const card = { id: 'c1', kind: 'permission', sessionId: 's1', label: '', tool: 'Bash', tier: 'high',
    detail: 'git push origin x', ts: agora() - 130, deadline: agora() + 200 }
  const app = await abrir('screen=actions', (url) => /pending/.test(url) && { status: 200, json: { ok: true, cards: [card] } })
  const visto = texto(app)
  for (const parte of [/Bash/, /git push origin x/, /há 2 min/, /responda em 3 min/]) assert.match(visto, parte)
})

for (const [codigo, frase] of [['expired', /prazo/], ['not_open', /já foi resolvido/]]) {
  test(`a recusa ${codigo} diz o motivo certo`, async () => {
    const app = await abrir('screen=permission&card=c1', (url) => {
      if (/cards-answer/.test(url)) return { status: 409, json: { ok: false, code: codigo } }
      return /cards\/c1/.test(url) && { status: 200, json: { id: 'c1', kind: 'permission', state: 'open',
        sessionId: 's1', options: ['a', 'd', 'l'], payload: { tool: 'Bash', tier: 'low', text: 'ls' } } }
    })
    app.botao(/^\s*Negar$/).onclick()
    await app.esperar()
    assert.match(app.doc.getElementById('toast').textContent, frase)
  })
}

test('pedido vencido não oferece botões', async () => {
  const app = await abrir('screen=permission&card=c1', (url) => /cards\/c1/.test(url) && { status: 200,
    json: { id: 'c1', kind: 'permission', state: 'expired', options: ['a', 'd', 'l'], payload: {} } })
  assert.match(texto(app), /prazo/)
  assert.equal(!!app.botao(/^\s*Negar$/), false)
})

async function mandarPedido(estado) {
  const app = await abrir('screen=home', (url, opts) => {
    if (/sessions-prompt\/s1\?/.test(url)) return { status: 200, json: { ok: true, state: estado } }
    if (/sessions-prompt/.test(url)) return { status: 200, json: { ok: true, queued: true, receipt: { nonce: 'a'.repeat(32), ts: 1 } } }
    return /dashboard/.test(url) && { status: 200, json: { ok: true, usage: {}, sessions: [
      { sessionId: 's1', cwd: 'C:/p', activity: 'idle', status: 'running', tokens: 0 }] } }
  })
  const folha = app.win.GK_UI
  folha.followDelivery({ api: 'https://x-y.trycloudflare.com' }, 's1', { receipt: { nonce: 'a'.repeat(32), ts: 1 } }, 'faça X')
  await app.disparar(4000)
  return { app, folha }
}

test('o recibo diz que a sessão recebeu', async () => {
  const { app, folha } = await mandarPedido('delivered')
  assert.match(app.doc.getElementById('toast').textContent, /recebeu/)
  assert.equal(folha.unsentText('s1'), '')
})

test('sem confirmação, avisa e guarda o texto para reenviar', async () => {
  const { app, folha } = await mandarPedido('unconfirmed')
  assert.match(app.doc.getElementById('toast').textContent, /não confirmou/)
  assert.equal(folha.unsentText('s1'), 'faça X')
})

test('o idioma do computador vale na próxima abertura', async () => {
  const app = abrirMiniApp({ hash: '#screen=home&api=https%3A%2F%2Fx-y.trycloudflare.com',
    rota: (url) => ({ status: 200, json: /whoami/.test(url)
      ? { ok: true, protocol_version: 1, api_url: '', language: 'en' } : { ok: true, sessions: [] } }) })
  await app.iniciar()
  assert.equal(app.win.localStorage.getItem('gk-lang'), 'en')
})
