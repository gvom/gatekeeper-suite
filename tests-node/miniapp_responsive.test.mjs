// Tela estreita, celular deitado e Telegram no computador. O layout em si é conferido em captura;
// aqui ficam as regras que, se sumirem, trazem os defeitos de volta.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const css = readFileSync(new URL('../miniapp/web/app.css', import.meta.url), 'utf-8').replace(/\/\*[\s\S]*?\*\//g, '')
const bloco = (cabecalho) => {
  const inicio = css.indexOf(cabecalho)
  assert.ok(inicio >= 0, 'falta ' + cabecalho)
  let nivel = 0
  for (let i = css.indexOf('{', inicio); i < css.length; i++) {
    if (css[i] === '{') nivel++
    if (css[i] === '}' && --nivel === 0) return css.slice(inicio, i)
  }
}

test('tabela do plano rola de lado em vez de partir palavras', () => {
  assert.match(bloco('.plan-table {'), /overflow-x: auto/)
  assert.match(bloco('.plan-table table {'), /overflow-wrap: normal/)
})

test('a 320 px o modo aparece inteiro e o estado desce para baixo do nome', () => {
  const estreita = bloco('@media (max-width: 360px)')
  assert.match(estreita, /\.compact-select \{[^}]*max-width: 72%/)
  assert.match(estreita, /\.session-card-head \{[^}]*flex-wrap: wrap/)
})

test('barra de navegação e painel seguem a largura do conteúdo', () => {
  assert.match(bloco('\nbody {'), /max-width: var\(--page\)/)
  assert.match(bloco('#tabs {'), /calc\(50% - var\(--page\) \/ 2 \+ 16px\)/)
  assert.match(bloco('.sheet {'), /max-width: var\(--page\)/)
})

test('deitado usa a largura; o teclado aberto em pé não conta como deitado', () => {
  assert.match(bloco('@media (min-width: 560px) and (max-height: 480px)'), /--page: 720px/)
})

test('o mouse tem retorno, e só onde existe mouse', () => {
  const mouse = bloco('@media (hover: hover) and (pointer: fine)')
  assert.match(mouse, /button:hover:not\(:disabled\)/)
  assert.equal(css.replace(mouse, '').includes('button:hover'), false)
})
