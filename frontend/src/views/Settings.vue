<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import PasswordInput from '../components/PasswordInput.vue'
import CalendarSyncCard from '../components/CalendarSyncCard.vue'
import { scoreColor } from '../constants'
import { LOCALES, setLocale } from '../i18n'

const { t, te, locale } = useI18n()

// The language also decides what the AI writes (analyses, research, parsed 日程), so a click alone does not switch it:
// the question is asked in the current language, which the user can read.
async function changeLocale(l) {
  if (l.code === locale.value) return
  const ok = await confirmDialog(t('settings.languageConfirm', { name: l.label }), {
    title: t('settings.languageConfirmTitle'),
    okText: t('settings.languageConfirmOk'),
  })
  if (ok) setLocale(l.code)
}

const DEGREES = [
  { key: 'bachelor', msg: 'settings.degreeBachelor' },
  { key: 'master', msg: 'settings.degreeMaster' },
  { key: 'doctor', msg: 'settings.degreeDoctor' },
]

const settings = ref(null)
const benchmarkInput = ref('')
const benchmarkJob = ref(null) // running research of the benchmark company
let poller
const keyInput = ref(null) // null = untouched (the saved key is shown), otherwise what was typed
const models = ref([])
const modelsError = ref('')

// the model list comes from the chosen provider itself, so it follows whatever the account offers
async function loadModels() {
  try {
    models.value = (await api.aiModels()).models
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
  geminiProject.value = settings.value.ai.gemini.user_project
  gmailHelpOpen.value = !gmailReady.value
  loadModels()
  loadTasks()
  api.benchmarkResearchStatus().then(followBenchmark).catch(() => {})
})
onUnmounted(() => {
  clearTimeout(poller)
  clearTimeout(loginTimer)
})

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
  if (b && b.total == null && providerReady(settings.value.ai_provider) && !benchmarkJob.value) researchBenchmark()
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

// site logins used by sync to fill the login form; email and password are shown as saved (plain text)
const LOGIN_SITES = [{ key: 'offerbox', label: 'OfferBox' }, { key: 'techoffer', label: 'TechOffer' }]
const loginInputs = ref({
  offerbox: { email: null, password: null }, techoffer: { email: null, password: null }, gmail: { email: null, password: null },
})

// a field is null = untouched (the saved value is shown), otherwise what was typed
function loginField(site, field) {
  return loginInputs.value[site][field] ?? settings.value.logins?.[site]?.[field] ?? ''
}

// saved as soon as a field is left (change event); only the fields that differ from the saved ones are sent,
// and emptying a field removes the saved value
async function saveLogin(site) {
  const input = loginInputs.value[site]
  const stored = settings.value.logins?.[site] ?? {}
  const login = {}
  for (const field of ['email', 'password']) {
    if (input[field] != null && input[field].trim() !== (stored[field] ?? '')) login[field] = input[field].trim()
  }
  if (Object.keys(login).length && !(await save({ logins: { [site]: login } }))) return
  loginInputs.value[site] = { email: null, password: null }
}

// scheduled syncs: one select per site ("off" or every N minutes); the backend starts the sync by itself (even with this page closed)
const INTERVALS = [30, 60, 120, 180, 360, 720, 1440]
const tasks = ref([])
const mailLastError = ref(null) // why the last mail fetch failed (a scheduled one included); null once one goes through
const mailFirstDone = ref(true) // scheduled mail fetches only read new mail, so the first full fetch has to be done by hand

function taskOf(source) {
  return tasks.value.find((x) => x.source === source && x.enabled)
}

function hasLogin(source) {
  const login = settings.value.logins?.[source]
  return !!(login?.email && (login.has_password || login.password))
}

function intervalText(minutes) {
  return minutes % 60 === 0 ? t('settings.taskHours', { n: minutes / 60 }) : t('settings.taskMinutes', { n: minutes })
}

// the select's value: '' = off, otherwise the interval in minutes (or 'daily:HH:MM' for a task made through the API)
function scheduleValue(source) {
  const task = taskOf(source)
  if (!task) return ''
  return task.mode === 'interval' ? String(task.interval_minutes) : `daily:${task.daily_time}`
}

