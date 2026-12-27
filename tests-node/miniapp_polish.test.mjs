// Acabamento: cor e peso iguais para o mesmo significado em todas as telas.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { abrirMiniApp } from './helpers/miniapp_dom.mjs'

const ok = (json) => ({ status: 200, json: { ok: true, ...json } })

async function abrir(tela, rotas) {
  const app = abrirMiniApp({
    hash: '#screen=' + tela + '&api=' + encodeURIComponent('https://x-y.trycloudflare.com'),
    rota: (url) => {
      const rota = url.split('/v1/miniapp/')[1].split('?')[0]
      if (rotas[rota]) return rotas[rota]
      return rota === 'whoami' ? ok({ protocol_version: 1, api_url: '' }) : rota === 'pending' ? ok({ cards: [] }) : { status: 404, json: null }
    },
  })
  await app.iniciar()
  return app
}

test('decisão negada usa a cor de negada, não a de "aguardando você"', async () => {
  const item = { id: 'd1', decision: 'deny', tool: 'Bash', command: 'rm -rf x', project: 'p', ts: 1, reason: '' }
  const app = await abrir('decisions', { decisions: ok({ items: [item], rules: [], days: 7, version: 'v' }) })
  const chip = app.tela().querySelector('.decision-card').querySelector('.chip-activity')
  assert.match(chip.textContent, /Negada/)
  assert.equal(chip.classList.contains('chip-activity-waiting'), false)
  assert.equal(chip.classList.contains('chip-activity-denied'), true)
})

// O ponto que pulsa quer dizer "trabalho em andamento": o que já terminou fica verde e parado.
test('só o que está em andamento pulsa', async () => {
  const css = readFileSync(new URL('../miniapp/web/app.css', import.meta.url), 'utf8')
  const pulsam = [...css.matchAll(/\.chip-activity-(\w+) \.dot \{ animation: gk-pulse/g)].map((m) => m[1])
  assert.deepEqual(pulsam, ['busy'])
  const item = { id: 'd1', decision: 'allow', tool: 'Bash', command: 'ls', project: 'p', ts: 1, reason: '' }
  const app = await abrir('decisions', { decisions: ok({ items: [item], rules: [], days: 7, version: 'v' }) })
  assert.ok(app.tela().querySelector('.decision-card').querySelector('.chip-activity-done'))
})

test('esperar o limite renovar é neutro, e sessão concluída não parece em execução', async () => {
  const sessao = (id, mais) => ({ sessionId: id, cwd: 'C:/x/' + id, status: 'active', activity: 'idle', ...mais })
  const app = await abrir('home', { dashboard: ok({ sessions: [sessao('lim', { status: 'waiting_reset' }),
    sessao('fim', { outcome: 'completed' }), sessao('run', { activity: 'busy' })] }) })
  const etiqueta = (re) => app.tela().all().find((n) => /chip-activity /.test(n.className + ' ') && re.test(n.textContent))
  assert.match(etiqueta(/limite/).className, /chip-activity-idle/)
  assert.match(etiqueta(/Conclu/).className, /chip-activity-done/)
  assert.match(etiqueta(/Executando/).className, /chip-activity-busy/)
})

test('nada cobre nem desfoca os valores travados da Configuração', () => {
  const ler = (f) => readFileSync(new URL('../miniapp/web/' + f, import.meta.url), 'utf8')
  assert.doesNotMatch(ler('app.css'), /backdrop-filter|card-lock-overlay/)
  assert.doesNotMatch(ler('screens_read.js'), /card-lock-overlay/)
})

test('desfazer não compete com a ação principal da Configuração', async () => {
  const app = await abrir('config', { config: ok({ lang: 'pt', items: [], settings: [] }) })
  assert.match(app.botao(/Desfazer última/).className, /btn-secondary/)
})
