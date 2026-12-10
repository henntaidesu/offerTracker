<script setup>
// Settings page: connect Google Calendar (OAuth client of the user's own) and iCloud (CalDAV, app-specific password),
// pick (or create) the calendar to sync 日程 with, sync now, 实时同步 on / off.
import { onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import PasswordInput from './PasswordInput.vue'
import { formatDateTime } from '../constants'

const { t, te, locale } = useI18n()

const PROVIDERS = [
  { key: 'google', name: 'calendarSync.google' },
  { key: 'icloud', name: 'calendarSync.icloud' },
]
const GOOGLE_LINKS = [
  { url: 'https://console.cloud.google.com/apis/credentials', msg: 'calendarSync.googleLinkConsole' },
  { url: 'https://console.cloud.google.com/apis/library/calendar-json.googleapis.com', msg: 'calendarSync.googleLinkApi' },
]
const APPLE_LINK = 'https://account.apple.com/account/manage'

const status = ref(null) // {google, icloud} as GET /calendar returns it
const calendars = ref({ google: [], icloud: [] })
const form = ref({ client_id: '', client_secret: '', apple_id: '', password: '' })
const busy = ref({ google: false, icloud: false }) // connecting
const newName = ref({ google: null, icloud: null }) // the name of a calendar being created; null = not creating
const creating = ref({ google: false, icloud: false })
const waitingGoogle = ref(false)
let timer = null
let waitUntil = 0

function apply(next) {
  status.value = next
  if (!form.value.client_id) form.value.client_id = next.google.client_id || ''
  if (!form.value.client_secret) form.value.client_secret = next.google.client_secret || ''
  if (!form.value.apple_id) form.value.apple_id = next.icloud.apple_id || ''
}

async function load() {
  try {
    apply(await api.calendarStatus())
  } catch (e) {
    toast(e.message, 'err')
    return
  }
  for (const p of PROVIDERS) if (status.value[p.key].connected) loadCalendars(p.key)
  follow()
}

async function loadCalendars(provider) {
  try {
    calendars.value[provider] = await api.listCalendars(provider)
  } catch (e) {
    calendars.value[provider] = []
    toast(e.message, 'err')
  }
}

// polls while a sync runs or the Google consent page is open; toasts how a sync ended
function follow() {
  clearTimeout(timer)
  const running = PROVIDERS.some((p) => status.value?.[p.key].job.state === 'running')
  if (!running && !waitingGoogle.value) return
  timer = setTimeout(async () => {
    const before = status.value
    try {
      apply(await api.calendarStatus())
    } catch {
      return follow()
    }
    for (const p of PROVIDERS) {
      const job = status.value[p.key].job
      if (before[p.key].job.state === 'running' && job.state !== 'running') toast(jobText(job), job.state === 'error' ? 'err' : 'ok')
    }
    if (waitingGoogle.value && status.value.google.connected) {
      waitingGoogle.value = false
      toast(t('calendarSync.connected'))
      loadCalendars('google')
    } else if (waitingGoogle.value && Date.now() > waitUntil) {
      waitingGoogle.value = false
    }
    follow()
  }, waitingGoogle.value ? 2000 : 1500)
}

onMounted(load)
onUnmounted(() => clearTimeout(timer))

function jobText(job) {
  if (!job?.code) return ''
  const key = `backend.${job.code}`
  return te(key) ? t(key, job.params ?? {}) : job.code
}

function clock(iso) {
  return iso ? new Date(iso).toLocaleString(locale.value, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
}

async function connectGoogle() {
  // the window is opened in the click itself, so the browser does not block it; it is sent to Google once the URL is known
  const win = window.open('', '_blank')
  if (!win) return toast(t('calendarSync.popupBlocked'), 'err')
  busy.value.google = true
  try {
    apply(await api.saveGoogleClient({ client_id: form.value.client_id.trim(), client_secret: form.value.client_secret.trim() }))
    win.location.href = (await api.googleAuthUrl()).url
    waitingGoogle.value = true
    waitUntil = Date.now() + 5 * 60 * 1000
    follow()
  } catch (e) {
    win.close()
    toast(e.message, 'err')
  } finally {
    busy.value.google = false
  }
}

async function connectICloud() {
  busy.value.icloud = true
  try {
    const next = await api.connectICloud({ apple_id: form.value.apple_id.trim(), password: form.value.password.trim() })
    status.value = { ...status.value, icloud: next }
    form.value.password = ''
    toast(t('calendarSync.connected'))
    loadCalendars('icloud')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    busy.value.icloud = false
  }
}

async function pickCalendar(provider, id) {
  const cal = calendars.value[provider].find((c) => c.id === id)
  if (!cal) return
  // "the old calendar keeps its events" only means something when the old one had been synced with
  const before = status.value[provider]
  const switched = !!(before.calendar_id && before.last_synced_at)
  try {
    status.value = { ...status.value, [provider]: await api.setCalendarTarget(provider, { calendar_id: cal.id, name: cal.name }) }
    toast(t(switched ? 'calendarSync.calendarChanged' : 'calendarSync.calendarSet'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function createCalendar(provider) {
  const name = (newName.value[provider] || '').trim()
  if (!name) return
  creating.value[provider] = true
  try {
    status.value = { ...status.value, [provider]: await api.createCalendar(provider, { name }) }
    newName.value[provider] = null
    toast(t('calendarSync.calendarCreated', { name }))
    loadCalendars(provider)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    creating.value[provider] = false
  }
}

async function setAutoSync(provider, enabled) {
  try {
    status.value = { ...status.value, [provider]: await api.setCalendarAutoSync(provider, enabled) }
    toast(t(enabled ? 'calendarSync.autoOn' : 'calendarSync.autoOff'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function syncNow(provider) {
  try {
    status.value = { ...status.value, [provider]: await api.syncCalendar(provider) }
    const job = status.value[provider].job
    if (job.state === 'error') toast(jobText(job), 'err')
    follow()
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function disconnect(p) {
  if (!(await confirmDialog(t('calendarSync.disconnectConfirm', { name: t(p.name) }), { danger: true, okText: t('calendarSync.disconnect') }))) return
  try {
    status.value = { ...status.value, [p.key]: await api.disconnectCalendar(p.key) }
    calendars.value[p.key] = []
    toast(t('calendarSync.disconnected'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// the target calendar may not be in the list (not loaded yet, or no longer writable): it still gets an entry
function calendarOptions(provider) {
  const s = status.value[provider]
  const list = calendars.value[provider]
  if (!s.calendar_id || list.some((c) => c.id === s.calendar_id)) return list
  return [{ id: s.calendar_id, name: s.calendar_name || s.calendar_id }, ...list]
}
</script>

<template>
  <div class="card">
    <div class="card-head"><h2>{{ $t('calendarSync.title') }}</h2></div>
    <div class="card-body rows">
      <template v-if="status">
        <div v-for="p in PROVIDERS" :key="p.key" class="row site">
          <div class="label">{{ $t(p.name) }}</div>

          <!-- connected: target calendar, sync now, scheduled sync -->
          <div v-if="status[p.key].connected" class="fields">
            <span class="field-label">{{ $t('calendarSync.account') }}</span>
            <div class="sync">
              <span class="account">{{ status[p.key].account || status[p.key].apple_id }}</span>
              <button type="button" class="btn sm ghost" @click="disconnect(p)">{{ $t('calendarSync.disconnect') }}</button>
            </div>

            <label class="field-label" :for="`cal-${p.key}`">{{ $t('calendarSync.calendar') }}</label>
            <form v-if="newName[p.key] !== null" class="sync" @submit.prevent="createCalendar(p.key)">
              <input :id="`cal-${p.key}`" v-model="newName[p.key]" class="input" maxlength="100" autocomplete="off"
                :placeholder="$t('calendarSync.newCalendarName')" @keydown.esc="newName[p.key] = null" />
              <button class="btn sm primary" :disabled="!newName[p.key].trim() || creating[p.key]">
                {{ creating[p.key] ? $t('calendarSync.creating') : $t('calendarSync.create') }}
              </button>
              <button type="button" class="btn sm ghost" @click="newName[p.key] = null">{{ $t('common.cancel') }}</button>
            </form>
            <div v-else class="sync">
              <select :id="`cal-${p.key}`" class="input" :value="status[p.key].calendar_id" @change="pickCalendar(p.key, $event.target.value)">
                <option v-if="!status[p.key].calendar_id" value="" disabled>{{ $t('calendarSync.pickCalendar') }}</option>
                <option v-for="c in calendarOptions(p.key)" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select>
              <button type="button" class="btn sm ghost" @click="newName[p.key] = $t('calendarSync.newCalendarDefault')">
                + {{ $t('calendarSync.newCalendar') }}
              </button>
            </div>

            <span class="field-label">{{ $t('calendarSync.syncNow') }}</span>
            <div class="sync">
              <button type="button" class="btn sm" :disabled="status[p.key].job.state === 'running' || !status[p.key].calendar_id"
                @click="syncNow(p.key)">
                {{ status[p.key].job.state === 'running' ? $t('calendarSync.syncing') : $t('calendarSync.syncNow') }}
              </button>
              <span class="sync-next">
                {{ status[p.key].last_synced_at ? $t('calendarSync.lastSynced', { time: clock(status[p.key].last_synced_at) }) : $t('calendarSync.neverSynced') }}
              </span>
            </div>
            <p v-if="status[p.key].job.code && status[p.key].job.state !== 'running'" class="note"
              :class="{ err: status[p.key].job.state === 'error' }">{{ jobText(status[p.key].job) }}</p>
            <!-- schedules a sync deleted because their event was deleted in the calendar; opened when the latest sync did -->
            <details v-if="status[p.key].recent_deleted?.length" class="help deleted" :open="status[p.key].job.params?.pulled_deleted > 0">
              <summary>{{ $t('calendarSync.deletedTitle', { n: status[p.key].recent_deleted.length }) }}</summary>
              <p>{{ $t('calendarSync.deletedHelp') }}</p>
              <ul>
                <li v-for="(d, i) in status[p.key].recent_deleted" :key="i">
                  <span class="num">{{ formatDateTime(d.start_at) }}</span> {{ d.company ? `${d.company} · ` : '' }}{{ d.title }}
                  <span class="sync-next">{{ $t('calendarSync.deletedAt', { time: clock(d.deleted_at) }) }}</span>
                </li>
              </ul>
            </details>

            <label class="field-label" :for="`auto-${p.key}`">{{ $t('calendarSync.auto') }}</label>
            <select :id="`auto-${p.key}`" class="input auto" :value="status[p.key].auto_sync ? 'on' : 'off'"
              @change="setAutoSync(p.key, $event.target.value === 'on')">
              <option value="on">{{ $t('calendarSync.on') }}</option>
              <option value="off">{{ $t('calendarSync.off') }}</option>
            </select>

            <!-- scheduled sync: the settings page puts its task select here (a label and a control, like the rows above) -->
            <slot name="schedule" :provider="p.key" />
          </div>

          <!-- Google, not connected: the user's own OAuth client -->
          <div v-else-if="p.key === 'google'" class="fields">
            <label class="field-label" for="cal-google-client">{{ $t('calendarSync.clientId') }}</label>
            <input id="cal-google-client" v-model="form.client_id" class="input" autocomplete="off" spellcheck="false"
              placeholder="xxxx.apps.googleusercontent.com" />
            <label class="field-label" for="cal-google-secret">{{ $t('calendarSync.clientSecret') }}</label>
            <PasswordInput id="cal-google-secret" v-model="form.client_secret" />
            <span />
            <div class="sync">
              <button type="button" class="btn sm primary" :disabled="!form.client_id.trim() || busy.google" @click="connectGoogle">
                {{ $t('calendarSync.connectGoogle') }}
              </button>
              <span v-if="waitingGoogle" class="sync-next">{{ $t('calendarSync.waitingGoogle') }}</span>
            </div>
            <details class="help">
              <summary>{{ $t('calendarSync.googleHowTo') }}</summary>
              <p>{{ $t('calendarSync.googleHelp') }}</p>
              <div class="links">
                <a v-for="l in GOOGLE_LINKS" :key="l.url" :href="l.url" target="_blank" rel="noopener noreferrer">{{ $t(l.msg) }} ↗</a>
              </div>
            </details>
          </div>

          <!-- iCloud, not connected: Apple ID + app-specific password -->
          <form v-else class="fields" @submit.prevent="connectICloud">
            <label class="field-label" for="cal-icloud-id">{{ $t('calendarSync.appleId') }}</label>
            <input id="cal-icloud-id" v-model="form.apple_id" type="email" class="input" autocomplete="off" />
            <label class="field-label" for="cal-icloud-pw">{{ $t('calendarSync.appPassword') }}</label>
            <PasswordInput id="cal-icloud-pw" v-model="form.password" placeholder="xxxx-xxxx-xxxx-xxxx" />
            <span />
            <div class="sync">
              <button class="btn sm primary" :disabled="!form.apple_id.trim() || !form.password.trim() || busy.icloud">
                {{ busy.icloud ? $t('calendarSync.connecting') : $t('calendarSync.connectICloud') }}
              </button>
            </div>
            <details class="help">
              <summary>{{ $t('calendarSync.icloudHowTo') }}</summary>
              <p>{{ $t('calendarSync.icloudHelp') }}</p>
              <div class="links">
                <a :href="APPLE_LINK" target="_blank" rel="noopener noreferrer">{{ $t('calendarSync.icloudLink') }} ↗</a>
              </div>
            </details>
          </form>
        </div>
      </template>
      <div v-else class="empty">{{ $t('common.loading') }}</div>
    </div>
  </div>
</template>

<style scoped>
/* same layout as the login rows of the settings page */
.card { margin-bottom: 12px; }
.card-head { padding-top: 12px; }
.card-body.rows { padding: 2px 16px; }
.row { display: grid; grid-template-columns: 180px minmax(0, 1fr); gap: 6px 16px; padding: 10px 0; align-items: start; }
.row + .row { border-top: 1px solid var(--border); }
.label { font-size: 13px; color: var(--text-2); line-height: 1.4; padding-top: 7px; }
.fields { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 8px 12px; align-items: center; }
.field-label { font-size: 13px; color: var(--text-2); line-height: 1.3; }
.fields > .input, .fields > .pw { max-width: 380px; height: 32px; }
.fields > .note, .fields > .help { grid-column: 2; margin: 0; }
.note { font-size: 12px; color: var(--text-2); line-height: 1.5; }
.err { color: var(--danger, #c0392b); }
.sync { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; }
.sync > .input { flex: 1 1 200px; max-width: 380px; height: 32px; }
.fields > .input.auto { width: 120px; }
.sync-next { font-size: 12px; color: var(--text-2); }
.account { font-size: 13px; }
.help summary { cursor: pointer; font-size: 13px; color: var(--text-2); }
.help summary:hover { color: var(--text); }
.help p { margin: 8px 0 6px; font-size: 12px; line-height: 1.7; color: var(--text-2); }
.deleted ul { margin: 0 0 6px; padding-left: 18px; font-size: 12px; line-height: 1.7; }
.links { display: flex; gap: 6px 20px; flex-wrap: wrap; font-size: 12px; }
.links a { color: var(--accent); }
.links a:hover { text-decoration: underline; }

@media (max-width: 760px) {
  .row { grid-template-columns: minmax(0, 1fr); }
  .fields { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .fields > .input, .fields > .pw { max-width: none; }
  .fields > .note, .fields > .help { grid-column: 1; }
}
</style>
