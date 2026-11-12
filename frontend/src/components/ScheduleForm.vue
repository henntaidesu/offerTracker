<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Modal from './Modal.vue'
import { api } from '../api'
import { toast } from '../toast'
import { REMIND_OPTIONS, SCHEDULE_MAP, SCHEDULE_TYPES, remindLabel } from '../constants'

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
const form = reactive({
  offer_id: s?.offer_id ?? (props.offerId ? Number(props.offerId) : ''),
  type: s?.type ?? 'interview',
  title: s?.title ?? '',
  all_day: s?.all_day ?? false,
  start: s ? s.start_at.slice(0, 16) : defaultStart(),
  end_time: s?.end_at ? s.end_at.slice(11, 16) : '',
  location: s?.location ?? '',
  url: s?.url ?? '',
  note: s?.note ?? '',
  remind_minutes: s ? s.remind_minutes : 60,
})
const saving = ref(false)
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

// the date input edits the date part of start; the time input the rest
const startDate = computed({
  get: () => form.start.slice(0, 10),
  set: (v) => (form.start = v + form.start.slice(10)),
})

function payload() {
  const start_at = form.all_day ? `${startDate.value}T00:00` : form.start
  return {
    type: form.type,
    title: form.title.trim() || SCHEDULE_MAP[form.type].label,
    start_at,
    end_at: !form.all_day && form.end_time ? `${form.start.slice(0, 10)}T${form.end_time}` : null,
    all_day: form.all_day,
    location: form.location.trim(),
    url: form.url.trim(),
    note: form.note,
    remind_minutes: form.remind_minutes,
  }
}

async function submit() {
  if (!form.offer_id) return toast(t('schedule.needOffer'), 'err')
  if (!form.start || form.start.length < 10) return toast(t('schedule.needStart'), 'err')
  saving.value = true
  try {
    const saved = s ? await api.updateSchedule(s.id, payload()) : await api.createSchedule(form.offer_id, payload())
    toast(s ? t('schedule.saved') : t('schedule.added'))
    emit('saved', saved)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

</script>

<template>
  <Modal :title="schedule ? $t('schedule.editTitle') : $t('schedule.newTitle')" width="620px" @close="emit('close')">
    <form id="schedule-form" class="grid" @submit.prevent="submit">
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
        <input v-model="form.title" class="input" :placeholder="$t('schedule.placeholder.title')" autofocus />
      </label>

      <template v-if="form.all_day">
        <label class="field span2"><span>{{ $t('schedule.label.date') }}<em>*</em></span>
          <input v-model="startDate" type="date" class="input" />
        </label>
      </template>
      <template v-else>
        <label class="field span2"><span>{{ $t('schedule.label.start') }}<em>*</em></span>
          <input v-model="form.start" type="datetime-local" class="input" />
        </label>
        <label class="field"><span>{{ $t('schedule.label.end') }}</span>
          <input v-model="form.end_time" type="time" class="input" />
        </label>
      </template>
      <label class="field check" :class="{ span2: form.all_day }">
        <span>{{ $t('schedule.label.allDay') }}</span>
        <input v-model="form.all_day" type="checkbox" />
      </label>

      <label class="field span2"><span>{{ $t('schedule.label.location') }}</span>
        <input v-model="form.location" class="input" :placeholder="$t('schedule.placeholder.location')" />
      </label>
      <label class="field span2"><span>{{ $t('schedule.label.remind') }}</span>
        <select v-model="form.remind_minutes" class="select">
          <option v-for="m in REMIND_OPTIONS" :key="String(m)" :value="m">{{ remindLabel(m) }}</option>
        </select>
      </label>

      <label class="field span4"><span>{{ $t('schedule.label.url') }}</span>
        <input v-model="form.url" class="input" placeholder="https://" />
      </label>

      <label class="field span4"><span>{{ $t('schedule.label.note') }}</span>
        <textarea v-model="form.note" class="textarea" rows="3" :placeholder="$t('schedule.placeholder.note')" />
      </label>
    </form>
    <template #footer>
      <button class="btn" type="button" @click="emit('close')">{{ $t('common.cancel') }}</button>
      <button class="btn primary" type="submit" form="schedule-form" :disabled="saving">
        {{ saving ? $t('schedule.saving') : $t('common.save') }}
      </button>
    </template>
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
.check input { width: 18px; height: 18px; margin: 8px 0 0; accent-color: var(--accent); }
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span4 { grid-column: span 2; }
}
</style>
