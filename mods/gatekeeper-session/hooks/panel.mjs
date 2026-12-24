// Painel lateral, faixa acima do prompt e motivo da permissão (GATE-20261223-16 e 17).
// Só elementos nativos. A escrita sai do clique do dono e vale para a lista fechada do servidor.
import { callPanel } from './local_api.mjs'
import { hex, hmacHex, language, randomHex, readKey, sha256, suiteBase } from './suite.mjs'

export const PANE = 'gatekeeper'
export const COMMAND = 'gatekeeper'
export const REFRESH_MS = 5000
const WHY_TRIES = 60
const HOME = { plugin: 'gatekeeper-session', key: 'home' }
const SETTINGS = { plugin: 'gatekeeper-session', key: 'settings' }
const TAB = { plugin: 'gatekeeper-session', key: 'tab' }
const NOTE = { plugin: 'gatekeeper-session', key: 'note' }
const PROBLEM = { plugin: 'gatekeeper-session', key: 'problem' }
const HIDDEN = { plugin: 'gatekeeper-session', key: 'bandHidden' }
const WHY = { plugin: 'gatekeeper-session', key: 'why' }

const TEXTS = {
  pt: {
    home: 'Início', settings: 'Configurações', minimize: 'Minimizar', open: 'Abrir painel',
    commandAbout: 'Abre ou minimiza o painel do Gatekeeper; "faixa" mostra ou esconde a linha acima do prompt',
    hint: '[faixa]', opened: 'Painel do Gatekeeper aberto.', closed: 'Painel minimizado.',
    notPlaced: 'O painel não coube agora: {reason}', bandOn: 'Faixa ligada.', bandOff: 'Faixa desligada.',
    loading: 'Carregando…', no_key: 'Sem a chave da suíte. Rode o instalador do Gatekeeper.',
    off: 'Serviço da Mini App parado. Ele precisa estar ligado para o painel funcionar.',
    bad_reply: 'Resposta não reconhecida. Nada foi mostrado nem alterado.',
    fiveHour: '5 h', sevenDay: 'Semana', noUsage: 'Uso não medido (governor desligado).',
    waitingReset: 'Pausado até a janela de uso renovar.', noSessions: 'Nenhuma sessão aberta.',
    pendingOne: '1 pendência', pendingMany: '{n} pendências', noPending: 'sem pendências', here: 'esta',
    auto: 'autônomo', manual: 'manual', busy: 'executando', waiting: 'esperando você', idle: 'parada',
    completed: 'concluída', paused: 'pausada', waiting_reset: 'esperando a janela', on: 'ligado', off_: 'desligado',
    onlyApp: 'Altere na Mini App', saved: '{key}: salvo.', savedRestart: '{key}: salvo. Vale depois de reiniciar o serviço.',
    notSaved: '{key}: não salvo. {detail}', why: 'Gatekeeper perguntou porque: {reason}', risk: 'Risco: {tier}',
    collision: '⚠ "{file}" também mudou na sessão "{other}"',
  },
  en: {
    home: 'Home', settings: 'Settings', minimize: 'Minimize', open: 'Open panel',
    commandAbout: 'Opens or minimizes the Gatekeeper panel; "band" shows or hides the line above the prompt',
    hint: '[band]', opened: 'Gatekeeper panel opened.', closed: 'Panel minimized.',
    notPlaced: 'The panel did not fit now: {reason}', bandOn: 'Band on.', bandOff: 'Band off.',
    loading: 'Loading…', no_key: 'The suite key is missing. Run the Gatekeeper installer.',
    off: 'The Mini App service is stopped. The panel needs it running.',
    bad_reply: 'Unrecognized reply. Nothing was shown or changed.',
    fiveHour: '5 h', sevenDay: 'Week', noUsage: 'Usage not measured (governor off).',
    waitingReset: 'Paused until the usage window renews.', noSessions: 'No open session.',
    pendingOne: '1 pending', pendingMany: '{n} pending', noPending: 'nothing pending', here: 'this one',
    auto: 'autonomous', manual: 'manual', busy: 'running', waiting: 'waiting for you', idle: 'stopped',
    completed: 'completed', paused: 'paused', waiting_reset: 'waiting for the window', on: 'on', off_: 'off',
    onlyApp: 'Change it in the Mini App', saved: '{key}: saved.', savedRestart: '{key}: saved. It applies after the service restarts.',
    notSaved: '{key}: not saved. {detail}', why: 'Gatekeeper asked because: {reason}', risk: 'Risk: {tier}',
    collision: '⚠ "{file}" also changed in session "{other}"',
  },
}

