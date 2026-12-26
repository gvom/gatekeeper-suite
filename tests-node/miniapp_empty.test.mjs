// Tela vazia: diz o que vai aparecer ali e só oferece uma saída que funciona neste computador.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas = {}) {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: async (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  await app.esperar()
  return app
}

const vazio = (app) => app.tela().querySelector('.empty-state')
const inicio = (pastas) => abrir('home', { dashboard: ok({ sessions: [] }), ...(pastas ? { 'sessions-new-dirs': ok(pastas) } : {}) })

test('Início vazio oferece Nova sessão quando o celular pode abrir uma', async () => {
  const app = await inicio({ enabled: true, dirs: ['C:/x/um'] })
  assert.match(vazio(app).textContent, /Nenhuma sessão aberta agora/)
  await app.botao(/^Nova sessão$/).onclick(); await app.esperar()
  assert.equal(app.win.__gkSheetOpen, true)
  assert.ok(app.doc.body.querySelector('.sheet textarea') || app.doc.body.querySelector('textarea'))
})

test('Início vazio não manda tocar em + com a função desligada: mostra como ligar', async () => {
  const app = await inicio({ enabled: false, dirs: [] })
  assert.doesNotMatch(vazio(app).textContent, /toque em \+/)
  assert.equal(!!app.botao(/^Nova sessão$/), false)
  await app.botao(/Como abrir pelo celular/).onclick(); await app.esperar()
  assert.match(app.doc.body.textContent, /configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true/)
})

test('sem pasta conhecida ou sem resposta, o Início vazio fica só com o texto que sempre vale', async () => {
  for (const pastas of [{ enabled: true, dirs: [] }, null]) {
    const app = await inicio(pastas)
    assert.match(vazio(app).textContent, /terminal do computador/)
    assert.equal(vazio(app).querySelectorAll('button').length, 0)
  }
})

test('com sessão aberta, o Início não consulta as pastas', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [{ sessionId: 's1', cwd: 'C:/x', activity: 'idle', links: [] }] }) })
  assert.equal(app.chamadas.filter((c) => /sessions-new-dirs/.test(c.url)).length, 0)
})

test('Ações vazia diz o que vai aparecer', async () => {
  const app = await abrir('actions')
  assert.match(vazio(app).querySelector('h2').textContent, /Nada pendente/)
  assert.match(vazio(app).textContent, /pedidos enviados ao celular aparecem aqui/)
})

test('Histórico separa o primeiro uso de um filtro sem resultado, que tem saída', async () => {
  const pagina = ok({ enabled: true, items: [], next: null })
  const app = await abrir('history', { 'sessions-history/all-0': pagina, 'sessions-history/completed-0': pagina })
  assert.match(vazio(app).textContent, /ficam listadas aqui/)
  assert.equal(!!app.botao(/Ver todas/), false)
  await app.botao(/^Concluídas$/).onclick(); await app.esperar()
  assert.doesNotMatch(vazio(app).textContent, /ficam listadas aqui/)
  await app.botao(/Ver todas/).onclick(); await app.esperar()
  const chip = app.tela().querySelector('.tier-chip')
  assert.equal(chip.getAttribute('aria-pressed'), 'true')
  assert.equal(app.doc.activeElement, chip)
  assert.match(vazio(app).textContent, /ficam listadas aqui/)
})

test('Decisões: sem interrupção leva a Todas, e Todas vazia explica a tela', async () => {
  const app = await abrir('decisions', { decisions: ok({ days: 7, items: [], rules: [] }) })
  assert.match(vazio(app).textContent, /Nada interrompeu/)
  await app.botao(/Ver todas/).onclick(); await app.esperar()
  assert.match(vazio(app).textContent, /com o motivo/)
  assert.equal(!!app.botao(/Ver todas/), false)
  assert.equal(app.tela().querySelectorAll('.tier-chip')[1].getAttribute('aria-pressed'), 'true')
})

test('trocar o filtro com o computador fora avisa em vez de calar', async () => {
  const historico = await abrir('history', { 'sessions-history/all-0': ok({ enabled: true, items: [], next: null }) })
  await historico.botao(/^Concluídas$/).onclick(); await historico.esperar()
  assert.notEqual(historico.doc.getElementById('toast').textContent, '')
})
