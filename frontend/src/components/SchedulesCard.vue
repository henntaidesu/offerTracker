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
const showPast = ref(false)

const now = localNow()
const isPast = (s) => s.done || (s.all_day ? s.start_at.slice(0, 10) < now.slice(0, 10) : (s.end_at ?? s.start_at).slice(0, 16) < now)
const upcoming = computed(() => props.offer.schedules.filter((s) => !isPast(s)))
const past = computed(() => props.offer.schedules.filter(isPast).reverse())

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

function onSaved(saved) {
  put(saved)
  editing.value = null
  refreshReminders()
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
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="card">
    <div class="card-head">
      <h2>{{ $t('schedule.heading') }}</h2>
      <button class="btn primary sm" @click="editing = {}">{{ $t('schedule.add') }}</button>
    </div>

    <div v-if="!offer.schedules.length" class="empty">{{ $t('schedule.empty') }}</div>

    <div v-else class="card-body">
      <h3 class="sub">{{ $t('schedule.upcoming') }} <span class="muted num">{{ upcoming.length }}</span></h3>
      <ul class="list">
        <li v-for="s in upcoming" :key="s.id" class="item" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
          <div class="when">
            <span class="d num">{{ formatDate(s.start_at) }}</span>
            <span class="w">{{ weekday(s) }}</span>
            <span class="tm num">{{ scheduleTime(s) }}</span>
            <span v-if="dayLabel(s)" class="rel">{{ dayLabel(s) }}</span>
          </div>
          <div class="body">
            <div class="top">
              <span class="badge">{{ SCHEDULE_MAP[s.type].label }}</span>
              <span class="ttl">{{ s.title }}</span>
            </div>
            <div class="meta">
              <span v-if="s.location">📍 {{ s.location }}</span>
              <a v-if="s.url" :href="s.url" target="_blank" rel="noopener" class="link">🔗 {{ $t('schedule.join') }}</a>
              <span class="muted">{{ $t('schedule.remindBadge', { when: remindLabel(s.remind_minutes) }) }}</span>
            </div>
            <div v-if="s.note" class="note">{{ s.note }}</div>
          </div>
          <div class="ops">
            <button class="btn ghost sm" :title="$t('schedule.markDone')" @click="toggleDone(s)">✓</button>
            <button class="btn ghost sm" :title="$t('common.edit')" @click="editing = s">✎</button>
            <button class="btn ghost sm" :title="$t('common.delete')" @click="remove(s)">✕</button>
          </div>
        </li>
        <li v-if="!upcoming.length" class="muted none">{{ $t('common.none') }}</li>
      </ul>

      <template v-if="past.length">
        <button class="sub toggle" @click="showPast = !showPast">
          {{ showPast ? '▾' : '▸' }} {{ $t('schedule.past') }} <span class="muted num">{{ past.length }}</span>
        </button>
        <ul v-if="showPast" class="list">
          <li v-for="s in past" :key="s.id" class="item past" :class="{ done: s.done }" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
            <div class="when">
              <span class="d num">{{ formatDate(s.start_at) }}</span>
              <span class="w">{{ weekday(s) }}</span>
              <span class="tm num">{{ scheduleTime(s) }}</span>
            </div>
            <div class="body">
              <div class="top">
                <span class="badge">{{ SCHEDULE_MAP[s.type].label }}</span>
                <span class="ttl">{{ s.title }}</span>
              </div>
              <div v-if="s.location" class="meta"><span>📍 {{ s.location }}</span></div>
              <div v-if="s.note" class="note">{{ s.note }}</div>
            </div>
            <div class="ops">
              <button class="btn ghost sm" :class="{ on: s.done }" :title="s.done ? $t('schedule.markUndone') : $t('schedule.markDone')" @click="toggleDone(s)">✓</button>
              <button class="btn ghost sm" :title="$t('common.edit')" @click="editing = s">✎</button>
              <button class="btn ghost sm" :title="$t('common.delete')" @click="remove(s)">✕</button>
            </div>
          </li>
        </ul>
      </template>
    </div>

    <ScheduleForm
      v-if="editing" :schedule="editing.id ? editing : null" :offer-id="offer.id"
      @close="editing = null" @saved="onSaved"
    />
  </div>
</template>

<style scoped>
.sub { display: flex; align-items: center; gap: 6px; margin: 0 0 8px; font-size: 13px; color: var(--text-2); font-weight: 600; }
.toggle { border: 0; background: none; padding: 0; margin-top: 18px; cursor: pointer; font-family: var(--font); }
.toggle:hover { color: var(--text); }
.list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.none { font-size: 13px; padding: 4px 0; }
.item {
  display: grid; grid-template-columns: 130px minmax(0, 1fr) auto; gap: 14px; align-items: start;
  padding: 10px 12px; border: 1px solid var(--border); border-left: 3px solid var(--c); border-radius: var(--radius-sm);
  background: var(--surface-2);
}
.item.past { opacity: .65; }
.item.done .ttl { text-decoration: line-through; }
.when { display: grid; grid-template-columns: auto 1fr; gap: 0 6px; font-size: 13px; }
.when .d { font-weight: 600; }
.when .w { color: var(--muted); }
.when .tm { grid-column: 1 / -1; color: var(--text-2); }
.when .rel { grid-column: 1 / -1; color: var(--warn); font-size: 12px; }
.top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.ttl { font-weight: 500; }
.meta { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 4px; font-size: 12px; color: var(--text-2); }
.link { color: var(--accent); }
.link:hover { text-decoration: underline; }
.note { margin-top: 4px; font-size: 13px; color: var(--text-2); white-space: pre-wrap; }
.ops { display: flex; gap: 2px; }
.ops .on { color: var(--ok); }
@media (max-width: 640px) {
  .item { grid-template-columns: 1fr auto; }
  .when { grid-column: 1 / -1; }
}
</style>
