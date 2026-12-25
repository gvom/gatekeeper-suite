// Tempo real: consulta barata de versões, busca só da seção que mudou, sem tirar o que está em uso.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const HOST = 'https://x-y.trycloudflare.com'
const hash = (screen, extra = '') => '#screen=' + screen + extra + '&api=' + encodeURIComponent(HOST)
const sessao = (id, mais = {}) => ({ sessionId: id, cwd: 'C:/x/' + id, status: 'running', activity: 'busy', elapsedS: 61, tokens: 10, ...mais })

// Servidor de mentira com versões: `mudar(secao)` faz a próxima consulta acusar a seção.
function servidor(rotas) {
  const v = {}
  const versao = (s) => 'a' + (v[s] || 0)
  const srv = { rotas, mudar: (s) => { v[s] = (v[s] || 0) + 1 }, consultas: 0,
    rota: async (url) => {
      const [rota, busca] = url.split('/v1/miniapp/')[1].split('?')
      if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
      if (rota === 'changes') {
        srv.consultas += 1
        srv.busca = new URLSearchParams(busca)
        if (srv.rotas.changes) return srv.rotas.changes()
        const [secao, tem] = srv.busca.get('since').split(':')
        return { status: 200, json: { ok: true, versions: { [secao]: versao(secao) }, changed: tem === versao(secao) ? [] : [secao] } }
      }
      const [secao, dar] = srv.rotas[rota] || []
      if (!dar) return { status: 404, json: null }
      const r = dar()
      return typeof r.status === 'number' ? r : { status: 200, json: { ok: true, ...r, version: versao(secao) } }
    } }
  return srv
}
const buscas = (app, nome) => app.chamadas.filter((c) => c.url.split('/v1/miniapp/')[1].split('?')[0] === nome).length
const card = (mais) => ({ id: 'c1', kind: 'plan', state: 'open', sessionId: 's1', options: ['execute', 'modify'], payload: { hash: 'h1' }, ...mais })
const PLANO = { plan: '# Plano\n\nFazer.', hash: 'h1', round: 1 }

