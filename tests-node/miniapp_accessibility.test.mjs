// Contraste, teclado e cores da edição (auditoria, Q7 e F1).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const css = readFileSync(new URL('../miniapp/web/app.css', import.meta.url), 'utf-8')
const cor = (nome) => css.match(new RegExp('--' + nome + ': (#[0-9a-f]{6})'))[1]
const luz = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  .reduce((t, c, i) => t + c * [0.2126, 0.7152, 0.0722][i], 0)
const contraste = (a, b) => { const [x, y] = [luz(cor(a)), luz(cor(b))].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05) }

test('texto legível: contraste de pelo menos 4,5', () => {
  for (const [a, b] of [['fg', 'bg'], ['hint', 'card'], ['link', 'card'], ['btn-fg', 'btn'],
    ['success-fg', 'success'], ['danger-fg', 'danger'], ['danger', 'card'], ['success', 'card']]) {
    assert.ok(contraste(a, b) >= 4.5, `${a} sobre ${b}: ${contraste(a, b).toFixed(2)}`)
  }
})

// Etiqueta: o texto fica sobre a própria cor diluída no cartão, e não sobre o cartão puro.
test('etiquetas de estado e textos de exemplo também passam de 4,5', () => {
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  const hexa = (c) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
  for (const tipo of ['busy', 'done', 'waiting', 'denied']) {
    const [, r, g, b, a, texto] = css.match(new RegExp('\\.chip-activity-' + tipo + ' \\{ background: rgba\\((\\d+), (\\d+), (\\d+), (\\.\\d+)\\); color: var\\(--([a-z-]+)\\)'))
    const fundo = hexa([r, g, b].map((v, i) => v * a + rgb(cor('card'))[i] * (1 - a)))
    const [x, y] = [luz(cor(texto)), luz(fundo)].sort((m, n) => n - m)
    assert.ok((x + 0.05) / (y + 0.05) >= 4.5, `${tipo}: ${((x + 0.05) / (y + 0.05)).toFixed(2)}`)
  }
  assert.match(css, /::placeholder \{ color: var\(--hint\); opacity: 1; \}/)
})

test('respeita quem reduz movimento e mostra o foco', () => {
  const reduzido = css.split('@media (prefers-reduced-motion: reduce) {')[1].split('\n}')[0]
  // Animação infinita encurtada vira pisca-pisca: tem de parar, e não acelerar.
  assert.doesNotMatch(reduzido, /animation-duration/)
  const infinitas = [...css.matchAll(/([^{}]+)\{[^{}]*animation:[^;]*infinite/g)].map((m) => m[1].trim().split('\n').pop())
  assert.ok(infinitas.length >= 2)
  const parados = reduzido.match(/([^{}]+)\{ animation: none; \}/)[1]
  for (const seletor of infinitas) assert.ok(parados.includes(seletor), seletor)
  assert.match(reduzido, /\.sheet \{ animation-name: gk-fade-in; \}/)
  // `behavior: 'smooth'` no script ignora o CSS: precisa consultar a preferência.
  const plano = readFileSync(new URL('../miniapp/web/screens_plan.js', import.meta.url), 'utf8')
  assert.match(plano, /scrollIntoView\(\{ behavior: menosMovimento\(\) \? 'auto' : 'smooth'/)
  assert.match(css, /:focus-visible \{ outline/)
})

test('pedido de edição colore o que entra e o que sai', async () => {
  const card = { id: 'c1', kind: 'permission', sessionId: 's1', state: 'open', options: ['a', 'd'],
    payload: { tool: 'Edit', tier: 'low', text: 'a.py\n-velho\n+novo' } }
  const app = abrirMiniApp({ hash: '#screen=permission&card=c1&api=https%3A%2F%2Fx-y.trycloudflare.com',
    rota: (url) => ({ status: 200, json: /whoami/.test(url) ? { ok: true, protocol_version: 1, api_url: '' }
      : /cards\/c1/.test(url) ? card : { ok: true } }) })
  await app.iniciar()
  const achar = (classe) => app.tela().all().filter((n) => n.className === classe).map((n) => n.textContent)
  assert.deepEqual(achar('diff-add'), ['+novo'])
  assert.deepEqual(achar('diff-del'), ['-velho'])
})

test('painel fecha com Esc', async () => {
  const app = abrirMiniApp({ rota: () => ({ status: 200, json: { ok: true, protocol_version: 1, api_url: '' } }) })
  await app.iniciar()
  const el = (tag, classe, texto) => { const n = app.doc.createElement(tag); if (classe) n.className = classe; if (texto) n.textContent = texto; return n }
  const iconLabel = (tag, _icone, texto) => el(tag, null, texto)
  const h = { el, iconLabel }
  app.win.GK_SHEET(h, 'Papéis', () => {})
  assert.equal(app.win.__gkSheetOpen, true)
  app.doc.listeners.keydown.slice().forEach((f) => f({ key: 'Escape' }))
  assert.equal(app.win.__gkSheetOpen, false)
  app.win.GK_SHEET(h, 'Papéis', () => {})
  app.doc.querySelector('.sheet-close').onclick()
  assert.equal(app.win.__gkSheetOpen, false, 'o botão Fechar também fecha')
})
