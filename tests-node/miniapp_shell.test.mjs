// Mini App carregada de verdade (os scripts do index.html, na ordem dele), com DOM de mentira.
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp, scriptsDoIndex } from './helpers/miniapp_dom.mjs'

const HOST = 'https://x-y.trycloudflare.com'
const PLANO = { plan: '# Plano\n\n## Fase 1\nFazer.', hash: 'h1', round: 1, plan_file_path: '/p.md' }

function backend(extra = {}) {
  return async (url) => {
    const rota = url.split('/v1/miniapp/')[1]
    for (const k of Object.keys(extra)) if (rota === k || rota.startsWith(k + '/')) return extra[k](rota, url)
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    if (rota === 'cards/c1') return { status: 200, json: { id: 'c1', kind: 'plan', state: 'open', sessionId: 's1', options: ['execute', 'modify'], payload: { hash: 'h1' } } }
    if (rota === 'plan/session/s1' || rota === 'plan/current') return { status: 200, json: PLANO }
    if (rota === 'pending') return { status: 200, json: { cards: [{ id: 'c1', kind: 'plan', ts: 1, sessionId: 's1' }] } }
    if (rota === 'sessions') return { status: 200, json: { sessions: [{ sessionId: 's1', cwd: 'C:/x/projeto' }] } }
    return { status: 200, json: { ok: true } }
  }
}
const hash = (screen, card = '', api = HOST) => '#screen=' + screen + '&card=' + card + '&api=' + encodeURIComponent(api)

test('index.html carrega os scripts da página na ordem', () => {
  assert.deepEqual(scriptsDoIndex(), ['app.js', 'live_sync.js', 'screens_read.js', 'screens_status.js', 'screens_sessions.js', 'screens_history.js', 'screens_decisions.js', 'screens_plan.js', 'screens_question.js'])
})

test('plano com card aberto mostra os botões de decisão', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('plan', 'c1') })
  await app.iniciar()
  assert.ok(app.botao(/Executar/), 'sem Executar: ' + app.texto())
  assert.ok(app.tela().querySelector('.decision-caret'), 'sem o menu Pedir mudanças')
  await app.botao(/Executar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /cards-answer\/c1$/)
  assert.equal(envio.body.value, 'execute')
})

test('os componentes de app.js e screens_sessions.js convivem em GK_UI', () => {
  const app = abrirMiniApp({ rota: backend() })
  for (const nome of ['decisionControl', 'api', 'showToast', 'modeSelect', 'confirm']) assert.equal(typeof app.win.GK_UI[nome], 'function', nome)
})

test('aba Ações oferece Abrir, Executar e Pedir mudanças para o plano', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('actions') })
  await app.iniciar()
  for (const re of [/Abrir plano/, /Executar/, /Pedir mudanças/]) assert.ok(app.botao(re), re + ' em ' + app.botoes().join('|'))
  assert.equal(app.botao(/Abrir plano/).className, 'btn-primary', 'ler vem antes de executar')
  assert.equal(app.botao(/Executar/).className, 'btn-secondary')
  await app.botao(/Executar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /cards-answer\/c1$/)
  assert.equal(envio.body.value, 'execute')
  assert.equal(app.tg.fechado, false, 'Ações continua aberta para os outros pedidos')
})

test('Pedir mudanças em Ações abre a tela do plano', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('actions') })
  await app.iniciar()
  await app.botao(/Pedir mudanças/).onclick(); await app.esperar()
  assert.ok(app.tela().querySelector('.plan-doc'))
  assert.equal(app.doc.activeElement, app.tela().querySelector('.general-box').querySelector('textarea'), 'já no campo do que mudar')
})

test('defeito de tela não é relatado como falta de conexão', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('plan', 'c1') })
  app.win.GK_UI.decisionControl = undefined
  await app.iniciar()
  assert.match(app.texto(), /erro interno/i)
  assert.doesNotMatch(app.texto(), /computador/i)
})

test('duas falhas e um acerto: a tela abre sozinha', async () => {
  let n = 0
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend({ whoami: () => {
    n += 1
    if (n < 3) throw new TypeError('Failed to fetch')
    return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
  } }) })
  await app.iniciar()
  assert.ok(await app.disparar(2000), 'primeira nova tentativa em 2 s')
  assert.ok(await app.disparar(4000), 'segunda nova tentativa em 4 s')
  assert.equal(n, 3)
  assert.ok(app.botao(/Executar/), app.texto())
})

