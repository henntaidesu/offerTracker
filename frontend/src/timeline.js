// The day rows of a company's timelines (the 邮件 and 消息 tabs): the date, and how far back it is.
import { localNow } from './constants'
import { intlLocale } from './i18n'

const today = () => new Date(`${localNow().slice(0, 10)}T00:00:00`)
const day = (date) => new Date(`${date}T00:00:00`)

// `unknown` is the words for a message without a date
export const dayLabel = (date, unknown) =>
  date ? day(date).toLocaleDateString(intlLocale(), { year: 'numeric', month: 'long', day: 'numeric', weekday: 'short' }) : unknown

// "today", "3 days ago", "2 months ago": how far back a day is, without counting on the calendar
export function dayAgo(date) {
  if (!date) return ''
  const n = Math.round((today() - day(date)) / 86400000)
  if (n < 0) return ''
  const rtf = new Intl.RelativeTimeFormat(intlLocale(), { numeric: 'auto' })
  if (n < 31) return rtf.format(-n, 'day')
  return n < 365 ? rtf.format(-Math.floor(n / 30), 'month') : rtf.format(-Math.floor(n / 365), 'year')
}
