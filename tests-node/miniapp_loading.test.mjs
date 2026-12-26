// Abertura: os dados da primeira tela saem junto com o whoami, sem desenhar nada antes dele.
import test from 'node:test'
import assert from 'node:assert/strict'
import { statSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const API = 'https://x-y.trycloudflare.com'
const caminho = (c) => c.url.split('/v1/miniapp/')[1]
const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

// `whoami` só responde quando o teste solta.
function abrir(tela, extra = '', who = ok({ protocol_version: 1, api_url: '' })) {
  let soltar
  const preso = new Promise((r) => { soltar = () => r(who) })
  const app = abrirMiniApp({
    hash: '#screen=' + tela + extra + '&api=' + encodeURIComponent(API),
    rota: (url) => (/whoami/.test(url) ? preso : { status: 500, json: null }),
  })
  return { app, soltar }
}

for (const [tela, extra, rota] of [['home', '', 'dashboard'], ['', '', 'dashboard'], ['actions', '', 'pending'],
  ['status', '', 'overview'], ['config', '', 'config'], ['permission', '&card=c1', 'cards/c1'], ['plan', '&card=c1', 'cards/c1'],
  ['question', '&card=c1', 'cards/c1'], ['session_stopped', '&card=c1', 'cards/c1'], ['live', '&session=s1', 'live/s1']]) {
  test(`${tela || 'sem tela'}: ${rota} sai com o whoami e não é pedido duas vezes`, async () => {
    const { app, soltar } = abrir(tela, extra)
    await app.iniciar()
    assert.deepEqual(app.chamadas.map(caminho), ['whoami', rota])
    assert.match(app.texto(), /Conectando/, 'nada aparece antes da conferência')
    soltar(); await app.esperar()
    assert.equal(app.chamadas.filter((c) => caminho(c) === rota).length, 1)
  })
}

test('servidor que não confere: os dados pedidos antes não chegam à tela', async () => {
  const { app, soltar } = abrir('home', '', ok({ protocol_version: 1, api_url: 'https://outro.trycloudflare.com' }))
  await app.iniciar(); soltar(); await app.esperar()
  assert.match(app.texto(), /inválido ou antigo/)
})

test('endereço recusado não recebe pedido nenhum', async () => {
  const app = abrirMiniApp({ hash: '#screen=home&api=https%3A%2F%2Fmau.example', rota: () => ok({}) })
  await app.iniciar()
  assert.equal(app.chamadas.length, 0)
})

test('a ilustração do estado vazio é leve', () => {
  assert.ok(statSync(new URL('../miniapp/web/empty.svg', import.meta.url)).size < 45000)
})
