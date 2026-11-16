<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { LOCALES, setLocale } from '../i18n'

const { t, te, locale } = useI18n()

const DEGREES = [
  { key: 'bachelor', msg: 'settings.degreeBachelor' },
  { key: 'master', msg: 'settings.degreeMaster' },
  { key: 'doctor', msg: 'settings.degreeDoctor' },
]

const settings = ref(null)
const benchmarkInput = ref('')
const benchmarkJob = ref(null) // running research of the benchmark company
let poller
const keyInput = ref('')
const models = ref([])
const modelsError = ref('')

// the model list comes from DeepSeek itself (GET /models), so it follows whatever the account offers
async function loadModels() {
  try {
    models.value = (await api.researchModels()).models
    modelsError.value = ''
  } catch (e) {
    models.value = []
    modelsError.value = e.message
  }
}

onMounted(async () => {
  try {
    settings.value = await api.getSettings()
  } catch (e) {
    toast(t('settings.loadFailed', { message: e.message }), 'err')
    return
  }
  benchmarkInput.value = settings.value.benchmark_company
  loadModels()
  api.benchmarkResearchStatus().then(followBenchmark).catch(() => {})
})
onUnmounted(() => clearTimeout(poller))

// status text comes from the backend as a code + params (same as ResearchCard)
function backendText(code, params) {
  if (!code) return ''
  const key = `backend.${code}`
  return te(key) ? t(key, params ?? {}) : code
}

// saving a company that has no report yet starts its research at once; its total becomes the benchmark when it is done
async function saveBenchmark() {
  if (!(await save({ benchmark_company: benchmarkInput.value.trim() }))) return
  benchmarkInput.value = settings.value.benchmark_company
  const b = settings.value.benchmark
  if (b && b.total == null && settings.value.deepseek_key && !benchmarkJob.value) researchBenchmark()
}

// the benchmark company need not be an offer, so its research can be started here; polled like ResearchCard does
async function researchBenchmark() {
  if (benchmarkInput.value.trim() !== settings.value.benchmark_company) {
    if (!(await save({ benchmark_company: benchmarkInput.value.trim() }))) return
    benchmarkInput.value = settings.value.benchmark_company
  }
  try {
    followBenchmark(await api.runBenchmarkResearch())
  } catch (e) {
    toast(e.message, 'err')
  }
}

function followBenchmark(status) {
  benchmarkJob.value = status.running ? status : null
  if (!status.running) return
  poller = setTimeout(async () => {
    try {
      const next = await api.benchmarkResearchStatus()
      if (next.running) return followBenchmark(next)
      benchmarkJob.value = null
      if (next.error) return toast(backendText(next.error.code, next.error.params), 'err')
      settings.value = await api.getSettings()
      toast(t('researchCard.done'))
    } catch (e) {
      benchmarkJob.value = null
      toast(e.message, 'err')
    }
  }, 2000)
}

const benchmarkJobText = computed(() => {
  const j = benchmarkJob.value
  const stage = backendText(j?.code, j?.params) || t('researchCard.investigating')
  return j?.total ? `${stage} ${j.done}/${j.total}` : stage
})

