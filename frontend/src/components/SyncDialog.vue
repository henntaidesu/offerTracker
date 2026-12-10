<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Modal from './Modal.vue'
import { api } from '../api'

const { t } = useI18n()
const props = defineProps({
  source: { type: String, required: true },
  label: { type: String, required: true },
})
const emit = defineEmits(['close', 'started'])

const STEPS = [{ key: 'starting' }, { key: 'waiting_login' }, { key: 'fetching' }, { key: 'saving' }]
const RUNNING = STEPS.map((s) => s.key)

// Progress comes from the backend as a code + params (backend/sync.js). `error` holds text that api.js already localized.
const job = ref({ state: 'starting', code: '', params: {} })
const error = ref('')
const message = computed(() => {
  if (error.value) return error.value
  if (job.value.code) return t('backend.' + job.value.code, job.value.params ?? {})
  return job.value.state === 'starting' ? t('syncDialog.starting') : ''
})
const running = computed(() => RUNNING.includes(job.value.state))
// the step the sync was at last: an error or a cancel leaves the steps there (an error marks it failed), instead of
// greying every step
const lastStep = ref(-1)
const stepIndex = computed(() => {
  if (job.value.state === 'done') return STEPS.length
  return running.value ? STEPS.findIndex((s) => s.key === job.value.state) : lastStep.value
})
let timer

function setJob(next) {
  job.value = next
  if (RUNNING.includes(next.state)) lastStep.value = STEPS.findIndex((s) => s.key === next.state)
}

async function poll() {
  try {
    setJob(await api.syncStatus(props.source))
    error.value = ''
  } catch (e) {
    error.value = e.message
    job.value = { state: 'error', code: '', params: {} }
  }
  if (running.value) timer = setTimeout(poll, 1200)
}

async function start() {
  error.value = ''
  lastStep.value = -1
  try {
    setJob(await api.syncStart(props.source))
  } catch (e) {
    // "already running" is not an error here: if a sync is in progress, follow it
    const status = await api.syncStatus(props.source).catch(() => null)
    if (!status || !RUNNING.includes(status.state)) {
      error.value = e.message
      job.value = { state: 'error', code: '', params: {} }
      return
    }
    setJob(status)
  }
  emit('started', job.value)
  poll()
}

async function cancel() {
  clearTimeout(timer)
  setJob(await api.syncCancel(props.source))
  if (running.value) poll() // too late to cancel (saving): it is followed to its end
}

onMounted(poll) // the page starts syncs in the background; this only shows one that is running
onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <Modal :title="$t('syncDialog.title', { label })" width="520px" @close="emit('close')">
    <ol class="steps">
      <li v-for="(s, i) in STEPS" :key="s.key"
        :class="{ done: i < stepIndex, on: i === stepIndex && running, fail: i === stepIndex && job.state === 'error' }">
        <span class="dot">{{ i < stepIndex ? '✓' : i === stepIndex && job.state === 'error' ? '✗' : i + 1 }}</span>{{ $t('syncDialog.steps.' + s.key) }}
      </li>
    </ol>

    <div class="msg" :class="job.state">
      <span v-if="running" class="spinner" />
      {{ message }}
    </div>

    <!-- only when Chrome shows a window (no login saved): with one saved it runs without a window and logs in by itself -->
    <p v-if="job.code === 'sync.waiting_login'" class="hint">
      {{ $t('syncDialog.loginHint', { label }) }}
    </p>
    <p class="hint">{{ $t('syncDialog.readNote', { label }) }}</p>

    <div v-if="job.state === 'done' && job.result" class="result">
      <div><span class="num">{{ job.result.created }}</span>{{ $t('syncDialog.created') }}</div>
      <div><span class="num">{{ job.result.updated }}</span>{{ $t('syncDialog.updated') }}</div>
      <div><span class="num">{{ job.result.total }}</span>{{ $t('syncDialog.read') }}</div>
    </div>

    <template #footer>
      <button v-if="running && job.state !== 'saving'" class="btn danger" @click="cancel">{{ $t('syncDialog.cancelSync') }}</button>
      <button v-else-if="!running && job.state !== 'done'" class="btn" @click="start">{{ $t('syncDialog.retry') }}</button>
      <button class="btn" :class="{ primary: !running }" @click="emit('close')">{{ running ? $t('syncDialog.runInBackground') : $t('common.close') }}</button>
    </template>
  </Modal>
</template>

<style scoped>
.steps { list-style: none; margin: 0 0 18px; padding: 0; display: flex; gap: 6px; }
.steps li {
  flex: 1; display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--muted);
  padding: 8px 10px; border-radius: 6px; background: var(--surface-2);
}
.dot {
  width: 20px; height: 20px; flex-shrink: 0; border-radius: 50%; display: grid; place-items: center;
  font-size: 11px; background: var(--surface-3); color: var(--text-2);
}
.steps li.done { color: var(--text-2); }
.steps li.done .dot { background: color-mix(in srgb, var(--ok) 25%, transparent); color: var(--ok); }
.steps li.on { color: var(--text); box-shadow: inset 0 0 0 1px var(--accent); }
.steps li.on .dot { background: var(--accent); color: #fff; }
.steps li.fail .dot { background: var(--danger-soft); color: var(--danger); }

.msg { display: flex; align-items: center; gap: 10px; min-height: 22px; }
.msg.error { color: var(--danger); }
.msg.done { color: var(--ok); }
.hint { margin: 10px 0 0; color: var(--text-2); font-size: 13px; line-height: 1.7; }

.spinner {
  width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
  border: 2px solid var(--surface-3); border-top-color: var(--accent);
  animation: spin .8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.result { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 16px; }
.result div { background: var(--surface-2); border-radius: 8px; padding: 12px; color: var(--muted); font-size: 12px; }
.result .num { display: block; font-size: 24px; font-weight: 600; color: var(--text); }

@media (max-width: 520px) {
  .steps { flex-wrap: wrap; }
  .steps li { flex-basis: calc(50% - 3px); }
}
</style>
