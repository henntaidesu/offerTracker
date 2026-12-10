<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import PasswordInput from '../components/PasswordInput.vue'
import CalendarSyncCard from '../components/CalendarSyncCard.vue'
import SlackCard from '../components/SlackCard.vue'
import SiteSyncButton from '../components/SiteSyncButton.vue'
import { scoreColor } from '../constants'
import { LOCALES, setLocale } from '../i18n'
import { setupState } from '../setup'
import { checkUpdate, lastCheck, loadSystem, runUpdate, setAutoUpdate, updateBusy, updateState } from '../systemUpdate'

const { t, te, locale } = useI18n()
const route = useRoute()

// The interface language switches at once (browser-local). The AI output language (settings.locale, first picked on
// SetupDialog) decides what every AI run writes, so each change is asked first.
async function changeAiLocale(l) {
  if (l.code === settings.value.locale) return
  const ok = await confirmDialog(t('settings.aiLanguageConfirm', { name: l.label }), {
    title: t('settings.aiLanguageConfirmTitle'),
    okText: t('settings.aiLanguageConfirmOk'),
  })
  if (ok && (await save({ locale: l.code }))) setupState.aiLocale = l.code
}

// 自动 AI 分析 / 自动背调: switches the backend looks at by itself (auto_ai.py)
const AUTO_SWITCHES = [
  { key: 'auto_analyze', label: 'settings.autoAnalyzeLabel' },
  { key: 'auto_research', label: 'settings.autoResearchLabel' },
]

