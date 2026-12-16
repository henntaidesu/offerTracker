<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { intlLocale } from '../i18n'
import ScheduleForm from '../components/ScheduleForm.vue'
import ScheduleEntryCard from '../components/ScheduleEntryCard.vue'
import { SCHEDULE_MAP, daysUntil, isoDate } from '../constants'
import { enableNotifications, refreshReminders, reminders } from '../reminders'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const today = isoDate(new Date())
const parseIso = (iso) => new Date(iso + 'T00:00:00')
const addDays = (iso, n) => {
  const d = parseIso(iso)
  return isoDate(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n))
}
const mondayOf = (iso) => addDays(iso, -((parseIso(iso).getDay() + 6) % 7))

// the view lives in the query so going back to the page keeps it:
// ?v=week&w=2026-11-30 (the week's Monday) for a week, ?m=2026-11 for a month (the default)
// the view last chosen is remembered, so the page opens in it next time (a ?v= in the link wins)
const VIEW_KEY = 'calendar.view'
const storedView = ref(localStorage.getItem(VIEW_KEY) === 'week' ? 'week' : 'month')
const view = computed(() => (['week', 'month'].includes(route.query.v) ? route.query.v : storedView.value))
const month = computed(() => (/^\d{4}-\d{2}$/.test(route.query.m ?? '') ? route.query.m : today.slice(0, 7)))
const weekStart = computed(() => mondayOf(/^\d{4}-\d{2}-\d{2}$/.test(route.query.w ?? '') ? route.query.w : today))
const tomorrow = addDays(today, 1)
const picked = ref(null) // the day clicked; null = today, or tomorrow once today is over (see `selected`)
const data = ref({ schedules: [], deadlines: [], unavailable: [] })
const loadedRange = ref(null) // [first, last] date `data` covers
const editing = ref(null) // {} = new, a schedule = edit it

// the 1st of the month `n` months after `ym` (YYYY-MM)
const monthStart = (ym, n = 0) => {
  const [y, m] = ym.split('-').map(Number)
  return isoDate(new Date(y, m - 1 + n, 1))
}
const weeksFrom = (a, b) => Math.round((parseIso(b) - parseIso(a)) / (7 * 86400000))
const dayOf = (iso) => {
  const d = parseIso(iso)
  return { iso, ym: iso.slice(0, 7), day: d.getDate(), weekend: d.getDay() % 6 === 0 }
}
// both views scroll up and down through a run of weeks (the span), grown as the scroll nears an end:
// month: a few months either side of the shown one; week: a few weeks either side
const SPAN_MONTHS = 3
const SPAN_WEEKS = 8
function spanAround(iso, v = view.value) {
  if (v === 'week') return [addDays(mondayOf(iso), -7 * SPAN_WEEKS), addDays(mondayOf(iso), 7 * SPAN_WEEKS)]
  const ym = iso.slice(0, 7)
  return [mondayOf(monthStart(ym, -SPAN_MONTHS)), mondayOf(addDays(monthStart(ym, SPAN_MONTHS + 1), -1))]
}
// the date the query points at: the week's Monday, or the month's 1st
const anchorIso = computed(() => (view.value === 'week' ? weekStart.value : `${month.value}-01`))
const span = ref(spanAround(anchorIso.value)) // [first Monday, last Monday]

// every day of the span
const days = computed(() =>
  Array.from({ length: (weeksFrom(span.value[0], span.value[1]) + 1) * 7 }, (_, i) => dayOf(addDays(span.value[0], i))),
)
const weeks = computed(() => Array.from({ length: days.value.length / 7 }, (_, i) => days.value.slice(i * 7, i * 7 + 7)))
const rangeKey = computed(() => `${days.value[0].iso}/${days.value.at(-1).iso}`)

async function load() {
  const range = days.value
  try {
    data.value = await api.listSchedules(range[0].iso, range.at(-1).iso)
    loadedRange.value = [range[0].iso, range.at(-1).iso]
  } catch (e) {
    toast(e.message, 'err')
  }
}
watch(rangeKey, load, { immediate: true })

// date -> entries: deadlines and all-day schedules first, then by start time; a schedule over several days is on each
// of them (cont = a day after its first, which sorts with the all-day ones)
const byDay = computed(() => {
  const map = {}
  for (const d of data.value.deadlines) (map[d.date] ??= []).push({ key: `d-${d.kind}-${d.version_id ?? d.offer_id}`, deadline: d, sort: '' })
  for (const s of data.value.schedules) {
    const first = s.start_at.slice(0, 10)
    // a timed one ending exactly at midnight does not reach into that day
    const last = !s.end_at ? first : !s.all_day && s.end_at.slice(11, 16) === '00:00' ? addDays(s.end_at.slice(0, 10), -1) : s.end_at.slice(0, 10)
    for (let iso = first; iso === first || iso <= last; iso = addDays(iso, 1)) {
      const cont = iso !== first
      const sort = s.all_day || cont ? '0' : s.start_at.slice(11, 16)
      ;(map[iso] ??= []).push({ key: `s-${s.id}-${iso}`, schedule: s, sort, cont })
    }
  }
  for (const list of Object.values(map)) list.sort((a, b) => a.sort.localeCompare(b.sort))
  return map
})

// ---- 不能参加的日子: days marked as not free for 就活; shown hatched. A click on the day card's button marks one;
// the marking mode (the head's 🚫 button) makes every click on a day toggle it, shift-click a run up to the last one ----
const unavailable = computed(() => Object.fromEntries(data.value.unavailable.map((u) => [u.date, u.note])))
const isNa = (iso) => iso in unavailable.value
// the schedules still to attend on a day marked 不能参加 (a deadline can be met before, so it does not count)
const clashes = (iso) => (isNa(iso) ? (byDay.value[iso] ?? []).filter((e) => e.schedule && !e.schedule.done && !e.schedule.due).length : 0)
const naTitle = (iso) => (unavailable.value[iso] ? `${t('schedule.na')} · ${unavailable.value[iso]}` : t('schedule.na'))

