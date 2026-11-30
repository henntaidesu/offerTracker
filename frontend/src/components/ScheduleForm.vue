<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import DatePicker from './DatePicker.vue'
import Modal from './Modal.vue'
import { api } from '../api'
import { toast } from '../toast'
import { REMIND_OPTIONS, SCHEDULE_MAP, SCHEDULE_TYPES, isoDate, remindLabel } from '../constants'

// schedule = edit it; otherwise a new one for offerId (or an offer picked here) on date (YYYY-MM-DD)
const props = defineProps({
  schedule: { type: Object, default: null },
  offerId: { type: [Number, String], default: null },
  date: { type: String, default: '' },
})
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()

function defaultStart() {
  if (props.date) return `${props.date}T10:00`
  // next whole hour
  const d = new Date(Date.now() + 3600000)
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset())
  return d.toISOString().slice(0, 13) + ':00'
}

const s = props.schedule
const start = s ? s.start_at.slice(0, 16) : defaultStart()
const form = reactive({
  offer_id: s?.offer_id ?? (props.offerId ? Number(props.offerId) : ''),
  type: s?.type ?? 'interview',
  title: s?.title ?? '',
  start_date: start.slice(0, 10),
  // an empty start time = 全天
  start_time: s?.all_day ? '' : start.slice(11, 16),
  // the end may fall on another day; an empty end time = no end
  end_date: s?.end_at ? s.end_at.slice(0, 10) : start.slice(0, 10),
  end_time: s?.end_at && !s.all_day ? s.end_at.slice(11, 16) : '',
  location: s?.location ?? '',
  url: s?.url ?? '',
  note: s?.note ?? '',
  remind_minutes: s ? s.remind_minutes : 60,
})
const allDay = computed(() => !form.start_time)
const offers = ref([])
const pickOffer = !s && !props.offerId

onMounted(async () => {
  if (!pickOffer) return
  try {
    offers.value = await api.listOffers({ sort: 'updated' })
  } catch (e) {
    toast(e.message, 'err')
  }
})

// moving the start date drags the end date along, so a one-day schedule stays one day
watch(() => form.start_date, (v, old) => {
  if (!v || !old || !form.end_date) return
  const shift = new Date(`${v}T00:00`) - new Date(`${old}T00:00`)
  form.end_date = isoDate(new Date(new Date(`${form.end_date}T00:00`).getTime() + shift))
})

function endAt() {
  if (allDay.value) return form.end_date && form.end_date > form.start_date ? `${form.end_date}T00:00` : null
  return form.end_time ? `${form.end_date || form.start_date}T${form.end_time}` : null
}

function payload() {
  return {
    type: form.type,
    title: form.title.trim() || SCHEDULE_MAP[form.type].label,
    start_at: `${form.start_date}T${form.start_time || '00:00'}`,
    end_at: endAt(),
    all_day: allDay.value,
    location: form.location.trim(),
    url: form.url.trim(),
    note: form.note,
    remind_minutes: form.remind_minutes,
  }
}

// ---- autosave: every change is saved shortly after; a new schedule is created on its first change ----
const savedId = ref(s?.id ?? null)
const error = ref('') // why the current input cannot be saved
const status = ref('') // '' | saving | saved
let timer = null
let pending = Promise.resolve()

function check() {
  if (!form.offer_id) return t('schedule.needOffer')
  if (!form.start_date) return t('schedule.needStart')
  const end = endAt()
  if (end && end < payload().start_at) return t('schedule.endBeforeStart')
  return ''
}

async function save() {
  timer = null
  error.value = check()
  if (error.value) return
  status.value = 'saving'
  try {
    const saved = savedId.value
      ? await api.updateSchedule(savedId.value, payload())
      : await api.createSchedule(form.offer_id, payload())
    savedId.value = saved.id
    status.value = 'saved'
    emit('saved', saved)
  } catch (e) {
    status.value = ''
    toast(e.message, 'err')
  }
}

watch(form, () => {
  clearTimeout(timer)
  status.value = ''
  timer = setTimeout(() => (pending = pending.then(save)), 600)
})

// closing saves what is still waiting for the timer
async function close() {
  if (timer) {
    clearTimeout(timer)
    pending = pending.then(save)
  }
  await pending
  emit('close')
}

</script>

<template>
  <Modal :title="schedule ? $t('schedule.editTitle') : $t('schedule.newTitle')" width="620px" @close="close">
    <form class="grid" @submit.prevent>
      <label v-if="pickOffer" class="field span4"><span>{{ $t('schedule.label.offer') }}<em>*</em></span>
        <select v-model="form.offer_id" class="select">
          <option value="" disabled>{{ $t('schedule.placeholder.offer') }}</option>
          <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.company }}{{ o.position ? ` · ${o.position}` : '' }}</option>
        </select>
      </label>

      <div class="field span4"><span>{{ $t('schedule.label.type') }}</span>
        <div class="types">
          <button
            v-for="ty in SCHEDULE_TYPES" :key="ty.key" type="button" class="type" :class="{ on: form.type === ty.key }"
            :style="{ '--c': ty.color }" @click="form.type = ty.key"
          >{{ ty.label }}</button>
        </div>
      </div>

      <label class="field span4"><span>{{ $t('schedule.label.title') }}</span>
        <input v-model="form.title" class="input" autofocus />
      </label>

      <div class="field span2">
        <span>{{ $t('schedule.label.start') }}<em>*</em><i v-if="allDay" class="tag">{{ $t('schedule.allDay') }}</i></span>
        <div class="pair">
          <DatePicker v-model="form.start_date" class="date" :clearable="false" />
          <input v-model="form.start_time" type="time" class="input" :title="$t('schedule.allDayHint')" />
        </div>
      </div>
      <div class="field span2"><span>{{ $t('schedule.label.end') }}</span>
        <div class="pair">
          <DatePicker v-model="form.end_date" class="date" :min="form.start_date" />
          <input v-if="!allDay" v-model="form.end_time" type="time" class="input" />
        </div>
      </div>

      <label class="field span2"><span>{{ $t('schedule.label.location') }}</span>
        <input v-model="form.location" class="input" />
      </label>
      <label class="field span2"><span>{{ $t('schedule.label.remind') }}</span>
        <select v-model="form.remind_minutes" class="select">
          <option v-for="m in REMIND_OPTIONS" :key="String(m)" :value="m">{{ remindLabel(m) }}</option>
        </select>
      </label>

      <label class="field span4"><span>{{ $t('schedule.label.url') }}</span>
        <input v-model="form.url" class="input" />
      </label>

      <label class="field span4"><span>{{ $t('schedule.label.note') }}</span>
        <textarea v-model="form.note" class="textarea" rows="3" />
      </label>

      <div class="span4 status" :class="{ err: error }">
        {{ error || (status === 'saving' ? $t('schedule.saving') : status === 'saved' ? $t('schedule.autoSaved') : '') }}
      </div>
    </form>
  </Modal>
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
.status { min-height: 18px; margin-top: -4px; font-size: 12px; color: var(--muted); text-align: right; }
.status.err { color: var(--danger); }
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span4 { grid-column: span 2; }
}
</style>
