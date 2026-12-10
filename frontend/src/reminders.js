import { reactive } from 'vue'
import { api } from './api'
import { t } from './i18n'
import { daysUntil, isoDate } from './constants'
import { toast } from './toast'

// Unfinished schedules of the next 14 days, polled once a minute while the app is open. A schedule pops a toast
// (and a desktop notification when allowed) once its reminder time is reached; which ones already did is kept in
// localStorage so a reload does not repeat them.
const SENT_KEY = 'reminded-schedules'
const POLL_MS = 60000
const LATE_MS = 15 * 60000 // a timed schedule without an end still reminds this long after it started

export const reminders = reactive({ upcoming: [], todayCount: 0 })
let timer = null
let router = null

function readSent() {
  try {
    return JSON.parse(localStorage.getItem(SENT_KEY) || '[]')
  } catch {
    return []
  }
}

function writeSent(list) {
  try {
    localStorage.setItem(SENT_KEY, JSON.stringify(list.slice(-300)))
  } catch {
    // 存储不可用时只是可能重复提醒
  }
}

// the stored local time ("2026-11-12T10:00:00", no zone) parses as local time
const startMs = (s) => new Date(s.start_at).getTime()

function message(s, now) {
  // a lead of a day or more fires on an earlier day, so the text names the day instead of saying "today"
  const days = daysUntil(s.start_at)
  const params = { company: s.company, title: s.title, time: s.start_at.slice(11, 16), date: s.start_at.slice(5, 10).replace('-', '/'), n: days }
  if (s.due) return t(days <= 0 ? 'schedule.reminderDueToday' : days === 1 ? 'schedule.reminderDueTomorrow' : 'schedule.reminderDueInDays', params)
  if (s.all_day) return t(days <= 0 ? 'schedule.reminderToday' : days === 1 ? 'schedule.reminderTomorrow' : 'schedule.reminderInDays', params)
  const mins = Math.round((startMs(s) - now) / 60000)
  if (mins <= 0) return t('schedule.reminderNow', params)
  if (mins <= 90) return t('schedule.reminderSoon', { ...params, n: mins })
  return t(days > 0 ? 'schedule.reminderLaterOn' : 'schedule.reminderLater', params)
}

function notify(s, text) {
  toast(`⏰ ${text}`, 'remind', 12000)
  if (!('Notification' in window) || Notification.permission !== 'granted') return
  try {
    const n = new Notification(t('schedule.reminderTitle'), { body: text, tag: `schedule-${s.id}` })
    n.onclick = () => {
      window.focus()
      router?.push(`/offers/${s.offer_id}/schedule`)
      n.close()
    }
  } catch {
    // some browsers only allow notifications from a service worker; the toast is enough
  }
}

function check() {
  const now = Date.now()
  const sent = readSent()
  const fresh = []
  for (const s of reminders.upcoming) {
    if (s.remind_minutes == null) continue
    const start = startMs(s)
    const until = s.all_day ? (s.end_at ? new Date(s.end_at).getTime() : start) + 86400000 : s.end_at ? new Date(s.end_at).getTime() : start + LATE_MS
    // the key includes the time and lead, so moving a schedule reminds again
    const key = `${s.id}@${s.start_at}@${s.remind_minutes}`
    if (now >= start - s.remind_minutes * 60000 && now < until && !sent.includes(key)) {
      notify(s, message(s, now))
      fresh.push(key)
    }
  }
  if (fresh.length) writeSent([...sent, ...fresh])
}

export async function refreshReminders() {
  try {
    reminders.upcoming = await api.upcomingSchedules(14)
  } catch {
    return // backend not reachable right now; try again on the next tick
  }
  const today = isoDate(new Date())
  // today's, and those that started earlier and are still running today
  reminders.todayCount = reminders.upcoming.filter((s) => s.start_at.slice(0, 10) <= today).length
  check()
}

export function startReminders(appRouter) {
  router = appRouter
  if (timer) return
  refreshReminders()
  timer = setInterval(refreshReminders, POLL_MS)
}

/** Asks for desktop notification permission; resolves to 'granted' / 'denied' / 'default' / 'unsupported'. */
export async function enableNotifications() {
  if (!('Notification' in window)) return 'unsupported'
  if (Notification.permission === 'default') return Notification.requestPermission()
  return Notification.permission
}
