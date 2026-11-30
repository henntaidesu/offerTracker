<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { scoreColor } from '../constants'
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
  gmailHelpOpen.value = !gmailReady.value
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

// the saved key is shown masked inside the empty input, like a saved password
const keyPlaceholder = computed(() => {
  const s = settings.value
  if (!s?.deepseek_key) return 'sk-...'
  return s.deepseek_key_from_env ? `${s.deepseek_key} ${t('settings.keyFromEnv')}` : t('settings.keySaved', { key: s.deepseek_key })
})

// site logins used by sync to fill the login form; the password is never sent back, only whether one is stored
const LOGIN_SITES = [{ key: 'offerbox', label: 'OfferBox' }, { key: 'techoffer', label: 'TechOffer' }]
const loginInputs = ref({
  offerbox: { email: null, password: '' }, techoffer: { email: null, password: '' }, gmail: { email: null, password: '' },
})

function loginEmail(site) {
  return loginInputs.value[site].email ?? settings.value.logins?.[site]?.email ?? ''
}

// saved as soon as a field is left (change event); an empty password field keeps the stored one
async function saveLogin(site, clear = false) {
  const input = loginInputs.value[site]
  const stored = settings.value.logins?.[site]?.email ?? ''
  let login
  if (clear) login = { email: '', password: '' }
  else if (input.password) login = { email: loginEmail(site).trim(), password: input.password }
  else if (input.email != null && input.email.trim() !== stored) login = { email: input.email.trim() }
  else return
  if (await save({ logins: { [site]: login } })) loginInputs.value[site] = { email: null, password: '' }
}

async function saveKey(key) {
  if (await save({ deepseek_api_key: key })) keyInput.value = ''
}

// Gmail: the login above is saved with the same saveLogin; this is a test of what is saved
const GMAIL_LINKS = [
  { url: 'https://myaccount.google.com/security', msg: 'settings.gmailLinkSecurity' },
  { url: 'https://myaccount.google.com/apppasswords', msg: 'settings.gmailLinkAppPasswords' },
]
const gmailReady = computed(() => !!(settings.value?.logins?.gmail?.email && settings.value.logins.gmail.has_password))
const testingGmail = ref(false)

// the app password field: null = untouched (the saved one is shown), otherwise what was typed. Saved when the field
// is left; emptying it removes the saved password
const gmailPassword = ref(null)
async function saveGmailPassword() {
  if (gmailPassword.value == null) return
  const value = gmailPassword.value.trim()
  if (value === (settings.value.logins?.gmail?.password ?? '')) {
    gmailPassword.value = null
    return
  }
  if (await save({ logins: { gmail: { password: value } } })) gmailPassword.value = null
}
const gmailHelpOpen = ref(false) // the how-to is open only until Gmail is set up

async function testGmail() {
  testingGmail.value = true
  try {
    await api.testMail()
    toast(t('settings.gmailTestOk'))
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
                :aria-pressed="locale === l.code" @click="setLocale(l.code)">{{ l.label }}</button>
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
                  <input v-model="benchmarkInput" class="input" autocomplete="off" />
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
            <div v-for="site in LOGIN_SITES" :key="site.key" class="row">
              <div class="label">{{ site.label }}</div>
              <div class="creds">
                <input :value="loginEmail(site.key)" @input="loginInputs[site.key].email = $event.target.value"
                  @change="saveLogin(site.key)" @keyup.enter="$event.target.blur()"
                  type="email" class="input" :placeholder="$t('settings.loginEmail')" autocomplete="off" />
                <input v-model="loginInputs[site.key].password" type="password" class="input" autocomplete="new-password"
                  @change="saveLogin(site.key)" @keyup.enter="$event.target.blur()"
                  :placeholder="settings.logins?.[site.key]?.has_password ? $t('settings.loginPasswordSaved') : $t('settings.loginPassword')" />
                <button v-if="settings.logins?.[site.key]?.email || settings.logins?.[site.key]?.has_password" type="button"
                  class="btn ghost" @click="saveLogin(site.key, true)">{{ $t('settings.clearKey') }}</button>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('settings.gmailTitle') }}</h2></div>
          <div class="card-body rows">
            <div class="row full">
              <details class="help" :open="gmailHelpOpen" @toggle="gmailHelpOpen = $event.target.open">
                <summary>{{ $t('settings.gmailHowTo') }}</summary>
                <p>{{ $t('settings.gmailHelp') }}</p>
                <div class="links">
                  <a v-for="l in GMAIL_LINKS" :key="l.url" :href="l.url" target="_blank" rel="noopener noreferrer">{{ $t(l.msg) }} ↗</a>
                </div>
              </details>
            </div>
            <div class="row">
              <div class="label">Gmail</div>
              <div class="creds">
                <input :value="loginEmail('gmail')" @input="loginInputs.gmail.email = $event.target.value"
                  @change="saveLogin('gmail')" @keyup.enter="$event.target.blur()"
                  type="email" class="input" :placeholder="$t('settings.gmailAddress')" autocomplete="off" />
                <!-- the app password is shown as it is saved (plain text); an empty field shows nothing -->
                <input :value="gmailPassword ?? settings.logins?.gmail?.password ?? ''" @input="gmailPassword = $event.target.value"
                  @change="saveGmailPassword" @keyup.enter="$event.target.blur()"
                  type="text" class="input" autocomplete="off" spellcheck="false" :placeholder="$t('settings.gmailPassword')" />
                <button v-if="settings.logins?.gmail?.email || settings.logins?.gmail?.has_password" type="button"
                  class="btn ghost" @click="saveLogin('gmail', true); gmailPassword = null">{{ $t('settings.clearKey') }}</button>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.gmailTest') }}</div>
              <div class="inline">
                <button type="button" class="btn" :disabled="!gmailReady || testingGmail" @click="testGmail">
                  {{ testingGmail ? $t('settings.gmailTesting') : $t('settings.gmailTest') }}
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>DeepSeek</h2></div>
          <div class="card-body rows">
            <div class="row">
              <div class="label">{{ $t('settings.keyLabel') }}</div>
              <div class="inline">
                <input v-model="keyInput" type="password" class="input" :placeholder="keyPlaceholder" autocomplete="new-password"
                  @change="keyInput.trim() && saveKey(keyInput)" @keyup.enter="$event.target.blur()" />
                <button v-if="settings.deepseek_key && !settings.deepseek_key_from_env" type="button" class="btn ghost"
                  @click="saveKey('')">{{ $t('settings.clearKey') }}</button>
              </div>
            </div>
            <div class="row">
              <div class="label">{{ $t('settings.modelLabel') }}</div>
              <div class="ctl">
                <div class="inline">
                  <select class="input" :value="settings.deepseek_model" @change="save({ deepseek_model: $event.target.value })">
                    <option v-if="!models.includes(settings.deepseek_model)" :value="settings.deepseek_model">
                      {{ settings.deepseek_model }}
                    </option>
                    <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
                  </select>
                  <button type="button" class="btn ghost" @click="loadModels">{{ $t('settings.refreshModels') }}</button>
                </div>
                <p v-if="modelsError" class="note err">{{ modelsError }}</p>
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
.creds { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 64px; gap: 8px; align-items: center; }
.creds .btn { width: 100%; padding: 0 4px; }

.note { margin: 6px 0 0; font-size: 12px; color: var(--text-2); line-height: 1.5; }
.err { color: var(--danger, #c0392b); }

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
  .creds { grid-template-columns: minmax(0, 1fr); }
  .creds .btn { width: auto; justify-self: start; padding: 0 10px; }
}
</style>
