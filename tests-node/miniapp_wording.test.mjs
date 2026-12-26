// Um nome para cada ação, uma saída principal na falha e nenhum jargão de dentro do código.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const web = (nome) => readFileSync(new URL('../miniapp/web/' + nome, import.meta.url), 'utf-8')
const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas, versao = 1) {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: async (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: versao, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

test('na falha, tentar de novo é a ação principal e fechar é secundária', async () => {
  const app = await abrir('home', { dashboard: { status: 500, json: null } })
  assert.ok(app.botao(/Tentar de novo/))
  assert.equal(app.doc.getElementById('btn-close').className, 'btn-secondary')
})

test('sem nova tentativa possível, fechar é a única ação e fica em destaque', async () => {
  const app = await abrir('home', {}, 99)
  assert.equal(!!app.botao(/Tentar de novo/), false)
  assert.match(app.texto(), /versões diferentes/)
  assert.equal(app.doc.getElementById('btn-close').className, 'btn-primary')
})

test('Retomar tira da pausa; no Histórico, a ação é Reabrir', async () => {
  const item = { sessionId: 's1', title: 'Tarefa', project: 'p', state: 'incomplete', startedAt: 1, lastAt: 2, canReopen: true }
  const app = await abrir('history', { 'sessions-history/all-0': ok({ enabled: true, items: [item], next: null }) })
  assert.ok(app.botao(/^Reabrir$/))
  assert.doesNotMatch(app.texto(), /Retomar/)
})

test('os textos das telas não usam nomes internos', () => {
  for (const nome of ['app.js', 'screens_sessions.js', 'screens_status.js', 'screens_read.js', 'screens_history.js']) {
    const textos = web(nome).split('var T = {')[1].split('\n  };')[0].match(/'[^'\n]*'/g).join('\n')
    for (const jargao of [/\bbroker\b/i, /\bdaemon\b/i, /link_send/, /próximo prompt|next prompt/i, /reset do limite/, / -- /, /\bpr[ao] (?:cima|baixo|desligar)\b/]) {
      assert.doesNotMatch(textos, jargao, nome)
    }
  }
})