// shown at once, saved after (a failed save reloads); note undefined = each day keeps its own
async function setUnavailable(dates, on, note) {
  const set = new Set(dates)
  const rest = data.value.unavailable.filter((u) => !set.has(u.date))
  const added = on ? dates.map((date) => ({ date, note: note ?? unavailable.value[date] ?? '' })) : []
  data.value = { ...data.value, unavailable: [...rest, ...added] }
  try {
    await (on ? api.markUnavailable(dates, note) : api.unmarkUnavailable(dates))
  } catch (e) {
    toast(e.message, 'err')
    load()
  }
}
const marking = ref(false)
let lastMark = null // { iso, on }: the day the last click toggled, and to what
function toggleMarking() {
  marking.value = !marking.value
  lastMark = null
}
function toggleNa(d, ev) {
  let dates = [d.iso]
  let on = !isNa(d.iso)
  if (ev?.shiftKey && lastMark && lastMark.iso !== d.iso) {
    const [a, b] = [lastMark.iso, d.iso].sort()
    dates = []
    for (let iso = a; iso <= b; iso = addDays(iso, 1)) dates.push(iso)
    on = lastMark.on
  }
  lastMark = { iso: d.iso, on }
  setUnavailable(dates, on)
}
const onKey = (e) => { if (e.key === 'Escape' && marking.value && !editing.value) toggleMarking() }
window.addEventListener('keydown', onKey)
onUnmounted(() => window.removeEventListener('keydown', onKey))

// ---- week view: a 0–24 h time grid per week (all-day entries and deadlines in a row above them) ----
// an open hour stretches so a week's grid fills the box, but is never shorter than this
const MIN_HOUR_PX = 36
const MIN_MINUTES = 30 // a short (or endless) schedule still gets a block this tall
const BAND_PX = 22
const minutesOf = (at) => Number(at.slice(11, 13)) * 60 + Number(at.slice(14, 16))

// date -> the all-day row's entries: deadlines and all-day schedules
const allDayByDay = computed(() => {
  const map = {}
  for (const [iso, list] of Object.entries(byDay.value)) {
    const rest = list.filter((e) => !e.schedule || e.schedule.all_day)
    if (rest.length) map[iso] = rest
  }
  return map
})

// hours no schedule of a week touches collapse into a thin band (runs of 2+ hours); a click on a band
// opens it. Working hours 09:00–18:00 are always open.
const openBands = ref(new Set()) // `${monday}/${from}-${to}`
function openBand(g) {
  openBands.value = new Set(openBands.value).add(g.key)
}

// a week's time grid: per date its timed blocks {s, start, end (minutes of that day), col, cols} — a schedule
// running past midnight is cut into one block per day, overlapping ones share the day's width side by side —
// and the hour segments (open, or folded into a band) with the y of each
function weekLayout(wd) {
  const timed = {}
  for (const d of wd) timed[d.iso] = []
  for (const s of data.value.schedules) {
    if (s.all_day) continue
    const startDay = s.start_at.slice(0, 10)
    const endDay = s.end_at ? s.end_at.slice(0, 10) : startDay
    for (const d of wd) {
      if (d.iso < startDay || d.iso > endDay) continue
      const start = d.iso === startDay ? minutesOf(s.start_at) : 0
      const end = d.iso === endDay && s.end_at ? minutesOf(s.end_at) : d.iso === endDay ? start : 1440
      if (end <= start && d.iso !== startDay) continue // ends exactly at midnight
      timed[d.iso].push({ key: `${s.id}-${d.iso}`, s, start, end, bottom: Math.min(1440, Math.max(end, start + MIN_MINUTES)) })
    }
  }
  for (const list of Object.values(timed)) {
    list.sort((a, b) => a.start - b.start || b.bottom - a.bottom)
    let cluster = []
    let colEnds = []
    let clusterEnd = -1
    const flush = () => { for (const b of cluster) b.cols = colEnds.length; cluster = []; colEnds = [] }
    for (const b of list) {
      if (b.start >= clusterEnd) flush()
      let c = colEnds.findIndex((end) => end <= b.start)
      if (c < 0) c = colEnds.push(b.bottom) - 1
      else colEnds[c] = b.bottom
      b.col = c
      cluster.push(b)
      clusterEnd = Math.max(clusterEnd, b.bottom)
    }
    flush()
  }

  const busy = Array(24).fill(false)
  for (let h = 9; h < 18; h++) busy[h] = true
  for (const list of Object.values(timed)) {
    for (const b of list) for (let h = Math.floor(b.start / 60); h < Math.ceil(b.bottom / 60); h++) busy[h] = true
  }
  const plan = []
  for (let h = 0; h < 24;) {
    let to = h + 1
    while (to < 24 && busy[to] === busy[h]) to++
    const key = `${wd[0].iso}/${h}-${to}`
    plan.push({ key, from: h, to, collapsed: !busy[h] && to - h >= 2 && !openBands.value.has(key) })
    h = to
  }
  const bands = plan.filter((g) => g.collapsed).length
  const openHours = plan.reduce((n, g) => n + (g.collapsed ? 0 : g.to - g.from), 0)
  const hourPx = Math.max(MIN_HOUR_PX, (boxH.value - bands * BAND_PX) / openHours)
  let y = 0
  const segments = plan.map((g) => {
    const height = g.collapsed ? BAND_PX : (g.to - g.from) * hourPx
    y += height
    return { ...g, y: y - height, height }
  })
  // minutes of the day -> y in the grid, and back
  const yOf = (min) => {
    const g = segments.find((g) => min < g.to * 60) ?? segments.at(-1)
    return g.y + ((min - g.from * 60) / ((g.to - g.from) * 60)) * g.height
  }
  const minOfY = (y) => {
    const g = segments.find((g) => y < g.y + g.height) ?? segments.at(-1)
    return g.from * 60 + ((y - g.y) / g.height) * (g.to - g.from) * 60
  }
  // the hour labels: every hour boundary inside an open stretch
  const hourLabels = segments.filter((g) => !g.collapsed).flatMap((g) =>
    Array.from({ length: g.to - g.from + 1 }, (_, i) => g.from + i).filter((h) => h > 0 && h < 24),
  ).filter((h, i, a) => a.indexOf(h) === i)
  return { monday: wd[0].iso, days: wd, timed, segments, height: y, hourPx, yOf, minOfY, hourLabels }
}
const weekPlans = computed(() => (view.value === 'week' ? weeks.value.map(weekLayout) : []))

