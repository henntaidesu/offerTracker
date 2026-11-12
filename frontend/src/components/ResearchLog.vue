<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { formatDateTime } from '../constants'
import Modal from './Modal.vue'
import ResearchChat from './ResearchChat.vue'

// Every DeepSeek exchange of one research run: prompt, reasoning and raw answer (see Trace in research.py)
const props = defineProps({
  runs: { type: Array, required: true },
  runId: { type: Number, default: null },
})
const emit = defineEmits(['close'])
const { t, te } = useI18n()

const selected = ref(props.runId ?? props.runs[0]?.id ?? null)
const run = ref(null)
const loading = ref(false)

function backendText(code, params) {
  if (!code) return ''
  const key = `backend.${code}`
  return te(key) ? t(key, params ?? {}) : code
}

watch(selected, async (id) => {
  if (id == null) return
  loading.value = true
  try {
    run.value = await api.researchRun(id)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    loading.value = false
  }
}, { immediate: true })

const tokens = computed(() => (run.value?.calls ?? []).reduce((n, c) => n + (c.usage?.total_tokens ?? 0), 0))
const stages = computed(() => {
  const list = run.value?.stages ?? []
  const total = Math.max(...list.map((s) => s.end ?? s.start), 1)
  return list.map((s) => ({ ...s, seconds: (s.end ?? s.start) - s.start, left: (s.start / total) * 100, width: Math.max(((s.end ?? s.start) - s.start) / total * 100, 0.5) }))
})
const sec = (s) => (s == null ? '—' : s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m${String(Math.round(s % 60)).padStart(2, '0')}s`)
const runLabel = (r) => `${formatDateTime(r.started_at)} · ${r.model} · ${r.ok ? t('researchCard.log.ok') : t('researchCard.log.failed')} · ${sec(r.seconds)}`

function download() {
  const blob = new Blob([JSON.stringify(run.value, null, 2)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `research-run-${run.value.id}.json`
  a.click()
  URL.revokeObjectURL(a.href)
}
</script>

<template>
  <Modal :title="$t('researchCard.log.title')" width="1100px" @close="emit('close')">
    <div class="bar-top">
      <select v-model="selected" class="input">
        <option v-for="r in runs" :key="r.id" :value="r.id">{{ runLabel(r) }}</option>
      </select>
      <button class="btn sm" :disabled="!run" @click="download">{{ $t('researchCard.log.download') }}</button>
    </div>

    <div v-if="loading && !run" class="muted">{{ $t('researchCard.log.loading') }}</div>
    <template v-else-if="run">
      <div class="meta muted small">
        <span :class="run.ok ? 'ok' : 'bad'">{{ run.ok ? $t('researchCard.log.ok') : $t('researchCard.log.failed') }}</span>
        · {{ run.model }} · {{ $t('researchCard.log.duration', { t: sec(run.seconds) }) }}
        · {{ $t('researchCard.log.calls', { n: run.calls?.length ?? 0 }) }}
        <template v-if="tokens"> · {{ $t('researchCard.log.tokens', { n: tokens.toLocaleString() }) }}</template>
      </div>
      <p v-if="run.error" class="err small">{{ backendText(run.error.code, run.error.params) }}</p>

      <h3>{{ $t('researchCard.log.timeline') }}</h3>
      <div class="timeline">
        <div v-for="s in stages" :key="s.code + s.start" class="trow">
          <span class="tname small">{{ backendText(s.code) }}</span>
          <div class="ttrack"><i :style="{ left: s.left + '%', width: s.width + '%' }" /></div>
          <span class="tsec small muted num">{{ sec(s.seconds) }}</span>
        </div>
      </div>

      <h3>{{ $t('researchCard.chat.title') }}</h3>
      <ResearchChat :key="run.id" :calls="run.calls ?? []" max-height="none" />
    </template>
  </Modal>
</template>

<style scoped>
.small { font-size: 12px; }
.bar-top { display: flex; gap: 8px; align-items: center; margin-bottom: 10px; }
.bar-top select { flex: 1; min-width: 0; }
.meta { margin-bottom: 6px; }
.ok { color: var(--ok); }
.bad { color: var(--danger); }
.err { color: var(--danger); margin: 4px 0; }
h3 { margin: 14px 0 8px; font-size: 13px; color: var(--text-2); font-weight: 600; }
h4 { margin: 10px 0 4px; font-size: 12px; color: var(--text-2); font-weight: 600; }
.timeline { display: grid; gap: 4px; }
.trow { display: grid; grid-template-columns: 130px 1fr 56px; gap: 8px; align-items: center; }
.ttrack { position: relative; height: 8px; border-radius: 4px; background: var(--surface-3); }
.ttrack i { position: absolute; top: 0; bottom: 0; border-radius: 4px; background: var(--accent); }
.tsec { text-align: right; }
@media (max-width: 560px) {
  .trow { grid-template-columns: 90px 1fr 48px; }
}
</style>
