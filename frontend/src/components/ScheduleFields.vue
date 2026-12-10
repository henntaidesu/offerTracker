<script setup>
import { computed, watch } from 'vue'
import DatePicker from './DatePicker.vue'
import { REMIND_OPTIONS, SCHEDULE_MODES, SCHEDULE_TYPES, isoDate, remindLabel } from '../constants'

// The fields of a 日程 (type, title, start / end, location, reminder, link, notes); edits `form` (see scheduleForm.js) in place.
const props = defineProps({
  form: { type: Object, required: true },
  autofocus: { type: Boolean, default: false },
})

// 时间日程 has start / end times, 全天日程 only days, 截止日程 a single day (no end) and usually no place
const timed = computed(() => props.form.mode === 'timed')
const due = computed(() => props.form.mode === 'due')

// a lead brought in from an outside calendar (e.g. 15 minutes) is not one of the choices: it gets an entry of its own
const remindOptions = computed(() => {
  const m = props.form.remind_minutes
  return m == null || REMIND_OPTIONS.includes(m) ? REMIND_OPTIONS : [...REMIND_OPTIONS, m].sort((a, b) => (a ?? -1) - (b ?? -1))
})

// a 截止 type is usually a 截止日程
watch(() => props.form.type, (v) => { if (v === 'deadline') props.form.mode = 'due' })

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

    <div class="field span4"><span>{{ $t('schedule.label.mode') }}</span>
      <div class="types">
        <button
          v-for="m in SCHEDULE_MODES" :key="m" type="button" class="type" :class="{ on: form.mode === m }"
          style="--c: var(--accent)" @click="form.mode = m"
        >{{ $t(`schedule.mode.${m}`) }}</button>
      </div>
    </div>

    <label class="field span4"><span>{{ $t('schedule.label.title') }}</span>
      <input v-model="form.title" class="input" maxlength="300" :autofocus="autofocus" />
    </label>

    <div class="field span2">
      <span>{{ $t(due ? 'schedule.label.due' : 'schedule.label.start') }}<em>*</em></span>
      <div class="pair">
        <DatePicker v-model="form.start_date" class="date" :clearable="false" />
        <input v-if="timed" v-model="form.start_time" type="time" class="input" />
      </div>
    </div>
    <div v-if="!due" class="field span2"><span>{{ $t('schedule.label.end') }}</span>
      <div class="pair">
        <DatePicker v-model="form.end_date" class="date" :min="form.start_date" />
        <input v-if="timed" v-model="form.end_time" type="time" class="input" />
      </div>
    </div>

    <label v-if="!due || form.location" class="field span2"><span>{{ $t('schedule.label.location') }}</span>
      <input v-model="form.location" class="input" maxlength="300" />
    </label>
    <label class="field span2"><span>{{ $t('schedule.label.remind') }}</span>
      <select v-model="form.remind_minutes" class="select">
        <option v-for="m in remindOptions" :key="String(m)" :value="m">{{ remindLabel(m) }}</option>
      </select>
    </label>

    <label class="field span4"><span>{{ $t(due ? 'schedule.label.link' : 'schedule.label.url') }}</span>
      <input v-model="form.url" class="input" maxlength="1000" />
    </label>

    <label class="field span4"><span>{{ $t('schedule.label.note') }}</span>
      <textarea v-model="form.note" class="textarea" rows="3" maxlength="5000" />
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
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span4 { grid-column: span 2; }
}
</style>
