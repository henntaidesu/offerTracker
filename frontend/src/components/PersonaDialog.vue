<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, codeMessage } from '../api'
import { toast } from '../toast'
import { formatFullTime } from '../constants'
import Modal from './Modal.vue'

// 人物像分析 of a group of the 图片 tab: the 適性検査 screenshots in it are read together (persona.py) and the AI says what
// kind of person the answers paint; for a company that turned the user down, also why that may have happened
const props = defineProps({
  offer: { type: Object, required: true },
  group: { type: Object, required: true }, // {id (null = 未分组), name}
  autostart: Boolean, // start right away when the group has no analysis yet
})
const emit = defineEmits(['close', 'done']) // done: a run ended; its pictures may have just been analyzed
const { t } = useI18n()

const POLL_MS = 1500
const data = ref(null) // GET /offers/{id}/personas/{group}
const tab = ref('result')
const starting = ref(false)

const job = computed(() => data.value?.job)
const result = computed(() => data.value?.result)
const answers = computed(() => data.value?.answers ?? [])
const errorText = computed(() => data.value?.error && codeMessage(data.value.error.code, data.value.error.params))
const rejected = computed(() => props.offer.status === 'rejected')
const stageText = computed(() => job.value && (job.value.stage === 'read'
  ? t('offerDetail.persona.stage.read', { i: Math.min(job.value.done + 1, job.value.total), n: job.value.total })
  : t('offerDetail.persona.stage.persona')))
const percent = computed(() => (job.value?.stage === 'read' && job.value.total ? Math.round((job.value.done / job.value.total) * 90) : null))

// the question an answer number points to, for the evidence chips
const byNo = computed(() => Object.fromEntries(answers.value.filter((a) => a.no).map((a) => [Number(a.no), a])))
const evidenceTitle = (no) => (byNo.value[no] ? `${byNo.value[no].question} → ${byNo.value[no].answer || t('offerDetail.persona.unread')}` : '')

let timer = null
async function load() {
  clearTimeout(timer)
  try {
    const was = data.value
    data.value = await api.getPersona(props.offer.id, props.group.id)
    if (was?.job && !data.value.job) emit('done')
  } catch (e) {
    toast(e.message, 'err')
    return
  }
  if (job.value) timer = setTimeout(load, POLL_MS)
}

onMounted(() => load().then(() => {
  if (props.autostart && data.value && !job.value && !result.value) analyze()
}))
onBeforeUnmount(() => clearTimeout(timer))

async function analyze() {
  starting.value = true
  try {
    data.value = await api.analyzePersona(props.offer.id, props.group.id)
    toast(t('offerDetail.persona.started'))
    tab.value = 'result'
    load()
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    starting.value = false
  }
}