async function save(patch) {
  try {
    settings.value = await api.saveSettings(patch)
    toast(t('settings.saved'))
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

// the saved key is shown masked inside the empty input
const keyPlaceholder = computed(() => {
  const s = settings.value
  if (!s?.deepseek_key) return 'sk-...'
  return s.deepseek_key_from_env ? `${s.deepseek_key} ${t('settings.keyFromEnv')}` : s.deepseek_key
})

async function saveKey(key) {
  if (await save({ deepseek_api_key: key })) keyInput.value = ''
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ $t('settings.title') }}</h1>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>{{ $t('settings.languageTitle') }}</h2></div>
      <div class="card-body">
        <div class="options">
          <label v-for="l in LOCALES" :key="l.code" class="opt" :class="{ on: locale === l.code }">
            <input type="radio" name="locale" :value="l.code" :checked="locale === l.code"
              @change="setLocale(l.code)" />
            {{ l.label }}
          </label>
        </div>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>{{ $t('settings.degreeTitle') }}</h2></div>
      <div class="card-body">
        <div class="options">
          <label v-for="d in DEGREES" :key="d.key" class="opt" :class="{ on: settings.degree === d.key }">
            <input type="radio" name="degree" :value="d.key" :checked="settings.degree === d.key"
              @change="save({ degree: d.key })" />
            {{ $t(d.msg) }}
          </label>
        </div>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>{{ $t('settings.benchmarkTitle') }}</h2></div>
      <div class="card-body">
        <form class="key-row" @submit.prevent="saveBenchmark">
          <input v-model="benchmarkInput" class="input grow" autocomplete="off" />
          <button class="btn primary" :disabled="benchmarkInput.trim() === settings.benchmark_company">{{ $t('common.save') }}</button>
          <button type="button" class="btn" :disabled="!benchmarkInput.trim() || !settings.deepseek_key || !!benchmarkJob"
            @click="researchBenchmark">{{ $t('settings.research') }}</button>
          <RouterLink v-if="settings.benchmark_company && benchmarkInput.trim() === settings.benchmark_company"
            to="/settings/benchmark" class="btn">{{ $t('settings.view') }}</RouterLink>
          <button v-if="settings.benchmark_company" type="button" class="btn ghost"
            @click="benchmarkInput = ''; saveBenchmark()">{{ $t('settings.clearKey') }}</button>
        </form>
        <p v-if="benchmarkJob" class="desc note">{{ benchmarkJobText }}</p>
        <p v-else-if="settings.benchmark?.total" class="desc note">
          {{ $t('settings.benchmarkActive', { company: settings.benchmark.company, total: settings.benchmark.total }) }}
        </p>
        <p v-else-if="settings.benchmark" class="desc note">
          <span class="err">{{ $t('settings.benchmarkPending') }}</span>
        </p>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>DeepSeek</h2></div>
      <div class="card-body">
        <div class="sub">{{ $t('settings.keyLabel') }}</div>
        <form class="key-row" @submit.prevent="keyInput.trim() && saveKey(keyInput)">
          <input v-model="keyInput" type="password" class="input" :placeholder="keyPlaceholder" autocomplete="off" />
          <button class="btn primary" :disabled="!keyInput.trim()">{{ $t('common.save') }}</button>
          <button v-if="settings.deepseek_key && !settings.deepseek_key_from_env" type="button" class="btn ghost"
            @click="saveKey('')">{{ $t('settings.clearKey') }}</button>
        </form>

        <div class="sub gap">{{ $t('settings.modelLabel') }}</div>
        <div class="model-row">
          <select class="input" :value="settings.deepseek_model" @change="save({ deepseek_model: $event.target.value })">
            <option v-if="!models.includes(settings.deepseek_model)" :value="settings.deepseek_model">
              {{ settings.deepseek_model }}
            </option>
            <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
          </select>
          <button type="button" class="btn ghost" @click="loadModels">{{ $t('settings.refreshModels') }}</button>
        </div>
        <p v-if="modelsError" class="desc err">{{ modelsError }}</p>
      </div>
    </div>
    <div v-else class="empty">{{ $t('common.loading') }}</div>
  </div>
</template>

<style scoped>
.card { margin-bottom: 16px; }
.key-row { display: flex; gap: 8px; }
.key-row .input { flex: 1; }
.desc { margin: 0 0 14px; color: var(--text-2); font-size: 13px; line-height: 1.7; }
.options { display: flex; flex-direction: column; gap: 8px; }
.opt {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
}
.opt:hover { border-color: var(--border-strong); }
.opt.on { border-color: var(--accent); background: var(--accent-soft); }
.opt input { accent-color: var(--accent); margin: 0; }
.model-row { display: flex; gap: 8px; }
.model-row .input { flex: 1; }
.err { color: var(--danger, #c0392b); }
.note { margin: 10px 0 0; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.grow { flex: 1; }
.sub { margin: 0 0 8px; font-size: 13px; font-weight: 600; }
.sub.gap { margin-top: 20px; }
</style>