// a schedule that is not one of the listed intervals still gets its own entry, so the select never shows a blank
function extraSchedule(source) {
  const task = taskOf(source)
  const value = scheduleValue(source)
  if (!task || INTERVALS.some((m) => String(m) === value)) return null
  const label = task.mode === 'daily'
    ? t('settings.taskDaily', { time: task.daily_time })
    : t('settings.taskEvery', { interval: intervalText(task.interval_minutes) })
  return { value, label }
}

function clock(iso) {
  return iso ? new Date(iso).toLocaleString(locale.value, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
}

async function loadTasks() {
  try {
    tasks.value = await api.syncTasks()
    const fetch = await api.mailFetchStatus()
    mailFirstDone.value = fetch.first_done
    mailLastError.value = fetch.last_error
  } catch (e) {
    toast(e.message, 'err')
  }
}

// picking "off" removes the site's tasks; picking an interval changes its task, or makes one
async function setSchedule(source, select) {
  const minutes = Number(select.value)
  const mine = tasks.value.filter((x) => x.source === source)
  try {
    if (!select.value) {
      await Promise.all(mine.map((x) => api.deleteSyncTask(x.id)))
      tasks.value = tasks.value.filter((x) => x.source !== source)
    } else {
      const body = { mode: 'interval', interval_minutes: minutes, enabled: true }
      const [first, ...extra] = mine
      const saved = first ? await api.updateSyncTask(first.id, body) : await api.createSyncTask({ source, ...body })
      await Promise.all(extra.map((x) => api.deleteSyncTask(x.id)))
      tasks.value = [...tasks.value.filter((x) => x.source !== source), saved]
    }
    toast(t('settings.saved'))
  } catch (e) {
    toast(e.message, 'err')
    await loadTasks()
    select.value = scheduleValue(source)
  }
}

// saved when the field is left; emptying it removes the saved key
async function saveKey() {
  if (keyInput.value == null) return
  const value = keyInput.value.trim()
  if (value !== (settings.value.deepseek_api_key ?? '') && !(await save({ deepseek_api_key: value }))) return
  keyInput.value = null
  if (settings.value.ai_provider === 'deepseek') loadModels()
}

// ---- AI provider: DeepSeek (API key), ChatGPT (subscription login), Gemini (Google login or API key) ----
const AI_PROVIDERS = [{ key: 'deepseek', label: 'DeepSeek' }, { key: 'chatgpt', label: 'ChatGPT' }, { key: 'gemini', label: 'Gemini' }]
// local speech models that transcribe videos (backend media.WHISPER_MODELS): name -> MB downloaded once
const WHISPER_MODELS = { tiny: 75, base: 145, small: 484, medium: 1530, 'large-v3-turbo': 1620 }
const currentModel = computed(() => settings.value?.[`${settings.value.ai_provider}_model`] ?? '')
const geminiProject = ref('')
const savingProject = ref(false)
const waitingLogin = ref('') // provider whose login window is open
let loginTimer
let loginUntil = 0

function providerReady(provider) {
  if (provider === 'deepseek') return !!settings.value.deepseek_key
  return !!settings.value.ai[provider].connected
}

async function pickProvider(provider) {
  if (settings.value.ai_provider === provider) return
  models.value = []
  aiTestResult.value = null
  if (await save({ ai_provider: provider })) loadModels()
}

// onboarding runs again with the project; the login itself is kept
async function saveGeminiProject() {
  savingProject.value = true
  try {
    settings.value = { ...settings.value, ai: await api.aiGeminiProject(geminiProject.value.trim()) }
    geminiProject.value = settings.value.ai.gemini.user_project
    toast(t('settings.saved'))
    if (settings.value.ai_provider === 'gemini') loadModels()
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    savingProject.value = false
  }
}

async function aiLogin(provider) {
  // the window is opened in the click itself, so the browser does not block it; it is sent to the login page once the URL is known
  const win = window.open('', '_blank')
  if (!win) return toast(t('calendarSync.popupBlocked'), 'err')
  try {
    win.location.href = (await api.aiLogin(provider)).url
  } catch (e) {
    win.close()
    return toast(e.message, 'err')
  }
  waitingLogin.value = provider
  loginUntil = Date.now() + 10 * 60 * 1000
  waitForLogin()
}

// the login finishes in the other window (its callback stores the tokens); this page polls until it shows up
function waitForLogin() {
  clearTimeout(loginTimer)
  loginTimer = setTimeout(async () => {
    const provider = waitingLogin.value
    if (!provider) return
    try {
      const ai = await api.aiStatus()
      settings.value = { ...settings.value, ai }
      if (ai[provider].error) {
        waitingLogin.value = ''
        return toast(backendText(ai[provider].error.code, { provider: provider === 'gemini' ? 'Gemini' : 'ChatGPT', ...ai[provider].error.params }), 'err')
      }
      if (ai[provider].connected) {
        waitingLogin.value = ''
        toast(t('settings.aiLoggedIn'))
        if (settings.value.ai_provider === provider) loadModels()
        return
      }
    } catch {
      // keep waiting
    }
    if (Date.now() > loginUntil) waitingLogin.value = ''
    else waitForLogin()
  }, 2000)
}

// test button: a chat call and a web search with the chosen AI and model (the result stays until the AI changes)
const testingAi = ref(false)
const aiTestResult = ref(null)

async function testAi() {
  testingAi.value = true
  aiTestResult.value = null
  try {
    aiTestResult.value = await api.aiTest()
    const { chat, search } = aiTestResult.value
    toast(chat.ok && search.ok ? t('settings.aiTestOk') : t('settings.aiTestFailed'), chat.ok && search.ok ? 'ok' : 'err')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    testingAi.value = false
  }
}

async function aiLogout(provider, name) {
  if (!(await confirmDialog(t('settings.aiLogoutConfirm', { name }), { danger: true, okText: t('settings.aiLogout') }))) return
  try {
    settings.value = { ...settings.value, ai: await api.aiLogout(provider) }
    if (settings.value.ai_provider === provider) loadModels()
  } catch (e) {
    toast(e.message, 'err')
  }
}

// Gmail: the login above is saved with the same saveLogin; this is a test of what is saved
const GMAIL_LINKS = [
  { url: 'https://myaccount.google.com/security', msg: 'settings.gmailLinkSecurity' },
  { url: 'https://myaccount.google.com/apppasswords', msg: 'settings.gmailLinkAppPasswords' },
]
const gmailReady = computed(() => !!(settings.value?.logins?.gmail?.email && settings.value.logins.gmail.has_password))
const testingGmail = ref(false)

const gmailHelpOpen = ref(false) // the how-to is open only until Gmail is set up

async function testGmail() {
  testingGmail.value = true
  try {
    await api.testMail()
    toast(t('settings.gmailTestOk'))
    mailLastError.value = null
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    testingGmail.value = false
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ $t('settings.title') }}</h1>
      </div>
    </div>

    <div class="stack">
      <div class="card">
        <div class="card-head"><h2>{{ $t('settings.generalTitle') }}</h2></div>
        <div class="card-body rows">
          <div class="row">
            <div class="label">{{ $t('settings.languageTitle') }}</div>
            <div class="seg">
              <button v-for="l in LOCALES" :key="l.code" type="button" :class="{ on: locale === l.code }"
                :aria-pressed="locale === l.code" @click="changeLocale(l)">{{ l.label }}</button>
            </div>
          </div>

          <template v-if="settings">
            <div class="row">
              <div class="label">{{ $t('settings.degreeTitle') }}</div>
              <div class="seg">
                <button v-for="d in DEGREES" :key="d.key" type="button" :class="{ on: settings.degree === d.key }"
                  :aria-pressed="settings.degree === d.key"
                  @click="settings.degree !== d.key && save({ degree: d.key })">{{ $t(d.msg) }}</button>
              </div>
            </div>

            <div class="row">
              <div class="label">{{ $t('settings.benchmarkTitle') }}</div>
              <div class="ctl">
                <form class="inline" @submit.prevent="saveBenchmark">
                  <!-- the benchmark's own score: it counts as 100, its raw total and grade beside it -->
                  <div v-if="settings.benchmark?.total != null" class="score" :style="{ '--c': scoreColor(settings.benchmark.total) }">
                    <span class="num big">100</span>
                    <span class="grade">{{ settings.benchmark.grade }} · {{ settings.benchmark.total }}</span>
                  </div>
                  <input v-model="benchmarkInput" class="input" autocomplete="off" :placeholder="$t('settings.benchmarkPlaceholder')" />
                  <button class="btn primary" :disabled="benchmarkInput.trim() === settings.benchmark_company">{{ $t('common.save') }}</button>
                  <RouterLink v-if="settings.benchmark_company && benchmarkInput.trim() === settings.benchmark_company"
                    to="/settings/benchmark" class="btn">{{ $t('settings.view') }}</RouterLink>
                  <button v-if="settings.benchmark_company" type="button" class="btn ghost"
                    @click="benchmarkInput = ''; saveBenchmark()">{{ $t('settings.clearKey') }}</button>
                </form>
                <p v-if="benchmarkJob" class="note">{{ benchmarkJobText }}</p>
                <p v-else-if="settings.benchmark && settings.benchmark.total == null" class="note err">
                  {{ $t('settings.benchmarkPending') }}
                </p>
              </div>
            </div>
          </template>
        </div>
      </div>

      <template v-if="settings">
        <div class="card">
          <div class="card-head"><h2>{{ $t('settings.loginTitle') }}</h2></div>
          <div class="card-body rows">
            <div v-for="site in LOGIN_SITES" :key="site.key" class="row site">
              <div class="label">{{ site.label }}</div>
              <div class="fields">
                <label class="field-label" :for="`login-${site.key}-email`">{{ $t('settings.loginEmail') }}</label>
                <input :id="`login-${site.key}-email`" :value="loginField(site.key, 'email')"
                  @input="loginInputs[site.key].email = $event.target.value"
                  @change="saveLogin(site.key)" @keyup.enter="$event.target.blur()"
                  type="email" class="input" autocomplete="off" />
                <label class="field-label" :for="`login-${site.key}-password`">{{ $t('settings.loginPassword') }}</label>
                <PasswordInput :id="`login-${site.key}-password`" :model-value="loginField(site.key, 'password')"
                  @update:model-value="loginInputs[site.key].password = $event" @change="saveLogin(site.key)" />

                <!-- scheduled sync of this site -->
                <label class="field-label" :for="`sync-${site.key}`">{{ $t('settings.taskTitle') }}</label>
                <div class="sync">
                  <select :id="`sync-${site.key}`" class="input" :value="scheduleValue(site.key)" @change="setSchedule(site.key, $event.target)">
                    <option value="">{{ $t('settings.taskOff') }}</option>
                    <option v-if="extraSchedule(site.key)" :value="extraSchedule(site.key).value">{{ extraSchedule(site.key).label }}</option>
                    <option v-for="m in INTERVALS" :key="m" :value="String(m)">{{ $t('settings.taskEvery', { interval: intervalText(m) }) }}</option>
                  </select>
                  <span v-if="taskOf(site.key)" class="sync-next">
                    {{ $t('settings.taskNext', { time: clock(taskOf(site.key).next_run_at) }) }}
                    <template v-if="taskOf(site.key).last_run_at"> · {{ $t('settings.taskLast', { time: clock(taskOf(site.key).last_run_at) }) }}</template>
                  </span>
                </div>
                <p v-if="taskOf(site.key) && !hasLogin(site.key)" class="note">{{ $t('settings.taskNoLogin', { site: site.label }) }}</p>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ $t('settings.gmailTitle') }}</h2>
            <button type="button" class="btn sm" :disabled="!gmailReady || testingGmail" @click="testGmail">
              {{ testingGmail ? $t('settings.gmailTesting') : $t('settings.gmailTest') }}
            </button>
          </div>
          <div class="card-body rows">
            <div class="row site">
              <div class="label">Gmail</div>
              <div class="fields">
                <label class="field-label" for="login-gmail-email">{{ $t('settings.loginEmail') }}</label>
                <input id="login-gmail-email" :value="loginField('gmail', 'email')"
                  @input="loginInputs.gmail.email = $event.target.value"
                  @change="saveLogin('gmail')" @keyup.enter="$event.target.blur()"
                  type="email" class="input" autocomplete="off" />
                <label class="field-label" for="login-gmail-password">{{ $t('settings.loginPassword') }}</label>
                <PasswordInput id="login-gmail-password" :model-value="loginField('gmail', 'password')"
                  @update:model-value="loginInputs.gmail.password = $event" @change="saveLogin('gmail')" />

                <!-- how to get the app password, right under the field it goes into -->
                <details class="help" :open="gmailHelpOpen" @toggle="gmailHelpOpen = $event.target.open">
                  <summary>{{ $t('settings.gmailHowTo') }}</summary>
                  <p>{{ $t('settings.gmailHelp') }}</p>
                  <div class="links">
                    <a v-for="l in GMAIL_LINKS" :key="l.url" :href="l.url" target="_blank" rel="noopener noreferrer">{{ $t(l.msg) }} ↗</a>
                  </div>
                </details>

                <!-- scheduled fetch of new mail -->
                <label class="field-label" for="sync-gmail">{{ $t('settings.taskMailTitle') }}</label>
                <div class="sync">
                  <select id="sync-gmail" class="input" :value="scheduleValue('gmail')" @change="setSchedule('gmail', $event.target)">
                    <option value="">{{ $t('settings.taskOff') }}</option>
                    <option v-if="extraSchedule('gmail')" :value="extraSchedule('gmail').value">{{ extraSchedule('gmail').label }}</option>
                    <option v-for="m in INTERVALS" :key="m" :value="String(m)">{{ $t('settings.taskEvery', { interval: intervalText(m) }) }}</option>
                  </select>
                  <span v-if="taskOf('gmail')" class="sync-next">
                    {{ $t('settings.taskNext', { time: clock(taskOf('gmail').next_run_at) }) }}
                    <template v-if="taskOf('gmail').last_run_at"> · {{ $t('settings.taskLast', { time: clock(taskOf('gmail').last_run_at) }) }}</template>
                  </span>
                </div>
                <p v-if="taskOf('gmail') && !gmailReady" class="note">{{ $t('settings.taskMailNoLogin') }}</p>
                <p v-else-if="taskOf('gmail') && !mailFirstDone" class="note">{{ $t('settings.taskMailFirst') }}</p>
                <p v-if="mailLastError" class="note err">
                  {{ $t('settings.mailLastError', { time: clock(mailLastError.at), error: backendText(mailLastError.code, mailLastError.params) }) }}
                </p>
              </div>
            </div>
          </div>
        </div>

        <!-- 日程 <-> Google / iCloud calendar; its scheduled sync is a sync task like the ones above -->
        <CalendarSyncCard>
          <template #schedule="{ source, id }">
            <div class="sync">
              <select :id="id" class="input" :value="scheduleValue(source)" @change="setSchedule(source, $event.target)">
                <option value="">{{ $t('settings.taskOff') }}</option>
                <option v-if="extraSchedule(source)" :value="extraSchedule(source).value">{{ extraSchedule(source).label }}</option>
                <option v-for="m in INTERVALS" :key="m" :value="String(m)">{{ $t('settings.taskEvery', { interval: intervalText(m) }) }}</option>
              </select>
              <span v-if="taskOf(source)" class="sync-next">
                {{ $t('settings.taskNext', { time: clock(taskOf(source).next_run_at) }) }}
                <template v-if="taskOf(source).last_run_at"> · {{ $t('settings.taskLast', { time: clock(taskOf(source).last_run_at) }) }}</template>
              </span>
            </div>
          </template>
        </CalendarSyncCard>

        <div class="card">
          <div class="card-head">
            <h2>{{ $t('settings.aiTitle') }}</h2>
            <button type="button" class="btn sm" :disabled="testingAi || !providerReady(settings.ai_provider)" @click="testAi">
              {{ testingAi ? $t('settings.aiTesting') : $t('settings.aiTest') }}
            </button>
          </div>
          <div class="card-body rows">
            <!-- result of the test button: a chat call and a web search, side by side -->
            <div v-if="aiTestResult" class="row">
              <div class="label">{{ $t('settings.aiTestTitle') }}</div>
              <div class="ctl test">
                <p class="muted small">{{ aiTestResult.provider_name }} · {{ aiTestResult.model }}</p>
                <p v-for="part in ['chat', 'search']" :key="part" :class="aiTestResult[part].ok ? 'ok' : 'err'">
                  {{ aiTestResult[part].ok ? '✓' : '✗' }} {{ $t(part === 'chat' ? 'settings.aiTestChat' : 'settings.aiTestSearch') }}
                  <span class="muted">（{{ $t('settings.aiTestSeconds', { n: aiTestResult[part].seconds }) }}）</span>：
                  <template v-if="!aiTestResult[part].ok">{{ backendText(aiTestResult[part].error.code, aiTestResult[part].error.params) }}</template>
                  <template v-else-if="part === 'chat'">{{ aiTestResult.chat.reply }}</template>
                  <template v-else>
                    {{ $t('settings.aiTestResults', { n: aiTestResult.search.count, query: aiTestResult.query }) }}
                    <a v-for="r in aiTestResult.search.sample" :key="r.url" :href="r.url" target="_blank" rel="noopener noreferrer"
                      class="hit">{{ r.title || r.url }} ↗</a>
                  </template>
                </p>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.aiProvider') }}</div>
              <div class="ctl">
                <div class="seg">
                  <button v-for="p in AI_PROVIDERS" :key="p.key" type="button" :class="{ on: settings.ai_provider === p.key }"
                    :aria-pressed="settings.ai_provider === p.key" @click="pickProvider(p.key)">{{ p.label }}</button>
                </div>
                <p v-if="!providerReady(settings.ai_provider)" class="note err">{{ $t('settings.aiNotReady') }}</p>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.modelLabel') }}</div>
              <div class="ctl">
                <div class="inline">
                  <select class="input" :value="currentModel" @change="save({ [`${settings.ai_provider}_model`]: $event.target.value })">
                    <option v-if="!models.includes(currentModel)" :value="currentModel">{{ currentModel }}</option>
                    <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
                  </select>
                  <button type="button" class="btn ghost" @click="loadModels">{{ $t('settings.refreshModels') }}</button>
                </div>
                <p v-if="modelsError" class="note err">{{ modelsError }}</p>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.whisperLabel') }}</div>
              <div class="ctl">
                <select class="input" :value="settings.whisper_model" @change="save({ whisper_model: $event.target.value })">
                  <option v-for="(mb, m) in WHISPER_MODELS" :key="m" :value="m">{{ m }}（{{ $t('settings.whisperSize', { mb }) }}）</option>
                </select>
                <p class="note">{{ $t('settings.whisperHelp') }}</p>
              </div>
            </div>

            <div v-if="settings.ai_provider === 'deepseek'" class="row site">
              <div class="label">DeepSeek</div>
              <div class="fields">
                <label class="field-label" for="deepseek-key">{{ $t('settings.keyLabel') }}</label>
                <PasswordInput id="deepseek-key" :model-value="keyInput ?? settings.deepseek_api_key ?? ''" placeholder="sk-..."
                  @update:model-value="keyInput = $event" @change="saveKey" />
                <p v-if="settings.deepseek_key_from_env" class="note">{{ $t('settings.keyFromEnv') }}</p>
              </div>
            </div>

            <div v-if="settings.ai_provider === 'chatgpt'" class="row site">
              <div class="label">ChatGPT</div>
              <div class="fields">
                <span class="field-label">{{ $t('settings.aiAccount') }}</span>
                <div class="inline">
                  <template v-if="settings.ai.chatgpt.connected">
                    <span class="account">{{ settings.ai.chatgpt.account }}<template v-if="settings.ai.chatgpt.plan"> · {{ settings.ai.chatgpt.plan }}</template></span>
                    <button type="button" class="btn sm ghost" @click="aiLogout('chatgpt', 'ChatGPT')">{{ $t('settings.aiLogout') }}</button>
                  </template>
                  <button v-else type="button" class="btn sm primary" :disabled="!!waitingLogin" @click="aiLogin('chatgpt')">
                    {{ waitingLogin === 'chatgpt' ? $t('settings.aiWaiting') : $t('settings.aiLoginChatgpt') }}
                  </button>
                </div>
              </div>
            </div>

            <div v-if="settings.ai_provider === 'gemini'" class="row site">
              <div class="label">Gemini</div>
              <div class="fields">
                <span class="field-label">{{ $t('settings.aiAccount') }}</span>
                <div class="inline">
                  <template v-if="settings.ai.gemini.connected">
                    <span class="account">{{ settings.ai.gemini.account }}<template v-if="settings.ai.gemini.tier"> · {{ settings.ai.gemini.tier }}</template></span>
                    <button type="button" class="btn sm ghost" @click="aiLogout('gemini', 'Gemini')">{{ $t('settings.aiLogout') }}</button>
                  </template>
                  <button v-else type="button" class="btn sm primary" :disabled="!!waitingLogin" @click="aiLogin('gemini')">
                    {{ waitingLogin === 'gemini' ? $t('settings.aiWaiting') : $t('settings.aiLoginGemini') }}
                  </button>
                </div>
                <!-- only when Google gave the account no managed project (Workspace / Standard): GOOGLE_CLOUD_PROJECT in the Gemini CLI -->
                <template v-if="settings.ai.gemini.needs_project || settings.ai.gemini.user_project">
                  <label class="field-label" for="gemini-project">{{ $t('settings.geminiProjectLabel') }}</label>
                  <form class="inline" @submit.prevent="saveGeminiProject">
                    <input id="gemini-project" v-model="geminiProject" class="input" autocomplete="off" placeholder="my-project-123" />
                    <button class="btn primary" :disabled="savingProject">{{ $t('common.save') }}</button>
                  </form>
                  <p v-if="settings.ai.gemini.needs_project && settings.ai.gemini.project_reason" class="note err">
                    Google：{{ settings.ai.gemini.project_reason }}
                  </p>
                  <p class="note">{{ $t('settings.geminiProjectHelp') }}</p>
                  <div class="links">
                    <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noopener noreferrer">{{ $t('settings.geminiProjectLink') }} ↗</a>
                    <a href="https://console.cloud.google.com/apis/library/cloudaicompanion.googleapis.com" target="_blank" rel="noopener noreferrer">{{ $t('settings.geminiApiLink') }} ↗</a>
                  </div>
                </template>
                <p class="note">{{ $t('settings.geminiNote') }}</p>
              </div>
            </div>
          </div>
        </div>
      </template>
      <div v-else class="empty">{{ $t('common.loading') }}</div>
    </div>
  </div>