const say = (lang, key, values = {}) => TEXTS[lang][key].replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ''))
const percent = (window) => (window && typeof window.utilization === 'number' ? Math.round(window.utilization) + '%' : '')

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

export const pendingTotal = (home) => home.sessions.reduce((sum, s) => sum + (s.pending || 0), 0)
const pendingText = (lang, n) => (n === 1 ? say(lang, 'pendingOne') : n ? say(lang, 'pendingMany', { n }) : say(lang, 'noPending'))

export function stateText(lang, s) {
  if (s.status === 'paused' || s.status === 'waiting_reset') return say(lang, s.status)
  if (s.activity === 'idle') return say(lang, s.outcome === 'completed' ? 'completed' : 'idle')
  return say(lang, s.activity === 'waiting' ? 'waiting' : 'busy')
}

export function bandText(lang, home, sid) {
  const mine = home.sessions.find((s) => s.sessionId === sid)
  const parts = ['Gatekeeper', pendingText(lang, pendingTotal(home))]
  for (const key of ['fiveHour', 'sevenDay']) {
    if (percent(home.usage[key])) parts.push(say(lang, key) + ' ' + percent(home.usage[key]))
  }
  if (mine && mine.auto) parts.push(say(lang, mine.auto.enabled ? 'auto' : 'manual'))
  for (const c of collisionsOf(home, sid)) parts.push(collisionText(lang, c, sid))
  return parts.join(' · ')
}

export function choicesFor(s) {
  if (!s.writable) return []
  const base = s.kind === 'bool' ? [] : s.choices.length ? s.choices : s.ladder
  return base.length && !base.includes(s.value) ? [s.value, ...base] : base
}

async function panelContext($) {
  const base = await suiteBase($)
  return { base, key: await readKey($, base), now: await $.clock.now(), hmacHex, randomHex,
    sha256Hex: async (bytes) => hex(await sha256(bytes)) }
}

const asked = { id: '', tool: '', input: null, tries: 0 }
const toasted = new Set()

// O mesmo texto de `decision_inbox.input_hash`: chaves em ordem, sem espaços.
export function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']'
  if (!value || typeof value !== 'object') return JSON.stringify(value ?? null)
  return '{' + Object.keys(value).sort().map((k) => JSON.stringify(k) + ':' + canonical(value[k])).join(',') + '}'
}

export const collisionsOf = (home, sid) => (home.collisions || []).filter((c) => c.sessions.includes(sid))

function collisionText(lang, c, sid) {
  return say(lang, 'collision', { file: c.file, other: c.names[c.sessions[0] === sid ? 1 : 0] })
}

async function setProblem($, problem) {
  if ((await $.state.get(PROBLEM)).value !== problem) await $.state.set(PROBLEM, problem)
}

async function loadHome($) {
  const { data, error } = await callPanel($, await panelContext($), 'GET', 'home')
  const bad = error || !data.ok
  await setProblem($, bad ? error || 'bad_reply' : '')
  const home = bad ? null : { usage: data.usage, governorEnabled: data.governorEnabled, waitingReset: data.waitingReset,
    sessions: data.sessions, collisions: data.collisions || [] }
  if (!same((await $.state.get(HOME)).value, home)) await $.state.set(HOME, home)
  if (home) await warnCollisions($, home)
}

async function warnCollisions($, home) {
  const sid = await $.session.id()
  for (const c of collisionsOf(home, sid)) {
    const id = c.file + '|' + c.sessions.join('|')
    if (toasted.has(id)) continue
    toasted.add(id)
    $.ui.toast(collisionText(await language($), c, sid))
  }
}

