// O que espera o dono vem primeiro, no Início e em Ações, e fica a um toque da decisão.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })
const sessao = (id, mais) => ({ sessionId: id, cwd: 'C:/x/' + id, status: 'running', activity: 'busy', links: [], ...mais })
const pedido = (id, kind, sessionId, mais) => ({ id, kind, sessionId, ...mais })

async function abrir(tela, rotas) {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: async (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return typeof rotas[rota] === 'function' ? rotas[rota]() : rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

const titulos = (app, sel) => app.tela().querySelectorAll(sel).map((n) => n.textContent.trim())
const inicio = (cards) => ({ dashboard: ok({ sessions: [sessao('s1', { activity: 'waiting', pending: cards.length })] }), pending: ok({ cards }),
  'cards/p1': ok({ id: 'p1', kind: 'permission', state: 'open', sessionId: 's1', options: ['a', 'd'], payload: { tool: 'Bash', tier: 'low', text: 'ls' } }) })

test('Início põe na frente quem espera o dono, depois quem parou sem terminar, e mantém o resto na ordem', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [
    sessao('um'), sessao('feita', { activity: 'idle', outcome: 'completed' }), sessao('travada', { activity: 'idle', outcome: 'needs_user' }),
    sessao('espera', { activity: 'waiting', pending: 1 }), sessao('incompleta', { activity: 'idle', outcome: 'incomplete' })] }) })
  assert.deepEqual(titulos(app, '.session-title'), ['espera', 'travada', 'incompleta', 'um', 'feita'])
})

test('Decidir é a única ação de destaque da sessão que espera, antes do modo', async () => {
  const app = await abrir('home', inicio([pedido('p1', 'permission', 's1')]))
  const card = app.tela().querySelector('.session-card')
  const botoes = card.querySelectorAll('button,select').map((n) => (n.tagName === 'SELECT' ? 'modo' : n.textContent.trim()))
  assert.deepEqual(botoes.slice(0, 2), ['Decidir', 'modo'])
  assert.equal(card.querySelectorAll('.btn-primary,.btn-chip-primary').length, 1)
})

test('sessão que não espera não tem Decidir', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [sessao('s1')] }) })
  assert.equal(!!app.botao(/Decidir/), false)
})

test('com um pedido só, Decidir abre o próprio pedido', async () => {
  const app = await abrir('home', inicio([pedido('p1', 'permission', 's1'), pedido('x', 'question', 'outra'),
    pedido('sug', 'suggestion', 's1')]))
  await app.botao(/Decidir/).onclick(); await app.esperar()
  assert.ok(app.botao(/^\s*Permitir$/), app.texto())
})

test('com vários, ou se a consulta falhar, Decidir abre Ações', async () => {
  const varios = await abrir('home', inicio([pedido('p1', 'permission', 's1'), pedido('p2', 'question', 's1')]))
  await varios.botao(/Decidir \(2\)/).onclick(); await varios.esperar()
  assert.equal(varios.tela().querySelectorAll('.action-card').length, 2)
  let cair = false
  const rotas = inicio([pedido('p1', 'permission', 's1')])
  const falha = await abrir('home', { ...rotas, pending: () => (cair ? { status: 500, json: null } : rotas.pending) })
  cair = true
  await falha.botao(/Decidir/).onclick(); await falha.esperar()
  assert.equal(falha.doc.getElementById('badge').textContent, 'Ações')
})

test('a resposta que chega depois de sair do Início não troca a tela', async () => {
  let soltar
  const rotas = inicio([pedido('p1', 'permission', 's1')])
  let segurar = false
  const app = await abrir('home', { ...rotas, pending: () => (segurar ? new Promise((r) => { soltar = () => r(rotas.pending) }) : rotas.pending) })
  segurar = true
  app.botao(/Decidir/).onclick(); await app.esperar()
  segurar = false
  app.doc.getElementById('tabs').querySelectorAll('button').find((b) => /Status/.test(b.textContent)).onclick()
  await app.esperar()
  soltar(); await app.esperar()
  assert.equal(app.doc.getElementById('badge').textContent, 'Status')
})

