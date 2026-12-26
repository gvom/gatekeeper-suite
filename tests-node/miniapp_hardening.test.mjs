// Fricções dos fluxos principais: pergunta que não pula, Live que não afirma o que não sabe, títulos em ordem.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas = {}, extra = '') {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + extra + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: async (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return typeof rotas[rota] === 'function' ? rotas[rota]() : rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

const pergunta = (t) => ({ question: t, header: t, options: [{ label: 'Sim' }, { label: 'Não' }] })
const card = (mais) => ok({ id: 'c1', state: 'open', sessionId: 's1', options: [], payload: {}, ...mais })
const PERGUNTAS = { 'cards/c1': card({ kind: 'question', payload: { questions: ['P1', 'P2', 'P3'].map(pergunta) } }) }
const abrirPergunta = () => abrir('question', PERGUNTAS, '&card=c1')
const atual = (app) => app.tela().querySelector('.q-title').textContent
const opcao = (app, re) => app.tela().querySelector('.q-options').childNodes.find((n) => re.test(n.textContent))
const temEspera = (app, ms) => app.disparar(ms).then(() => true, () => false)

test('responder avança sozinho uma pergunta', async () => {
  const app = await abrirPergunta()
  opcao(app, /Sim/).onclick()
  assert.equal(atual(app), 'P1')
  await app.disparar(220)
  assert.equal(atual(app), 'P2')
})

test('responder e tocar logo em Próxima avança uma pergunta, não duas', async () => {
  const app = await abrirPergunta()
  opcao(app, /Sim/).onclick()
  app.botao(/Próxima/).onclick()
  await temEspera(app, 220)
  assert.equal(atual(app), 'P2')
})

test('trocar de ideia antes do avanço não pula nada', async () => {
  const app = await abrirPergunta()
  opcao(app, /Sim/).onclick()
  opcao(app, /Outro/).onclick()
  await temEspera(app, 220)
  assert.equal(atual(app), 'P1', 'abriu o campo de texto: espera a pessoa escrever')
})

test('Live mostra que está carregando, e só depois que não há nada', async () => {
  let soltar
  const app = await abrir('live', { 'live/s1': () => new Promise((r) => { soltar = () => r(ok({ text: '', cwd: 'C:/x', status: 'busy' })) }) }, '&session=s1')
  const terminal = () => app.tela().querySelector('.live-terminal').textContent
  assert.equal(terminal(), 'Carregando…')
  soltar(); await app.esperar()
  assert.equal(terminal(), 'Nada no terminal ainda.')
})

test('Live que falha explica no lugar do texto, e uma falha depois não apaga o que já foi lido', async () => {
  let resposta = { status: 500, json: null }
  let app = await abrir('live', { 'live/s1': () => resposta }, '&session=s1')
  const terminal = () => app.tela().querySelector('.live-terminal').textContent
  assert.match(terminal(), /erro interno/)
  assert.doesNotMatch(app.texto(), /Nada no terminal|Carregando/)
  resposta = ok({ text: 'linha 1', cwd: 'C:/x', status: 'busy' })
  app = await abrir('live', { 'live/s1': () => resposta }, '&session=s1')
  resposta = { status: 500, json: null }
  await app.disparar(3000)
  assert.equal(terminal(), 'linha 1')
})

// Níveis dos títulos da página, começando pelo nome da tela no topo.
function niveis(app) {
  const topo = app.doc.getElementById('badge')
  const lista = topo.hidden ? [] : [1]
  return lista.concat(app.tela().querySelectorAll('h1,h2,h3,h4').map((n) => Number(n.tagName.slice(1))))
}

test('cada tela tem um título principal e não salta níveis', async () => {
  const sessoes = ok({ sessions: [{ sessionId: 's1', cwd: 'C:/x/um', activity: 'idle', links: [] }] })
  const plano = ok({ plan: '## Contexto\n\nTexto.\n\n### Detalhe\n\n## Fase 1', hash: 'h', round: 1 })
  const telas = {
    home: [{ dashboard: sessoes }],
    actions: [{ pending: ok({ cards: [{ id: 'c1', kind: 'question', sessionId: 's1' }] }), sessions: sessoes }],
    permission: [{ 'cards/c1': card({ kind: 'permission', options: ['a', 'd'], payload: { tool: 'Bash', tier: 'low', text: 'ls' } }) }, '&card=c1'],
    question: [PERGUNTAS, '&card=c1'],
    plan: [{ 'cards/c1': card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } }), 'plan/session/s1': plano }, '&card=c1'],
    session_stopped: [{ 'cards/c1': card({ kind: 'session_stopped', payload: { reason: 'Parou.', pending: ['Fase 2'] } }) }, '&card=c1'],
    decisions: [{ decisions: ok({ days: 7, items: [], rules: [{ id: 'r', project: 'x', command: 'npm test', expires: 9e9 }] }) }],
  }
  for (const [tela, [rotas, extra]] of Object.entries(telas)) {
    const n = niveis(await abrir(tela, rotas, extra))
    assert.equal(n.filter((x) => x === 1).length, 1, tela + ': um h1, veio ' + n)
    assert.ok(n.length > 1, tela + ': sem títulos de seção')
    n.forEach((x, i) => assert.ok(i === 0 ? x === 1 : x <= n[i - 1] + 1, tela + ': ' + n))
  }
})

test('título do plano continua título, com o botão de anotar dentro dele', async () => {
  const app = await abrir('plan', { 'cards/c1': card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } }),
    'plan/session/s1': ok({ plan: '# Migrar', hash: 'h', round: 1 }) }, '&card=c1')
  const titulo = app.tela().querySelector('.plan-heading')
  assert.equal(titulo.getAttribute('role'), null)
  const botao = titulo.querySelector('span')
  assert.equal(botao.getAttribute('role'), 'button')
  botao.onkeydown({ key: 'Enter', target: botao, preventDefault() {} })
  assert.equal(app.win.__gkSheetOpen, true)
  app.win.GK_CLOSE_SHEET()
  titulo.onclick({ target: titulo })
  assert.equal(app.win.__gkSheetOpen, true)
})

test('a tela de decisões não repete o próprio título numa seção', async () => {
  const app = await abrir('decisions', { decisions: ok({ days: 7, items: [], rules: [{ id: 'r', project: 'x', command: 'npm test', expires: 9e9 }] }) })
  const textos = app.tela().querySelectorAll('h1,h2').map((n) => n.textContent)
  assert.equal(new Set(textos).size, textos.length, textos.join(' | '))
})
