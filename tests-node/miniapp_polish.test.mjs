// Acabamento: cor e peso iguais para o mesmo significado em todas as telas.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas) {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

test('decisão negada usa a cor de negada, não a de "aguardando você"', async () => {
  const item = { id: 'd1', decision: 'deny', tool: 'Bash', command: 'rm -rf x', project: 'p', ts: 1, reason: '' }
  const app = await abrir('decisions', { decisions: ok({ items: [item], rules: [], days: 7, version: 'v' }) })
  const chip = app.tela().querySelector('.decision-card').querySelector('.chip-activity')
  assert.match(chip.textContent, /Negada/)
  assert.equal(chip.classList.contains('chip-activity-waiting'), false)
  assert.equal(chip.classList.contains('chip-activity-reset'), true)
})

test('desfazer não compete com a ação principal da Configuração', async () => {
  const app = await abrir('config', { config: ok({ lang: 'pt', items: [], settings: [] }) })
  assert.match(app.botao(/Desfazer última/).className, /btn-secondary/)
})
