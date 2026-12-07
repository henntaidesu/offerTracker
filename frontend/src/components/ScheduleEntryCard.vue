<script setup>
import { SCHEDULE_MAP, remindLabel, scheduleTime } from '../constants'

// one 日程 as a card (the calendar's day list and its 接下来 14 天 timeline); past = it is over, shown greyed
defineProps({ schedule: { type: Object, required: true }, past: Boolean })
defineEmits(['edit'])
</script>

<template>
  <div class="entry" :class="{ done: schedule.done, past }" :style="{ '--c': SCHEDULE_MAP[schedule.type].color }">
    <div class="row1">
      <span class="num tm">{{ scheduleTime(schedule) }}</span>
      <span class="badge">{{ SCHEDULE_MAP[schedule.type].label }}</span>
      <span v-if="past && !schedule.done" class="over">{{ $t('schedule.over') }}</span>
      <button class="btn ghost sm edit" :title="$t('common.edit')" @click="$emit('edit', schedule)">✎</button>
    </div>
    <div class="ttl">{{ schedule.title }}</div>
    <RouterLink :to="`/offers/${schedule.offer_id}/schedule`" class="co">{{ schedule.company }}{{ schedule.position ? ` · ${schedule.position}` : '' }}</RouterLink>
    <div class="meta">
      <span v-if="schedule.location">📍 {{ schedule.location }}</span>
      <a v-if="schedule.url && !past" :href="schedule.url" target="_blank" rel="noopener" class="link">🔗 {{ $t('schedule.join') }}</a>
      <span v-if="!past" class="muted">{{ $t('schedule.remindBadge', { when: remindLabel(schedule.remind_minutes) }) }}</span>
    </div>
    <div v-if="schedule.note" class="note">{{ schedule.note }}</div>
  </div>
</template>

<style scoped>
.entry {
  display: block; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-2);
  border: 1px solid var(--border); border-left: 3px solid var(--c); transition: opacity .2s, filter .2s;
}
.entry.past { --c: var(--muted); opacity: .55; filter: grayscale(1); }
.entry.past:hover { opacity: .85; }
.entry.done { opacity: .5; }
.entry.done .ttl { text-decoration: line-through; }
.row1 { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.row1 .tm { color: var(--text-2); }
.over { font-size: 11px; color: var(--muted); border: 1px solid var(--border-strong); border-radius: 999px; padding: 0 6px; }
.edit { margin-left: auto; height: 22px; padding: 0 6px; }
.ttl { margin-top: 3px; font-weight: 500; }
.co { display: inline-block; margin-top: 2px; font-size: 12px; color: var(--accent); }
.co:hover { text-decoration: underline; }
.meta { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 4px; font-size: 12px; color: var(--text-2); }
.link { color: var(--accent); }
.note { margin-top: 4px; font-size: 12px; color: var(--text-2); white-space: pre-wrap; }
</style>
