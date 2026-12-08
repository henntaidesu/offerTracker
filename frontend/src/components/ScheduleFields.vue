<script setup>
import { computed, watch } from 'vue'
import DatePicker from './DatePicker.vue'
import { REMIND_OPTIONS, SCHEDULE_TYPES, isoDate, remindLabel } from '../constants'

// The fields of a 日程 (type, title, start / end, location, reminder, link, notes); edits `form` (see scheduleForm.js) in place.
const props = defineProps({
  form: { type: Object, required: true },
  autofocus: { type: Boolean, default: false },
})

const allDay = computed(() => !props.form.start_time)
// a 截止 has a single point in time (no end) and no place
const isDeadline = computed(() => props.form.type === 'deadline')

watch(isDeadline, (v) => {
  if (!v) return
  props.form.end_date = props.form.start_date
  props.form.end_time = ''
})

// moving the start date drags the end date along, so a one-day schedule stays one day
watch(() => props.form.start_date, (v, old) => {
  const f = props.form
  if (!v || !old || !f.end_date) return
  const shift = new Date(`${v}T00:00`) - new Date(`${old}T00:00`)
  f.end_date = isoDate(new Date(new Date(`${f.end_date}T00:00`).getTime() + shift))
})
</script>

<template>
  <div class="grid">
    <div class="field span4"><span>{{ $t('schedule.label.type') }}</span>
      <div class="types">
        <button
          v-for="ty in SCHEDULE_TYPES" :key="ty.key" type="button" class="type" :class="{ on: form.type === ty.key }"
          :style="{ '--c': ty.color }" @click="form.type = ty.key"
        >{{ ty.label }}</button>
      </div>
    </div>

    <label class="field span4"><span>{{ $t('schedule.label.title') }}</span>
      <input v-model="form.title" class="input" :autofocus="autofocus" />
    </label>

    <div class="field span2">
      <span>{{ $t(isDeadline ? 'schedule.label.due' : 'schedule.label.start') }}<em>*</em><i v-if="allDay" class="tag">{{ $t('schedule.allDay') }}</i></span>
      <div class="pair">
        <DatePicker v-model="form.start_date" class="date" :clearable="false" />
        <input v-model="form.start_time" type="time" class="input" :title="$t('schedule.allDayHint')" />
      </div>
    </div>
    <div v-if="!isDeadline" class="field span2"><span>{{ $t('schedule.label.end') }}</span>
      <div class="pair">
        <DatePicker v-model="form.end_date" class="date" :min="form.start_date" />
        <input v-if="!allDay" v-model="form.end_time" type="time" class="input" />
      </div>
    </div>

    <label v-if="!isDeadline || form.location" class="field span2"><span>{{ $t('schedule.label.location') }}</span>
      <input v-model="form.location" class="input" />
    </label>
    <label class="field span2"><span>{{ $t('schedule.label.remind') }}</span>
      <select v-model="form.remind_minutes" class="select">
        <option v-for="m in REMIND_OPTIONS" :key="String(m)" :value="m">{{ remindLabel(m) }}</option>
      </select>
    </label>

    <label class="field span4"><span>{{ $t(isDeadline ? 'schedule.label.link' : 'schedule.label.url') }}</span>
      <input v-model="form.url" class="input" />
    </label>

    <label class="field span4"><span>{{ $t('schedule.label.note') }}</span>
      <textarea v-model="form.note" class="textarea" rows="3" />
    </label>
  </div>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.span2 { grid-column: span 2; }
.span4 { grid-column: span 4; }
.types { display: flex; flex-wrap: wrap; gap: 6px; }
.type {
  height: 30px; padding: 0 12px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border-strong); background: transparent; color: var(--text-2); font: 500 12px var(--font);
}
.type:hover { color: var(--text); }
.type.on {
  background: color-mix(in srgb, var(--c) 16%, transparent); color: color-mix(in srgb, var(--c) 70%, white);
  border-color: color-mix(in srgb, var(--c) 50%, transparent);
}
.pair { display: flex; gap: 8px; }
.pair .input { min-width: 0; flex: 1 1 0; }
.pair .date { flex: 1.4 1 0; min-width: 0; }
.tag { margin-left: 8px; padding: 0 6px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); font-style: normal; font-size: 11px; }
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span4 { grid-column: span 2; }
}
</style>