async function loadSettings($) {
  const { data, error } = await callPanel($, await panelContext($), 'GET', 'config')
  const bad = error || !data.ok
  await setProblem($, bad ? error || 'bad_reply' : '')
  if (!bad) await $.state.set(SETTINGS, data.settings)
}

async function isOpen($) {
  return (await $.ui.panes()).some((pane) => pane.id === PANE)
}

async function show($, lang) {
  await $.state.set(TAB, 'home')
  await $.state.set(NOTE, '')
  const opened = await $.ui.open({ id: PANE, title: 'Gatekeeper' })
  await loadHome($)
  return opened.isPlaced ? say(lang, 'opened') : say(lang, 'notPlaced', { reason: opened.reason || '' })
}

async function goTo($, tab) {
  await $.state.set(NOTE, '')
  await $.state.set(TAB, tab)
  await (tab === 'settings' ? loadSettings($) : loadHome($))
}

async function save($, lang, key, value) {
  const { status, data, error } = await callPanel($, await panelContext($), 'POST', 'config', { key, value })
  const detail = error ? say(lang, error) : (data && (data.detail || data.code)) || ''
  const note = status === 200 && data.ok
    ? say(lang, data.needs_restart ? 'savedRestart' : 'saved', { key }) : say(lang, 'notSaved', { key, detail })
  await $.state.set(NOTE, note)
  await loadSettings($)
}

async function findWhy($) {
  if (!asked.id || asked.tries >= WHY_TRIES) return
  asked.tries += 1
  const id = asked.id
  const ctx = await panelContext($)
  const inputHash = await ctx.sha256Hex(new TextEncoder().encode(canonical(asked.input)))
  const { data } = await callPanel($, ctx, 'POST', 'why', { sid: await $.session.id(), tool: asked.tool, inputHash })
  if (!data || !data.reason || id !== asked.id) return
  asked.id = ''
  await $.state.set(WHY, { id, reason: data.reason, tier: data.tier })
}

// Um relógio só: o do inbox, em register.mjs.
let last = 0
export async function tickPanel($) {
  await findWhy($)
  const now = await $.clock.now()
  if (now - last < REFRESH_MS) return
  last = now
  if (!((await $.state.get(HIDDEN)).value) || (await isOpen($))) await loadHome($)
}

export async function startPanel($) {
  const lang = await language($)
  await $.command.register({ name: COMMAND, description: say(lang, 'commandAbout'), argumentHint: say(lang, 'hint'), immediate: true })
  await $.state.set(HIDDEN, (await $.store.get('bandHidden')) === true)
}

function homeRows({ Box, Text }, lang, home, sid) {
  const mine = [...home.sessions].sort((a, b) => Number(b.sessionId === sid) - Number(a.sessionId === sid))
  const usage = ['fiveHour', 'sevenDay'].filter((k) => percent(home.usage[k]))
  return [
    ...(usage.length ? usage.map((k) => h(Text, null, say(lang, k) + ': ' + percent(home.usage[k])))
      : [h(Text, { dimColor: true }, say(lang, 'noUsage'))]),
    home.waitingReset ? h(Text, { bold: true }, say(lang, 'waitingReset')) : null,
    ...(mine.length ? [] : [h(Text, { dimColor: true }, say(lang, 'noSessions'))]),
    ...mine.map((s) => h(Box, { flexDirection: 'column', marginTop: 1 },
      h(Text, { bold: true }, (s.name || s.project || s.sessionId.slice(0, 8)) + (s.sessionId === sid ? ' (' + say(lang, 'here') + ')' : '')),
      h(Text, null, [stateText(lang, s), pendingText(lang, s.pending), s.auto ? say(lang, s.auto.enabled ? 'auto' : 'manual') : '']
        .filter(Boolean).join(' · ')),
      s.currentPhase ? h(Text, { dimColor: true }, s.currentPhase) : null)),
  ]
}

