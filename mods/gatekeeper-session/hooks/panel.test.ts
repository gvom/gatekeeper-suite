import { expect, test } from 'claude-code/testing'

const home = {
  usage: { fiveHour: { utilization: 41.2, resetsAt: null }, sevenDay: { utilization: 12, resetsAt: null } },
  governorEnabled: true, waitingReset: false,
  sessions: [
    { sessionId: 'outra', name: 'api', project: 'api', goal: '', currentPhase: '', status: 'running', activity: 'waiting', outcome: '', pending: 2, auto: { enabled: false, floor: 'open' } },
    { sessionId: 's1', name: 'web', project: 'web', goal: '', currentPhase: 'fase-2: Telas', status: 'running', activity: 'busy', outcome: '', pending: 0, auto: { enabled: true, floor: 'open' } },
  ],
}
const settings = [
  { key: 'GATEKEEPER_LIVE', kind: 'bool', value: 'false', choices: [], ladder: [], description: 'Espelha a sessão', groupLabel: 'Remoto', needsRestart: false, writable: true },
  { key: 'GOVERNOR_ENABLED', kind: 'bool', value: 'true', choices: [], ladder: [], description: 'Governor', groupLabel: 'Governor', needsRestart: false, writable: false },
]

function world(on, values) {
  const written = []
  on('env.get', (_, e) => ({ value: e.name === 'GATEKEEPER_UI_LANGUAGE' ? 'pt' : e.name === 'CLAUDE_CONFIG_DIR' ? 'C:/cfg' : undefined }))
  on('session.id', () => ({ value: 's1' }))
  on('clock.now', () => ({ value: 1000000 }))
  on('fs.read', () => ({ deny: 'nada' }))
  on('fs.exists', () => ({ value: false }))
  on('state.get', (_, e) => ({ value: { value: values[e.key], version: 1 } }))
  on('state.set', (_, e) => { values[e.key] = e.value; written.push(e.key); return { value: { isSet: true, version: 2 } } })
  let open = false
  on('ui.open', (_, e) => { written.push('open ' + e.id); open = true; return { value: { isPlaced: true } } })
  on('ui.close', (_, e) => { written.push('close ' + e.id); open = false; return { value: undefined } })
  on('ui.panes', () => ({ value: open ? [{ id: 'gatekeeper', title: 'Gatekeeper', isShown: true, isFocused: false }] : [] }))
  return written
}

const PANE = { plugin: 'gatekeeper-session', component: 'Pane', requestId: 'gatekeeper',
  props: { title: 'Gatekeeper', isFocused: false, bodyColumns: 40, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} } } as const
const BAND = { plugin: 'gatekeeper-session', component: 'AbovePrompt', requestId: 'above-prompt',
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 6, bodyColumns: 100, scroll: { offset: 0, bodyRows: 5 }, view: {} } } as const

test('o painel abre em Início, com esta sessão primeiro', async ($, on) => {
  world(on, { home, tab: 'home' })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Text', text: /\(esta\)/ }))?.text).toBe('web (esta)')
    expect((await ui.find({ type: 'Text', text: /5 h/ }))?.text).toBe('5 h: 41%')
    expect((await ui.find({ type: 'Text', text: /esperando você/ }))?.text).toBe('esperando você · 2 pendências · manual')
    await ui.unmount()
  }
})

test('Configurações mostra controle só do que o painel altera', async ($, on) => {
  world(on, { home, settings, tab: 'settings' })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Button', key: 'GATEKEEPER_LIVE' })).toBeTruthy()
  expect(await ui.find({ type: 'Button', key: 'GOVERNOR_ENABLED' })).toBeFalsy()
  expect((await ui.find({ type: 'Text', text: /Altere na Mini App/ }))?.text).toBe('true · Altere na Mini App')
  await ui.unmount()
})

test('a faixa resume pendências, uso e modo; sem dados, nada desenha', async ($, on) => {
  const values = { home, bandHidden: false } as Record<string, unknown>
  world(on, values)
  on('ui.render', ($, e) => { const { Text } = $.ui.resolve(e); return h(Text, null, 'engine') })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /Gatekeeper/ }))?.text).toBe('Gatekeeper · 2 pendências · 5 h 41% · Semana 12% · autônomo')
  await ui.unmount()
  values.home = { ...home, collisions: [{ file: 'app.py', sessions: ['outra', 's1'], names: ['api', 'web'] }] }
  const hit = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await hit.find({ type: 'Text', text: /app.py/ }))?.text).toContain('⚠ "app.py" também mudou na sessão "api"')
  await hit.unmount()
  values.home = null
  const empty = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await empty.find({ type: 'Text' }))?.text).toBe('engine')
  await empty.unmount()
})

test('serviço parado aparece com a causa', async ($, on) => {
  world(on, { problem: 'off', tab: 'home' })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /Serviço da Mini App parado/ })).toBeTruthy()
  await ui.unmount()
})

test('/gatekeeper abre em Início, minimiza e alterna a faixa', async ($, on) => {
  const values = { tab: 'settings' } as Record<string, unknown>
  const done = world(on, values)
  on('store.set', () => ({ value: undefined }))
  const run = (args: string) => $.command.run({ command: 'gatekeeper', args })
  expect((await run('')).text).toBe('Painel do Gatekeeper aberto.')
  expect(values.tab).toBe('home')
  expect((await run('')).text).toBe('Painel minimizado.')
  expect(done.filter((d) => /^(open|close) /.test(d))).toEqual(['open gatekeeper', 'close gatekeeper'])
  expect((await run('faixa')).text).toBe('Faixa desligada.')
  expect(values.bandHidden).toBe(true)
})

test('clicar sem o serviço no ar diz que não salvou', async ($, on) => {
  const values = { settings, tab: 'settings' } as Record<string, unknown>
  world(on, values)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await ui.press({ key: 'GATEKEEPER_LIVE' })
  expect(String(values.note)).toMatch(/^GATEKEEPER_LIVE: não salvo\./)
  await ui.unmount()
})

test('o motivo aparece só no pedido a que pertence', async ($, on) => {
  world(on, { why: { id: 't1', reason: 'apaga a pasta', tier: 'high' } })
  on('ui.render', ($, e) => { const { Text } = $.ui.resolve(e); return h(Text, null, 'engine') })
  const ask = (id: string) => ({ plugin: 'gatekeeper-session', component: 'Ask', requestId: 'site:ask:' + id, surface: 'terminal',
    props: { tool: 'Bash', input: {}, tool_use_id: id } }) as const
  const mine = await $.ui.mount(ask('t1'))
  expect((await mine.find({ type: 'Text', text: /perguntou/ }))?.text).toBe('Gatekeeper perguntou porque: apaga a pasta')
  await mine.unmount()
  const other = await $.ui.mount(ask('t2'))
  expect(await other.find({ type: 'Text', text: /perguntou/ })).toBeFalsy()
  await other.unmount()
})