async function stop() {
  try {
    data.value = await api.stopPersona(props.offer.id, props.group.id)
    toast(t('offerDetail.persona.stopped'))
    load()
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <Modal :title="$t('offerDetail.persona.title', { name: group.name })" width="860px" @close="emit('close')">
    <div class="body">
      <div v-if="!data" class="muted small">…</div>

      <!-- a run under way -->
      <div v-else-if="job" class="running">
        <div class="run-head">
          <span class="spin" aria-hidden="true" />
          <span>{{ stageText }}</span>
          <span v-if="percent != null" class="num muted">{{ percent }}%</span>
          <button class="btn ghost sm stop" @click="stop">{{ $t('offerDetail.persona.stop') }}</button>
        </div>
        <div class="progress" :class="{ indeterminate: percent == null }"><i :style="percent != null ? { width: percent + '%' } : null" /></div>
      </div>

      <!-- nothing analyzed yet -->
      <div v-else-if="!result" class="start">
        <p v-if="errorText" class="error">{{ $t('offerDetail.persona.failed') }}：{{ errorText }}</p>
        <p class="muted small">
          {{ $t('offerDetail.persona.intro', { n: data.images }) }}
          <template v-if="rejected">{{ $t('offerDetail.persona.introRejected') }}</template>
        </p>
        <button class="btn primary" :disabled="starting || !data.images" @click="analyze">✦ {{ $t('offerDetail.persona.analyze') }}</button>
      </div>

      <template v-else>
        <p v-if="errorText" class="error">{{ $t('offerDetail.persona.failed') }}：{{ errorText }}</p>
        <div class="head">
          <div class="seg">
            <button type="button" :class="{ on: tab === 'result' }" @click="tab = 'result'">{{ $t('offerDetail.persona.tabResult') }}</button>
            <button type="button" :class="{ on: tab === 'answers' }" @click="tab = 'answers'">
              {{ $t('offerDetail.persona.tabAnswers') }} <span class="num muted">{{ answers.length }}</span>
            </button>
          </div>
          <button class="btn sm" :disabled="starting" @click="analyze">↻ {{ $t('offerDetail.persona.reanalyze') }}</button>
        </div>

        <div v-if="tab === 'result'" class="result">
          <div class="summary">
            <p v-if="result.persona" class="persona">{{ result.persona }}</p>
            <p>{{ result.summary }}</p>
          </div>

          <section v-if="result.rejection" class="rejection">
            <h4>{{ $t('offerDetail.persona.rejection') }}</h4>
            <p v-if="result.rejection.summary">{{ result.rejection.summary }}</p>
            <ul v-if="result.rejection.reasons.length" class="items">
              <li v-for="(r, i) in result.rejection.reasons" :key="i">
                <div>
                  <span class="lk" :class="r.likelihood">{{ $t(`offerDetail.persona.likelihood.${r.likelihood}`) }}</span>
                  <b>{{ r.reason }}</b>
                </div>
                <div v-if="r.detail" class="detail">{{ r.detail }}</div>
                <div v-if="r.evidence.length" class="ev">
                  <span v-for="no in r.evidence" :key="no" class="chip num" :title="evidenceTitle(no)">{{ no }}</span>
                </div>
              </li>
            </ul>
            <template v-if="result.rejection.improve.length">
              <h5>{{ $t('offerDetail.persona.improve') }}</h5>
              <ul class="list"><li v-for="(x, i) in result.rejection.improve" :key="i">{{ x }}</li></ul>
            </template>
          </section>

          <section v-if="result.traits.length">
            <h4>{{ $t('offerDetail.persona.traits') }}</h4>
            <ul class="traits">
              <li v-for="(x, i) in result.traits" :key="i">
                <div class="trait-head">
                  <b class="name">{{ x.name }}</b>
                  <span v-if="x.score" class="meter" :aria-label="`${x.score} / 5`"><i v-for="n in 5" :key="n" :class="{ on: n <= x.score }" /></span>
                  <span v-if="x.score" class="num muted small">{{ x.score }}/5</span>
                </div>
                <div v-if="x.detail" class="detail">{{ x.detail }}</div>
                <div v-if="x.evidence.length" class="ev">
                  <span v-for="no in x.evidence" :key="no" class="chip num" :title="evidenceTitle(no)">{{ no }}</span>
                </div>
              </li>
            </ul>
          </section>

          <section v-if="result.strengths.length">
            <h4>{{ $t('offerDetail.persona.strengths') }}</h4>
            <ul class="list"><li v-for="(x, i) in result.strengths" :key="i">{{ x }}</li></ul>
          </section>
          <section v-if="result.concerns.length">
            <h4>{{ $t('offerDetail.persona.concerns') }}</h4>
            <ul class="list"><li v-for="(x, i) in result.concerns" :key="i">{{ x }}</li></ul>
          </section>
          <section v-if="result.inconsistencies.length">
            <h4>{{ $t('offerDetail.persona.inconsistencies') }}</h4>
            <ul class="list">
              <li v-for="(x, i) in result.inconsistencies" :key="i">
                {{ x.detail }}
                <span v-for="no in x.evidence" :key="no" class="chip num" :title="evidenceTitle(no)">{{ no }}</span>
              </li>
            </ul>
          </section>
          <section v-if="result.fit">
            <h4>{{ $t('offerDetail.persona.fit') }}</h4>
            <p class="para">{{ result.fit }}</p>
          </section>
          <section v-if="result.tips.length">
            <h4>{{ $t('offerDetail.persona.tips') }}</h4>
            <ul class="list"><li v-for="(x, i) in result.tips" :key="i">{{ x }}</li></ul>
          </section>
          <p class="meta muted">{{ $t('offerDetail.persona.meta', { model: data.model, time: formatFullTime(data.created_at), n: answers.length }) }}</p>
        </div>

        <ol v-else class="answers">
          <li v-for="(a, i) in answers" :key="i">
            <span class="no num muted">{{ a.no || '·' }}</span>
            <span class="q">{{ a.question }}</span>
            <span class="a" :class="{ muted: !a.answer }">{{ a.answer || $t('offerDetail.persona.unread') }}</span>
          </li>
        </ol>
      </template>
    </div>
  </Modal>
</template>

<style scoped>
.body { display: flex; flex-direction: column; gap: 12px; max-height: 74vh; overflow-y: auto; padding-right: 4px; }
.small { font-size: 12px; }
.error { margin: 0; color: var(--danger); font-size: 13px; line-height: 1.6; }
.start { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; }
.start p { margin: 0; line-height: 1.7; }

.running { display: flex; flex-direction: column; gap: 10px; }
.run-head { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.stop { margin-left: auto; }
.spin { width: 12px; height: 12px; border: 2px solid var(--border-strong); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; }
.progress { height: 4px; border-radius: 2px; background: var(--surface-3); overflow: hidden; }
.progress i { display: block; height: 100%; background: var(--accent); transition: width 0.4s; }
.progress.indeterminate i { width: 30%; animation: slide 1.2s ease-in-out infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }

.head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.seg button { padding: 4px 12px; font-size: 13px; }

.result { display: flex; flex-direction: column; gap: 16px; font-size: 13px; line-height: 1.7; }
.summary p { margin: 0; }
.persona { font-size: 16px; font-weight: 600; color: var(--text); margin-bottom: 6px !important; }
section h4 { margin: 0 0 8px; font-size: 13px; color: var(--text-2); font-weight: 600; }
section h5 { margin: 10px 0 4px; font-size: 12px; color: var(--text-2); font-weight: 600; }
.para { margin: 0; }
.list, .items, .traits { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; }
.list li { padding-left: 14px; position: relative; }
.list li::before { content: '·'; position: absolute; left: 4px; color: var(--muted); }
.items, .traits { gap: 10px; }
.detail { color: var(--text-2); }
.meta { margin: 0; font-size: 12px; }

.trait-head { display: flex; align-items: center; gap: 10px; }
.trait-head .name { min-width: 0; }
.meter { display: inline-flex; gap: 3px; margin-left: auto; }
.meter i { width: 18px; height: 6px; border-radius: 3px; background: var(--surface-3); }
.meter i.on { background: var(--accent); }

.ev { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.chip {
  display: inline-block; padding: 0 6px; border-radius: 4px; font-size: 11px; line-height: 18px; cursor: help;
  background: var(--accent-soft); color: var(--accent); margin-left: 2px;
}

.rejection { padding: 10px 12px; border: 1px solid var(--danger); border-radius: var(--radius-sm); background: var(--danger-soft); }
.rejection > p { margin: 0 0 8px; }
.lk { display: inline-block; padding: 0 6px; margin-right: 6px; border-radius: 4px; font-size: 11px; line-height: 18px; color: #fff; background: var(--muted); }
.lk.high { background: var(--danger); }
.lk.medium { background: var(--warn); }

.answers { margin: 0; padding: 0; list-style: none; font-size: 13px; line-height: 1.6; }
.answers li { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; gap: 10px; padding: 6px 0; border-bottom: 1px solid var(--border); }
.answers .no { text-align: right; }
.answers .a { font-weight: 600; white-space: nowrap; }
</style>
