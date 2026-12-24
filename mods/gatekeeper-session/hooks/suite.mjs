// O que todo arquivo do mod usa: pasta e chave da suíte, idioma e assinatura.

// Mesma chave e mesmo padrão (`en`) do resto da suíte.
export async function language($) {
  let code = ''
  try { code = String((await $.env.get('GATEKEEPER_UI_LANGUAGE')) || '') } catch (e) { code = '' }
  return code.trim().toLowerCase().startsWith('pt') ? 'pt' : 'en'
}

export function configDir(env) {
  const override = env.CLAUDE_CONFIG_DIR
  if (override) return override.replace(/[\\/]+$/, '')
  const home = env.USERPROFILE || env.HOME || ''
  return home.replace(/[\\/]+$/, '') + '/.claude'
}

export async function suiteBase($) {
  return configDir({
    CLAUDE_CONFIG_DIR: await $.env.get('CLAUDE_CONFIG_DIR'),
    USERPROFILE: await $.env.get('USERPROFILE'),
    HOME: await $.env.get('HOME'),
  })
}

export function hex(buffer) {
  return Array.from(new Uint8Array(buffer)).map((b) => b.toString(16).padStart(2, '0')).join('')
}

const HMAC_BLOCK = 64

export async function sha256(bytes) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
}

function concat(a, b) {
  const out = new Uint8Array(a.length + b.length)
  out.set(a)
  out.set(b, a.length)
  return out
}

// HMAC-SHA256 (RFC 2104) sobre `digest`: o runtime dos mods nao tem `importKey` nem `sign`.
export async function hmacHex(keyText, message) {
  const enc = new TextEncoder()
  const raw = enc.encode(keyText)
  const key = new Uint8Array(HMAC_BLOCK)
  key.set(raw.length > HMAC_BLOCK ? await sha256(raw) : raw)
  const inner = await sha256(concat(key.map((b) => b ^ 0x36), enc.encode(message)))
  return hex(await sha256(concat(key.map((b) => b ^ 0x5c), inner)))
}

export async function readKey($, base) {
  try {
    const text = await $.fs.read(base + '/gatekeeper_secret.key')
    const key = String(text || '').trim()
    return key.length >= 32 ? key : ''
  } catch (e) {
    return ''
  }
}

export function randomHex(bytes) {
  const buf = new Uint8Array(bytes)
  crypto.getRandomValues(buf)
  return hex(buf)
}
