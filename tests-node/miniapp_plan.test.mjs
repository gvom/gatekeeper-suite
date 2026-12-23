// Tela de plano: edição, nota ao aprovar, comparação e formatação (GATE-20261223-07).
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const TEXTO = '# Plano\n\n| Ticket | Fase |\n|---|---|\n| 07 | **oito** |\n\n- Fazer A.\n```\na = 1\n```\nFim `x`.'
const hash = '#screen=plan&card=c1&api=' + encodeURIComponent('https://x-y.trycloudflare.com')

async function abrir(plano = {}, extra = {}, payload = { edits: true }) {
  const app = abrirMiniApp({ hash, rota: async (url) => {
    const rota = url.split('/v1/miniapp/')[1]
    if (extra[rota]) return extra[rota]
    if (rota === 'whoami') return { status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }
    if (rota === 'cards/c1') return { status: 200, json: { id: 'c1', kind: 'plan', state: 'open', sessionId: 's1', options: ['execute', 'modify'], payload: { hash: 'h1', ...payload } } }
    if (rota === 'plan/session/s1') return { status: 200, json: { plan: TEXTO, hash: 'h1', round: 2, editable: true, ...plano } }
    return { status: 200, json: { ok: true } }
  } })
  await app.iniciar()
  return app
}
const bloco = (app, re) => app.tela().querySelectorAll('.plan-block').find((n) => re.test(n.textContent))
const noCorpo = (app, re) => app.doc.body.querySelectorAll('button').find((b) => re.test(b.textContent))
async function editar(app, re, texto) {
  bloco(app, re).onclick()
  noCorpo(app, /Editar/).onclick()
  const campo = app.doc.body.querySelector('.plan-edit')
  const antes = campo.value
  campo.value = texto
  noCorpo(app, /Salvar/).onclick(); await app.esperar()
  return antes
}
const envio = (app) => app.chamadas.find((c) => c.method === 'POST')

test('tabela, negrito e código viram elementos', async () => {
  const app = await abrir()
  const tela = app.tela()
  assert.deepEqual(tela.querySelectorAll('th').map((n) => n.textContent), ['Ticket', 'Fase'])
  assert.deepEqual(tela.querySelectorAll('td').map((n) => n.textContent), ['07', 'oito'])
  assert.equal(tela.querySelector('strong').textContent, 'oito')
  assert.equal(tela.querySelector('code').textContent, 'x')
})

test('executar leva as edições por linha e o comentário geral', async () => {
  const app = await abrir()
  assert.equal(await editar(app, /Fazer A/, '- Fazer B.'), '- Fazer A.')
  assert.match(await editar(app, /Ticket/, ''), /^\| Ticket \| Fase \|\n\|---\|---\|\n\| 07/)
  assert.match(await editar(app, /a = 1/, '```\na = 2\n```'), /^```\na = 1\n```$/)
  const geral = app.tela().querySelectorAll('textarea')[0]
  geral.value = 'Sem mexer no login.'; geral.oninput()
  await app.botao(/Executar/).onclick(); await app.esperar()
  const { value, feedback, edits } = envio(app).body
  assert.deepEqual([value, feedback], ['execute', 'Sem mexer no login.'])
  assert.deepEqual(JSON.parse(JSON.stringify(edits)), [{ from: 6, to: 7, text: '- Fazer B.' }, { from: 2, to: 5, text: '' },
    { from: 7, to: 10, text: '```\na = 2\n```' }])
})

test('editar de novo substitui, e voltar ao original desfaz', async () => {
  const app = await abrir()
  await editar(app, /Fazer A/, '- Fazer B.')
  assert.equal(await editar(app, /Fazer A/, '- Fazer C.'), '- Fazer B.')
  assert.equal(app.tela().querySelectorAll('.ann-item').length, 1)
  await editar(app, /Fazer A/, '- Fazer A.')
  await app.botao(/Executar/).onclick(); await app.esperar()
  assert.equal(envio(app).body.edits, undefined)
})

test('pedir mudanças leva a edição como texto', async () => {
  const app = await abrir()
  await editar(app, /Fazer A/, '- Fazer B.')
  app.tela().querySelector('.decision-caret').onclick()
  await app.botao(/^Pedir mudanças$/).onclick(); await app.esperar()
  assert.match(envio(app).body.feedback, /Trocar isto[\s\S]*Fazer A[\s\S]*por[\s\S]*Fazer B/)
})

test('quem espera a resposta não sabe editar: não oferece editar', async () => {
  const app = await abrir({}, {}, {})  // hook antigo, ainda vivo, com o PC já atualizado
  bloco(app, /Fazer A/).onclick()
  assert.equal(noCorpo(app, /Editar/), undefined)
})

test('PC que não sabe editar não oferece editar nem comparar', async () => {
  const app = await abrir({ editable: undefined }, {}, {})
  bloco(app, /Fazer A/).onclick()
  assert.equal(noCorpo(app, /Editar/), undefined)
  assert.ok(noCorpo(app, /Comentar/))
  assert.equal(app.tela().querySelector('.plan-diff'), null)
})

test('comparação só é buscada ao abrir, e a primeira versão diz que não há anterior', async () => {
  const linhas = [{ op: '-', text: 'B' }, { op: '+', text: 'C' }, { op: '@', text: '' }]
  const app = await abrir({}, { 'plan/changes/s1': { status: 200, json: { ok: true, lines: linhas } } })
  const caixa = app.tela().querySelector('.plan-diff')
  assert.ok(!app.chamadas.some((c) => /plan\/changes/.test(c.url)))
  caixa.ontoggle(); await app.esperar()
  assert.equal(caixa.querySelector('.diff-add').textContent, '+ C')
  assert.equal(caixa.querySelector('.diff-del').textContent, '- B')
  const sem = await abrir({}, { 'plan/changes/s1': { status: 404, json: { code: 'no_previous' } } })
  sem.tela().querySelector('.plan-diff').ontoggle(); await sem.esperar()
  assert.match(sem.texto(), /Não há versão anterior/)
})
