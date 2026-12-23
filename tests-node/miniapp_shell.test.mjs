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

test('index.html carrega os cinco scripts da página', () => {
  assert.deepEqual(scriptsDoIndex(), ['app.js', 'screens_read.js', 'screens_sessions.js', 'screens_plan.js', 'screens_question.js'])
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

test('aba Ações oferece Executar, Modificar e Abrir para o plano', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('actions') })
  await app.iniciar()
  for (const re of [/Executar/, /Modificar/, /Abrir/]) assert.ok(app.botao(re), re + ' em ' + app.botoes().join('|'))
  await app.botao(/Executar/).onclick(); await app.esperar()
  const envio = app.chamadas.find((c) => c.method === 'POST')
  assert.match(envio.url, /cards-answer\/c1$/)
  assert.equal(envio.body.value, 'execute')
  assert.equal(app.tg.fechado, false, 'Ações continua aberta para os outros pedidos')
})

test('Modificar em Ações abre a tela do plano', async () => {
  const app = abrirMiniApp({ rota: backend(), hash: hash('actions') })
  await app.iniciar()
  await app.botao(/Modificar/).onclick(); await app.esperar()
  assert.ok(app.tela().querySelector('.plan-doc'))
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
    status: () => new Promise((_r, rej) => { recusar = rej }) }) })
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