test('seção que não mudou não é buscada de novo; a que mudou, sim', async () => {
  const srv = servidor({ dashboard: ['home', () => ({ usage: {}, sessions: [sessao('um')] })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
  await app.iniciar()
  for (let i = 0; i < 3; i += 1) assert.ok(await app.disparar(3000), 'consulta a cada 3 s')
  assert.equal(srv.consultas, 3)
  assert.equal(buscas(app, 'dashboard'), 1)
  srv.mudar('home')
  await app.disparar(3000)
  assert.equal(buscas(app, 'dashboard'), 2)
  await app.disparar(3000)
  assert.equal(buscas(app, 'dashboard'), 2)
})

test('tela escondida não consulta', async () => {
  const srv = servidor({ dashboard: ['home', () => ({ sessions: [] })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
  await app.iniciar()
  app.doc.hidden = true
  await app.disparar(3000)
  assert.equal(srv.consultas, 0)
})

test('Home troca só o card que mudou e devolve o foco', async () => {
  let lista = [sessao('um'), sessao('dois')]
  const srv = servidor({ dashboard: ['home', () => ({ usage: {}, sessions: lista })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
  await app.iniciar()
  const [um, dois] = app.tela().querySelectorAll('.session-card')
  dois.querySelector('select').focus()
  lista = [sessao('tres'), sessao('um', { elapsedS: 62.5 }), sessao('dois', { goal: 'novo objetivo' })]
  srv.mudar('home')
  await app.disparar(3000)
  const depois = app.tela().querySelectorAll('.session-card')
  assert.equal(depois.length, 3)
  assert.equal(depois[1], um, 'card igual é o mesmo nó')
  assert.notEqual(depois[2], dois)
  assert.match(depois[2].textContent, /novo objetivo/)
  assert.equal(app.doc.activeElement, depois[2].querySelector('select'))
})

test('Home com campo em edição avisa e só redesenha depois', async () => {
  let lista = [sessao('um')]
  const srv = servidor({ dashboard: ['home', () => ({ sessions: lista })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
  await app.iniciar()
  app.win.__gkSheetOpen = true
  lista = [sessao('um', { goal: 'mudou' })]
  srv.mudar('home')
  await app.disparar(3000)
  assert.doesNotMatch(app.texto(), /mudou/)
  assert.equal(buscas(app, 'dashboard'), 1)
  assert.ok(app.doc.getElementById('sync-notice'), 'sem aviso de novidade')
  app.win.__gkSheetOpen = false
  await app.disparar(3000)
  assert.match(app.texto(), /mudou/)
  assert.equal(app.doc.getElementById('sync-notice'), null)
})

test('backend sem a rota: volta ao intervalo antigo, sem erro e sem insistir', async () => {
  for (const resposta of [{ status: 404, json: null }, { status: 200, json: { ok: true } }]) {
    const srv = servidor({ changes: () => resposta, dashboard: ['home', () => ({ sessions: [sessao('um')] })] })
    const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
    await app.iniciar()
    await app.disparar(3000)
    assert.equal(await app.disparar(3000), false, 'não consulta mais')
    assert.ok(await app.disparar(5000))
    assert.equal(buscas(app, 'dashboard'), 2)
    assert.equal(srv.consultas, 1)
    assert.equal(app.doc.getElementById('toast'), null)
    assert.match(app.texto(), /um/)
  }
})

test('servidor fora do ar por um momento não vira backend antigo', async () => {
  let cair = true
  const srv = servidor({ dashboard: ['home', () => ({ sessions: [] })] })
  srv.rotas.changes = () => ({ status: 500, json: null })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('home') })
  await app.iniciar()
  await app.disparar(3000)
  cair = false; srv.rotas.changes = undefined; srv.mudar('home')
  assert.equal(await app.disparar(5000), false)
  assert.ok(await app.disparar(6000), 'recua e consulta de novo')
  assert.equal(buscas(app, 'dashboard'), 2)
  assert.equal(cair, false)
})

test('Ações mostra pedido novo sem recarregar os que já estavam', async () => {
  let cards = [{ id: 'c1', kind: 'question', sessionId: 's1' }]
  const srv = servidor({ pending: ['actions', () => ({ cards })], sessions: ['actions', () => ({ sessions: [sessao('s1')] })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('actions') })
  await app.iniciar()
  const antigo = app.tela().querySelector('.action-card')
  cards = [...cards, { id: 'c2', kind: 'permission', sessionId: 's1' }]
  srv.mudar('actions')
  await app.disparar(3000)
  const agora = app.tela().querySelectorAll('.action-card')
  assert.equal(agora.length, 2)
  assert.equal(agora[0], antigo)
  cards = []
  srv.mudar('actions')
  await app.disparar(3000)
  assert.equal(app.tela().querySelectorAll('.action-card').length, 0)
  assert.ok(app.tela().querySelector('.empty-state'))
})

test('plano anotado e decidido fora: avisa e mantém o rascunho', async () => {
  let atual = card()
  const srv = servidor({ 'cards/c1': ['card', () => atual], 'plan/session/s1': ['', () => (atual.state === 'open' ? PLANO : { status: 404, json: null })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('plan', '&card=c1') })
  await app.iniciar()
  const campo = app.tela().querySelector('.general-box').querySelector('textarea')
  campo.value = 'meu comentário'; campo.oninput()
  atual = card({ state: 'answered' })
  srv.mudar('card')
  await app.disparar(3000)
  assert.equal(srv.busca.get('card'), 'c1')
  assert.equal(app.tela().querySelector('.general-box').querySelector('textarea'), campo)
  assert.equal(campo.value, 'meu comentário')
  const aviso = app.doc.getElementById('sync-notice')
  assert.match(aviso.textContent, /já.*decidido/i)
  await aviso.querySelector('button').onclick(); await app.esperar()
  assert.match(app.texto(), /já.*decidido/i)
  assert.equal(app.botao(/Executar/), undefined)
  assert.equal(app.doc.getElementById('sync-notice'), null)
})

test('plano sem anotação: decidido fora troca a tela sozinho', async () => {
  let atual = card()
  const srv = servidor({ 'cards/c1': ['card', () => atual], 'plan/session/s1': ['', () => PLANO] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('plan', '&card=c1') })
  await app.iniciar()
  assert.ok(app.botao(/Executar/))
  atual = card({ state: 'closed' })
  srv.mudar('card')
  await app.disparar(3000)
  assert.equal(app.botao(/Executar/), undefined)
  assert.match(app.texto(), /já.*decidido/i)
})

test('pergunta com opção marcada nunca é redesenhada', async () => {
  let atual = card({ kind: 'question', payload: { questions: [{ question: 'Qual?', options: [{ label: 'A' }, { label: 'B' }] }] } })
  const srv = servidor({ 'cards/c1': ['card', () => atual] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('question', '&card=c1') })
  await app.iniciar()
  app.tela().querySelectorAll('.q-option')[1].onclick()
  atual = { ...atual, state: 'consumed' }
  srv.mudar('card')
  await app.disparar(3000)
  assert.ok(app.tela().querySelector('.q-option-on'))
  assert.ok(app.doc.getElementById('sync-notice'))
})

test('permissão respondida no chat aparece como respondida', async () => {
  let atual = card({ kind: 'permission', sessionId: '', options: ['a', 'd'], payload: { tool: 'Bash', text: 'ls' } })
  const srv = servidor({ 'cards/c1': ['card', () => atual] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('permission', '&card=c1') })
  await app.iniciar()
  srv.mudar('card')  // só o estado do modo mudou: continua aberto, nada é redesenhado
  const antes = app.tela().querySelector('.perm-card')
  await app.disparar(3000)
  assert.equal(app.tela().querySelector('.perm-card'), antes)
  atual = { ...atual, state: 'consumed' }
  srv.mudar('card')
  await app.disparar(3000)
  assert.equal(app.tela().querySelector('.perm-card'), null)
})

const config = (valor) => ({ lang: 'pt', categories: ['A', 'B'], essentials: [], settings: [
  { key: 'GATEKEEPER_X', value: valor, category: 'A', kind: 'bool', editable: true },
  { key: 'GATEKEEPER_Y', value: 'true', category: 'B', kind: 'bool', editable: true }] })

test('Configuração em edição só avisa; sem edição troca só a categoria que mudou', async () => {
  let valor = 'true'
  const srv = servidor({ config: ['config', () => config(valor)] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('config') })
  await app.iniciar()
  const [a, b] = app.tela().querySelectorAll('.cat-details')
  a.querySelector('.edit-toggle').onclick()
  valor = 'false'; srv.mudar('config')
  await app.disparar(3000)
  assert.equal(app.tela().querySelectorAll('.cat-details')[0], a)
  assert.equal(buscas(app, 'config'), 1)
  assert.ok(app.doc.getElementById('sync-notice'))
  a.querySelectorAll('.edit-toggle')[1].onclick()  // Cancelar
  await app.esperar()
  const depois = app.tela().querySelectorAll('.cat-details')
  valor = 'true'; srv.mudar('config')
  await app.disparar(3000)
  const fim = app.tela().querySelectorAll('.cat-details')
  assert.notEqual(fim[0], depois[0])
  assert.equal(fim[1], depois[1])
  assert.notEqual(b, fim[1], 'cancelar reconstrói a tela, como antes')
})

test('live busca o texto só quando ele muda', async () => {
  let texto = 'linha 1'
  const srv = servidor({ 'live/s1': ['live', () => ({ text: texto, cwd: 'C:/x', status: 'busy' })] })
  const app = abrirMiniApp({ rota: srv.rota, hash: hash('live', '&session=s1') })
  await app.iniciar()
  assert.match(app.texto(), /linha 1/)
  await app.disparar(3000)
  assert.equal(buscas(app, 'live/s1'), 1)
  assert.equal(srv.busca.get('session'), 's1')
  texto = 'linha 2'; srv.mudar('live')
  await app.disparar(3000)
  assert.match(app.texto(), /linha 2/)
})

test('resposta atrasada de uma tela não mexe na seguinte nem liga consulta nela', async () => {
  let soltar
  const srv = servidor({ config: ['config', () => config('true')], pending: ['actions', () => ({ cards: [] })] })
  const rota = async (url) => {
    const r = await srv.rota(url)
    if (/\/config$/.test(url)) await new Promise((res) => { soltar = res })
    return r
  }
  const app = abrirMiniApp({ rota, hash: hash('config') })
  await app.iniciar()
  app.doc.getElementById('tabs').querySelectorAll('button').find((b) => /Ações/.test(b.textContent)).onclick()
  await app.esperar()
  const antes = app.texto()
  soltar(); await app.esperar()
  assert.equal(app.texto(), antes)
  assert.equal([...app.timers.values()].filter((t) => t.ms === 3000).length, 1)
})

test('pergunta que carrega depois da troca de tela não desenha na tela nova', async () => {
  let soltar
  const srv = servidor({ pending: ['actions', () => ({ cards: [] })],
    'cards/c1': ['card', () => card({ kind: 'question', options: [['a']], payload: { questions: [{ question: 'Qual cor?', options: [{ label: 'a' }] }] } })] })
  const rota = async (url) => {
    const r = await srv.rota(url)
    if (/cards\/c1/.test(url)) await new Promise((res) => { soltar = res })
    return r
  }
  const app = abrirMiniApp({ rota, hash: hash('question', '&card=c1') })
  await app.iniciar()
  app.doc.getElementById('screen').querySelectorAll('button')[0].onclick()
  await app.esperar()
  soltar(); await app.esperar()
  assert.doesNotMatch(app.texto(), /Qual cor/)
})

test('salvar várias configurações termina com um resumo do que gravou e do que falhou', async () => {
  const srv = servidor({ config: ['config', () => ({ ...config('true'), categories: ['A'], settings: config('true').settings.map((s) => ({ ...s, category: 'A' })) })] })
  const respostas = { GATEKEEPER_X: { status: 200, json: { ok: true, needs_restart: true } }, GATEKEEPER_Y: { status: 400, json: { ok: false } } }
  const rota = async (url, opts = {}) => (opts.method === 'POST' && respostas[url.split('/config/')[1]]) || srv.rota(url, opts)
  const app = abrirMiniApp({ rota, hash: hash('config') })
  const perguntas = []
  app.tg.showConfirm = (t, cb) => { perguntas.push(t); cb(false) }
  await app.iniciar()
  const mudar = async () => {
    app.tela().querySelector('.edit-toggle').onclick()
    app.tela().querySelectorAll('.switch').forEach((c) => { c.checked = false; c.onchange() })
    app.tela().querySelector('.edit-toggle').onclick(); await app.esperar()
  }
  await mudar()
  assert.equal(perguntas.length, 1, 'uma pergunta só, no fim')
  assert.match(perguntas[0], /1 salvas\. Não salvas: Y/)
  respostas.GATEKEEPER_X = respostas.GATEKEEPER_Y = { status: 200, json: { ok: true } }
  await mudar()
  assert.match(app.doc.getElementById('toast').textContent, /^2 salvas\.$/)
})
