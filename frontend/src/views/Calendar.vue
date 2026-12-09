<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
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
// the shown month lives in ?m=2026-11 so going back to the page keeps it
const month = computed(() => (/^\d{4}-\d{2}$/.test(route.query.m ?? '') ? route.query.m : today.slice(0, 7)))
const t0 = new Date()
const tomorrow = isoDate(new Date(t0.getFullYear(), t0.getMonth(), t0.getDate() + 1))
const picked = ref(null) // the day clicked; null = today, or tomorrow once today is over (see `selected`)
const data = ref({ schedules: [], deadlines: [] })
const loadedRange = ref(null) // [first, last] date `data` covers
const editing = ref(null) // {} = new, a schedule = edit it

// 6 weeks starting on Monday, covering the whole month
const days = computed(() => {
  const [y, m] = month.value.split('-').map(Number)
  const first = new Date(y, m - 1, 1)
  const start = new Date(y, m - 1, 1 - ((first.getDay() + 6) % 7))
  return Array.from({ length: 42 }, (_, i) => {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    const iso = isoDate(d)
    return { iso, day: d.getDate(), inMonth: d.getMonth() === m - 1, weekend: d.getDay() % 6 === 0 }
  })
})

async function load() {
  const range = days.value
  try {
    data.value = await api.listSchedules(range[0].iso, range.at(-1).iso)
    loadedRange.value = [range[0].iso, range.at(-1).iso]
  } catch (e) {
    toast(e.message, 'err')
  }
}
watch(month, load, { immediate: true })

// date -> entries: deadlines and all-day schedules first, then by start time
const byDay = computed(() => {
  const map = {}
  for (const d of data.value.deadlines) (map[d.date] ??= []).push({ key: `d-${d.kind}-${d.version_id ?? d.offer_id}`, deadline: d, sort: '' })
  for (const s of data.value.schedules) {
    const sort = s.all_day ? '0' : s.start_at.slice(11, 16)
    ;(map[s.start_at.slice(0, 10)] ??= []).push({ key: `s-${s.id}`, schedule: s, sort })
  }
  for (const list of Object.values(map)) list.sort((a, b) => a.sort.localeCompare(b.sort))
  return map
})

const weekdays = computed(() =>
  // 2024-01-01 was a Monday
  Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(intlLocale(), { weekday: 'short' })),
)
const monthTitle = computed(() => {
  const [y, m] = month.value.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(intlLocale(), { year: 'numeric', month: 'long' })
})
const dayTitle = (iso) =>
  new Date(iso + 'T00:00:00').toLocaleDateString(intlLocale(), { month: 'long', day: 'numeric', weekday: 'short' })

function shift(n) {
  const [y, m] = month.value.split('-').map(Number)
  const d = new Date(y, m - 1 + n, 1)
  router.replace({ query: { ...route.query, m: isoDate(d).slice(0, 7) } })
}
function goToday() {
  picked.value = today
  router.replace({ query: { ...route.query, m: today.slice(0, 7) } })
}
function pick(d) {
  picked.value = d.iso
  if (!d.inMonth) router.replace({ query: { ...route.query, m: d.iso.slice(0, 7) } })
}

function deadlineLabel(d) {
  return d.kind === 'es' ? t('schedule.esDeadline') : t('schedule.offerDeadline')
}
function deadlineTo(d) {
  return d.kind === 'es' ? `/entry-sheets?version=${d.version_id}` : `/offers/${d.offer_id}`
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

// the form autosaves; refresh after each save while it stays open
async function onSaved() {
  await Promise.all([load(), refreshReminders()])
}

const perm = ref('Notification' in window ? Notification.permission : 'unsupported')
async function askNotify() {
  perm.value = await enableNotifications()
  if (perm.value === 'denied') toast(t('schedule.notifyDenied'), 'err')
  else if (perm.value === 'unsupported') toast(t('schedule.notifyUnsupported'), 'err')
  else if (perm.value === 'granted') toast(t('schedule.notifyOn'))
}
</script>

<template>
  <div class="page cal-page">
    <div class="page-head">
      <div>
        <h1>{{ $t('schedule.calendarTitle') }}</h1>
      </div>
      <div class="head-actions">
        <span v-if="perm === 'granted'" class="muted small">🔔 {{ $t('schedule.notifyOn') }}</span>
        <button v-else-if="perm !== 'unsupported'" class="btn" @click="askNotify">🔔 {{ $t('schedule.notifyEnable') }}</button>
        <button class="btn primary" @click="editing = {}">{{ $t('schedule.add') }}</button>
      </div>
    </div>

    <div class="layout">
      <div class="card cal">
        <div class="cal-head">
          <h2 class="month">{{ monthTitle }}</h2>
          <div class="nav">
            <button class="btn sm" :title="$t('schedule.prev')" :aria-label="$t('schedule.prev')" @click="shift(-1)">‹</button>
            <button class="btn sm" @click="goToday">{{ $t('schedule.thisMonth') }}</button>
            <button class="btn sm" :title="$t('schedule.next')" :aria-label="$t('schedule.next')" @click="shift(1)">›</button>
          </div>
        </div>
        <div class="grid">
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
                <span v-if="!e.schedule.all_day" class="num tm">{{ e.schedule.start_at.slice(11, 16) }}</span>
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
                <ScheduleEntryCard v-if="e.schedule" :schedule="e.schedule" :past="isPast(e.schedule)" @edit="editing = $event" />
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
                  <button class="gdate" @click="picked = g.date; router.replace({ query: { ...route.query, m: g.date.slice(0, 7) } })">
                    <span>{{ dayTitle(g.date) }}</span><span class="rel" :class="{ now: daysUntil(g.date) === 0 }">{{ relDay(g.date) }}</span>
                  </button>
                </li>
                <li v-for="s in g.items" :key="s.id" class="tl-item" :class="{ past: isPast(s) }" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
                  <ScheduleEntryCard :schedule="s" :past="isPast(s)" @edit="editing = $event" />
                </li>
              </template>
            </ol>
          </div>
        </div>
      </div>
    </div>

    <ScheduleForm
      v-if="editing" :schedule="editing.id ? editing : null" :date="editing.id ? '' : selected"
      @close="editing = null" @saved="onSaved"
    />
  </div>
</template>

<style scoped>
.head-actions { display: flex; align-items: center; gap: 10px; }
.small { font-size: 12px; }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 14px; align-items: start; }
.side { display: flex; flex-direction: column; gap: 14px; }

.cal { padding: 14px; }
.cal-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.month { font-size: 17px; }
.nav { display: flex; gap: 6px; }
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

/* 接下来 14 天: the rail runs through every day; a ring marks each day, a dot (the schedule's colour) each card */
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
