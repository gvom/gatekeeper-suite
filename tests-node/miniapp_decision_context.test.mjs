// O que o dono vê ao decidir pelo celular: projeto, risco, envio, rascunho, conexão e teclado.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const HOST = 'https://x-y.trycloudflare.com'
const hash = (tela, extra = '') => '#screen=' + tela + extra + '&api=' + encodeURIComponent(HOST)
const card = (mais = {}) => ({ id: 'c1', kind: 'permission', state: 'open', sessionId: '3f9a1c22-0000', project: 'checkout-api',
  options: ['a', 'd', 'l'], payload: { tool: 'Bash', tier: 'high', text: 'rm -rf dist', detail: 'rm -rf dist' }, ...mais })
const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas = {}, extra = '&card=c1', selecao) {
  const app = abrirMiniApp({ hash: hash(tela, extra), rota: async (url, opts = {}) => {
    const rota = url.split('/v1/miniapp/')[1].split('?')[0]
    for (const chave of [(opts.method || 'GET') + ' ' + rota, rota]) {
      if (rotas[chave]) return typeof rotas[chave] === 'function' ? rotas[chave]() : rotas[chave]
    }
    return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
  } })
  if (selecao) app.win.getSelection = selecao
  app.perguntas = []
  app.responder = true
  app.tg.showConfirm = (t, cb) => { app.perguntas.push(t); cb(app.responder) }
  await app.iniciar()
  return app
}

test('permissão, pergunta e plano dizem o projeto e a sessão', async () => {
  const telas = {
    permission: card(),
    question: card({ kind: 'question', payload: { questions: [{ question: 'Qual?', options: [{ label: 'A' }] }] } }),
    plan: card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } }),
  }
  for (const [tela, c] of Object.entries(telas)) {
    const app = await abrir(tela, { 'cards/c1': ok(c), ['plan/session/' + c.sessionId]: ok({ plan: '# P', hash: 'h', round: 1 }) })
    assert.equal(app.tela().querySelector('.card-origin').textContent, 'checkout-api · 3f9a1c22', tela)
  }
})

test('PC antigo, sem o projeto, mostra a sessão; sem sessão, nada', async () => {
  let app = await abrir('permission', { 'cards/c1': ok(card({ project: undefined })) })
  assert.equal(app.tela().querySelector('.card-origin').textContent, 'Sessão 3f9a1c22')
  app = await abrir('permission', { 'cards/c1': ok(card({ project: '', sessionId: '' })) })
  assert.equal(app.tela().querySelector('.card-origin'), null)
})

test('risco alto repete risco, projeto e comando na confirmação', async () => {
  const app = await abrir('permission', { 'cards/c1': ok(card()) })
  assert.match(app.tela().querySelector('.perm-risk-high').textContent, /^Risco alto$/i)
  app.responder = false
  await app.botao(/^\s*Permitir$/).onclick()
  assert.match(app.perguntas[0], /Risco alto em checkout-api[\s\S]*Bash: rm -rf dist[\s\S]*mesmo assim/i)
  assert.equal(app.chamadas.some((c) => c.method === 'POST'), false)
})

test('risco máximo (veto) recebe a confirmação forte e texto legível', async () => {
  const app = await abrir('permission', { 'cards/c1': ok(card({ payload: { tool: 'Bash', tier: 'veto', text: 'sudo rm -rf /x', detail: 'sudo rm -rf /x' } })) })
  assert.match(app.tela().querySelector('.perm-risk-veto').textContent, /^Risco máximo$/i)
  app.responder = false
  await app.botao(/^\s*Permitir$/).onclick()
  assert.match(app.perguntas[0], /Risco máximo em checkout-api[\s\S]*sudo rm -rf \/x/i)
})

test('confirmação cabe no diálogo do Telegram e diz que o comando foi cortado', async () => {
  const longo = 'curl $& ' + 'x'.repeat(600)
  const app = await abrir('permission', { 'cards/c1': ok(card({ project: 'p'.repeat(90), payload: { tool: 'Bash', tier: 'critical', text: longo, detail: longo } })) })
  app.responder = false
  await app.botao(/^\s*Permitir$/).onclick()
  assert.ok(app.perguntas[0].length <= 256, String(app.perguntas[0].length))
  assert.match(app.perguntas[0], /curl \$& x+…/)
})

