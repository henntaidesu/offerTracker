<script setup>
import { onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Modal from './Modal.vue'
import ScheduleFields from './ScheduleFields.vue'
import { api } from '../api'
import { toast } from '../toast'
import { scheduleError, scheduleFormOf, schedulePayload } from '../scheduleForm'

// schedule = edit it; otherwise a new one for offerId (or an offer picked here) on date (YYYY-MM-DD)
const props = defineProps({
  schedule: { type: Object, default: null },
  offerId: { type: [Number, String], default: null },
  date: { type: String, default: '' },
})
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()

const s = props.schedule
const form = scheduleFormOf(s, { offerId: props.offerId, date: props.date })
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

// ---- autosave: every change is saved shortly after; a new schedule is created on its first change ----
const savedId = ref(s?.id ?? null)
const error = ref('') // why the current input cannot be saved
const status = ref('') // '' | saving | saved
let timer = null
let pending = Promise.resolve()

function check() {
  if (!form.offer_id) return t('schedule.needOffer')
  return scheduleError(form)
}

async function save() {
  timer = null
  error.value = check()
  if (error.value) return
  status.value = 'saving'
  try {
    const saved = savedId.value
      ? await api.updateSchedule(savedId.value, schedulePayload(form))
      : await api.createSchedule(form.offer_id, schedulePayload(form))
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
    <form @submit.prevent>
      <label v-if="pickOffer" class="field offer"><span>{{ $t('schedule.label.offer') }}<em>*</em></span>
        <select v-model="form.offer_id" class="select">
          <option value="" disabled>{{ $t('schedule.placeholder.offer') }}</option>
          <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.company }}{{ o.position ? ` · ${o.position}` : '' }}</option>
        </select>
      </label>

      <ScheduleFields :form="form" autofocus />

      <div class="status" :class="{ err: error }">
        {{ error || (status === 'saving' ? $t('schedule.saving') : status === 'saved' ? $t('schedule.autoSaved') : '') }}
      </div>
    </form>
  </Modal>
</template>

<style scoped>
.offer { margin-bottom: 14px; }
.status { min-height: 18px; margin-top: 10px; font-size: 12px; color: var(--muted); text-align: right; }
.status.err { color: var(--danger); }
</style>
