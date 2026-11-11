export const STATUSES = [
  { key: 'new', label: '新收到', color: '#8b95a7' },
  { key: 'reviewing', label: '考虑中', color: '#a78bfa' },
  { key: 'casual', label: '面谈', color: '#38bdf8' },
  { key: 'interviewing', label: '选考中', color: '#f5a524' },
  { key: 'offered', label: '内定', color: '#34d399' },
  { key: 'accepted', label: '已接受', color: '#22c55e' },
  { key: 'declined', label: '已拒绝', color: '#f472b6' },
  { key: 'closed', label: '已结束', color: '#5b6472' },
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

export const SOURCES = ['TechOffer', 'OfferBox']
export const WORK_STYLES = ['远程', '混合', '现场']

export const EVENT_TYPES = [
  { key: 'message', label: '消息' },
  { key: 'casual', label: '面谈' },
  { key: 'interview', label: '面试' },
  { key: 'test', label: '笔试 / 编程测试' },
  { key: 'offer', label: '内定通知' },
  { key: 'note', label: '备注' },
  { key: 'status', label: '状态变更' },
]
export const EVENT_MAP = Object.fromEntries(EVENT_TYPES.map((e) => [e.key, e]))

/** Monthly salary in 円 -> "29.0万" (one decimal 万円). */
const man = (yen) => `${(yen / 10000).toFixed(1)}万`

export function formatSalary(o) {
  const { salary_min: lo, salary_max: hi } = o
  if (lo == null && hi == null) return '—'
  if (lo != null && hi != null) return lo === hi ? man(lo) : `${man(lo)}–${man(hi)}`
  return lo != null ? `${man(lo)}〜` : `〜${man(hi)}`
}

export function formatDate(s) {
  return s ? s.slice(0, 10) : '—'
}

export function formatDateTime(s) {
  if (!s) return '—'
  const [d, t = ''] = s.split('T')
  return t && !t.startsWith('00:00') ? `${d} ${t.slice(0, 5)}` : d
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
