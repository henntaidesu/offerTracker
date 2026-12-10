<script setup>
import { computed, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import SyncDialog from './SyncDialog.vue'

// 立即同步 of one site: runs in the background, the button shows the progress; the dialog only opens for a manual login or on click
const props = defineProps({ source: { type: String, required: true }, label: { type: String, required: true } })
const { t, te } = useI18n()

const RUNNING = ['starting', 'waiting_login', 'fetching', 'saving']
const job = ref(null) // latest status, while followed
const open = ref(false)
let timer

const running = computed(() => RUNNING.includes(job.value?.state))
const message = (j) => (j?.code && te(`backend.${j.code}`) ? t(`backend.${j.code}`, j.params ?? {}) : '')

async function poll() {
  clearTimeout(timer)
  const prev = job.value
  let next
  try {
    next = await api.syncStatus(props.source)
  } catch (e) {
    toast(e.message, 'err')
    job.value = null
    return
  }
  job.value = next
  if (RUNNING.includes(next.state)) {
    // logging in by hand needs the Chrome window and its hint, so bring the dialog up once
    if (next.state === 'waiting_login' && prev?.state !== 'waiting_login') open.value = true
    timer = setTimeout(poll, 1500)
    return
  }
  job.value = null
  if (!prev) return // nothing was running when this page started following it
  if (next.state !== 'cancelled') toast(`${props.label} ${message(next)}`, next.state === 'done' ? 'ok' : 'err', 6000)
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

// a sync started elsewhere (another tab, the scheduler) is followed too
api.syncStatus(props.source).then((j) => {
  if (RUNNING.includes(j.state)) { job.value = j; poll() }
}).catch(() => {})
onUnmounted(() => clearTimeout(timer))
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
