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
const data = ref({ schedules: [], deadlines: [] })
const loadedRange = ref(null) // [first, last] date `data` covers
const editing = ref(null) // {} = new, a schedule = edit it

// month: 6 weeks starting on Monday, covering the whole month; week: the 7 days from its Monday
const days = computed(() => {
  const week = view.value === 'week'
  const start = week ? weekStart.value : mondayOf(`${month.value}-01`)
  const m = Number(month.value.slice(5, 7))
  return Array.from({ length: week ? 7 : 42 }, (_, i) => {
    const iso = addDays(start, i)
    const d = parseIso(iso)
    return { iso, day: d.getDate(), inMonth: week || d.getMonth() === m - 1, weekend: d.getDay() % 6 === 0 }
  })
})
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

// ---- week view: a 0–24 h time grid (all-day entries and deadlines in a row above it) ----
// an open hour stretches so the grid fills the visible height, but is never shorter than this
const MIN_HOUR_PX = 36
const bodyH = ref(0) // the scroll box's height, kept by a ResizeObserver
const MIN_MINUTES = 30 // a short (or endless) schedule still gets a block this tall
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

// date -> timed blocks {s, start, end (minutes of that day), col, cols}; a schedule running past midnight
// is cut into one block per day; overlapping ones share the day's width side by side
const timedByDay = computed(() => {
  const map = {}
  for (const d of days.value) map[d.iso] = []
  for (const s of data.value.schedules) {
    if (s.all_day) continue
    const startDay = s.start_at.slice(0, 10)
    const endDay = s.end_at ? s.end_at.slice(0, 10) : startDay
    for (const d of days.value) {
      if (d.iso < startDay || d.iso > endDay) continue
      const start = d.iso === startDay ? minutesOf(s.start_at) : 0
      const end = d.iso === endDay && s.end_at ? minutesOf(s.end_at) : d.iso === endDay ? start : 1440
      if (end <= start && d.iso !== startDay) continue // ends exactly at midnight
      map[d.iso].push({ key: `${s.id}-${d.iso}`, s, start, end, bottom: Math.min(1440, Math.max(end, start + MIN_MINUTES)) })
    }
  }
  for (const list of Object.values(map)) {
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
  return map
})
// hours no schedule of the week touches collapse into a thin band (runs of 2+ hours);
// a click on a band opens it until the week changes. Working hours 09:00–18:00 are always open.
const BAND_PX = 22
const openBands = ref(new Set())
watch(rangeKey, () => { openBands.value = new Set() })
const segPlan = computed(() => {
  const busy = Array(24).fill(false)
  for (let h = 9; h < 18; h++) busy[h] = true
  for (const list of Object.values(timedByDay.value)) {
    for (const b of list) for (let h = Math.floor(b.start / 60); h < Math.ceil(b.bottom / 60); h++) busy[h] = true
  }
  const segs = []
  for (let h = 0; h < 24;) {
    let to = h + 1
    while (to < 24 && busy[to] === busy[h]) to++
    const key = `${h}-${to}`
    segs.push({ key, from: h, to, collapsed: !busy[h] && to - h >= 2 && !openBands.value.has(key) })
    h = to
  }
  return segs
})
const hourPx = computed(() => {
  const plan = segPlan.value
  const bands = plan.filter((g) => g.collapsed).length
  const openHours = plan.reduce((n, g) => n + (g.collapsed ? 0 : g.to - g.from), 0)
  return Math.max(MIN_HOUR_PX, (bodyH.value - bands * BAND_PX) / openHours)
})
const segments = computed(() => {
  let y = 0
  return segPlan.value.map((g) => {
    const height = g.collapsed ? BAND_PX : (g.to - g.from) * hourPx.value
    y += height
    return { ...g, y: y - height, height }
  })
})
const gridHeight = computed(() => segments.value.reduce((n, g) => n + g.height, 0))
// minutes of the day -> y in the grid, and back
function yOf(min) {
  const g = segments.value.find((g) => min < g.to * 60) ?? segments.value.at(-1)
  return g.y + ((min - g.from * 60) / ((g.to - g.from) * 60)) * g.height
}
function minOfY(y) {
  const g = segments.value.find((g) => y < g.y + g.height) ?? segments.value.at(-1)
  return g.from * 60 + ((y - g.y) / g.height) * (g.to - g.from) * 60
}
function openBand(g) {
  openBands.value = new Set(openBands.value).add(g.key)
}
// the hour labels: every hour boundary inside an open stretch
const hourLabels = computed(() =>
  segments.value.filter((g) => !g.collapsed).flatMap((g) =>
    Array.from({ length: g.to - g.from + 1 }, (_, i) => g.from + i).filter((h) => h > 0 && h < 24),
  ).filter((h, i, a) => a.indexOf(h) === i),
)

const blockStyle = (b) => ({
  top: `${yOf(b.start)}px`,
  height: `${yOf(b.bottom) - yOf(b.start) - 2}px`,
  left: `calc(${(b.col / b.cols) * 100}% + 2px)`,
  width: `calc(${100 / b.cols}% - 4px)`,
  '--c': SCHEDULE_MAP[b.s.type].color,
})
const hm = (min) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`
const blockTime = (b) => (b.end > b.start ? `${hm(b.start)}–${hm(b.end)}` : hm(b.start))

// the red "now" line in today's column
const nowTop = computed(() => {
  const d = new Date(now.value)
  return yOf(d.getHours() * 60 + d.getMinutes())
})

// double-click an empty spot: a new schedule starting at that half hour
function newAt(d, ev) {
  const min = Math.min(1410, Math.floor(minOfY(ev.offsetY) / 30) * 30)
  picked.value = d.iso
  editing.value = { at: `${d.iso}T${hm(min)}` }
}

// a week opens scrolled to its top: the empty hours are folded, so it mostly fits
const wkBody = ref(null)
const ro = new ResizeObserver(([e]) => { bodyH.value = e.contentRect.height })
watch(wkBody, (el, old) => {
  if (old) ro.unobserve(old)
  if (el) ro.observe(el)
})
onUnmounted(() => ro.disconnect())
function scrollWeek() {
  nextTick(() => { if (wkBody.value) wkBody.value.scrollTop = 0 })
}
watch([view, rangeKey], ([v]) => v === 'week' && scrollWeek(), { immediate: true })

const weekdays = computed(() =>
  // 2024-01-01 was a Monday
  Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(intlLocale(), { weekday: 'short' })),
)
const periodTitle = computed(() => {
  if (view.value === 'week') {
    const fmt = new Intl.DateTimeFormat(intlLocale(), { year: 'numeric', month: 'short', day: 'numeric' })
    return fmt.formatRange(parseIso(days.value[0].iso), parseIso(days.value[6].iso))
  }
  return parseIso(`${month.value}-01`).toLocaleDateString(intlLocale(), { year: 'numeric', month: 'long' })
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
  storedView.value = v
  localStorage.setItem(VIEW_KEY, v)
  // keep the selected day in sight when it is on screen, else the start of the shown period
  const shown = selected.value >= days.value[0].iso && selected.value <= days.value.at(-1).iso
  const anchor = shown && days.value.find((d) => d.iso === selected.value)?.inMonth
    ? selected.value
    : view.value === 'week' ? weekStart.value : `${month.value}-01`
  showDate(anchor, v)
}
function shift(n) {
  if (view.value === 'week') return showDate(addDays(weekStart.value, 7 * n))
  const [y, m] = month.value.split('-').map(Number)
  showDate(isoDate(new Date(y, m - 1 + n, 1)))
}
function goToday() {
  picked.value = today
  showDate(today)
}
function goDate(iso) {
  picked.value = iso
  showDate(iso)
}
function pick(d) {
  picked.value = d.iso
  if (!d.inMonth) showDate(d.iso)
}

function deadlineLabel(d) {
  return d.kind === 'es' ? t('schedule.esDeadline') : t('schedule.offerDeadline')
}
function deadlineTo(d) {
  if (d.kind === 'es') return d.offer_id ? `/offers/${d.offer_id}/es` : '/entry-sheets'
  return `/offers/${d.offer_id}`
}

// nothing of today is left once each of its schedules is over or done (a deadline of today keeps it);
// known only after today's data has loaded, so the card does not jump to tomorrow and back
const todayOver = computed(() => {
  const r = loadedRange.value
  if (!r || today < r[0] || today > r[1]) return false
  return (byDay.value[today] ?? []).every((e) => e.schedule && (e.schedule.done || isPast(e.schedule)))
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
            <button v-if="notifyState === 'default'" class="btn sm" @click="turnOnNotifications">🔔 {{ $t('schedule.notifyEnable') }}</button>
            <span v-else class="small notify" :class="{ on: notifyState === 'granted' }">🔔 {{ $t(NOTIFY_TEXT[notifyState]) }}</span>
            <button class="btn sm primary" @click="editing = {}">{{ $t('schedule.add') }}</button>
          </div>
        </div>
        <!-- week: a 0–24 h time grid like a desk calendar's -->
        <div v-if="view === 'week'" class="wk">
          <div class="wk-row wk-head">
            <div class="gutter"></div>
            <button
              v-for="(d, i) in days" :key="d.iso" type="button" class="wk-day"
              :class="{ today: d.iso === today, on: d.iso === selected, weekend: d.weekend }" @click="pick(d)"
            >
              <span>{{ weekdays[i] }}</span><span class="dn num">{{ d.day }}</span>
            </button>
          </div>
          <div class="wk-row wk-allday">
            <div class="gutter muted">{{ $t('schedule.allDay') }}</div>
            <div v-for="d in days" :key="d.iso" class="ad-cell" :class="{ on: d.iso === selected }" @click="pick(d)">
              <span
                v-for="e in allDayByDay[d.iso] ?? []" :key="e.key" class="chip"
                :class="{ dl: e.deadline, done: e.schedule?.done, link: e.schedule }"
                :style="{ '--c': e.schedule ? SCHEDULE_MAP[e.schedule.type].color : 'var(--danger)' }"
                :title="e.schedule ? `${e.schedule.company} · ${e.schedule.title}` : `${deadlineLabel(e.deadline)} · ${e.deadline.company ?? e.deadline.name}`"
                @click.stop="e.schedule ? (editing = e.schedule) : pick(d)"
              >
                <template v-if="e.schedule">{{ e.schedule.company }}</template>
                <template v-else>⚑ {{ e.deadline.company ?? e.deadline.name }}</template>
              </span>
            </div>
          </div>
          <div ref="wkBody" class="wk-body">
            <div class="wk-row wk-grid" :style="{ height: `${gridHeight}px`, '--h': `${hourPx}px` }">
              <div class="gutter hours">
                <span v-for="h in hourLabels" :key="h" class="hr num" :style="{ top: `${yOf(h * 60)}px` }">{{ hm(h * 60) }}</span>
              </div>
              <!-- the hour lines, and a band for each folded stretch across the whole week -->
              <template v-for="g in segments" :key="g.key">
                <div v-if="!g.collapsed" class="seg-open" :style="{ top: `${g.y}px`, height: `${g.height}px` }"></div>
                <button
                  v-else type="button" class="seg-band" :style="{ top: `${g.y}px`, height: `${g.height}px` }"
                  :title="$t('schedule.expandHours')" @click="openBand(g)"
                >
                  <span class="num">{{ hm(g.from * 60) }} – {{ hm(g.to * 60) }}</span>
                </button>
              </template>
              <div
                v-for="d in days" :key="d.iso" class="col" :class="{ today: d.iso === today, weekend: d.weekend }"
                @click.self="pick(d)" @dblclick.self="newAt(d, $event)"
              >
                <button
                  v-for="b in timedByDay[d.iso]" :key="b.key" type="button" class="blk"
                  :class="{ done: b.s.done, past: isPast(b.s), short: b.bottom - b.start < 45 }" :style="blockStyle(b)"
                  :title="`${blockTime(b)} ${b.s.company} · ${b.s.title}`" @click="picked = d.iso; editing = b.s"
                >
                  <span class="num tm">{{ blockTime(b) }}</span>
                  <span class="co">{{ b.s.company }}</span>
                  <span class="ti">{{ b.s.title }}</span>
                </button>
                <div v-if="d.iso === today" class="now" :style="{ top: `${nowTop}px` }"></div>
              </div>
            </div>
          </div>
        </div>

        <div v-else class="grid">
          <div v-for="w in weekdays" :key="w" class="wd">{{ w }}</div>
          <button
            v-for="d in days" :key="d.iso" type="button" class="cell"
            :class="{ out: !d.inMonth, today: d.iso === today, on: d.iso === selected, weekend: d.weekend }"
            @click="pick(d)" @dblclick="picked = d.iso; editing = {}"
          >
            <span class="dn num">{{ d.day }}</span>
            <span
              v-for="e in (byDay[d.iso] ?? []).slice(0, 3)" :key="e.key" class="chip"
              :class="{ dl: e.deadline, done: e.schedule?.done }"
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

      <div class="side">
        <div class="card day-card">
          <div class="card-head">
            <h2>{{ dayTitle(selected) }}</h2>
            <button class="btn ghost sm" @click="editing = {}">＋</button>
          </div>
          <div class="card-body">
            <div v-if="!byDay[selected]?.length" class="muted small">{{ $t('schedule.dayEmpty') }}</div>
            <ul v-else class="day-list">
              <li v-for="e in byDay[selected]" :key="e.key">
                <ScheduleEntryCard
                  v-if="e.schedule" :schedule="e.schedule" :past="isPast(e.schedule)" :busy="toggling.has(e.schedule.id)"
                  @edit="editing = $event" @toggle-done="toggleDone"
                />
                <RouterLink v-else :to="deadlineTo(e.deadline)" class="entry dl" :class="{ past: deadlinePast(e.deadline) }" style="--c: var(--danger)">
                  <div class="row1"><span class="badge">⚑ {{ deadlineLabel(e.deadline) }}</span></div>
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
.wk-body { flex: 1; min-height: 0; height: 70vh; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.wk-grid { position: relative; overflow: hidden; }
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
.grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }
.wd { text-align: center; font-size: 12px; color: var(--muted); padding: 2px 0 6px; }
.cell {
  min-height: 104px; padding: 6px; display: flex; flex-direction: column; gap: 3px; align-items: stretch;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
  color: var(--text); font: 12px var(--font); text-align: left; cursor: pointer; min-width: 0;
}
.cell:hover { border-color: var(--border-strong); }
.cell.out { background: transparent; opacity: .5; }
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

.day-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.entry {
  display: block; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-2);
  border: 1px solid var(--border); border-left: 3px solid var(--c);
}
.entry.past { opacity: .55; filter: grayscale(1); }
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
  .grid { flex: 1; min-height: 0; grid-template-rows: auto repeat(6, minmax(0, 1fr)); }
  .wk { flex: 1; }
  .wk-body { height: auto; }
  .cell { min-height: 0; overflow: hidden; }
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
  .cell { min-height: 56px; padding: 4px; }
  .chip { font-size: 0; padding: 0; height: 4px; border: 0; background: var(--c); }
  .more { display: none; }
}
</style>