test('durante o envio os botões travam; a falha devolve os botões e explica', async () => {
  let soltar
  const app = await abrir('permission', { 'cards/c1': ok(card()),
    'POST cards-answer/c1': () => new Promise((r) => { soltar = () => r({ status: 500, json: null }) }) })
  app.botao(/^\s*Negar$/).onclick(); await app.esperar()
  assert.ok(app.botao(/Enviando…/).disabled)
  assert.ok(app.botao(/^\s*Negar$/).disabled)
  soltar(); await app.esperar()
  assert.equal(app.botao(/^\s*Negar$/).disabled, false)
  assert.ok(app.botao(/^\s*Permitir$/))
  const aviso = app.doc.getElementById('toast').textContent
  assert.match(aviso, /erro interno/)
  assert.doesNotMatch(aviso, /HTTP|network|500/)
})

test('prazo: a tela diz o que acontece se ele passar', async () => {
  const prazo = Date.now() / 1000 + 600
  let app = await abrir('permission', { 'cards/c1': ok(card({ deadline: prazo })) })
  assert.match(app.texto(), /a decisão fica no terminal/)
  app = await abrir('permission', { 'cards/c1': ok(card()) })
  assert.doesNotMatch(app.texto(), /a decisão fica no terminal/)
})

test('Voltar do Telegram volta de tela, e fecha antes o painel aberto', async () => {
  const app = await abrir('plan', { 'cards/c1': ok(card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } })),
    'plan/session/3f9a1c22-0000': ok({ plan: 'Fazer A.', hash: 'h', round: 1 }), dashboard: ok({ sessions: [] }) })
  assert.equal(app.tg.BackButton.visivel, true)
  app.tela().querySelector('.plan-block').onclick()
  assert.equal(app.win.__gkSheetOpen, true)
  app.tg.BackButton.tocar(); await app.esperar()
  assert.equal(app.win.__gkSheetOpen, false)
  assert.ok(app.tela().querySelector('.plan-doc'), 'só o painel fechou')
  app.tg.BackButton.tocar(); await app.esperar()
  assert.equal(app.tela().querySelector('.plan-doc'), null)
  assert.equal(app.tg.BackButton.visivel, false, 'no Início não há para onde voltar')
})

test('comentário digitado sobrevive a fechar o painel; Cancelar joga fora', async () => {
  const app = await abrir('plan', { 'cards/c1': ok(card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } })),
    'plan/session/3f9a1c22-0000': ok({ plan: 'Fazer A.', hash: 'h', round: 1 }) })
  const noCorpo = (re) => app.doc.body.querySelectorAll('button').find((b) => re.test(b.textContent))
  const compor = () => {
    app.tela().querySelector('.plan-block').onclick()
    noCorpo(/Comentar/).onclick()
    return app.doc.querySelector('.sheet').querySelector('textarea')
  }
  compor().digitar('trocar a ordem')
  noCorpo(/Fechar/).onclick()
  assert.equal(compor().value, 'trocar a ordem')
  noCorpo(/Cancelar/).onclick()
  assert.equal(compor().value, '')
})

test('rascunho de um trecho não aparece em outro trecho do mesmo bloco', async () => {
  let trecho = ''
  let no
  const selecao = () => ({ isCollapsed: !trecho, anchorNode: no, toString: () => trecho, removeAllRanges() { trecho = '' } })
  const plano = await abrir('plan', { 'cards/c1': ok(card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } })),
    'plan/session/3f9a1c22-0000': ok({ plan: 'Fazer A e depois B.', hash: 'h', round: 1 }) }, '&card=c1', selecao)
  no = plano.tela().querySelector('.plan-block')
  no.contains = (x) => x === no
  const compor = (texto) => {
    trecho = texto
    plano.doc.listeners.selectionchange.forEach((f) => f())
    plano.doc.querySelector('.selection-note').onclick()
    plano.doc.body.querySelectorAll('button').find((b) => /Comentar/.test(b.textContent)).onclick()
    return plano.doc.querySelector('.sheet').querySelector('textarea')
  }
  compor('Fazer A').digitar('só do A')
  plano.win.GK_CLOSE_SHEET()
  assert.equal(compor('depois B').value, '')
  plano.win.GK_CLOSE_SHEET()
  assert.equal(compor('Fazer A').value, 'só do A')
})

