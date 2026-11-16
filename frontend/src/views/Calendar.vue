<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { intlLocale } from '../i18n'
import ScheduleForm from '../components/ScheduleForm.vue'
import { SCHEDULE_MAP, daysUntil, isoDate, remindLabel, scheduleTime } from '../constants'
import { enableNotifications, refreshReminders, reminders } from '../reminders'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const today = isoDate(new Date())
// the shown month lives in ?m=2026-11 so going back to the page keeps it
const month = computed(() => (/^\d{4}-\d{2}$/.test(route.query.m ?? '') ? route.query.m : today.slice(0, 7)))
const selected = ref(today)
const data = ref({ schedules: [], deadlines: [] })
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
  selected.value = today
  router.replace({ query: { ...route.query, m: today.slice(0, 7) } })
}
function pick(d) {
  selected.value = d.iso
  if (!d.inMonth) router.replace({ query: { ...route.query, m: d.iso.slice(0, 7) } })
}

function deadlineLabel(d) {
  return d.kind === 'es' ? t('schedule.esDeadline') : t('schedule.offerDeadline')
}
function deadlineTo(d) {
  return d.kind === 'es' ? `/entry-sheets?version=${d.version_id}` : `/offers/${d.offer_id}`
}

// side list: the next 14 days, grouped by date
const upcomingGroups = computed(() => {
  const groups = []
  for (const s of reminders.upcoming) {
    const date = s.start_at.slice(0, 10)
    if (groups.at(-1)?.date !== date) groups.push({ date, items: [] })
    groups.at(-1).items.push(s)
  }
  return groups
})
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
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ $t('schedule.calendarTitle') }}</h1>
        <p>{{ $t('schedule.calendarSubtitle') }}</p>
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
            @click="pick(d)" @dblclick="selected = d.iso; editing = {}"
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
        <div class="card">
          <div class="card-head">
            <h2>{{ dayTitle(selected) }}</h2>
            <button class="btn ghost sm" @click="editing = {}">＋</button>
          </div>
          <div class="card-body">
            <div v-if="!byDay[selected]?.length" class="muted small">{{ $t('schedule.dayEmpty') }}</div>
            <ul v-else class="day-list">
              <li v-for="e in byDay[selected]" :key="e.key">
                <div
                  v-if="e.schedule" class="entry" :class="{ done: e.schedule.done }"
                  :style="{ '--c': SCHEDULE_MAP[e.schedule.type].color }"
                >
                  <div class="row1">
                    <span class="num tm">{{ scheduleTime(e.schedule) }}</span>
                    <span class="badge">{{ SCHEDULE_MAP[e.schedule.type].label }}</span>
                    <button class="btn ghost sm edit" :title="$t('common.edit')" @click="editing = e.schedule">✎</button>
                  </div>
                  <div class="ttl">{{ e.schedule.title }}</div>
                  <RouterLink :to="`/offers/${e.schedule.offer_id}/schedule`" class="co">{{ e.schedule.company }}{{ e.schedule.position ? ` · ${e.schedule.position}` : '' }}</RouterLink>
                  <div class="meta">
                    <span v-if="e.schedule.location">📍 {{ e.schedule.location }}</span>
                    <a v-if="e.schedule.url" :href="e.schedule.url" target="_blank" rel="noopener" class="link">🔗 {{ $t('schedule.join') }}</a>
                    <span class="muted">{{ $t('schedule.remindBadge', { when: remindLabel(e.schedule.remind_minutes) }) }}</span>
                  </div>
                  <div v-if="e.schedule.note" class="note">{{ e.schedule.note }}</div>
                </div>
                <RouterLink v-else :to="deadlineTo(e.deadline)" class="entry dl" style="--c: var(--danger)">
                  <div class="row1"><span class="badge">⚑ {{ deadlineLabel(e.deadline) }}</span></div>
                  <div class="ttl">{{ e.deadline.company ?? e.deadline.name }}</div>
                  <div v-if="e.deadline.kind === 'es'" class="muted small">{{ e.deadline.name }}</div>
                </RouterLink>
              </li>
            </ul>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('schedule.nextDays') }}</h2><span class="muted num">{{ reminders.upcoming.length }}</span></div>
          <div class="card-body">
            <div v-if="!upcomingGroups.length" class="muted small">{{ $t('schedule.noUpcoming') }}</div>
            <div v-for="g in upcomingGroups" :key="g.date" class="group">
              <button class="gdate" @click="selected = g.date; router.replace({ query: { ...route.query, m: g.date.slice(0, 7) } })">
                <span>{{ dayTitle(g.date) }}</span><span class="rel" :class="{ now: daysUntil(g.date) === 0 }">{{ relDay(g.date) }}</span>
              </button>
              <RouterLink
                v-for="s in g.items" :key="s.id" :to="`/offers/${s.offer_id}/schedule`" class="up"
                :style="{ '--c': SCHEDULE_MAP[s.type].color }"
              >
                <span class="num tm">{{ scheduleTime(s) }}</span>
                <span class="up-t">{{ s.company }} · {{ s.title }}</span>
              </RouterLink>
            </div>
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
.entry.done { opacity: .6; }
.entry.done .ttl { text-decoration: line-through; }
a.entry:hover { border-color: var(--border-strong); }
.row1 { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.row1 .tm { color: var(--text-2); }
.edit { margin-left: auto; height: 22px; padding: 0 6px; }
.ttl { margin-top: 3px; font-weight: 500; }
.co { display: inline-block; margin-top: 2px; font-size: 12px; color: var(--accent); }
.co:hover { text-decoration: underline; }
.meta { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 4px; font-size: 12px; color: var(--text-2); }
.link { color: var(--accent); }
.note { margin-top: 4px; font-size: 12px; color: var(--text-2); white-space: pre-wrap; }

.group + .group { margin-top: 12px; }
.gdate {
  width: 100%; display: flex; justify-content: space-between; padding: 0 0 4px; margin-bottom: 4px;
  border: 0; border-bottom: 1px solid var(--border); background: none; cursor: pointer;
  color: var(--text-2); font: 600 12px var(--font);
}
.gdate:hover { color: var(--text); }
.rel { font-weight: 500; color: var(--muted); }
.rel.now { color: var(--warn); }
.up { display: flex; gap: 8px; align-items: baseline; padding: 4px 6px; border-radius: 4px; font-size: 13px; }
.up:hover { background: var(--surface-2); }
.up::before { content: ''; flex-shrink: 0; width: 6px; height: 6px; border-radius: 50%; background: var(--c); transform: translateY(-1px); }
.up .tm { flex-shrink: 0; color: var(--text-2); font-size: 12px; }
.up-t { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

@media (max-width: 1100px) {
  .layout { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .cell { min-height: 56px; padding: 4px; }
  .chip { font-size: 0; padding: 0; height: 4px; border: 0; background: var(--c); }
  .more { display: none; }
}
</style>