function control($, { Button, Select, Text }, lang, s) {
  if (s.writable && s.kind === 'bool') {
    const isOn = s.value === 'true'
    return h(Button, { key: s.key, label: say(lang, isOn ? 'on' : 'off_'), onPress: () => save($, lang, s.key, String(!isOn)) })
  }
  const options = choicesFor(s)
  if (options.length) {
    return h(Select, { key: s.key, value: s.value, options: options.map((value) => ({ value, label: value || '—' })),
      onSelect: (value) => save($, lang, s.key, value) })
  }
  return h(Text, { dimColor: true }, (s.value || '—') + ' · ' + say(lang, 'onlyApp'))
}

function settingRows($, ui, lang, settings) {
  const { Box, Text } = ui
  let group = ''
  return settings.flatMap((s) => {
    const title = s.groupLabel !== group ? [h(Text, { bold: true }, s.groupLabel)] : []
    group = s.groupLabel
    return [...title, h(Box, { flexDirection: 'column', marginBottom: 1 }, h(Text, null, s.description), control($, ui, lang, s))]
  })
}

export function registerPanel(on) {
  on('command.run', { command: COMMAND }, async ($, e) => {
    const lang = await language($)
    if (/^(faixa|band)$/i.test(e.args.trim())) {
      const hidden = !((await $.state.get(HIDDEN)).value)
      await $.store.set('bandHidden', hidden)
      await $.state.set(HIDDEN, hidden)
      return { text: say(lang, hidden ? 'bandOff' : 'bandOn'), isTextDisplayOnly: true }
    }
    if (await isOpen($)) {
      await $.ui.close({ id: PANE })
      return { text: say(lang, 'closed'), isTextDisplayOnly: true }
    }
    return { text: await show($, lang), isTextDisplayOnly: true }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const home = (await $.state.get(HOME)).value
    if (!home || e.props.hasSurvey || ((await $.state.get(HIDDEN)).value)) return next(e)
    const lang = await language($)
    const sessionId = await $.session.id()
    const { Box, Button, Text } = $.ui.resolve(e)
    return h(Box, { gap: 1 },
      h(Text, { dimColor: !pendingTotal(home) && !collisionsOf(home, sessionId).length, wrap: 'truncate' }, bandText(lang, home, sessionId)),
      h(Button, { key: 'open', plain: true, dimColor: true, label: say(lang, 'open'), onPress: () => show($, lang) }))
  })

  on('ui.render', { component: 'Ask' }, async ($, e, next) => {
    const why = (await $.state.get(WHY)).value
    if (!why || why.id !== e.props.tool_use_id) {
      if (asked.id !== e.props.tool_use_id) Object.assign(asked, { id: e.props.tool_use_id, tool: e.props.tool, input: e.props.input, tries: 0 })
      return next(e)
    }
    const lang = await language($)
    const { Box, Text } = $.ui.resolve(e)
    return h(Box, { flexDirection: 'column' },
      h(Text, { bold: true }, say(lang, 'why', { reason: why.reason })),
      why.tier ? h(Text, { dimColor: true }, say(lang, 'risk', { tier: why.tier })) : null,
      await next(e))
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const lang = await language($)
    const sessionId = await $.session.id()
    const ui = $.ui.resolve(e)
    const { Box, Button, Text } = ui
    const tab = ((await $.state.get(TAB)).value) || 'home'
    const [problem, note, home, settings] = [(await $.state.get(PROBLEM)).value, (await $.state.get(NOTE)).value, (await $.state.get(HOME)).value, (await $.state.get(SETTINGS)).value]
    const button = (name) => h(Button, { key: 'tab-' + name, label: say(lang, name), ...(tab === name ? { variant: 'primary' } : {}),
      onPress: () => goTo($, name) })
    let body = [h(Text, { dimColor: true }, say(lang, 'loading'))]
    if (problem) body = [h(Text, null, say(lang, problem))]
    else if (tab === 'home' && home) body = homeRows(ui, lang, home, sessionId)
    else if (tab === 'settings' && settings) body = settingRows($, ui, lang, settings)
    return h(Box, { flexDirection: 'column' },
      h(Box, { gap: 1, marginBottom: 1 }, button('home'), button('settings'),
        h(Button, { key: 'minimize', role: 'dismiss', label: say(lang, 'minimize'), onPress: () => $.ui.close({ id: PANE }) })),
      note ? h(Text, { bold: true }, note) : null, ...body)
  })
}