test('painel aberto numa aba mostra o Voltar do Telegram, e fechar o esconde', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [] }) }, '')
  assert.equal(app.tg.BackButton.visivel, false)
  app.doc.getElementById('tabs').querySelector('.tab-fab').onclick(); await app.esperar()
  assert.equal(app.tg.BackButton.visivel, true)
  app.tg.BackButton.tocar()
  assert.equal(app.win.__gkSheetOpen, false)
  assert.equal(app.tg.BackButton.visivel, false)
})

test('bloco do plano abre com Enter e Espaço', async () => {
  const app = await abrir('plan', { 'cards/c1': ok(card({ kind: 'plan', options: ['execute'], payload: { hash: 'h' } })),
    'plan/session/3f9a1c22-0000': ok({ plan: 'Fazer A.', hash: 'h', round: 1 }) })
  const no = app.tela().querySelector('.plan-block')
  for (const key of ['Enter', ' ']) {
    no.onkeydown({ key, target: no, preventDefault() {} })
    assert.equal(app.win.__gkSheetOpen, true, key)
    app.win.GK_CLOSE_SHEET()
  }
  no.onkeydown({ key: 'a', target: no, preventDefault() {} })
  assert.equal(app.win.__gkSheetOpen, false)
})

test('duas falhas seguidas avisam que os dados pararam; o primeiro acerto tira o aviso', async () => {
  let cair = false
  const app = await abrir('home', { dashboard: ok({ sessions: [], version: 'a' }),
    changes: () => { if (cair) throw new TypeError('rede'); return ok({ versions: { home: 'a' } }) } }, '')
  const faixa = () => { const n = app.doc.getElementById('stale'); return n && !n.hidden ? n.textContent : '' }
  await app.disparar(3000)
  cair = true
  await app.disparar(3000)
  assert.equal(faixa(), '', 'uma falha só não alarma')
  await app.disparar(6000)
  assert.match(faixa(), /Sem conexão com o computador\. Dados de \d/)
  cair = false
  await app.disparar(12000)
  assert.equal(faixa(), '')
})

test('Ações põe na frente o que vence antes, com a pergunta escrita', async () => {
  const agora = Date.now() / 1000
  const app = await abrir('actions', { pending: ok({ cards: [
    { id: 'p', kind: 'session_stopped', sessionId: 's1', label: 'Publicar agora?', deadline: agora + 60 },
    { id: 'a', kind: 'question', sessionId: 's1', label: 'Qual banco?', deadline: agora + 900 },
    { id: 'b', kind: 'permission', sessionId: 's1', deadline: agora + 300 }] }), sessions: ok({ sessions: [] }) }, '')
  const textos = app.tela().querySelectorAll('.action-card').map((n) => n.textContent)
  assert.match(textos[0], /permiss/i)
  assert.match(textos[1], /Qual banco\?/)
  assert.match(textos[2], /Publicar agora\?/)
})

test('aba atual é anunciada e a troca de tela leva o foco', async () => {
  const app = await abrir('home', { dashboard: ok({ sessions: [] }), sessions: ok({ sessions: [] }) }, '')
  const atual = () => app.doc.getElementById('tabs').querySelectorAll('button').filter((b) => b.getAttribute('aria-current') === 'page').map((b) => b.textContent.trim())
  assert.deepEqual(atual(), ['Início'])
  app.doc.getElementById('tabs').querySelectorAll('button').find((b) => /Ações/.test(b.textContent)).onclick()
  await app.esperar()
  assert.match(atual()[0], /Ações/)
  assert.equal(app.doc.activeElement, app.tela())
})