test('voltar a ter rede ou reabrir a tela tenta na hora', async () => {
  for (const evento of ['online', 'visibilitychange']) {
    let n = 0
    const app = abrirMiniApp({ hash: hash('actions'), rota: backend({ whoami: () => {
      n += 1
      if (n < 2) throw new TypeError('Failed to fetch')
      return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    } }) })
    await app.iniciar()
    await app.evento(evento)
    assert.equal(n, 2, evento)
  }
})

test('requisição sem resposta vence em 8 s em vez de travar a tela', async () => {
  const app = abrirMiniApp({ hash: hash('actions', '', 'https://pc.tail1.ts.net'), rota: (_u, opts) => new Promise((_r, rej) => {
    opts.signal.addEventListener('abort', () => rej(new Error('aborted')))
  }) })
  await app.iniciar()
  assert.ok(await app.disparar(8000), 'sem limite de 8 s')
  assert.match(app.texto(), /computador/i)
})

const CAUSAS = [
  ['celular sem rede', { online: false }, () => { throw new TypeError('x') }, /celular está sem internet/i],
  ['PC fora', { hash: hash('home', '', 'https://pc.tail1.ts.net') }, () => { throw new TypeError('x') }, /desligado, hibernando ou sem internet/i],
  ['botão antigo', {}, () => { throw new TypeError('x') }, /botão.*antigo|endereço.*antigo/i],
  ['sessão vencida', { authDate: Math.floor(Date.now() / 1000) - 4000 }, () => ({ status: 404, json: null }), /venceu/i],
  ['limite', {}, () => ({ status: 429, json: null }), /muitas consultas/i],
  ['erro interno', {}, () => ({ status: 500, json: null }), /erro interno/i],
]
for (const [nome, opcoes, whoami, esperado] of CAUSAS) {
  test('texto diz a causa: ' + nome, async () => {
    const app = abrirMiniApp({ hash: hash('home'), ...opcoes, rota: backend({ whoami }) })
    await app.iniciar()
    assert.match(app.texto(), esperado)
  })
}

test('sessão vencida não fica tentando de novo', async () => {
  const app = abrirMiniApp({ hash: hash('home'), authDate: Math.floor(Date.now() / 1000) - 4000,
    rota: backend({ whoami: () => ({ status: 404, json: null }) }) })
  await app.iniciar()
  assert.equal(await app.disparar(2000), false)
})

test('api.json publicado: botão antigo cai no endereço fixo', async () => {
  const app = abrirMiniApp({ hash: hash('actions'), apiJson: { api: 'https://pc.tail1.ts.net' }, rota: backend() })
  await app.iniciar()
  assert.ok(app.chamadas.length)
  assert.ok(app.chamadas.every((c) => c.url.startsWith('https://pc.tail1.ts.net/')), app.chamadas[0].url)
})

test('sem api.json, host fora da lista é recusado e o quick tunnel é aceito', async () => {
  for (const ruim of ['https://evil.example', 'https://trycloudflare.com.evil.example', 'http://x.trycloudflare.com', 'https://u:p@evil.example']) {
    const app = abrirMiniApp({ hash: hash('home', '', ruim), rota: backend() })
    await app.iniciar()
    assert.equal(app.chamadas.length, 0, ruim)
  }
  const ok = abrirMiniApp({ hash: hash('actions'), rota: backend() })
  await ok.iniciar()
  assert.ok(ok.chamadas.length)
})

test('api.json inválido é ignorado, nunca usado', async () => {
  for (const ruim of [{ api: 'http://pc.ts.net' }, { api: 'javascript:alert(1)' }, { api: 'https://pc.ts.net/caminho' }, { api: 7 }, null, [], new Error('json')]) {
    const app = abrirMiniApp({ hash: hash('actions'), apiJson: ruim, rota: backend() })
    await app.iniciar()
    assert.ok(app.chamadas.every((c) => c.url.startsWith(HOST)), JSON.stringify(ruim))
  }
})