test('em Ações, o destaque fica só no que espera o dono', async () => {
  const app = await abrir('actions', { sessions: ok({ sessions: [] }), pending: ok({ cards: [
    pedido('a', 'permission', 's1'), pedido('b', 'question', 's1'), pedido('p', 'plan', 's1'),
    pedido('st', 'session_stopped', 's1'), pedido('su', 'suggestion', 's1', { label: 'X' })] }) })
  const destaque = app.tela().querySelectorAll('.action-card').map((n) => n.querySelectorAll('.btn-primary,.action-open-primary').length)
  assert.deepEqual(destaque, [1, 1, 1, 0, 0])
})

test('card que muda de lugar não perde o foco', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [] }) })
  const { doc } = app
  const pai = doc.createElement('div')
  doc.body.appendChild(pai)
  const item = (key) => ({ key, build: () => doc.createElement('button') })
  app.win.GK_SYNC.reconcile(pai, [item('a'), item('b')])
  const b = pai.childNodes[1]
  b.focus()
  // O navegador tira o foco de um nó movido; o DOM de teste não.
  const inserir = pai.insertBefore.bind(pai)
  pai.insertBefore = (no, ref) => { if (doc.activeElement === no) doc.activeElement = doc.body; return inserir(no, ref) }
  app.win.GK_SYNC.reconcile(pai, [item('b'), item('a')])
  assert.equal(pai.childNodes[0], b)
  assert.equal(doc.activeElement, b)
})

test('o foco segue o mesmo controle quando Decidir aparece no card', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [] }) })
  const { doc } = app
  const pai = doc.createElement('div')
  doc.body.appendChild(pai)
  const card = (nomes) => [{ key: 'c', data: nomes, build: () => {
    const caixa = doc.createElement('div')
    nomes.forEach((n) => { const b = doc.createElement('button'); b.textContent = n; caixa.appendChild(b) })
    return caixa
  } }]
  app.win.GK_SYNC.reconcile(pai, card(['Enviar', 'Pausar']))
  pai.childNodes[0].childNodes[1].focus()
  app.win.GK_SYNC.reconcile(pai, card(['Decidir', 'Enviar', 'Pausar']))
  assert.equal(doc.activeElement.textContent, 'Pausar')
  app.win.GK_SYNC.reconcile(pai, card(['Decidir', 'Enviar', 'Retomar']))
  assert.equal(doc.activeElement.textContent, 'Retomar', 'o rótulo mudou: vale a posição')
})

test('com um painel aberto, a resposta de Decidir não tira a pessoa dele', async () => {
  let soltar, segurar = false
  const rotas = inicio([pedido('p1', 'permission', 's1')])
  const app = await abrir('home', { ...rotas, pending: () => (segurar ? new Promise((r) => { soltar = () => r(rotas.pending) }) : rotas.pending) })
  segurar = true
  const botao = app.botao(/Decidir/)
  assert.match(botao.getAttribute('aria-label'), /^Decidir · .*s1/)
  botao.onclick(); await app.esperar()
  app.win.__gkSheetOpen = true
  soltar(); await app.esperar()
  assert.equal(app.doc.getElementById('badge').textContent, 'Início')
  assert.equal(botao.disabled, false)
})

test('cartão da sessão dá o aval do projeto com confirmação e o retira sem perguntar', async () => {
  const auto = (state, enabled) => ({ enabled, enabledPinned: enabled, floor: 'open', floorPinned: enabled, policy: { state, digest: 'd1', asks: 'total' } })
  const app = await abrir('home', { dashboard: ok({ sessions: [sessao('s1', { auto: auto('deny', false) })] }),
    'sessions-policy/s1': () => ok({ auto: auto(app.chamadas.filter((c) => c.method === 'POST').at(-1).body.value, true) }) })
  const perguntas = []
  app.win.Telegram.WebApp.showConfirm = (texto, cb) => { perguntas.push(texto); cb(true) }
  await app.botao(/Dar aval ao projeto/).onclick(); await app.esperar()
  assert.match(perguntas[0], /Autônomo total/)
  await app.botao(/Retirar aval do projeto/).onclick(); await app.esperar()
  assert.equal(perguntas.length, 1)
  assert.deepEqual(app.chamadas.filter((c) => c.method === 'POST').map((c) => c.body), [{ value: 'allow', digest: 'd1' }, { value: 'deny', digest: 'd1' }])
})
