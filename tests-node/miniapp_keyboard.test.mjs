// Idioma da página, foco e teclado (auditoria de 27/12/2026).
import test from 'node:test'
import assert from 'node:assert/strict'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })
const tecla = (key, extra = {}) => ({ key, defaultPrevented: false, preventDefault() { this.defaultPrevented = true }, ...extra })

async function abrir(tela, card, idioma = 'pt') {
  const app = abrirMiniApp({
    idioma,
    hash: '#screen=' + tela + '&card=c1&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: (url) => {
      if (/whoami/.test(url)) return ok({ protocol_version: 1, api_url: '' })
      if (/cards\/c1/.test(url)) return ok(card)
      return { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

const pergunta = (n = 1, multiSelect = false) => ({ id: 'c1', kind: 'question', sessionId: 's1', state: 'open', options: [],
  payload: { questions: Array.from({ length: n }, (_, i) => ({ question: 'P' + (i + 1), header: 'H' + i, multiSelect,
    options: [{ label: 'A' }, { label: 'B' }] })) } })
const permissao = { id: 'c1', kind: 'permission', sessionId: 's1', state: 'open', options: ['a', 'd', 'n'],
  payload: { tool: 'Bash', tier: 'low', text: 'ls' } }
const opcoes = (app) => app.tela().querySelectorAll('.q-option')

test('a página declara o idioma em que está escrita', async () => {
  assert.equal((await abrir('permission', permissao, 'pt')).doc.documentElement.lang, 'pt-BR')
  assert.equal((await abrir('permission', permissao, 'en')).doc.documentElement.lang, 'en')
  assert.equal((await abrir('permission', permissao, 'es')).doc.documentElement.lang, 'en', 'sem tradução, a tela sai em inglês')
})

test('a seta de mais opções diz se está aberta', async () => {
  const app = await abrir('permission', permissao)
  const seta = app.tela().querySelector('.decision-caret')
  assert.equal(seta.getAttribute('aria-expanded'), 'false')
  seta.onclick()
  assert.equal(seta.getAttribute('aria-expanded'), 'true')
  seta.onclick()
  assert.equal(seta.getAttribute('aria-expanded'), 'false')
})

test('escolha única: um Tab só, e as setas andam sem escolher', async () => {
  const app = await abrir('question', pergunta())
  assert.deepEqual(opcoes(app).map((o) => o.tabIndex), [0, -1, -1])
  opcoes(app)[0].focus()
  const ev = tecla('ArrowDown', { target: opcoes(app)[0] })
  app.tela().querySelector('.q-options').onkeydown(ev)
  assert.equal(app.doc.activeElement, opcoes(app)[1])
  assert.ok(ev.defaultPrevented)
  assert.equal(opcoes(app).filter((o) => o.getAttribute('aria-checked') === 'true').length, 0)
  app.tela().querySelector('.q-options').onkeydown(tecla('ArrowUp'))
  app.tela().querySelector('.q-options').onkeydown(tecla('ArrowUp'))
  assert.equal(app.doc.activeElement, opcoes(app)[2], 'dá a volta')
})

test('várias escolhas: cada opção continua no Tab', async () => {
  const app = await abrir('question', pergunta(1, true))
  assert.equal(opcoes(app).some((o) => o.tabIndex === -1), false)
})

test('escolher não perde o foco; a próxima pergunta o recebe no título', async () => {
  const app = await abrir('question', pergunta(2))
  opcoes(app)[1].focus(); opcoes(app)[1].onclick()
  assert.equal(app.doc.activeElement, opcoes(app)[1])
  assert.equal(opcoes(app)[1].tabIndex, 0)
  await app.disparar(220)
  assert.equal(app.doc.activeElement.textContent, 'P2')
})

test('Tab não sai do painel aberto', async () => {
  const app = await abrir('permission', permissao)
  const h = { el: (tag, c, t) => { const n = app.doc.createElement(tag); if (c) n.className = c; if (t) n.textContent = t; return n },
    iconLabel: (tag, _i, t) => { const n = app.doc.createElement(tag); n.textContent = t; return n } }
  let ultimo
  const fechar = app.win.GK_SHEET(h, 'Painel', (corpo) => { corpo.appendChild(h.el('button', null, 'Meio')); ultimo = corpo.appendChild(h.el('button', null, 'Fim')) })
  const primeiro = app.doc.querySelector('.sheet-close')
  const apertar = (ev) => { app.doc.listeners.keydown.forEach((f) => f(ev)); return ev }
  ultimo.focus()
  assert.ok(apertar(tecla('Tab')).defaultPrevented)
  assert.equal(app.doc.activeElement, primeiro)
  apertar(tecla('Tab', { shiftKey: true }))
  assert.equal(app.doc.activeElement, ultimo)
  app.tela().querySelector('.decision-caret').focus()
  apertar(tecla('Tab'))
  assert.equal(app.doc.activeElement, primeiro, 'foco que escapou volta ao painel')
  fechar()
})