test('erro atrasado de uma tela não apaga a tela seguinte', async () => {
  let recusar
  const app = abrirMiniApp({ hash: hash('status'), rota: backend({
    overview: () => new Promise((_r, rej) => { recusar = rej }) }) })
  await app.iniciar()
  await app.evento('nada')
  const aba = app.doc.getElementById('tabs').querySelectorAll('button').find((b) => /Ações/.test(b.textContent))
  aba.onclick(); await app.esperar()
  const antes = app.texto()
  recusar(new TypeError('x')); await app.esperar()
  assert.equal(app.texto(), antes)
})

test('sem conseguir ler api.json, tenta de novo em vez de confiar no botão', async () => {
  const app = abrirMiniApp({ hash: hash('home'), rota: backend(), apiJson: new TypeError('rede'), apiJsonRede: true })
  await app.iniciar()
  assert.equal(app.chamadas.length, 0)
  assert.ok(app.botao(/Tentar/), app.texto())
})

test('dois planos na mesma sessão têm nomes diferentes em Ações', async () => {
  const cards = ['a.md', 'b.md'].map((label, i) => ({ id: 'c' + i, kind: 'plan', sessionId: 's1', label }))
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend({ pending: () => ({ status: 200, json: { ok: true, cards } }) }) })
  await app.iniciar()
  assert.match(app.texto(), /a\.md/); assert.match(app.texto(), /b\.md/)
})

test('os botões de cada sessão seguem o estado dela', async () => {
  const casos = [
    [{ activity: 'busy', status: 'running' }, ['Pausar', 'Enviar pedido'], ['Continuar', 'Retomar', 'Novo pedido'], /Executando/],
    [{ activity: 'idle', status: 'running', outcome: 'completed' }, ['Novo pedido'], ['Continuar', 'Pausar'], /Concluída/],
    [{ activity: 'idle', status: 'running', outcome: 'incomplete', outcomePending: ['criar a tela'] }, ['Continuar'], ['Pausar', 'Novo pedido'], /criar a tela/],
    [{ activity: 'idle', status: 'running', outcome: 'needs_user', outcomeReason: 'Qual banco usar?' }, ['Continuar'], ['Pausar'], /Qual banco usar\?/],
    [{ activity: 'idle', status: 'running', outcome: 'unverified' }, ['Continuar'], ['Pausar'], /não verificada/],
    [{ activity: 'idle', status: 'paused', outcome: 'incomplete' }, ['Retomar'], ['Continuar', 'Pausar'], /Pausada/]
  ]
  for (const [s, tem, naoTem, texto] of casos) {
    const sessions = [{ sessionId: 's1', cwd: 'C:/x/projeto', tokens: 0, ...s }]
    const app = abrirMiniApp({ hash: hash('home'), rota: backend({ dashboard: () => ({ status: 200, json: { ok: true, usage: {}, sessions } }) }) })
    await app.iniciar()
    for (const t of tem) assert.ok(app.botao(new RegExp(t)), t + ' em ' + JSON.stringify(s))
    for (const t of naoTem) assert.ok(!app.botao(new RegExp(t)), 'sobrou ' + t + ' em ' + JSON.stringify(s))
    assert.match(app.texto(), texto)
  }
})

test('sugestão aparece inteira em Ações e Executar manda à sessão', async () => {
  const card = { id: 'abc', kind: 'suggestion', sessionId: 's1', label: 'trocar X', why: 'mais simples', risk: 'baixo' }
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend({ pending: () => ({ status: 200, json: { ok: true, cards: [card, { ...card, id: 'def', label: 'medir Y', deferred: true }] } }) }) })
  await app.iniciar()
  for (const t of [/trocar X/, /mais simples/, /Risco: baixo/, /Sugestão · adiada/]) assert.match(app.texto(), t)
  await app.botao(/Executar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /suggestions\/s1$/)
  assert.deepEqual(envio.body, { id: 'abc', value: 'run' })
})

const PARADA = { id: 'z1', kind: 'session_stopped', state: 'open', sessionId: 's1', options: ['continue', 'stop'],
  payload: { reason: 'Uso o banco A ou o banco B?', project: 'projeto', pending: ['criar a tela'] } }

