<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import ScheduleForm from './ScheduleForm.vue'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import { refreshReminders } from '../reminders'
import { SCHEDULE_MAP, daysUntil, formatDate, localNow, remindLabel, scheduleTime } from '../constants'
import { intlLocale } from '../i18n'

// the 日程 tab of an offer; edits offer.schedules in place
const props = defineProps({ offer: { type: Object, required: true } })
const { t } = useI18n()

const editing = ref(null) // {} = new, a schedule = edit it

const now = localNow()
const isPast = (s) => s.done || (s.all_day ? (s.end_at ?? s.start_at).slice(0, 10) < now.slice(0, 10) : (s.end_at ?? s.start_at).slice(0, 16) < now)
// one time axis, oldest first: the 现在 marker sits before the first schedule that has not started yet
const nowIndex = computed(() => {
  const i = props.offer.schedules.findIndex((s) => s.start_at.slice(0, 16) >= now)
  return i === -1 ? props.offer.schedules.length : i
})

function dayLabel(s) {
  const n = daysUntil(s.start_at)
  if (n === 0) return t('schedule.today')
  if (n === 1) return t('schedule.tomorrow')
  return n > 1 && n <= 7 ? t('schedule.inDays', { n }) : ''
}
const weekday = (s) => new Date(s.start_at.slice(0, 10) + 'T00:00:00').toLocaleDateString(intlLocale(), { weekday: 'short' })

function put(saved) {
  const list = props.offer.schedules.filter((x) => x.id !== saved.id)
  list.push(saved)
  list.sort((a, b) => a.start_at.localeCompare(b.start_at) || a.id - b.id)
  props.offer.schedules = list
}

// the form autosaves; each save lands here while it stays open
async function onSaved(saved) {
  put(saved)
  refreshReminders()
  await refreshEvents()
}

