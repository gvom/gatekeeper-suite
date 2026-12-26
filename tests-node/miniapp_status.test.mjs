// Tela Status: está tudo saudável, e por quê?
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const HASH = '#screen=status&api=' + encodeURIComponent('https://x-y.trycloudflare.com')
const HORA = Math.floor(Date.now() / 3600000) * 3600
const horas = (f = () => ({})) => Array.from({ length: 24 }, (_, i) => ({ start: HORA - (23 - i) * 3600, allow: 0, deny: 0, ask: 0, ...f(i) }))
const janela = (mais) => ({ utilization: 50, threshold: 92, resetsAt: new Date(Date.now() + 7.2e6).toISOString(), forecast: 'hits', minutesToThreshold: 84, ...mais })
const base = () => ({ ok: true, generatedAt: Date.now() / 1000, verdict: { level: 'ok', reasons: [] },
  connections: { ok: true, items: { gatekeeper: { status: 'ok', code: 'hook_ok' }, telegram: { status: 'ok', code: 'broker' },
    tunnel: { status: 'ok', code: 'reachable' }, governor: { status: 'ok', code: 'monitor_alive' } } },
  usage: { ok: true, enabled: true, paused: false, stale: false, windows: { fiveHour: janela(), sevenDay: janela({ forecast: 'steady', minutesToThreshold: null }) } },
  decisions: { ok: true, complete: true, corrupt: 0, totals: { allow: 7, deny: 2, ask: 1 }, hours: horas((i) => (i === 23 ? { allow: 7, deny: 2, ask: 1 } : {})) },
  llm: { ok: true, latencyRead: true, backends: [{ name: 'ollama', failures: 0, openForS: 0, samples: 4, avgMs: 120, maxMs: 300 },
    { name: 'gemini', failures: 2, openForS: 40, samples: null, avgMs: null, maxMs: null }] },
  sessions: { ok: true, items: [{ sessionId: 's1', title: 'projeto', activity: 'busy', phases: [{ id: 'f1', title: 'Medir', status: 'done' }, { id: 'f2', title: 'Fazer', status: 'running' }] },
    { sessionId: 's2', title: 'outro', activity: 'idle', phases: null }] } })

async function abrir(corpo, { idioma = 'pt', rotas = {} } = {}) {
  const app = abrirMiniApp({ hash: HASH, idioma, rota: async (url) => {
    const rota = url.split('/v1/miniapp/')[1].split('?')[0]
    if (rota in rotas) return rotas[rota]()
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    if (rota === 'overview') return corpo ? { status: 200, json: corpo } : { status: 404, json: null }
    return { status: 404, json: null }
  } })
  await app.iniciar()
  return app
}

test('mostra veredito, conexões, consumo, decisões e LLM, sem a lista de sessões', async () => {
  const app = await abrir(base())
  for (const re of [/Tudo saudável/, /Telegram/, /Túnel/, /Governor/, /Janela de 5 horas/, /Janela semanal/, /92%/, /1h 24min/,
    /7 permitidas/, /2 negadas/, /1 perguntada/, /ollama/, /120 ms/, /gemini/]) assert.match(app.texto(), re)
  assert.equal(app.tela().querySelectorAll('.session-card').length, 0)
  assert.equal(app.chamadas.filter((c) => /\/(sessions|dashboard)$/.test(c.url)).length, 0)
  assert.ok(app.tela().querySelectorAll('svg').some((s) => s.getAttribute('role') === 'img' && /7 permitidas/.test(s.getAttribute('aria-label'))))
})

test('veredito ruim vem primeiro e diz o porquê', async () => {
  const corpo = { ...base(), verdict: { level: 'problem', reasons: ['telegram_down', 'usage_soon', 'motivo_novo'] } }
  const app = await abrir(corpo)
  assert.match(app.tela().querySelector('.verdict').textContent, /parado/i)
  assert.match(app.tela().querySelector('.verdict').textContent, /Telegram/)
  assert.equal(app.tela().querySelector('.verdict').querySelectorAll('li').length, 3)
  assert.equal(app.tela().querySelector('.status-screen').firstChild, app.tela().querySelector('.verdict'))
  assert.doesNotMatch(app.texto(), /motivo_novo|undefined|NaN/)
})