test('sessão parada: aba Ações leva ao card com motivo, pendências e texto livre', async () => {
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend({
    pending: () => ({ status: 200, json: { ok: true, cards: [{ id: 'z1', kind: 'session_stopped', sessionId: 's1', label: '' }] } }),
    'cards/z1': () => ({ status: 200, json: PARADA })
  }) })
  await app.iniciar()
  assert.match(app.texto(), /Sessão parada/)
  await app.botao(/Sessão parada/).onclick(); await app.esperar()
  assert.match(app.texto(), /banco A ou o banco B\?/); assert.match(app.texto(), /criar a tela/)
  app.tela().querySelector('textarea').value = 'use o B'
  await app.botao(/Continuar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /cards-answer\/z1$/)
  assert.deepEqual(envio.body, { value: 'continue', text: 'use o B' })
})

test('sessão parada: falha explica a causa e mantém o texto digitado', async () => {
  const app = abrirMiniApp({ hash: hash('session_stopped', 'z1'), rota: backend({
    'cards/z1': () => ({ status: 200, json: PARADA }),
    'cards-answer/z1': () => ({ status: 409, json: { ok: false, code: 'no_session' } })
  }) })
  await app.iniciar()
  const campo = app.tela().querySelector('textarea'); campo.value = 'use o B'
  await app.botao(/Continuar/).onclick(); await app.esperar()
  assert.equal(app.tela().querySelector('textarea').value, 'use o B')
  assert.ok(!app.botao(/Continuar/).disabled)
  assert.match(app.doc.body.textContent, /fechada no computador/)
  assert.doesNotMatch(app.doc.body.textContent, /já foi resolvido/)
})

const pendente = { pending: () => ({ status: 200, json: { ok: true, cards: [{ id: 'z1', kind: 'session_stopped', sessionId: 's1', label: '' }] } }),
  'cards/z1': () => ({ status: 200, json: PARADA }) }

test('Voltar leva à tela anterior, não sempre ao Início', async () => {
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend(pendente) })
  await app.iniciar()
  await app.botao(/Sessão parada/).onclick(); await app.esperar()
  await app.botao(/Voltar/).onclick(); await app.esperar()
  assert.ok(app.botao(/Sessão parada/), 'não voltou a Ações: ' + app.texto())
})

test('tela que falhou ao abrir também tem Voltar', async () => {
  const app = abrirMiniApp({ hash: hash('actions'), rota: backend({ ...pendente, 'cards/z1': () => ({ status: 500, json: {} }) }) })
  await app.iniciar()
  await app.botao(/Sessão parada/).onclick(); await app.esperar()
  assert.ok(app.botao(/Tentar/), app.texto())
  await app.botao(/Voltar/).onclick(); await app.esperar()
  assert.ok(app.botao(/Sessão parada/), 'não voltou a Ações: ' + app.texto())
})

test('Voltar refaz o caminho inteiro e, sem caminho, vai ao Início', async () => {
  const app = abrirMiniApp({ hash: hash('session_stopped', 'z1'), rota: backend(pendente) })
  const h = {}
  app.win.GK_SCREENS.meio = (ctx, root, x) => { h.go = x.go; root.appendChild(x.backLink()); root.appendChild(x.el('p', '', 'MEIO')) }
  app.win.GK_SCREENS.home = (ctx, root, x) => root.appendChild(x.el('p', '', 'INICIO'))
  app.win.GK_SCREENS.actions = (ctx, root, x) => { h.go = x.go; root.appendChild(x.el('p', '', 'ACOES')) }
  await app.iniciar()
  await app.botao(/Voltar/).onclick(); await app.esperar()
  assert.match(app.texto(), /INICIO/)
  app.doc.getElementById('tabs').querySelectorAll('button').find((b) => /Ações/.test(b.textContent)).onclick()
  h.go('meio'); h.go('meio'); h.go('session_stopped', { card: 'z1' }); await app.esperar()
  await app.botao(/Voltar/).onclick(); assert.match(app.texto(), /MEIO/)
  await app.botao(/Voltar/).onclick(); assert.match(app.texto(), /ACOES/)
})

