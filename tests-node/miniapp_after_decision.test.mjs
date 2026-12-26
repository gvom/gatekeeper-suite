// Depois de decidir: próxima pendência ou fechar; Negar visível e sem confirmação (auditoria, Q2).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const CARD = { id: 'c1', kind: 'permission', sessionId: 's1', state: 'open',
  options: ['a', 'd', 'l'], payload: { tool: 'Bash', tier: 'low', text: 'ls' } }

async function abrir(pendentes) {
  const app = abrirMiniApp({
    hash: '#screen=permission&card=c1&api=https%3A%2F%2Fx-y.trycloudflare.com',
    rota: (url) => {
      if (/whoami/.test(url)) return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
      if (/pending/.test(url)) return { status: 200, json: { ok: true, cards: pendentes } }
      if (/cards\/c1/.test(url)) return { status: 200, json: CARD }
      return { status: 200, json: { ok: true, sessions: [] } }
    },
  })
  app.confirmacoes = 0
  app.tg.showConfirm = (_t, cb) => { app.confirmacoes += 1; cb(true) }
  app.lerResultado = () => app.disparar(1500)
  await app.iniciar()
  return app
}

test('Negar está ao lado de Permitir, sai sem confirmação e fecha quando era o último', async () => {
  const app = await abrir([CARD])
  app.botao(/^\s*Negar$/).onclick()
  await app.esperar()
  assert.equal(app.confirmacoes, 0)
  assert.match(app.texto(), /Negado\./)
  assert.equal(app.tg.fechado, false, 'dá tempo de ler o resultado')
  await app.lerResultado()
  assert.equal(app.chamadas.find((c) => /cards-answer/.test(c.url)).body.decision, 'd')
  assert.equal(app.tg.fechado, true)
})

test('com outro pedido esperando, mostra a lista em vez de fechar', async () => {
  const app = await abrir([{ ...CARD, id: 'c2' }])
  app.botao(/^\s*Permitir$/).onclick()
  await app.esperar()
  assert.equal(app.confirmacoes, 1)
  assert.equal(app.tg.fechado, false)
  assert.equal(app.chamadas.filter((c) => /pending/.test(c.url)).length >= 2, true)
})

test('sessão parada não segura a tela aberta', async () => {
  const app = await abrir([{ ...CARD, id: 'c3', kind: 'stopped' }])
  app.botao(/^\s*Negar$/).onclick()
  await app.esperar()
  await app.lerResultado()
  assert.equal(app.tg.fechado, true)
})

test('elemento escondido some mesmo com display próprio, e o aviso fica acima das folhas', () => {
  const css = readFileSync(new URL('../miniapp/web/app.css', import.meta.url), 'utf-8')
  assert.match(css, /\[hidden\] \{ display: none !important; \}/)
  const z = (sel) => Number(css.slice(css.indexOf(sel)).match(/z-index: (\d+)/)[1])
  assert.ok(z('#toast {') > z('.sheet-backdrop {'))
})