const blockStyle = (p, b) => ({
  top: `${p.yOf(b.start)}px`,
  height: `${p.yOf(b.bottom) - p.yOf(b.start) - 2}px`,
  left: `calc(${(b.col / b.cols) * 100}% + 2px)`,
  width: `calc(${100 / b.cols}% - 4px)`,
  '--c': SCHEDULE_MAP[b.s.type].color,
})
const hm = (min) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`
const blockTime = (b) => (b.end > b.start ? `${hm(b.start)}–${hm(b.end)}` : hm(b.start))

// the red "now" line in today's column
const nowMin = computed(() => {
  const d = new Date(now.value)
  return d.getHours() * 60 + d.getMinutes()
})

// double-click an empty spot: a new schedule starting at that half hour
function newAt(p, d, ev) {
  if (marking.value) return
  const min = Math.min(1410, Math.floor(p.minOfY(ev.offsetY) / 30) * 30)
  picked.value = d.iso
  editing.value = { at: `${d.iso}T${hm(min)}` }
}

// ---- scrolling: both views are a column of week rows in one scroll box. Month: six rows fill the box, and
// the month most of them show is the one in the title (its days lit, the others dimmed). Week: a week's grid
// fills the box and the scroll snaps to each; the date row above shows the week in the middle of the box ----
const box = ref(null)
const boxH = ref(0) // the scroll box's height
const boxTop = ref(0) // its scrollTop
const ready = ref(false) // scrolled to the query's date once the box has a size; until then the focus is the query's
const rowH = computed(() => Math.max(56, Math.floor(boxH.value / 6))) // a month row
// where each week row starts, and where the last one ends
const rowTops = computed(() => {
  const tops = [0]
  if (view.value === 'week') for (const p of weekPlans.value) tops.push(tops.at(-1) + p.height)
  else for (let i = 0; i < weeks.value.length; i++) tops.push((i + 1) * rowH.value)
  return tops
})
// the row that y falls in
const rowIn = (tops, y) => {
  let i = 0
  while (i < tops.length - 2 && tops[i + 1] <= y) i++
  return i
}
const ro = new ResizeObserver(([e]) => {
  const h = e.contentRect.height
  if (!h || h === boxH.value) return
  boxH.value = h
  if (!ready.value) {
    nextTick(async () => {
      await scrollToDate(anchorIso.value, false)
      ready.value = true
    })
  }
})
watch(box, (el, old) => {
  if (old) ro.unobserve(old)
  boxH.value = 0
  ready.value = false
  if (el) {
    span.value = spanAround(anchorIso.value)
    ro.observe(el)
  }
})
onUnmounted(() => ro.disconnect())
// a switch of view starts over (the new box scrolls to the query's date)
watch(view, () => { ready.value = false }, { flush: 'sync' })
// when rows change height (a resize, a week's hours filling in), the row at the top stays in place
watch(rowTops, (tops, old) => {
  if (!ready.value || tops.length !== old.length) return
  const i = rowIn(old, boxTop.value)
  if (tops[i] !== old[i]) setTop(tops[i] + boxTop.value - old[i])
}, { flush: 'post' })

const focusRow = computed(() => {
  if (!ready.value) return null
  if (view.value === 'week') return rowIn(rowTops.value, boxTop.value + boxH.value / 2)
  return Math.min(weeks.value.length - 1, Math.round(boxTop.value / rowH.value))
})
const focusMonth = computed(() => {
  if (view.value !== 'month' || focusRow.value === null) return month.value
  const first = focusRow.value
  const count = {}
  for (const d of days.value.slice(first * 7, first * 7 + 42)) count[d.ym] = (count[d.ym] ?? 0) + 1
  return Object.keys(count).reduce((a, b) => (count[b] > count[a] ? b : a), month.value)
})
const focusWeek = computed(() =>
  view.value === 'week' && focusRow.value !== null ? weeks.value[focusRow.value][0].iso : weekStart.value,
)
// the week the date row and the all-day row show
const shownWeek = computed(() => Array.from({ length: 7 }, (_, i) => dayOf(addDays(focusWeek.value, i))))
// the query follows the scroll (going back to the page keeps the place); a date put in the query otherwise is scrolled to
const focusIso = computed(() => (view.value === 'week' ? focusWeek.value : `${focusMonth.value}-01`))
watch(focusIso, (iso) => { if (iso !== anchorIso.value) showDate(iso) })
watch(anchorIso, (iso) => { if (ready.value && iso !== focusIso.value) scrollToDate(iso) })

function setTop(y) {
  if (!box.value) return
  box.value.scrollTop = y
  boxTop.value = box.value.scrollTop
}
// grow the span to cover [from, to] (Mondays), keeping what is on screen in place; the focus holds still meanwhile
let growing = false
async function extend(from, to) {
  const [a, b] = span.value
  if (from >= a && to <= b) return
  growing = true
  const wasReady = ready.value
  ready.value = false
  const top = boxTop.value
  span.value = [from < a ? from : a, to > b ? to : b]
  await nextTick()
  if (from < a) setTop(top + rowTops.value[weeksFrom(from, a)])
  ready.value = wasReady
  growing = false
}
let aim = null // the date ‹ › last headed for, while the scroll to it runs (so quick clicks add up)
let settle = 0
function onScroll() {
  const el = box.value
  boxTop.value = el.scrollTop
  clearTimeout(settle)
  settle = setTimeout(() => { aim = null }, 150)
  if (growing) return
  // a screenful from an end: add 13 weeks (month) or 8 (week) there
  const n = view.value === 'week' ? 8 : 13
  const [a, b] = span.value
  if (el.scrollTop < el.clientHeight) extend(addDays(a, -7 * n), b)
  else if (el.scrollTop + 2 * el.clientHeight > el.scrollHeight) extend(a, addDays(b, 7 * n))
}
// bring the week of `iso` (week view) or of the 1st of its month (month view) to the top: a glide when near, a jump when far
async function scrollToDate(iso, smooth = true) {
  const el = box.value
  if (!el || !boxH.value) return
  const week = view.value === 'week'
  const ym = iso.slice(0, 7)
  const first = mondayOf(week ? iso : monthStart(ym))
  const need = week ? [addDays(first, -28), addDays(first, 28)] : [mondayOf(monthStart(ym, -2)), mondayOf(monthStart(ym, 3))]
  if (weeksFrom(need[1], span.value[0]) > 26 || weeksFrom(span.value[1], need[0]) > 26) {
    const wasReady = ready.value
    ready.value = false
    span.value = spanAround(iso)
    await nextTick()
    setTop(rowTops.value[weeksFrom(span.value[0], first)])
    ready.value = wasReady
    return
  }
  await extend(...need)
  const idx = weeksFrom(span.value[0], first)
  const top = rowTops.value[idx]
  if (smooth && Math.abs(idx - (focusRow.value ?? idx)) <= (week ? 4 : 12)) el.scrollTo({ top, behavior: 'smooth' })
  else setTop(top)
}
const monthLabel = (iso) => parseIso(iso).toLocaleDateString(intlLocale(), { month: 'short' })

const weekdays = computed(() =>
  // 2024-01-01 was a Monday
  Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(intlLocale(), { weekday: 'short' })),
)
const periodTitle = computed(() => {
  if (view.value === 'week') {
    const fmt = new Intl.DateTimeFormat(intlLocale(), { year: 'numeric', month: 'short', day: 'numeric' })
    return fmt.formatRange(parseIso(shownWeek.value[0].iso), parseIso(shownWeek.value[6].iso))
  }
  return parseIso(`${focusMonth.value}-01`).toLocaleDateString(intlLocale(), { year: 'numeric', month: 'long' })
})
const dayTitle = (iso) =>
  parseIso(iso).toLocaleDateString(intlLocale(), { month: 'long', day: 'numeric', weekday: 'short' })

// show the period that holds `iso` in the current view (or in `v`)
function showDate(iso, v = view.value) {
  const { m, w, v: _, ...query } = route.query
  if (v === 'week') Object.assign(query, { v: 'week', w: mondayOf(iso) })
  else Object.assign(query, { v: 'month', m: iso.slice(0, 7) })
  router.replace({ query })
}
function setView(v) {
  if (v === view.value) return
  // keep the selected day in sight when it is on screen, else the start of the shown period
  const anchor = view.value === 'week'
    ? (selected.value >= focusWeek.value && selected.value <= addDays(focusWeek.value, 6) ? selected.value : focusWeek.value)
    : (selected.value.startsWith(focusMonth.value) ? selected.value : `${focusMonth.value}-01`)
  storedView.value = v
  localStorage.setItem(VIEW_KEY, v)
  showDate(anchor, v)
}
function shift(n) {
  aim = view.value === 'week' ? addDays(aim ?? focusWeek.value, 7 * n) : monthStart((aim ?? focusMonth.value).slice(0, 7), n)
  scrollToDate(aim)
}
function goDate(iso) {
  picked.value = iso
  aim = null
  scrollToDate(iso)
}
const goToday = () => goDate(today)
// a click only selects the day, also one of the month before or after: the view scrolls, never flips;
// in the marking mode it also toggles 不能参加
function pick(d, ev) {
  picked.value = d.iso
  if (marking.value) toggleNa(d, ev)
}

function deadlineLabel(d) {
  return d.kind === 'es' ? t('schedule.esDeadline') : t('schedule.offerDeadline')
}
function deadlineTo(d) {
  if (d.kind === 'es') return d.offer_id ? `/offers/${d.offer_id}/es` : '/entry-sheets'
  return `/offers/${d.offer_id}`
}

// nothing of today is left once each of its schedules is over or done (a deadline of today keeps it, unless already met);
// known only after today's data has loaded, so the card does not jump to tomorrow and back
const todayOver = computed(() => {
  const r = loadedRange.value
  if (!r || today < r[0] || today > r[1]) return false
  return (byDay.value[today] ?? []).every((e) => (e.schedule ? e.schedule.done || isPast(e.schedule) : e.deadline.done))
})
// the day card shows the clicked day, else today, or tomorrow once today is over (switches live as the clock ticks)
const selected = computed(() => picked.value ?? (todayOver.value ? tomorrow : today))

// side list: the next 7 days after the one the day card covers (today, or tomorrow when it shows tomorrow), by date
const UPCOMING_DAYS = 7
const upcoming = computed(() => {
  const from = selected.value === tomorrow ? 2 : 1
  return reminders.upcoming.filter((s) => {
    const n = daysUntil(s.start_at)
    return n >= from && n < from + UPCOMING_DAYS
  })
})
const upcomingGroups = computed(() => {
  const groups = []
  for (const s of upcoming.value) {
    const date = s.start_at.slice(0, 10)
    if (groups.at(-1)?.date !== date) groups.push({ date, items: [] })
    groups.at(-1).items.push(s)
  }
  return groups
})
// a schedule is over once its end has passed (no end: its start; all day: the end of its last day); ticks every minute
const now = ref(Date.now())
const tick = setInterval(() => { now.value = Date.now() }, 60000)
onUnmounted(() => clearInterval(tick))
function endMs(s) {
  if (s.all_day) return new Date((s.end_at || s.start_at).slice(0, 10) + 'T00:00:00').getTime() + 86400000
  return new Date(s.end_at || s.start_at).getTime()
}
const isPast = (s) => endMs(s) <= now.value
const deadlinePast = (d) => d.date < today

function relDay(iso) {
  const n = daysUntil(iso)
  return n === 0 ? t('schedule.today') : n === 1 ? t('schedule.tomorrow') : t('schedule.inDays', { n })
}
// the day card says 今天 / 明天 for those two days, the date otherwise
const selectedTitle = computed(() => {
  const n = daysUntil(selected.value)
  return n === 0 || n === 1 ? relDay(selected.value) : dayTitle(selected.value)
})

// desktop notifications for the reminders: 'default' (not on yet) / 'granted' / 'denied' / 'unsupported'
const notifyState = ref('Notification' in window ? Notification.permission : 'unsupported')
const NOTIFY_TEXT = { granted: 'schedule.notifyOn', denied: 'schedule.notifyDenied', unsupported: 'schedule.notifyUnsupported' }
async function turnOnNotifications() {
  notifyState.value = await enableNotifications()
  if (notifyState.value === 'denied') toast(t('schedule.notifyDenied'), 'err')
}

// the form autosaves; refresh after each save while it stays open
async function onSaved() {
  await Promise.all([load(), refreshReminders()])
}

// a card's ✓: mark it done (or not done) without opening the form
const toggling = ref(new Set()) // ids being saved
async function toggleDone(s) {
  if (toggling.value.has(s.id)) return
  toggling.value = new Set(toggling.value).add(s.id)
  try {
    await api.updateSchedule(s.id, { done: !s.done })
    await onSaved()
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    const next = new Set(toggling.value)
    next.delete(s.id)
    toggling.value = next
  }
}
</script>

<template>
  <div class="page cal-page">
    <div class="layout">
      <div class="card cal">
        <div class="cal-head">
          <div class="nav">
            <div class="seg" role="tablist">
              <button type="button" role="tab" :class="{ on: view === 'month' }" :aria-selected="view === 'month'" @click="setView('month')">{{ $t('schedule.viewMonth') }}</button>
              <button type="button" role="tab" :class="{ on: view === 'week' }" :aria-selected="view === 'week'" @click="setView('week')">{{ $t('schedule.viewWeek') }}</button>
            </div>
            <button class="btn sm" @click="shift(-1)">‹ {{ $t(view === 'week' ? 'schedule.prevWeek' : 'schedule.prevMonth') }}</button>
            <button class="btn sm" @click="shift(1)">{{ $t(view === 'week' ? 'schedule.nextWeek' : 'schedule.nextMonth') }} ›</button>
            <button class="btn sm" @click="goToday">{{ $t('schedule.today') }}</button>
            <h2 class="period">{{ periodTitle }}</h2>
          </div>
          <div class="head-actions">
            <span v-if="marking" class="small na-hint">{{ $t('schedule.naHint') }}</span>
            <button class="btn sm" :class="{ 'na-on': marking }" :aria-pressed="marking" @click="toggleMarking">
              {{ marking ? $t('schedule.naMarkDone') : `🚫 ${$t('schedule.naMarkMode')}` }}
            </button>
            <button v-if="notifyState === 'default'" class="btn sm" @click="turnOnNotifications">🔔 {{ $t('schedule.notifyEnable') }}</button>
            <span v-else class="small notify" :class="{ on: notifyState === 'granted' }">🔔 {{ $t(NOTIFY_TEXT[notifyState]) }}</span>
            <button class="btn sm primary" @click="editing = {}">{{ $t('schedule.add') }}</button>
          </div>
        </div>
        <!-- week: a 0–24 h time grid like a desk calendar's -->
        <div v-if="view === 'week'" class="wk" :class="{ marking }">
          <div class="wk-row wk-head">
            <div class="gutter"></div>
            <button
              v-for="(d, i) in shownWeek" :key="d.iso" type="button" class="wk-day"
              :class="{ today: d.iso === today, on: d.iso === selected, weekend: d.weekend, na: isNa(d.iso) }"
              :title="isNa(d.iso) ? naTitle(d.iso) : undefined" @click="pick(d, $event)"
            >
              <span>{{ weekdays[i] }}</span><span class="dn num">{{ d.day }}</span>
              <span v-if="isNa(d.iso)" class="na-mark">{{ clashes(d.iso) ? '⚠' : '🚫' }}</span>
            </button>
          </div>
          <div class="wk-row wk-allday">
            <div class="gutter muted">{{ $t('schedule.allDay') }}</div>
            <div v-for="d in shownWeek" :key="d.iso" class="ad-cell" :class="{ on: d.iso === selected, na: isNa(d.iso) }" @click="pick(d, $event)">
              <span
                v-for="e in allDayByDay[d.iso] ?? []" :key="e.key" class="chip"
                :class="{ dl: e.deadline, done: (e.schedule ?? e.deadline).done, link: e.schedule }"
                :style="{ '--c': e.schedule ? SCHEDULE_MAP[e.schedule.type].color : 'var(--danger)' }"
                :title="e.schedule ? `${e.schedule.company} · ${e.schedule.title}` : `${deadlineLabel(e.deadline)} · ${e.deadline.company ?? e.deadline.name}`"
                @click.stop="e.schedule && !marking ? (editing = e.schedule) : pick(d, $event)"
              >
                <template v-if="e.schedule">{{ e.schedule.company }}</template>
                <template v-else>⚑ {{ e.deadline.company ?? e.deadline.name }}</template>
              </span>
            </div>
          </div>
          <!-- the weeks one under another, each a time grid; the scroll snaps to each -->
          <div ref="box" class="wk-body" @scroll.passive="onScroll">
            <div v-for="p in weekPlans" :key="p.monday" class="wk-row wk-grid" :style="{ height: `${p.height}px`, '--h': `${p.hourPx}px` }">
              <div class="gutter hours">
                <span v-for="h in p.hourLabels" :key="h" class="hr num" :style="{ top: `${p.yOf(h * 60)}px` }">{{ hm(h * 60) }}</span>
              </div>
              <!-- the hour lines, and a band for each folded stretch across the whole week -->
              <template v-for="g in p.segments" :key="g.key">
                <div v-if="!g.collapsed" class="seg-open" :style="{ top: `${g.y}px`, height: `${g.height}px` }"></div>
                <button
                  v-else type="button" class="seg-band" :style="{ top: `${g.y}px`, height: `${g.height}px` }"
                  :title="$t('schedule.expandHours')" @click="openBand(g)"
                >
                  <span class="num">{{ hm(g.from * 60) }} – {{ hm(g.to * 60) }}</span>
                </button>
              </template>
              <div
                v-for="d in p.days" :key="d.iso" class="col" :class="{ today: d.iso === today, weekend: d.weekend, na: isNa(d.iso) }"
                @click.self="pick(d, $event)" @dblclick.self="newAt(p, d, $event)"
              >
                <button
                  v-for="b in p.timed[d.iso]" :key="b.key" type="button" class="blk"
                  :class="{ done: b.s.done, past: isPast(b.s), short: b.bottom - b.start < 45 }" :style="blockStyle(p, b)"
                  :title="`${blockTime(b)} ${b.s.company} · ${b.s.title}`" @click="marking ? pick(d, $event) : (picked = d.iso, editing = b.s)"
                >
                  <span class="num tm">{{ blockTime(b) }}</span>
                  <span class="co">{{ b.s.company }}</span>
                  <span class="ti">{{ b.s.title }}</span>
                </button>
                <div v-if="d.iso === today" class="now" :style="{ top: `${p.yOf(nowMin)}px` }"></div>
              </div>
            </div>
          </div>
        </div>

        <!-- month: the weeks scroll up and down; the 1st of each month carries its name -->
        <div v-else class="mo" :class="{ marking }">
          <div class="mo-row mo-head">
            <div v-for="w in weekdays" :key="w" class="wd">{{ w }}</div>
          </div>
          <div ref="box" class="mo-body" @scroll.passive="onScroll">
            <div v-for="w in weeks" :key="w[0].iso" class="mo-row" :style="{ height: `${rowH}px` }">
              <button
                v-for="d in w" :key="d.iso" type="button" class="cell"
                :class="{ out: d.ym !== focusMonth, today: d.iso === today, on: d.iso === selected, weekend: d.weekend, na: isNa(d.iso) }"
                @click="pick(d, $event)" @dblclick="marking || (picked = d.iso, editing = {})"
              >
                <span class="dh">
                  <span class="dn num">{{ d.day }}</span><span v-if="d.day === 1" class="mname">{{ monthLabel(d.iso) }}</span>
                  <span v-if="isNa(d.iso)" class="na-mark" :title="naTitle(d.iso)">
                    {{ clashes(d.iso) ? '⚠' : '🚫' }} {{ unavailable[d.iso] || $t('schedule.na') }}
                  </span>
                </span>
                <span
                  v-for="e in (byDay[d.iso] ?? []).slice(0, 3)" :key="e.key" class="chip"
                  :class="{ dl: e.deadline, done: (e.schedule ?? e.deadline).done }"
                  :style="{ '--c': e.schedule ? SCHEDULE_MAP[e.schedule.type].color : 'var(--danger)' }"
                  :title="e.schedule ? `${e.schedule.company} · ${e.schedule.title}` : `${deadlineLabel(e.deadline)} · ${e.deadline.company ?? e.deadline.name}`"
                >
                  <template v-if="e.schedule">
                    <span v-if="!e.schedule.all_day && !e.cont" class="num tm">{{ e.schedule.start_at.slice(11, 16) }}</span>
                    {{ e.schedule.company }}
                  </template>
                  <template v-else>⚑ {{ e.deadline.company ?? e.deadline.name }}</template>
                </span>
                <span v-if="(byDay[d.iso]?.length ?? 0) > 3" class="more">{{ $t('schedule.more', { n: byDay[d.iso].length - 3 }) }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="side">
        <div class="card day-card">
          <div class="card-head">
            <h2>{{ selectedTitle }}</h2>
            <button class="btn ghost sm" @click="editing = {}">＋</button>
          </div>
          <div class="card-body">
            <!-- 不能参加: mark the day, or say why / take it back -->
            <div v-if="isNa(selected)" class="na-bar">
              <div class="na-row">
                <span class="na-tag">🚫 {{ $t('schedule.na') }}</span>
                <button class="btn ghost sm" @click="setUnavailable([selected], false)">{{ $t('schedule.naUnmark') }}</button>
              </div>
              <input
                :key="selected" class="input na-note" :value="unavailable[selected]" maxlength="200" :placeholder="$t('schedule.naNote')"
                @change="setUnavailable([selected], true, $event.target.value.trim())" @keydown.enter="$event.target.blur()"
              >
              <div v-if="clashes(selected)" class="na-clash">⚠ {{ $t('schedule.naClash', { n: clashes(selected) }) }}</div>
            </div>
            <button v-else class="btn ghost sm na-add" @click="setUnavailable([selected], true)">🚫 {{ $t('schedule.naMark') }}</button>
            <div v-if="!byDay[selected]?.length" class="muted small">{{ $t('schedule.dayEmpty') }}</div>
            <ul v-else class="day-list">
              <li v-for="e in byDay[selected]" :key="e.key">
                <ScheduleEntryCard
                  v-if="e.schedule" :schedule="e.schedule" :past="isPast(e.schedule)" :busy="toggling.has(e.schedule.id)"
                  @edit="editing = $event" @toggle-done="toggleDone"
                />
                <RouterLink v-else :to="deadlineTo(e.deadline)" class="entry dl" :class="{ done: e.deadline.done, past: !e.deadline.done && deadlinePast(e.deadline) }" style="--c: var(--danger)">
                  <div class="row1">
                    <span class="badge">⚑ {{ deadlineLabel(e.deadline) }}</span>
                    <!-- a reply deadline of an offer already answered on its site -->
                    <span v-if="e.deadline.done" class="replied">✓ {{ $t('schedule.replied') }}</span>
                  </div>
                  <div class="ttl">{{ e.deadline.company ?? e.deadline.name }}</div>
                  <div v-if="e.deadline.kind === 'es'" class="muted small">{{ e.deadline.name }}</div>
                </RouterLink>
              </li>
            </ul>
          </div>
        </div>

        <div class="card up-card">
          <div class="card-head"><h2>{{ $t('schedule.nextDays') }}</h2><span class="muted num">{{ upcoming.length }}</span></div>
          <div class="card-body">
            <div v-if="!upcomingGroups.length" class="muted small">{{ $t('schedule.noUpcoming') }}</div>
            <!-- a timeline: a ring per day, a dot per schedule; what is over is greyed -->
            <ol v-else class="tl">
              <template v-for="g in upcomingGroups" :key="g.date">
                <li class="tl-day">
                  <button class="gdate" @click="goDate(g.date)">
                    <span>{{ dayTitle(g.date) }}</span><span class="rel" :class="{ now: daysUntil(g.date) === 0 }">{{ relDay(g.date) }}</span>
                  </button>
                </li>
                <li v-for="s in g.items" :key="s.id" class="tl-item" :class="{ past: isPast(s) }" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
                  <ScheduleEntryCard :schedule="s" :past="isPast(s)" :busy="toggling.has(s.id)" @edit="editing = $event" @toggle-done="toggleDone" />
                </li>
              </template>
            </ol>
          </div>
        </div>
      </div>
    </div>

    <ScheduleForm
      v-if="editing" :schedule="editing.id ? editing : null" :date="editing.id ? '' : (editing.at ?? selected)"
      @close="editing = null" @saved="onSaved" @deleted="onSaved"
    />
  </div>
</template>

<style scoped>
.head-actions { display: flex; align-items: center; gap: 10px; }
.small { font-size: 12px; }
.notify { color: var(--muted); }
.notify.on { color: var(--text-2); }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 14px; align-items: start; }
.side { display: flex; flex-direction: column; gap: 14px; }

.cal { padding: 14px; }
.cal-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.period { font-size: 17px; margin: 0 0 0 6px; white-space: nowrap; }
.nav { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }

/* week: time grid */
.wk { display: flex; flex-direction: column; min-height: 0; border: 1px solid var(--border); border-radius: var(--radius-sm); overflow: hidden; }
.wk-row { display: grid; grid-template-columns: 56px repeat(7, minmax(0, 1fr)); }
/* the rows above the scrolling grid keep a scrollbar's room so their columns line up with it */
.wk-head, .wk-allday { overflow-y: hidden; scrollbar-gutter: stable; }
.wk-head { border-bottom: 1px solid var(--border); }
.wk-day {
  display: flex; align-items: center; justify-content: center; gap: 6px; padding: 8px 0;
  border: 0; border-left: 1px solid var(--border); background: none; cursor: pointer;
  color: var(--text-2); font: 12px var(--font);
}
.wk-day.weekend { color: var(--muted); }
.wk-day .dn { font-size: 15px; font-weight: 600; color: var(--text); width: 28px; height: 28px; display: grid; place-items: center; border-radius: 50%; }
.wk-day.today .dn { background: var(--accent); color: #fff; }
.wk-day.on:not(.today) .dn { box-shadow: inset 0 0 0 1px var(--accent); }
.wk-allday { border-bottom: 1px solid var(--border-strong); max-height: 96px; overflow-y: auto; }
.gutter { font-size: 11px; color: var(--muted); text-align: right; padding: 6px 8px 0 0; }
.ad-cell { border-left: 1px solid var(--border); padding: 4px; display: flex; flex-direction: column; gap: 3px; min-width: 0; min-height: 30px; cursor: pointer; }
.ad-cell.on { background: color-mix(in srgb, var(--accent) 7%, transparent); }
.chip.link { cursor: pointer; }
/* rows added above keep the view in place by script, so the browser's own scroll anchoring is off */
.wk-body {
  flex: 1; min-height: 0; height: 70vh; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable;
  overflow-anchor: none; scroll-snap-type: y mandatory;
}
.wk-grid { position: relative; overflow: hidden; scroll-snap-align: start; }
/* a heavier line where one week ends and the next begins */
.wk-grid + .wk-grid::before { content: ''; position: absolute; top: 0; left: 0; right: 0; height: 2px; background: var(--border-strong); z-index: 4; pointer-events: none; }
.hours { position: relative; padding: 0; }
.hr { position: absolute; right: 8px; transform: translateY(-50%); font-size: 11px; }
.col { position: relative; border-left: 1px solid var(--border); cursor: default; }
.seg-open, .seg-band { position: absolute; left: 56px; right: 0; }
.seg-open { pointer-events: none; background: repeating-linear-gradient(to bottom, var(--border) 0 1px, transparent 1px var(--h)); }
/* a folded stretch of empty hours: a thin striped band across the week, click to open it */
.seg-band {
  z-index: 1; display: flex; align-items: center; justify-content: center; padding: 0; cursor: pointer;
  border: 0; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border);
  background: repeating-linear-gradient(135deg, var(--surface-2) 0 6px, transparent 6px 12px);
  color: var(--muted); font: 11px var(--font);
}
.seg-band:hover { color: var(--text-2); background-color: var(--surface-2); }
.col.weekend { background-color: color-mix(in srgb, var(--surface-2) 50%, transparent); }
.col.today { background-color: color-mix(in srgb, var(--accent) 5%, transparent); }
.blk {
  position: absolute; overflow: hidden; padding: 3px 6px; text-align: left; cursor: pointer;
  display: flex; flex-direction: column; gap: 1px; border: 0; border-left: 3px solid var(--c); border-radius: 4px;
  background: color-mix(in srgb, var(--c) 22%, var(--surface)); color: color-mix(in srgb, var(--c) 55%, white);
  font: 11.5px/1.3 var(--font);
}
.blk:hover { background: color-mix(in srgb, var(--c) 32%, var(--surface)); z-index: 2; }
.blk .tm { font-size: 10.5px; opacity: .85; }
.blk .co { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.blk .ti { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; opacity: .85; }
.blk.short { flex-direction: row; align-items: center; gap: 4px; padding-top: 1px; padding-bottom: 1px; }
.blk.short .ti { display: none; }
.blk.done { opacity: .5; text-decoration: line-through; }
.blk.past:not(.done) { opacity: .6; }
.now { position: absolute; left: 0; right: 0; height: 2px; background: var(--danger); z-index: 3; pointer-events: none; }
.now::before { content: ''; position: absolute; left: -5px; top: -4px; width: 10px; height: 10px; border-radius: 50%; background: var(--danger); }
/* month: scrolling week rows; the header keeps a scrollbar's room so its columns line up with them */
.mo { display: flex; flex-direction: column; min-height: 0; }
.mo-row { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; padding-bottom: 4px; box-sizing: border-box; }
.mo-head { overflow-y: hidden; scrollbar-gutter: stable; padding-bottom: 0; }
.mo-body { height: 70vh; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; overflow-anchor: none; }
.wd { text-align: center; font-size: 12px; color: var(--muted); padding: 2px 0 6px; }
.cell {
  min-height: 0; overflow: hidden; padding: 6px; display: flex; flex-direction: column; gap: 3px; align-items: stretch;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
  color: var(--text); font: 12px var(--font); text-align: left; cursor: pointer; min-width: 0;
  transition: opacity .2s, background-color .2s;
}
.cell:hover { border-color: var(--border-strong); }
.cell.out { background: transparent; opacity: .5; }
.dh { display: flex; align-items: center; gap: 4px; }
.mname { font-size: 12px; font-weight: 600; color: var(--text-2); }
.cell.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
.dn { font-size: 12px; color: var(--text-2); width: 22px; height: 22px; display: grid; place-items: center; border-radius: 50%; }
.cell.weekend .dn { color: var(--muted); }
.cell.today .dn { background: var(--accent); color: #fff; }
.chip {
  display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  padding: 1px 6px; border-radius: 4px; font-size: 11.5px;
  background: color-mix(in srgb, var(--c) 16%, transparent); color: color-mix(in srgb, var(--c) 65%, white);
  border-left: 2px solid var(--c);
}
.chip.dl { background: transparent; border: 1px dashed color-mix(in srgb, var(--c) 60%, transparent); }
.chip.done { opacity: .5; text-decoration: line-through; }
.chip .tm { opacity: .8; margin-right: 2px; }
.more { font-size: 11px; color: var(--muted); padding-left: 4px; }

/* 不能参加: the day is hatched in red; the marking mode's clicks toggle it, so no text gets selected by shift-clicks */
.cal-page { --na-hatch: repeating-linear-gradient(135deg, color-mix(in srgb, var(--danger) 14%, transparent) 0 5px, transparent 5px 11px); }
.marking { user-select: none; }
.marking .cell, .marking .col, .marking .ad-cell, .marking .wk-day { cursor: crosshair; }
.btn.na-on { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 50%, transparent); background: var(--danger-soft); }
.na-hint { color: var(--danger); }
.cell.na { background-image: var(--na-hatch); border-color: color-mix(in srgb, var(--danger) 40%, var(--border)); }
.cell.na.out { opacity: .6; }
.col.na, .ad-cell.na { background-image: var(--na-hatch); }
.wk-day.na { color: var(--danger); }
.na-mark { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; color: var(--danger); }
.dh .na-mark { margin-left: auto; }
.na-add { margin: -2px 0 8px -6px; color: var(--muted); }
.na-bar {
  margin-bottom: 10px; padding: 8px 10px; border-radius: var(--radius-sm); display: flex; flex-direction: column; gap: 6px;
  border: 1px solid color-mix(in srgb, var(--danger) 40%, var(--border)); background-image: var(--na-hatch);
}
.na-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.na-tag { font-size: 12px; font-weight: 600; color: var(--danger); }
.na-note { height: 30px; font-size: 12px; }
.na-clash { font-size: 12px; color: var(--warn); }

.day-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.entry {
  display: block; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-2);
  border: 1px solid var(--border); border-left: 3px solid var(--c);
}
.entry.past { opacity: .55; filter: grayscale(1); }
.entry.done { opacity: .5; }
.entry.done .ttl { text-decoration: line-through; }
.replied { margin-left: auto; color: var(--ok); }
a.entry:hover { border-color: var(--border-strong); }
.row1 { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.row1 .tm { color: var(--text-2); }
.ttl { margin-top: 3px; font-weight: 500; }

/* 接下来 7 天: the rail runs through every day; a ring marks each day, a dot (the schedule's colour) each card */
.tl { list-style: none; margin: 0; padding: 0 0 0 22px; position: relative; }
.tl::before { content: ''; position: absolute; left: 6px; top: 8px; bottom: 8px; width: 2px; background: var(--border-strong); border-radius: 1px; }
.tl-day { position: relative; margin: 14px 0 8px; }
.tl-day:first-child { margin-top: 0; }
.tl-day::before {
  content: ''; position: absolute; left: -21px; top: 2px; width: 12px; height: 12px; border-radius: 50%;
  background: var(--surface); border: 2px solid var(--accent); z-index: 1;
}
.tl-item { position: relative; margin-bottom: 8px; }
.tl-item::before {
  content: ''; position: absolute; left: -19px; top: 12px; width: 8px; height: 8px; border-radius: 50%;
  background: var(--c); z-index: 1;
}
.tl-item.past::before { background: var(--muted); }
.gdate {
  width: 100%; display: flex; justify-content: space-between; padding: 0 0 4px;
  border: 0; border-bottom: 1px solid var(--border); background: none; cursor: pointer;
  color: var(--text-2); font: 600 12px var(--font);
}
.gdate:hover { color: var(--text); }
.rel { font-weight: 500; color: var(--muted); }
.rel.now { color: var(--warn); }

/* wide screens: the page is the window's height and does not scroll; the calendar fills it,
   and the right column's cards scroll inside themselves (the day card at most 45% of it) */
@media (min-width: 1101px) {
  .cal-page { height: 100vh; min-height: 560px; display: flex; flex-direction: column; padding-bottom: 28px; }
  .layout { flex: 1; min-height: 0; grid-template-rows: minmax(0, 1fr); align-items: stretch; }
  .cal { display: flex; flex-direction: column; min-height: 0; }
  .wk, .mo { flex: 1; }
  .wk-body, .mo-body { flex: 1; min-height: 0; height: auto; }
  .side { min-height: 0; }
  .side .card { display: flex; flex-direction: column; min-height: 0; }
  .side .card-body { flex: 0 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; }
  .side .card-body::-webkit-scrollbar-thumb { border-color: var(--surface); }
  .day-card { flex: 0 0 auto; max-height: 45%; }
  .up-card { flex: 0 1 auto; }
}
@media (max-width: 1100px) {
  .layout { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .cell { padding: 4px; }
  .chip { font-size: 0; padding: 0; height: 4px; border: 0; background: var(--c); }
  .more { display: none; }
}
</style>