</template>

<style scoped>
/* label on the left, control on the right; one hairline between rows */
.stack { max-width: 880px; }
.card { margin-bottom: 12px; }
.card-head { padding-top: 12px; }
.card-body.rows { padding: 2px 16px; }
.row { display: grid; grid-template-columns: 180px minmax(0, 1fr); align-items: center; gap: 6px 16px; padding: 10px 0; }
.row + .row { border-top: 1px solid var(--border); }
.row.full { display: block; }
.label { font-size: 13px; color: var(--text-2); line-height: 1.4; }
.row .seg { justify-self: start; max-width: 100%; }
.row .input, .row .btn { height: 32px; }
.row .btn.ghost { padding: 0 10px; }

.inline { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.inline .input { flex: 1 1 180px; min-width: 0; }

.note { margin: 6px 0 0; font-size: 12px; color: var(--text-2); line-height: 1.5; }
.note.err { color: var(--danger); }

/* a site's row holds its login and, below it, its scheduled syncs */
.row.site { align-items: start; }
.row.site .label { padding-top: 7px; }
/* one fixed label column, so the inputs of every site (and Gmail) start at the same place */
.fields { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 8px 12px; align-items: center; }
.field-label { font-size: 13px; color: var(--text-2); line-height: 1.3; }
.fields > .input, .fields > .pw { max-width: 380px; }
.fields > .note { grid-column: 2; margin: 0; }
.fields > .help, .fields > .links { grid-column: 2; }
.sync { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; }
.sync .input { flex: 0 1 200px; }
.sync-next { font-size: 12px; color: var(--text-2); }
.err { color: var(--danger, #c0392b); }
.account { font-size: 13px; }
.test p { margin: 0 0 4px; font-size: 13px; line-height: 1.6; }
.test .ok { color: var(--text); }
.test .muted { color: var(--text-2); }
.test .small { font-size: 12px; }
.test .hit { display: block; margin-left: 1.2em; font-size: 12px; color: var(--accent); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.test .hit:hover { text-decoration: underline; }

.score {
  flex: none; display: inline-flex; align-items: baseline; gap: 6px; height: 32px; padding: 0 10px; border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--c) 14%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--c) 40%, transparent);
  color: color-mix(in srgb, var(--c) 75%, white); align-self: center; line-height: 32px;
}
.big { font-size: 15px; font-weight: 600; }
.grade { font-size: 12px; font-weight: 600; }

.help summary { cursor: pointer; font-size: 13px; color: var(--text-2); }
.help summary:hover { color: var(--text); }
.help p { margin: 8px 0 6px; font-size: 12px; line-height: 1.7; color: var(--text-2); }
.links { display: flex; gap: 6px 20px; flex-wrap: wrap; font-size: 12px; }
.links a { color: var(--accent); }
.links a:hover { text-decoration: underline; }

@media (max-width: 760px) {
  .row { grid-template-columns: minmax(0, 1fr); }
  .fields { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .fields > .input, .fields > .pw { max-width: none; }
  .fields > .note, .fields > .help, .fields > .links { grid-column: 1; }
  .fields > .field-label:not(:first-child) { margin-top: 6px; }
}
</style>
