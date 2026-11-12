import { currentLocale, t, te } from './i18n'

// Option labels are getters so they follow the active locale: `.label` reads the current translation.
function option(group, key, extra = {}) {
  return {
    key,
    ...extra,
    get label() {
      return t(`constants.${group}.${key}`)
    },
  }
}

export const STATUSES = [
  option('status', 'new', { color: '#8b95a7' }),
  option('status', 'reviewing', { color: '#a78bfa' }),
  option('status', 'casual', { color: '#38bdf8' }),
  option('status', 'interviewing', { color: '#f5a524' }),
  option('status', 'offered', { color: '#34d399' }),
  option('status', 'accepted', { color: '#22c55e' }),
  option('status', 'declined', { color: '#f472b6' }),
  option('status', 'closed', { color: '#5b6472' }),
]
export const STATUS_MAP = Object.fromEntries(STATUSES.map((s) => [s.key, s]))
export const ACTIVE_STATUSES = ['new', 'reviewing', 'casual', 'interviewing', 'offered']
// status only moves forward (mirrors schemas.can_move); declined / closed end an open offer
export const STATUS_FLOW = ['new', 'reviewing', 'casual', 'interviewing', 'offered', 'accepted']
export const FINAL_STATUSES = ['accepted', 'declined', 'closed']

/** The status the 下一步 button moves to, or null when the offer is finished. */
export function nextStatus(status) {
  if (FINAL_STATUSES.includes(status)) return null
  return STATUS_FLOW[STATUS_FLOW.indexOf(status) + 1] ?? null
}

export const ES_STATUSES = [
  option('esStatus', 'draft', { color: '#8b95a7' }),
  option('esStatus', 'submitted', { color: '#38bdf8' }),
  option('esStatus', 'passed', { color: '#34d399' }),
  option('esStatus', 'failed', { color: '#f472b6' }),
]
export const ES_STATUS_MAP = Object.fromEntries(ES_STATUSES.map((s) => [s.key, s]))
// kinds of 設問 a sheet can hold: section = heading only; choice = pick one; multi = pick several
export const ES_KINDS = [
  option('esKind', 'textarea'),
  option('esKind', 'text'),
  option('esKind', 'choice'),
  option('esKind', 'multi'),
  option('esKind', 'section'),
]
// common 設問 one click adds to a sheet (these are Japanese question texts, not UI labels)
export const ES_PRESET_QUESTIONS = ['志望動機', '自己PR', '学生時代に力を入れたこと', '挫折経験', '将来の目標']

// Card types of an エントリーシート: the label in the add module's type picker and the name a new card starts with.
// Japanese form wording like the questions themselves, so it is not translated.
export const ES_CARD_KINDS = {
  education: { label: '学歴', defaultName: '' },
  pr: { label: '自己PR', defaultName: '自己PR' },
  research: { label: '研究テーマ・概要', defaultName: '研究テーマ・概要（研究/卒論が無い方は学業を通じて身につけた専門性やスキル）' },
  motivation: { label: '志望動機', defaultName: '志望動機および入社後に取り組みたいこと' },
  skills: { label: 'プログラミング言語', defaultName: '使用できるプログラミング言語、使用期間、レベル' },
}

export const SOURCES = ['TechOffer', 'OfferBox']
// stored values stay in Chinese (existing rows depend on them); workStyleLabel() translates them for display
export const WORK_STYLES = ['远程', '混合', '现场']
const WORK_STYLE_KEYS = { 远程: 'remote', 混合: 'hybrid', 现场: 'onsite' }
export function workStyleLabel(value) {
  const key = WORK_STYLE_KEYS[value]
  return key ? t(`constants.workStyle.${key}`) : value
}

export const EVENT_TYPES = [
  option('event', 'message'),
  option('event', 'casual'),
  option('event', 'interview'),
  option('event', 'test'),
  option('event', 'offer'),
  option('event', 'note'),
  option('event', 'status'),
]
export const EVENT_MAP = Object.fromEntries(EVENT_TYPES.map((e) => [e.key, e]))

/** Monthly salary in 円 -> "29.0万" (zh / ja) or "¥290K" (en). */
function salaryAmount(yen) {
  return currentLocale() === 'en'
    ? t('constants.salary.k', { n: Math.round(yen / 1000) })
    : t('constants.salary.man', { n: (yen / 10000).toFixed(1) })
}

export function formatSalary(o) {
  const { salary_min: lo, salary_max: hi } = o
  if (lo == null && hi == null) return '—'
  if (lo != null && hi != null) return lo === hi ? salaryAmount(lo) : `${salaryAmount(lo)}–${salaryAmount(hi)}`
  return lo != null ? `${salaryAmount(lo)}〜` : `〜${salaryAmount(hi)}`
}

/** Timeline title: backend events carry a code + params; old rows keep their stored Chinese title. */
export function eventTitle(e) {
  if (!e.title_code) return e.title
  const key = `backend.${e.title_code}`
  if (!te(key)) return e.title
  const params = { ...(e.title_params ?? {}) }
  // from / to / status hold status keys; show their labels
  for (const k of ['from', 'to', 'status']) {
    if (typeof params[k] === 'string' && STATUS_MAP[params[k]]) params[k] = STATUS_MAP[params[k]].label
  }
  return t(key, params)
}

export function formatDate(s) {
  return s ? s.slice(0, 10) : '—'
}

/** ISO timestamp -> 2026-11-12 18:03:21 */
export function formatFullTime(s) {
  return s ? s.replace('T', ' ').slice(0, 19) : '—'
}

export function formatDateTime(s) {
  if (!s) return '—'
  const [d, time = ''] = s.split('T')
  return time && !time.startsWith('00:00') ? `${d} ${time.slice(0, 5)}` : d
}

/** Days from today until an ISO date (negative = past). */
export function daysUntil(s) {
  if (!s) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return Math.round((new Date(s.slice(0, 10) + 'T00:00:00') - today) / 86400000)
}

export function localNow() {
  const d = new Date()
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset())
  return d.toISOString().slice(0, 16)
}

// DeepSeek background-check total (0-100) → color; thresholds match the backend grades
export function scoreColor(score) {
  if (score == null) return 'var(--muted)'
  return score >= 80 ? 'var(--ok)' : score >= 65 ? 'var(--accent)' : score >= 50 ? 'var(--warn)' : 'var(--danger)'
}