test('bloco ilegível diz isso e não mostra zero', async () => {
  const ruim = { ok: false, code: 'unreadable' }
  const app = await abrir({ ...base(), usage: ruim, decisions: { ok: false, code: 'no_data' }, llm: ruim, sessions: ruim, connections: ruim })
  assert.equal(app.tela().querySelectorAll('.block-missing').length, 5)
  assert.match(app.texto(), /não consegui ler/i)
  assert.match(app.texto(), /ainda não há registro/i)
  assert.doesNotMatch(app.texto(), /\b0 (permitidas|negadas)|0%|0 ms|undefined|NaN/)
})

test('governor desligado não mostra uso velho', async () => {
  const app = await abrir({ ...base(), usage: { ok: true, enabled: false } })
  assert.match(app.texto(), /Governor desligado/)
  assert.doesNotMatch(app.texto(), /50%|Janela de 5 horas/)
})

test('sem amostra não vira latência zero, janela reiniciada não mostra o número antigo', async () => {
  const c = base()
  c.usage.windows = { fiveHour: janela({ utilization: null, forecast: 'expired', minutesToThreshold: null }), sevenDay: null }
  const app = await abrir(c)
  assert.match(app.texto(), /sem medição/i)
  assert.match(app.texto(), /reiniciou/i)
  assert.doesNotMatch(app.texto(), /null|50%/)
})

test('seletor troca as fases e a escolha sobrevive à atualização', async () => {
  let corpo = { ...base(), version: 'a1' }
  const app = await abrir(corpo, { rotas: { overview: () => ({ status: 200, json: corpo }),
    changes: () => ({ status: 200, json: { ok: true, versions: { status: corpo.version }, changed: [] } }) } })
  assert.match(app.texto(), /Fazer/)
  const sel = app.tela().querySelector('select')
  sel.value = 's2'; sel.onchange()
  assert.doesNotMatch(app.texto(), /Fazer/)
  assert.match(app.texto(), /sem plano/i)
  corpo = { ...base(), version: 'a2', verdict: { level: 'attention', reasons: ['paused'] } }
  const grafico = app.tela().querySelector('.chart-hours')
  await app.disparar(3000)
  assert.match(app.texto(), /atenção/i)
  assert.equal(app.tela().querySelector('select'), sel, 'seletor não é recriado')
  assert.equal(app.tela().querySelector('.chart-hours'), grafico, 'gráfico igual não é redesenhado')
  assert.match(app.texto(), /sem plano/i)
})

test('tocar numa hora mostra os números dela; a tabela traz as mesmas horas', async () => {
  const app = await abrir(base())
  const alvos = app.tela().querySelectorAll('.chart-hit')
  assert.equal(alvos.length, 24)
  alvos[23].onclick()
  assert.match(app.tela().querySelector('.chart-readout').textContent, /7 permitidas/)
  assert.equal(app.tela().querySelector('table').querySelectorAll('tr').length, 2, 'cabeçalho e a única hora com decisão')
})

test('diagnóstico só é buscado quando aberto', async () => {
  let n = 0
  const app = await abrir(base(), { rotas: { diagnostics: () => { n += 1; return { status: 200, json: { ok: true, overall: 'warning', items: [{ key: 'hooks', status: 'warning', summary: 'falta um hook', remediation: 'instale' }] } } } } })
  assert.equal(n, 0)
  const det = app.tela().querySelector('.diag')
  det.open = true; det.ontoggle(); await app.esperar()
  det.ontoggle(); await app.esperar()
  assert.equal(n, 1)
  assert.match(det.textContent, /falta um hook/)
})

test('backend antigo sem overview mostra o resumo de antes, sem erro', async () => {
  const app = await abrir(null, { rotas: { status: () => ({ status: 200, json: { ok: true, lang: 'pt', status: { state: 'RUNNING', inflightTools: 1 } } }) } })
  assert.match(app.texto(), /RUNNING/)
  assert.doesNotMatch(app.texto(), /não reconheceu/)
})

test('inglês completo', async () => {
  const app = await abrir(base(), { idioma: 'en' })
  assert.match(app.texto(), /All healthy/)
  assert.doesNotMatch(app.texto(), /saudável|Janela|permitidas|Conexões|undefined/)
})

test('sem modelo configurado, o Status leva à Configuração', async () => {
  const corpo = base()
  corpo.llm.backends = []
  const app = await abrir(corpo)
  assert.match(app.texto(), /Nenhum modelo configurado/)
  await app.botao(/Escolher modelos/).onclick(); await app.esperar()
  assert.equal(app.doc.getElementById('badge').textContent, 'Configuração')
})