test('card da sessão recolhe live e vínculos em Mais, e o modo se explica', async () => {
  const sessao = { sessionId: 's1', cwd: 'C:/x/um', activity: 'idle', auto: { enabled: true, floor: 'open' },
    links: [{ id: 'l1', kind: 'local', a: 's1', b: 's2' }] }
  const app = await abrir('home', { dashboard: ok({ sessions: [sessao] }) }, '')
  const mais = app.tela().querySelector('.session-more')
  assert.match(mais.querySelector('summary').textContent, /Mais · 1 vínculo/)
  assert.ok(mais.querySelector('.switch'))
  assert.ok(mais.querySelector('.link-row'))
  assert.deepEqual(app.tela().querySelector('.session-card').querySelector('.session-actions').querySelectorAll('button').map((b) => b.textContent.trim()), ['Continuar'])
  const sel = app.tela().querySelector('select')
  assert.deepEqual(sel.children.map((o) => o.textContent), ['Manual', 'Autônomo', 'Autônomo total'])
  assert.match(app.tela().querySelector('.mode-row').textContent, /libera se a análise falhar/)
})

test('Configuração mostra nome, chave, unidade e categoria, e cada controle tem nome', async () => {
  const base = { category: 'guardiao', editable: true, help: 'Ajuda.' }
  const app = await abrir('config', { config: ok({ lang: 'pt', categories: ['guardiao'], categoryLabels: { guardiao: 'Guardião' }, essentials: [], settings: [
    { ...base, key: 'GATEKEEPER_TIMEOUT', title: 'Tempo total da decisão', unit: 's', kind: 'duration_s', value: '120', minimum: 1, maximum: 600 },
    { ...base, key: 'GATEKEEPER_PARANOID', title: 'Modo rigoroso', unit: '', kind: 'bool', value: 'false' }] }) }, '')
  const texto = app.texto()
  assert.match(texto, /Guardião/)
  assert.match(texto, /Tempo total da decisãoGATEKEEPER_TIMEOUT/)
  assert.match(texto, /120 s/)
  assert.equal(app.tela().querySelector('.switch').getAttribute('aria-label'), 'Modo rigoroso')
  const ajuda = app.tela().querySelector('.k-help')
  ajuda.onkeydown({ key: 'Enter', target: ajuda, preventDefault() {} })
  assert.equal(ajuda.getAttribute('aria-expanded'), 'true')
  assert.equal(app.tela().querySelector('.help-desc').hidden, false)
})

test('estilos: cores legíveis, sem faixa lateral e com alvo de toque', () => {
  const css = readFileSync(new URL('../miniapp/web/app.css', import.meta.url), 'utf-8')
  const cor = (nome) => css.match(new RegExp('--' + nome + ': (#[0-9a-f]{6})'))[1]
  const luz = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [0.2126, 0.7152, 0.0722][i], 0)
  const contraste = (a, b) => { const [x, y] = [luz(a), luz(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05) }
  const erro = css.match(/\.err \{ color: (#[0-9a-f]{6})/)[1]
  for (const [frente, fundo] of [[erro, cor('bg')], [erro, cor('card')], [cor('link'), cor('card')], [cor('hint'), cor('border')]]) {
    assert.ok(contraste(frente, fundo) >= 4.5, `${frente} em ${fundo}: ${contraste(frente, fundo).toFixed(2)}`)
  }
  assert.doesNotMatch(css, /inset 3px 0 0|border-left: 3px solid var\(--(btn|warning|success)\)/)
  assert.match(css, /button, select, input[^{]*\{ font-family: inherit; min-height: 44px; \}/)
  assert.match(css, /button:disabled \{ background: var\(--border\)/)
  assert.doesNotMatch(css, /outline: none; border-color/)
})

test('Encerrar sessão fica em Mais, pede confirmação e só depois envia', async () => {
  const sessao = { sessionId: 's1', cwd: 'C:/x/um', activity: 'busy', status: 'active', auto: { enabled: false, floor: 'balanced' } }
  const app = await abrir('home', { dashboard: ok({ sessions: [sessao] }), 'POST sessions-close/s1': ok({}) }, '')
  const encerrar = () => app.tela().querySelector('.session-more').querySelectorAll('button').find((b) => /Encerrar sessão/.test(b.textContent))
  const envios = () => app.chamadas.filter((c) => c.method === 'POST').length
  app.responder = false
  encerrar().onclick()
  await app.esperar()
  assert.match(app.perguntas[0], /Encerrar um\?[\s\S]*trabalhando[\s\S]*Histórico/)
  assert.equal(envios(), 0)
  app.responder = true
  encerrar().onclick()
  await app.esperar()
  assert.equal(envios(), 1)
})