// the backend keeps a 进展 timeline entry in step with each 日程; pull the events so it shows the change
async function refreshEvents() {
  try {
    props.offer.events = (await api.getOffer(props.offer.id)).events
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function toggleDone(s) {
  try {
    put(await api.updateSchedule(s.id, { done: !s.done }))
    refreshReminders()
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function remove(s) {
  if (!(await confirmDialog(t('schedule.deleteConfirm', { title: s.title }), { title: t('schedule.deleteTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteSchedule(s.id)
    props.offer.schedules = props.offer.schedules.filter((x) => x.id !== s.id)
    toast(t('schedule.deleted'))
    refreshReminders()
    refreshEvents()
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="card">
    <ol class="axis">
      <template v-for="(s, i) in offer.schedules" :key="s.id">
        <li v-if="i === nowIndex" class="now"><span>{{ $t('schedule.now') }}</span></li>
        <li class="row" :class="{ past: isPast(s) }" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
          <div class="node">
            <span class="d num">{{ formatDate(s.start_at).slice(5).replace('-', '/') }}</span>
            <span class="muted">{{ weekday(s) }}</span>
            <span v-if="!isPast(s) && dayLabel(s)" class="rel">{{ dayLabel(s) }}</span>
          </div>
          <span class="dot" />
          <div class="sched" :class="{ done: s.done }" @click="editing = s">
            <div class="top">
              <span class="badge">{{ SCHEDULE_MAP[s.type].label }}</span>
              <span class="ttl">{{ s.title }}</span>
              <div class="ops" @click.stop>
                <button
                  class="btn ghost sm" :class="{ on: s.done }" :title="s.done ? $t('schedule.markUndone') : $t('schedule.markDone')"
                  @click="toggleDone(s)"
                >✓</button>
                <button class="btn ghost sm" :title="$t('common.delete')" @click="remove(s)">✕</button>
              </div>
            </div>
            <div class="meta">
              <span class="num">🕒 {{ formatDate(s.start_at) }} {{ scheduleTime(s) }}</span>
              <span v-if="s.location">📍 {{ s.location }}</span>
              <a v-if="s.url" :href="s.url" target="_blank" rel="noopener" class="link" @click.stop>🔗 {{ $t('schedule.join') }}</a>
              <span v-if="!isPast(s)" class="muted">{{ $t('schedule.remindBadge', { when: remindLabel(s.remind_minutes) }) }}</span>
            </div>
            <div class="note" :title="s.note">{{ s.note }}</div>
          </div>
        </li>
      </template>
      <li v-if="nowIndex === offer.schedules.length" class="now"><span>{{ $t('schedule.now') }}</span></li>
      <li class="row">
        <div class="node" />
        <span class="dot ghost" />
        <button class="sched add" type="button" @click="editing = {}">
          <span class="plus">+</span>
          <span>{{ $t('schedule.addLabel') }}</span>
        </button>
      </li>
    </ol>

    <ScheduleForm
      v-if="editing" :schedule="editing.id ? editing : null" :offer-id="offer.id"
      @close="editing = null" @saved="onSaved"
    />
  </div>
</template>

<style scoped>
/* columns: date | dot on the vertical axis | card (full remaining width, fixed height) */
.axis { --date-w: 92px; --axis-x: calc(var(--date-w) + 16px + 7px); position: relative; list-style: none; margin: 0; padding: 18px 20px; }
.axis::before {
  content: ''; position: absolute; top: 18px; bottom: 18px; left: calc(20px + var(--axis-x) - 1px); width: 2px; background: var(--border-strong);
}
.row { position: relative; display: grid; grid-template-columns: var(--date-w) 14px minmax(0, 1fr); gap: 0 16px; align-items: center; }
.row + .row, .now + .row { margin-top: 12px; }
.node { display: flex; flex-direction: column; align-items: flex-end; font-size: 12px; line-height: 1.4; }
.node .d { font-size: 14px; font-weight: 600; }
.rel { color: var(--warn); }
.dot { position: relative; z-index: 1; width: 14px; height: 14px; border-radius: 50%; background: var(--c); box-shadow: 0 0 0 3px var(--surface); }
.row.past .dot { background: var(--surface); border: 2px solid var(--c); }
.dot.ghost { background: var(--surface); border: 2px dashed var(--border-strong); }
.row.past .sched { opacity: .6; }
.now { position: relative; display: flex; align-items: center; margin: 14px 0 2px; padding-left: calc(var(--axis-x) - 22px); }
.now::before { content: ''; position: absolute; left: 0; right: 0; height: 2px; background: var(--accent); opacity: .4; }
.now span {
  position: relative; z-index: 1; padding: 1px 10px; border-radius: 999px; background: var(--accent); color: #fff;
  font-size: 11px; font-weight: 600;
}
.sched {
  display: flex; flex-direction: column; justify-content: center; gap: 6px; height: 104px; padding: 12px 16px; cursor: pointer;
  border: 1px solid var(--border); border-left: 3px solid var(--c); border-radius: var(--radius-sm);
  background: var(--surface-2); transition: border-color .15s; overflow: hidden;
}
.sched:hover { border-color: var(--border-strong); border-left-color: var(--c); }
.sched.done .ttl { text-decoration: line-through; }
.top { display: flex; align-items: center; gap: 8px; min-width: 0; }
.ttl { font-size: 15px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ops { display: flex; gap: 2px; margin-left: auto; opacity: 0; transition: opacity .15s; }
.sched:hover .ops { opacity: 1; }
.ops .on { color: var(--ok); opacity: 1; }
.meta { display: flex; gap: 14px; flex-wrap: nowrap; overflow: hidden; font-size: 12px; color: var(--text-2); white-space: nowrap; }
.link { color: var(--accent); }
.link:hover { text-decoration: underline; }
.note { min-height: 1.4em; font-size: 13px; line-height: 1.4; color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.add {
  flex-direction: row; align-items: center; justify-content: center; gap: 10px;
  border: 2px dashed var(--border-strong); background: transparent; color: var(--muted); font: 500 13px var(--font);
}
.add .plus {
  display: grid; place-items: center; width: 36px; height: 36px; border: 2px solid currentColor; border-radius: 50%;
  font: 300 24px/1 var(--font);
}
.add:hover { border-color: var(--accent); color: var(--accent); }
@media (max-width: 640px) {
  .axis { --date-w: 56px; padding: 14px 12px; }
  .axis::before { left: calc(12px + var(--axis-x) - 1px); }
}
</style>