// turning 自动分析 on starts at once with every company that has mail or messages the analysis has not read (old ones
// included), one AI call each: that is asked first
async function setAutoSwitch(s, on) {
  if (settings.value[s.key] === on) return
  if (s.key === 'auto_analyze' && on && !(await confirmDialog(t('settings.autoAnalyzeConfirm'), {
    title: t(s.label), okText: t('settings.autoOn'),
  }))) return
  save({ [s.key]: on })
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

// the model list comes from the chosen provider itself, so it follows whatever the account offers.
// It is only asked for once the provider is set up (key saved / logged in), unless 刷新列表 is pressed.
async function loadModels({ force = false } = {}) {
  if (!force && !providerReady(settings.value.ai_provider)) {
    models.value = []
    modelsError.value = ''
    return
  }
  try {
    models.value = (await api.aiModels()).models
    modelsError.value = ''
    // Qwen has no default model (it is whatever the user's server serves): the first one listed until another is picked
    if (settings.value.ai_provider === 'qwen' && !settings.value.qwen_model && models.value.length) {
      await save({ qwen_model: models.value[0] })
    }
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
  gmailHelpOpen.value = !gmailReady.value
  loadModels()
  loadTasks()
  refreshLater()
  openSystem()
  api.benchmarkResearchStatus().then(followBenchmark).catch(() => {})
  loadStyle()
})
onUnmounted(() => {
  alive = false
  clearTimeout(styleTimer)
  clearTimeout(poller)
  clearTimeout(loginTimer)
  clearTimeout(refreshTimer)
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
  // only a field that now shows what is saved goes back to "untouched": one typed into while the save was on its way
  // (the password, right after the account) keeps its text, and its own change event saves it
  const saved = settings.value.logins?.[site] ?? {}
  for (const field of ['email', 'password']) {
    const typed = loginInputs.value[site][field]
    if (typed != null && typed.trim() === (saved[field] ?? '')) loginInputs.value[site][field] = null
  }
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

// the scheduler runs with this page open too: every half minute the tasks (下次运行, how their last run went) and a
// pending Gmail sync error are read again, quietly
let refreshTimer
let alive = true // false once the page is left: a look under way then schedules no other
function refreshLater() {
  clearTimeout(refreshTimer)
  if (!alive) return
  refreshTimer = setTimeout(async () => {
    try {
      tasks.value = await api.syncTasks()
      // with Gmail sync on, an error that appeared (or went away) meanwhile is shown
      if (settings.value.gmail_sync) settings.value.gmail_sync_error = (await api.getSettings()).gmail_sync_error
    } catch {} // tried again next time
    refreshLater()
  }, 30000)
}

// the latest run of a scheduled site sync failed (skipped for want of a login, auto login failed …): why, under its select
function taskError(source) {
  const job = taskOf(source)?.job
  if (job?.state !== 'error') return null
  return job.code === 'sync.scheduled_needs_login' && hasLogin(source) ? null : job // the login has been saved since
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

// Qwen on the user's own server, a form of its own (nothing shared with DeepSeek's): the address, the key if the server
// wants one, and the DeepSeek Search API key it searches the web with; saved when a field is left
const QWEN_FIELDS = ['base_url', 'api_key', 'search_key']
const qwenInput = ref({ base_url: null, api_key: null, search_key: null }) // null = untouched (the saved value is shown)

function qwenField(field) {
  return qwenInput.value[field] ?? settings.value.ai.qwen[field] ?? ''
}

async function saveQwen() {
  const saved = settings.value.ai.qwen
  const next = Object.fromEntries(QWEN_FIELDS.map((f) => [f, qwenField(f).trim()]))
  const untouched = { base_url: null, api_key: null, search_key: null }
  if (QWEN_FIELDS.every((f) => next[f] === saved[f])) {
    qwenInput.value = untouched
    return
  }
  try {
    settings.value = { ...settings.value, ai: await api.aiQwen(next) }
    qwenInput.value = untouched
    toast(t('settings.saved'))
  } catch (e) {
    return toast(e.message, 'err')
  }
  aiTestResult.value = null
  if (settings.value.ai_provider === 'qwen') loadModels()
}

// ---- AI provider: DeepSeek (API key), ChatGPT (subscription login), Qwen (the user's own server) ----
const AI_PROVIDERS = [{ key: 'deepseek', label: 'DeepSeek' }, { key: 'chatgpt', label: 'ChatGPT' }, { key: 'qwen', label: 'Qwen' }]
const currentModel = computed(() => settings.value?.[`${settings.value.ai_provider}_model`] ?? '')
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
        return toast(backendText(ai[provider].error.code, { provider: 'ChatGPT', ...ai[provider].error.params }), 'err')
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
    toast(t('settings.aiLoggedOut'))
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

// gmailSyncError already says "syncing to Gmail failed": errors.gmail_sync_failed (which says it too) gives only its detail
function gmailSyncErrorText(err) {
  return err.code === 'errors.gmail_sync_failed' ? err.params?.error ?? '' : backendText(err.code, err.params)
}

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

// ---- 系统管理: version, 自动更新, and the update from git (state shared with App.vue's notice: systemUpdate.js) ----
const UPDATE_CHECKS = [0, 1440, 4320, 10080] // minutes between automatic checks (1, 3, 7 days), 0 = off; they only look,
// unless 自动更新 is on: then what they find is installed
const system = computed(() => updateState.system)

// 自动更新 → 自动安装: what the automatic check finds is installed at once (and the backend restarts); the page follows (systemUpdate.js)
// 写信习惯: how far the learning is; a run started here is followed until it is over, then the rules it wrote are shown
const styleState = ref(null)
let styleTimer
async function loadStyle() {
  clearTimeout(styleTimer)
  try {
    const was = styleState.value?.running
    styleState.value = await api.mailStyle()
    if (styleState.value.running) styleTimer = setTimeout(loadStyle, 2000)
    else if (was) {
      settings.value = await api.getSettings()
      if (!styleState.value.meta?.error) toast(t('settings.mailStyleDone'))
    }
  } catch {} // the status line stays as it was
}
async function learnStyle() {
  try {
    styleState.value = await api.learnMailStyle()
    loadStyle()
  } catch (e) {
    toast(e.message, 'err')
  }
}

// a text setting saved when the field is left (签名); a failed save puts back what is stored
async function saveText(key, input) {
  if (input.value === (settings.value[key] ?? '')) return
  if (!(await save({ [key]: input.value }))) input.value = settings.value[key] ?? ''
}

async function saveFromName(input) {
  const value = input.value.trim()
  if (value === (settings.value.mail_from_name ?? '')) return
  if (!(await save({ mail_from_name: value }))) input.value = settings.value.mail_from_name ?? ''
}

// 允许其他设备访问: the page server (frontend/accessGuard.js) answers other devices of the network only while it is on;
// the addresses they can use are this computer's network addresses with the port of this page
const access = ref(null)
const accessUrls = computed(() => (access.value?.addresses ?? []).map((ip) => `http://${ip}:${window.location.port || 80}`))
async function loadAccess() {
  try {
    access.value = await api.systemAccess()
  } catch {
    access.value = null
  }
}
async function saveAllowRemote(on) {
  if (settings.value.allow_remote === on) return
  if (on && !(await confirmDialog(t('settings.remoteConfirm'), {
    title: t('settings.remoteTitle'), okText: t('settings.autoOn'), danger: true,
  }))) return
  if (await save({ allow_remote: on })) loadAccess()
}

async function saveAutoUpdate(on) {
  if (await save({ auto_update: on })) setAutoUpdate(on)
}

// the sidebar notice links to #system: scroll the card into view once it is there
async function showSystemCard() {
  if (route.hash !== '#system') return
  await nextTick()
  document.getElementById('system')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
watch(() => route.hash, showSystemCard)

async function openSystem() {
  loadAccess()
  await loadSystem()
  showSystemCard()
  // the page only shows what the last check found (automatic or 检查更新): opening it does not fetch anything
}
</script>

<template>
  <div class="page">
    <div class="stack">
      <div class="card">
        <div class="card-head"><h2>{{ $t('settings.generalTitle') }}</h2></div>
        <div class="card-body rows">
          <div class="row">
            <div class="label">{{ $t('settings.languageTitle') }}</div>
            <div class="seg">
              <button v-for="l in LOCALES" :key="l.code" type="button" :class="{ on: locale === l.code }"
                :aria-pressed="locale === l.code" @click="setLocale(l.code)">{{ l.label }}</button>
            </div>
          </div>

          <div v-if="settings?.locale" class="row">
            <div class="label">{{ $t('settings.aiLanguageTitle') }}</div>
            <div class="seg">
              <button v-for="l in LOCALES" :key="l.code" type="button" :class="{ on: settings.locale === l.code }"
                :aria-pressed="settings.locale === l.code" @click="changeAiLocale(l)">{{ l.label }}</button>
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
                  <SiteSyncButton :source="site.key" :label="site.label" @finished="loadTasks" />
                  <span v-if="taskOf(site.key)" class="sync-next">
                    {{ $t('settings.taskNext', { time: clock(taskOf(site.key).next_run_at) }) }}
                  </span>
                </div>
                <p v-if="taskOf(site.key) && !hasLogin(site.key)" class="note">{{ $t('settings.taskNoLogin', { site: site.label }) }}</p>
                <p v-else-if="taskError(site.key)" class="note err">
                  {{ $t('settings.taskLastError', { time: clock(taskError(site.key).finished_at), error: backendText(taskError(site.key).code, taskError(site.key).params) }) }}
                </p>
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

                <!-- the name sent mail shows with the address ("山田 太郎 <…@gmail.com>"), as Gmail sends the account name -->
                <label class="field-label" for="mail-from-name">{{ $t('settings.mailFromName') }}</label>
                <input id="mail-from-name" :value="settings.mail_from_name" class="input" autocomplete="off"
                  @change="saveFromName($event.target)" @keyup.enter="$event.target.blur()" />

                <!-- 签名, 撤销发送 and the sync with Gmail: how mail written here behaves, as in Gmail's own settings -->
                <label class="field-label" for="mail-signature">{{ $t('settings.mailSignature') }}</label>
                <textarea id="mail-signature" :value="settings.mail_signature" class="textarea" rows="4"
                  @change="saveText('mail_signature', $event.target)" />
                <label class="field-label" for="undo-seconds">{{ $t('settings.undoSend') }}</label>
                <select id="undo-seconds" class="input" :value="settings.undo_seconds" @change="save({ undo_seconds: Number($event.target.value) })">
                  <option v-for="n in [0, 5, 10, 20, 30]" :key="n" :value="n">{{ n ? $t('settings.undoSeconds', { n }) : $t('settings.taskOff') }}</option>
                </select>
                <span class="field-label">{{ $t('settings.gmailSync') }}</span>
                <div class="seg">
                  <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: settings.gmail_sync === on }"
                    :aria-pressed="settings.gmail_sync === on"
                    @click="settings.gmail_sync !== on && save({ gmail_sync: on })">{{ $t(on ? 'settings.autoOn' : 'settings.taskOff') }}</button>
                </div>
                <span class="field-label">{{ $t('settings.gmailLabels') }}</span>
                <div class="seg">
                  <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: settings.gmail_labels === on }"
                    :aria-pressed="settings.gmail_labels === on" :disabled="!settings.gmail_sync"
                    @click="settings.gmail_labels !== on && save({ gmail_labels: on })">{{ $t(on ? 'settings.autoOn' : 'settings.taskOff') }}</button>
                </div>
                <p v-if="settings.gmail_sync && settings.gmail_sync_error" class="note err">
                  {{ $t('settings.gmailSyncError', { time: clock(settings.gmail_sync_error.at), error: gmailSyncErrorText(settings.gmail_sync_error) }) }}
                </p>

                <!-- 写信习惯: what the AI learned of how the user writes (from their changes to AI replies and their own sent mails) -->
                <label class="field-label" for="mail-style">{{ $t('settings.mailStyle') }}</label>
                <textarea id="mail-style" :value="settings.mail_style" class="textarea" rows="7"
                  @change="saveText('mail_style', $event.target)" />
                <span class="field-label">{{ $t('settings.mailStyleAuto') }}</span>
                <div class="style-ctl">
                  <div class="seg">
                    <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: settings.mail_style_auto === on }"
                      :aria-pressed="settings.mail_style_auto === on"
                      @click="settings.mail_style_auto !== on && save({ mail_style_auto: on })">{{ $t(on ? 'settings.autoOn' : 'settings.taskOff') }}</button>
                  </div>
                  <button type="button" class="btn sm" :disabled="styleState?.running" @click="learnStyle">
                    {{ styleState?.running ? $t('settings.mailStyleLearning') : $t('settings.mailStyleLearn') }}
                  </button>
                </div>
                <p v-if="styleState?.meta?.error" class="note err">
                  {{ $t('settings.mailStyleFailed', { error: backendText(styleState.meta.error.code, styleState.meta.error.params) }) }}
                </p>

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

        <!-- 日程 <-> Google / iCloud calendar -->
        <CalendarSyncCard>
          <!-- its scheduled sync: the same select as the sites' (task source calendar_google / calendar_icloud) -->
          <template #schedule="{ provider }">
            <label class="field-label" :for="`sync-calendar_${provider}`">{{ $t('settings.taskTitle') }}</label>
            <div class="sync">
              <select :id="`sync-calendar_${provider}`" class="input" :value="scheduleValue(`calendar_${provider}`)"
                @change="setSchedule(`calendar_${provider}`, $event.target)">
                <option value="">{{ $t('settings.taskOff') }}</option>
                <option v-if="extraSchedule(`calendar_${provider}`)" :value="extraSchedule(`calendar_${provider}`).value">
                  {{ extraSchedule(`calendar_${provider}`).label }}
                </option>
                <option v-for="m in INTERVALS" :key="m" :value="String(m)">{{ $t('settings.taskEvery', { interval: intervalText(m) }) }}</option>
              </select>
              <span v-if="taskOf(`calendar_${provider}`)" class="sync-next">
                {{ $t('settings.taskNext', { time: clock(taskOf(`calendar_${provider}`).next_run_at) }) }}
              </span>
            </div>
          </template>
        </CalendarSyncCard>

        <!-- Slack 通知: new mail / messages / 日程 and reminders posted to a channel -->
        <SlackCard />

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
                    {{ $t('settings.aiTestResults', { n: aiTestResult.search.count, query: aiTestResult.query }, aiTestResult.search.count) }}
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
                  <button type="button" class="btn ghost" @click="loadModels({ force: true })">{{ $t('settings.refreshModels') }}</button>
                </div>
                <p v-if="modelsError" class="note err">{{ modelsError }}</p>
              </div>
            </div>
            <div v-for="s in AUTO_SWITCHES" :key="s.key" class="row">
              <div class="label">{{ $t(s.label) }}</div>
              <div class="seg">
                <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: settings[s.key] === on }"
                  :aria-pressed="settings[s.key] === on"
                  @click="setAutoSwitch(s, on)">{{ $t(on ? 'settings.autoOn' : 'settings.taskOff') }}</button>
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

            <div v-if="settings.ai_provider === 'qwen'" class="row site">
              <div class="label">Qwen</div>
              <div class="fields">
                <label class="field-label" for="qwen-url">{{ $t('settings.qwenUrl') }}</label>
                <input id="qwen-url" :value="qwenField('base_url')" class="input" autocomplete="off" spellcheck="false"
                  placeholder="http://127.0.0.1:11434/v1"
                  @input="qwenInput.base_url = $event.target.value" @change="saveQwen" @keyup.enter="$event.target.blur()" />
                <label class="field-label" for="qwen-key">{{ $t('settings.qwenKey') }}</label>
                <PasswordInput id="qwen-key" :model-value="qwenField('api_key')" :placeholder="$t('settings.qwenKeyPlaceholder')"
                  @update:model-value="qwenInput.api_key = $event" @change="saveQwen" />
                <label class="field-label" for="qwen-search-key">{{ $t('settings.qwenSearchKey') }}</label>
                <PasswordInput id="qwen-search-key" :model-value="qwenField('search_key')" placeholder="sk-..."
                  @update:model-value="qwenInput.search_key = $event" @change="saveQwen" />
                <p :class="['note', { err: !settings.ai.qwen.search_key }]">{{ $t('settings.qwenSearchHelp') }}</p>
              </div>
            </div>

          </div>
        </div>

        <!-- 系统管理: version, and the update from git (git pull + changed deps, then the backend restarts) -->
        <div v-if="system" id="system" class="card">
          <div class="card-head"><h2>{{ $t('settings.systemTitle') }}</h2></div>
          <div class="card-body rows">
            <div class="row">
              <div class="label">{{ $t('settings.systemVersion') }}</div>
              <div class="ctl">
                <template v-if="system.current">
                  <span class="version"><code>{{ system.branch }} · {{ system.current.short }}</code> · {{ clock(system.current.date) }}</span>
                </template>
                <p v-else class="note err">{{ $t(`settings.systemReason_${system.reason}`) }}</p>
              </div>
            </div>
            <div v-if="system.supported" class="row">
              <div class="label">{{ $t('settings.systemUpdate') }}</div>
              <div class="ctl">
                <div class="inline">
                  <button type="button" class="btn" :disabled="updateBusy" @click="checkUpdate()">
                    {{ updateState.checking ? $t('settings.systemChecking') : $t('settings.systemCheck') }}
                  </button>
                  <button type="button" class="btn primary" :disabled="updateBusy || (lastCheck && !lastCheck.error && !lastCheck.behind)"
                    @click="runUpdate">
                    {{ updateState.updating ? $t('settings.systemUpdating') : $t('settings.systemUpdateBtn') }}
                  </button>
                </div>
                <p v-if="updateState.restarting" class="note">{{ $t('settings.systemRestarting') }}</p>
                <template v-else-if="lastCheck">
                  <p v-if="lastCheck.error" class="note err">
                    {{ $t('settings.systemCheckFailed', { time: clock(lastCheck.checked_at), error: backendText(lastCheck.error.code, lastCheck.error.params) }) }}
                  </p>
                  <p v-else-if="!lastCheck.behind" class="note">{{ $t('settings.systemUpToDate') }} · {{ $t('settings.systemCheckedAt', { time: clock(lastCheck.checked_at) }) }}</p>
                  <template v-else>
                    <p class="note">{{ $t('settings.systemBehind', { n: lastCheck.behind }, lastCheck.behind) }}</p>
                    <ul class="commits">
                      <li v-for="c in lastCheck.commits" :key="c.short">
                        <code>{{ c.short }}</code> {{ c.subject }} <span class="when">{{ clock(c.date) }}</span>
                      </li>
                    </ul>
                  </template>
                  <p v-if="lastCheck.ahead" class="note err">{{ $t('settings.systemAhead', { n: lastCheck.ahead }) }}</p>
                  <p v-if="lastCheck.dirty?.length" class="note err">{{ $t('settings.systemDirty', { files: lastCheck.dirty.join(', ') }) }}</p>
                </template>
                <p v-else-if="!updateState.checking" class="note">{{ $t('settings.systemNotChecked') }}</p>
                <p v-if="!system.supervised" class="note">{{ $t('settings.systemNotSupervised') }}</p>
              </div>
            </div>
            <!-- 自动更新: how often to check (or off), and whether what is found is only told or installed at once -->
            <div v-if="system.supported" class="row">
              <div class="label">{{ $t('settings.systemAutoUpdate') }}</div>
              <div class="ctl">
                <div class="inline">
                  <select class="input auto-check" :value="settings.update_check"
                    @change="save({ update_check: Number($event.target.value) })">
                    <option v-for="m in UPDATE_CHECKS" :key="m" :value="m">
                      {{ m ? $t('settings.taskEvery', { interval: $t('settings.taskDays', { n: m / 1440 }) }) : $t('settings.taskOff') }}
                    </option>
                  </select>
                  <div v-if="settings.update_check" class="seg">
                    <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: settings.auto_update === on }"
                      :aria-pressed="settings.auto_update === on"
                      @click="settings.auto_update !== on && saveAutoUpdate(on)">
                      {{ $t(on ? 'settings.systemAutoInstall' : 'settings.systemAutoNotify') }}
                    </button>
                  </div>
                </div>
                <p v-if="settings.update_check" class="note">
                  {{ $t(settings.auto_update ? 'settings.systemAutoUpdateNote' : 'settings.systemAutoNotifyNote') }}
                </p>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.remoteTitle') }}</div>
              <div class="ctl">
                <div class="seg">
                  <button v-for="on in [false, true]" :key="String(on)" type="button" :class="{ on: !!settings.allow_remote === on }"
                    :aria-pressed="!!settings.allow_remote === on"
                    @click="saveAllowRemote(on)">{{ $t(on ? 'settings.autoOn' : 'settings.taskOff') }}</button>
                </div>
                <p v-if="!settings.allow_remote" class="note">{{ $t('settings.remoteOffNote') }}</p>
                <template v-else>
                  <p v-if="accessUrls.length" class="note">
                    {{ $t('settings.remoteUrls') }} <code v-for="u in accessUrls" :key="u" class="url">{{ u }}</code>
                  </p>
                </template>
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
.fields > .input, .fields > .pw, .fields > .textarea { max-width: 380px; }
.fields > .seg { justify-self: start; }
.style-ctl { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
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

.version { font-size: 13px; }
.auto-check { max-width: 200px; }
.version code, .commits code { font-size: 12px; }
.url { margin-left: 6px; font-size: 12px; user-select: all; }
.commits { margin: 6px 0 0; padding-left: 18px; font-size: 12px; line-height: 1.7; color: var(--text); max-height: 200px; overflow: auto; }
.commits .when { color: var(--text-2); }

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
