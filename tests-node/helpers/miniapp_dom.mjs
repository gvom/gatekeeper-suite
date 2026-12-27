// DOM mínimo para carregar a Mini App real (os scripts do index.html, na ordem dele) sem navegador.
// Só o que as telas usam: nós, texto, classes, eventos de propriedade e temporizadores manuais.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import vm from 'node:vm'

const WEB = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'miniapp', 'web')

class Node {
  constructor(tag, doc) {
    this.tagName = String(tag || '').toUpperCase(); this.doc = doc; this.childNodes = []
    this.parentNode = null; this.attrs = {}; this.style = {}; this.hidden = false; this.disabled = false
    this.value = ''; this._text = ''; this.className = ''; this.id = ''
    const self = this
    const lista = () => self.className.split(/\s+/).filter(Boolean)
    this.classList = {
      add: (...n) => { self.className = [...new Set([...lista(), ...n])].join(' ') },
      remove: (...n) => { self.className = lista().filter((c) => !n.includes(c)).join(' ') },
      contains: (n) => lista().includes(n),
      toggle: (n, on) => { const quer = on === undefined ? !lista().includes(n) : on
        if (quer) self.classList.add(n); else self.classList.remove(n); return quer },
    }
  }
  get firstChild() { return this.childNodes[0] || null }
  get children() { return this.childNodes.filter((n) => n.tagName !== '#TEXT') }
  appendChild(n) { if (n.parentNode) n.parentNode.removeChild(n); this.childNodes.push(n); n.parentNode = this; return n }
  insertBefore(n, ref) {
    if (n.parentNode) n.parentNode.removeChild(n)
    const i = ref ? this.childNodes.indexOf(ref) : -1
    if (i < 0) this.childNodes.push(n); else this.childNodes.splice(i, 0, n)
    n.parentNode = this; return n
  }
  replaceChild(novo, velho) { this.insertBefore(novo, velho); return this.removeChild(velho) }
  removeChild(n) { const i = this.childNodes.indexOf(n); if (i >= 0) this.childNodes.splice(i, 1); n.parentNode = null; return n }
  remove() { if (this.parentNode) this.parentNode.removeChild(this) }
  get textContent() { return this._text + this.childNodes.map((n) => n.textContent).join('') }
  set textContent(v) { this.childNodes.forEach((n) => { n.parentNode = null }); this.childNodes = []; this._text = String(v) }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.className = String(v); if (k === 'id') this.id = String(v) }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null }
  removeAttribute(k) { delete this.attrs[k] }
  addEventListener(n, fn) { (this.ouvintes ||= {})[n] = [...(this.ouvintes[n] || []), fn] }
  digitar(texto) { this.value = texto; (this.ouvintes?.input || []).forEach((f) => f({ target: this })); if (this.oninput) this.oninput() }
  focus() { this.doc.activeElement = this } blur() { if (this.doc.activeElement === this) this.doc.activeElement = null }
  scrollIntoView() {}
  contains(n) { return n === this || this.childNodes.some((c) => c.contains && c.contains(n)) }
  all() { return this.childNodes.flatMap((n) => [n, ...n.all()]) }
  matches(sel) {
    if (sel.includes(',')) return sel.split(',').some((s) => this.matches(s.trim()))
    if (sel[0] === '.') return this.classList.contains(sel.slice(1))
    if (sel[0] === '#') return this.id === sel.slice(1)
    return this.tagName === sel.toUpperCase()
  }
  querySelector(sel) { return this.all().find((n) => n.matches(sel)) || null }
  querySelectorAll(sel) { return this.all().filter((n) => n.matches(sel)) }
}

export function scriptsDoIndex() {
  const html = readFileSync(path.join(WEB, 'index.html'), 'utf-8')
  return [...html.matchAll(/<script[^>]*src="([^"?]+)[^"]*"/g)].map((m) => m[1]).filter((s) => !/^https?:/.test(s))
}

