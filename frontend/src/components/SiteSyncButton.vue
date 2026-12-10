<script setup>
import { computed, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import SyncDialog from './SyncDialog.vue'

// 立即同步 of one site: runs in the background, the button shows the progress; the dialog only opens for a manual login or on click
const props = defineProps({ source: { type: String, required: true }, label: { type: String, required: true } })
const emit = defineEmits(['finished']) // a followed sync is over (done, error or cancelled)
const { t, te } = useI18n()
const IDLE_CHECK = 20000 // while nothing runs: how often to look for a sync started elsewhere (the scheduler, another tab)

const RUNNING = ['starting', 'waiting_login', 'fetching', 'saving']
const job = ref(null) // latest status, while followed
const open = ref(false)
let timer
let alive = true // false once unmounted: an answer that comes later schedules nothing and tells nothing

const running = computed(() => RUNNING.includes(job.value?.state))
const message = (j) => (j?.code && te(`backend.${j.code}`) ? t(`backend.${j.code}`, j.params ?? {}) : '')

async function poll() {
  clearTimeout(timer)
  if (!alive) return
  const prev = job.value
  let next
  try {
    next = await api.syncStatus(props.source)
  } catch (e) {
    if (!alive) return
    toast(e.message, 'err')
    job.value = null
    watchIdle()
    return
  }
  if (!alive) return
  job.value = next
  if (RUNNING.includes(next.state)) {
    // logging in by hand needs the Chrome window and its hint, so bring the dialog up once (only when a window is
    // shown: with a saved login Chrome runs without one and logs in by itself)
    if (next.code === 'sync.waiting_login' && prev?.code !== 'sync.waiting_login') open.value = true
    timer = setTimeout(poll, 1500)
    return
  }
  job.value = null
  watchIdle()
  if (!prev) return // nothing was running when this page started following it
  emit('finished')
  if (next.state !== 'cancelled') toast(`${props.label} ${message(next)}`, next.state === 'done' ? 'ok' : 'err', 6000)
}

// a sync started elsewhere (another tab, the scheduler) is followed too: looked for now and then while nothing runs
function watchIdle() {
  clearTimeout(timer)
  if (!alive) return
  timer = setTimeout(async () => {
    try {
      const j = await api.syncStatus(props.source)
      if (!alive) return
      if (RUNNING.includes(j.state)) {
        job.value = j
        return poll()
      }
    } catch {} // looked for again next time
    watchIdle()
  }, IDLE_CHECK)
}

async function start() {
  if (running.value) {
    open.value = true // already running: show its progress
    return
  }
  try {
    job.value = await api.syncStart(props.source)
  } catch (e) {
    // "already running" (e.g. a scheduled sync) is not an error: follow it
    const status = await api.syncStatus(props.source).catch(() => null)
    if (!status || !RUNNING.includes(status.state)) {
      toast(e.message, 'err')
      return
    }
    job.value = status
  }
  poll()
}

api.syncStatus(props.source).then((j) => {
  if (RUNNING.includes(j.state)) { job.value = j; poll() } else if (!job.value) watchIdle()
}).catch(() => watchIdle())
onUnmounted(() => {
  alive = false
  clearTimeout(timer)
})
</script>

<template>
  <button type="button" class="btn sm" :class="{ busy: running }" :title="message(job) || undefined" @click="start">
    {{ running ? $t('settings.syncing') : $t('settings.syncNow') }}
  </button>
  <SyncDialog v-if="open" :source="source" :label="label" @close="open = false" @started="(j) => { job = j; poll() }" />
</template>

<style scoped>
.btn.busy { border-color: var(--accent); }
</style>
