<script setup>
import { computed, onMounted } from 'vue'
import { codeMessage } from '../api'
import { cancelAnalyzeAll, globalJob, jobResult, loadGlobalJob, startAnalyzeAll } from '../analysis'
import { formatDateTime } from '../constants'

// The global AI 分析 of the overview page: the backend analyzes, company after company, the messages and mails that no analysis
// has read yet. What was analyzed before is not sent again. The run goes on in the backend; this card follows it.
const job = globalJob
const running = computed(() => job.value?.state === 'running')
const pending = computed(() => job.value?.pending ?? { offers: 0, messages: 0, mails: 0 })
const percent = computed(() => (job.value?.total ? Math.round((job.value.done / job.value.total) * 100) : 0))
// how the last run ended (a run that never started, state "idle", has nothing to show)
const finished = computed(() => job.value && ['done', 'cancelled'].includes(job.value.state))

onMounted(loadGlobalJob)
</script>

<template>
  <section class="card all">
    <div class="card-head">
      <h2>{{ $t('analyze.all.title') }}</h2>
      <span class="muted">{{ $t('analyze.all.hint') }}</span>
    </div>
    <div class="card-body">
      <template v-if="running">
        <div class="row">
          <span class="spinner" />
          <span class="num prog">{{ $t('analyze.all.progress', { done: job.done, total: job.total }) }}</span>
          <span class="track"><span class="fill" :style="{ width: `${percent}%` }" /></span>
          <button type="button" class="btn danger sm" @click="cancelAnalyzeAll">{{ $t('analyze.all.stop') }}</button>
        </div>
        <p v-if="job.running.length" class="working muted">
          {{ $t('analyze.all.working') }}
          <template v-for="(o, i) in job.running" :key="o.id">
            <template v-if="i">、</template>
            <RouterLink :to="`/offers/${o.id}/messages`">{{ o.company }}</RouterLink>
          </template>
        </p>
      </template>

      <template v-else-if="job">
        <div class="row">
          <span :class="pending.offers ? '' : 'ok'">
            {{ pending.offers ? $t('analyze.all.pending', pending) : $t('analyze.all.upToDate') }}
          </span>
          <span class="spacer" />
          <button type="button" class="btn primary" :disabled="!pending.offers" @click="startAnalyzeAll">{{ $t('analyze.all.run') }}</button>
        </div>
        <p v-if="finished" class="result muted">
          <span v-if="job.finished_at" class="num">{{ formatDateTime(job.finished_at) }} · </span>{{ jobResult(job) }}
        </p>
        <div v-if="finished && job.failed.length" class="fails">
          <h4>{{ $t('analyze.all.failedTitle') }}</h4>
          <ul>
            <li v-for="f in job.failed" :key="f.offer_id">
              <RouterLink :to="`/offers/${f.offer_id}/messages`">{{ f.company }}</RouterLink>
              <span class="muted">{{ codeMessage(f.code, f.params) }}</span>
            </li>
          </ul>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.all { margin-bottom: 14px; }
.row { display: flex; align-items: center; gap: 12px; min-width: 0; flex-wrap: wrap; }
.spacer { flex: 1; }
.ok { color: var(--ok); }
.prog { flex: none; font-size: 13px; }
.track { flex: 1; min-width: 120px; height: 8px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
.fill { display: block; height: 100%; background: var(--accent); border-radius: 4px; transition: width .4s; }
.spinner {
  width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
  border: 2px solid var(--surface-3); border-top-color: var(--accent);
  animation: spin .8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
.working { margin: 10px 0 0; font-size: 12px; line-height: 1.7; overflow-wrap: anywhere; }
.working a, .fails a { color: var(--accent); }
.working a:hover, .fails a:hover { text-decoration: underline; }
.result { margin: 10px 0 0; font-size: 12px; }
.fails { margin-top: 10px; }
.fails h4 { margin: 0 0 4px; font-size: 12px; font-weight: 600; color: var(--text-2); }
.fails ul { list-style: none; margin: 0; padding: 0; font-size: 12.5px; line-height: 1.7; }
.fails li { display: flex; gap: 10px; flex-wrap: wrap; }
</style>