// `rota(url, opts)` devolve {status, json} ou lança (falha de rede). `api.json` some por padrão.
export function abrirMiniApp({ rota, hash = '#screen=home&api=https%3A%2F%2Fx-y.trycloudflare.com',
  apiJson = null, apiJsonRede = false, idioma = 'pt', authDate = null, online = true } = {}) {
  const doc = { hidden: false, listeners: {}, activeElement: null }
  const criar = (tag) => new Node(tag, doc)
  doc.body = criar('body')
  doc.documentElement = criar('html')
  doc.createElement = criar
  doc.createElementNS = (_ns, tag) => criar(tag)
  doc.createTextNode = (t) => { const n = criar('#text'); n._text = String(t); return n }
  doc.getElementById = (id) => doc.body.all().find((n) => n.id === id) || null
  doc.querySelector = (s) => doc.body.querySelector(s)
  doc.querySelectorAll = (s) => doc.body.querySelectorAll(s)
  doc.addEventListener = (n, fn) => { (doc.listeners[n] = doc.listeners[n] || []).push(fn) }
  doc.removeEventListener = (n, fn) => { doc.listeners[n] = (doc.listeners[n] || []).filter((f) => f !== fn) }
  for (const [tag, id, pai] of [['header', 'topbar'], ['span', 'title', 'topbar'], ['span', 'badge', 'topbar'],
    ['nav', 'tabs'], ['main', 'screen'], ['p', 'loading', 'screen'], ['footer', 'foot'], ['button', 'btn-close', 'foot']]) {
    const n = criar(tag); n.id = id; (pai ? doc.getElementById(pai) : doc.body).appendChild(n)
  }
  const chamadas = []
  const timers = new Map(); let seq = 0
  const agora = Date.now()
  const auth = authDate === null ? Math.floor(agora / 1000) : authDate
  const tg = { initData: 'auth_date=' + auth + '&hash=x', initDataUnsafe: { user: { language_code: idioma } },
    ready() {}, expand() {}, close() { tg.fechado = true }, fechado: false,
    showConfirm: (_t, cb) => cb(true), HapticFeedback: { notificationOccurred() {}, impactOccurred() {}, selectionChanged() {} },
    MainButton: { show() {}, hide() {}, setText() {}, onClick() {}, offClick() {}, enable() {}, disable() {}, showProgress() {}, hideProgress() {}, setParams() {} },
    BackButton: { visivel: false, show() { this.visivel = true }, hide() { this.visivel = false }, onClick(f) { this.tocar = f }, offClick() {} }, onEvent() {}, offEvent() {} }
  const winListeners = {}
  const win = {
    document: doc, location: { hash, origin: 'https://dono.github.io', href: 'https://dono.github.io/' + hash },
    Telegram: { WebApp: tg }, navigator: { onLine: online }, console, URL, URLSearchParams, AbortController,
    localStorage: { d: {}, getItem(k) { return this.d[k] ?? null }, setItem(k, v) { this.d[k] = v }, removeItem(k) { delete this.d[k] } },
    setTimeout: (fn, ms) => { seq += 1; timers.set(seq, { fn, ms }); return seq },
    clearTimeout: (id) => timers.delete(id),
    setInterval: (fn, ms) => { seq += 1; timers.set(seq, { fn, ms, repete: true }); return seq },
    clearInterval: (id) => timers.delete(id),
    requestAnimationFrame: (fn) => fn(), scrollY: 0, scrollTo() {},
    addEventListener: (n, fn) => { (winListeners[n] = winListeners[n] || []).push(fn) },
    removeEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
    fetch: async (url, opts = {}) => {
      if (/api\.json/.test(url)) {
        if (apiJsonRede) throw apiJson
        if (apiJson === null) return { ok: false, status: 404, json: async () => ({}) }
        return { ok: true, status: 200, json: async () => { if (apiJson instanceof Error) throw apiJson; return apiJson } }
      }
      chamadas.push({ url, method: opts.method || 'GET', body: opts.body ? JSON.parse(opts.body) : undefined })
      const r = await rota(url, opts)
      return { ok: r.status >= 200 && r.status < 300, status: r.status, json: async () => r.json }
    },
  }
  win.window = win; win.self = win
  vm.createContext(win)
  for (const s of scriptsDoIndex()) vm.runInContext(readFileSync(path.join(WEB, s), 'utf-8'), win, { filename: s })
  const esperar = async () => { for (let i = 0; i < 30; i += 1) await new Promise((r) => setImmediate(r)) }
  const app = {
    win, doc, tg, chamadas, timers, esperar,
    tela: () => doc.getElementById('screen'),
    texto: () => doc.getElementById('screen').textContent,
    botoes: () => doc.getElementById('screen').querySelectorAll('button').map((b) => b.textContent.trim()),
    botao: (re) => doc.getElementById('screen').querySelectorAll('button').find((b) => re.test(b.textContent)),
    iniciar: async () => { (doc.listeners.DOMContentLoaded || []).forEach((f) => f()); await esperar() },
    evento: async (nome) => { [...(winListeners[nome] || []), ...(doc.listeners[nome] || [])].forEach((f) => f({})); await esperar() },
    // Dispara o próximo temporizador que não seja o timeout de uma requisição em curso.
    disparar: async (ms) => {
      const achado = [...timers.entries()].find(([, t]) => t.ms === ms)
      if (!achado) return false
      if (!achado[1].repete) timers.delete(achado[0])
      achado[1].fn(); await esperar(); return true
    },
  }
  return app
}