test('sessão parada já resolvida não oferece botões', async () => {
  const app = abrirMiniApp({ hash: hash('session_stopped', 'z1'), rota: backend({ 'cards/z1': () => ({ status: 200, json: { ...PARADA, state: 'taken' } }) }) })
  await app.iniciar()
  assert.match(app.texto(), /já foi resolvid/); assert.ok(!app.botao(/Continuar/))
})

const AVAL = { id: 'y1', kind: 'policy', state: 'open', sessionId: 's1', options: ['allow', 'deny'],
  payload: { project: 'loja', path: 'C:/loja/.gatekeeper-suite.json', asks: 'total', digest: 'd1' } }
const avalPendente = { pending: () => ({ status: 200, json: { ok: true, cards: [{ id: 'y1', kind: 'policy', sessionId: 's1', label: 'loja' }] } }),
  'cards/y1': () => ({ status: 200, json: AVAL }) }

test('aval do projeto: Ações leva ao pedido, que diz o que muda e envia a resposta', async () => {
  for (const [botao, valor] of [[/^Permitir$/, 'allow'], [/^Recusar$/, 'deny']]) {
    const app = abrirMiniApp({ hash: hash('actions'), rota: backend(avalPendente) })
    await app.iniciar()
    await app.botao(/Aval para o projeto/).onclick(); await app.esperar()
    assert.match(app.texto(), /Autônomo total/); assert.match(app.texto(), /gatekeeper-suite\.json/)
    await app.botao(botao).onclick(); await app.esperar()
    const envio = app.chamadas.find((c) => c.method === 'POST')
    assert.match(envio.url, /cards-answer\/y1$/)
    assert.deepEqual(envio.body, { value: valor })
  }
})

test('aval do projeto: arquivo mudou explica e não diz que deu certo', async () => {
  const app = abrirMiniApp({ hash: hash('policy', 'y1'), rota: backend({ ...avalPendente,
    'cards-answer/y1': () => ({ status: 409, json: { ok: false, code: 'changed' } }) }) })
  await app.iniciar()
  await app.botao(/^Permitir$/).onclick(); await app.esperar()
  assert.match(app.doc.body.textContent, /arquivo mudou/)
  assert.doesNotMatch(app.doc.body.textContent, /Aval dado/)
})

test('governor desligado aparece na home no lugar do uso', async () => {
  const dash = (ligado) => ({ dashboard: () => ({ status: 200, json: { ok: true, governorEnabled: ligado, usage: {}, sessions: [] } }) })
  const off = abrirMiniApp({ rota: backend(dash(false)), hash: hash('home') })
  await off.iniciar()
  assert.match(off.texto(), /Governor desligado/)
  const on = abrirMiniApp({ rota: backend(dash(true)), hash: hash('home') })
  await on.iniciar()
  assert.doesNotMatch(on.texto(), /Governor desligado/)
})

test('Executar em Ações não ignora edição guardada: abre o plano', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('actions') })
  app.win.localStorage.setItem('gk-plan-draft:h1', JSON.stringify({ anns: [], general: 'trocar o banco' }))
  await app.iniciar()
  await app.botao(/Executar/).onclick(); await app.esperar()
  assert.equal(app.chamadas.some((c) => c.method === 'POST'), false)
  assert.ok(app.tela().querySelector('.plan-doc'))
})

test('aba Ações mostra quantos pedidos esperam, em qualquer aba', async () => {
  const cards = [{ id: 'a', kind: 'permission', sessionId: 's1' }, { id: 'b', kind: 'question', sessionId: 's1' },
    { id: 'c', kind: 'plan', sessionId: 's2' }, { id: 'd', kind: 'suggestion', sessionId: 's2', deferred: true }]
  const numero = (app) => { const n = app.doc.getElementById('tabs').querySelector('.tab-count'); return n && n.textContent }
  for (const tela of ['home', 'status', 'actions']) {
    const app = abrirMiniApp({ rota: backend({ pending: () => ({ status: 200, json: { cards } }) }), hash: hash(tela) })
    await app.iniciar(); await app.esperar()
    assert.equal(numero(app), '3', tela)
  }
  const vazio = abrirMiniApp({ rota: backend({ pending: () => ({ status: 200, json: { cards: [] } }) }), hash: hash('home') })
  await vazio.iniciar(); await vazio.esperar()
  assert.equal(numero(vazio), null)
})
