import { createI18n } from 'vue-i18n'

// zh is the source of truth: every key must exist in all three locales.
export const LOCALES = [
  { code: 'ja', label: '日本語', intl: 'ja-JP' },
  { code: 'zh', label: '中文', intl: 'zh-CN' },
  { code: 'en', label: 'English', intl: 'en-US' },
]

const STORAGE_KEY = 'locale'
const modules = import.meta.glob('./messages/**/*.js', { eager: true })

// The namespace is the file path under messages/: messages/offers.js -> "offers",
// messages/backend/sync.js -> "backend.sync". Nested folders hold backend codes (see api.js).
const messages = Object.fromEntries(LOCALES.map(({ code }) => [code, {}]))
for (const [path, mod] of Object.entries(modules)) {
  const keys = path.replace(/^\.\/messages\//, '').replace(/\.js$/, '').split('/')
  for (const { code } of LOCALES) {
    let node = messages[code]
    for (const k of keys.slice(0, -1)) node = node[k] ??= {}
    node[keys.at(-1)] = mod.default[code]
  }
}

function detectLocale() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (LOCALES.some((l) => l.code === saved)) return saved
  } catch {
    // 存储不可用时退回浏览器语言
  }
  const browser = (navigator.language || '').slice(0, 2).toLowerCase()
  return LOCALES.some((l) => l.code === browser) ? browser : 'zh'
}

export const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: 'zh',
  messages,
  missingWarn: false,
  fallbackWarn: false,
})

/** Translate outside components (constants, api, toasts). Inside components prefer useI18n().
 * plural: the count that picks the form of a message written as 'one | many' (English); other messages ignore it. */
export function t(key, params, plural) {
  return plural == null ? i18n.global.t(key, params ?? {}) : i18n.global.t(key, params ?? {}, plural)
}

/** True when a key exists in the active locale (or its fallback). */
export function te(key) {
  return i18n.global.te(key)
}

/** The interface language this browser saved (switched in settings), or null. */
export function savedLocale() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return LOCALES.some((l) => l.code === saved) ? saved : null
  } catch {
    return null
  }
}

export function currentLocale() {
  return i18n.global.locale.value
}

/** BCP-47 tag for Intl formatting (dates, numbers) in the active locale. */
export function intlLocale() {
  return LOCALES.find((l) => l.code === currentLocale()).intl
}

/** Switches the interface language; `save: false` only shows it (the first-run screen saves it on confirm). */
export function setLocale(code, { save = true } = {}) {
  if (!LOCALES.some((l) => l.code === code)) return
  i18n.global.locale.value = code
  document.documentElement.lang = intlLocale()
  if (!save) return
  try {
    localStorage.setItem(STORAGE_KEY, code)
  } catch {
    // 存储不可用时本次会话内有效
  }
}

// applied once at startup so <html lang> matches the detected locale
document.documentElement.lang = intlLocale()
