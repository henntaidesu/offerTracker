<script setup>
// Settings page: Slack 通知 — an Incoming Webhook of the user's own Slack app; new mail, new site messages, new 日程 and
// reminders are posted to its channel by the backend (backend/app/slack.py), also while this page is closed.
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import PasswordInput from './PasswordInput.vue'

const { t, locale } = useI18n()

const KINDS = [
  { key: 'mail', msg: 'slack.kindMail' },
  { key: 'messages', msg: 'slack.kindMessages' },
  { key: 'schedules', msg: 'slack.kindSchedules' },
  { key: 'remind', msg: 'slack.kindRemind' },
]
const SLACK_APPS = 'https://api.slack.com/apps'

const status = ref(null) // GET /slack
const webhook = ref('')
const busy = ref(false)

onMounted(async () => {
  try {
    status.value = await api.slackStatus()
  } catch (e) {
    toast(e.message, 'err')
  }
})

function clock(iso) {
  return iso ? new Date(iso).toLocaleString(locale.value, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
}

async function run(fn, ok) {
  busy.value = true
  try {
    status.value = await fn()
    if (ok) toast(ok)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  } finally {
    busy.value = false
  }
}

async function connect() {
  // the backend posts a test message first and keeps the URL only when Slack took it
  if (await run(() => api.saveSlack({ webhook: webhook.value.trim() }), t('slack.connected'))) webhook.value = ''
}

async function disconnect() {
  if (!(await confirmDialog(t('slack.disconnectConfirm'), { danger: true, okText: t('slack.disconnect') }))) return
  run(() => api.saveSlack({ webhook: '' }), t('slack.disconnected'))
}

function setKind(key, on) {
  run(() => api.saveSlack({ [key]: on }), t('settings.saved'))
}
</script>

<template>
  <div class="card">
    <div class="card-head"><h2>{{ $t('slack.title') }}</h2></div>
    <div class="card-body rows">
      <template v-if="status">
        <div class="row">
          <div class="label">Incoming Webhook</div>

          <div v-if="status.connected" class="fields">
            <span class="field-label">{{ $t('slack.state') }}</span>
            <div class="sync">
              <span class="account">{{ $t('slack.connectedHint', { hint: status.hint }) }}</span>
              <button type="button" class="btn sm" :disabled="busy" @click="run(api.testSlack, $t('slack.testSent'))">
                {{ $t('slack.test') }}
              </button>
              <button type="button" class="btn sm ghost" :disabled="busy" @click="disconnect">{{ $t('slack.disconnect') }}</button>
            </div>
            <p v-if="status.error" class="note err">
              {{ $t('slack.lastError', { time: clock(status.error.at), error: status.error.error }) }}
            </p>
            <p v-else-if="status.sent_at" class="note">{{ $t('slack.lastSent', { time: clock(status.sent_at) }) }}</p>
          </div>

          <form v-else class="fields" @submit.prevent="connect">
            <label class="field-label" for="slack-webhook">URL</label>
            <PasswordInput id="slack-webhook" v-model="webhook" placeholder="https://hooks.slack.com/services/…" />
            <span />
            <div class="sync">
              <button class="btn sm primary" :disabled="!webhook.trim() || busy">
                {{ busy ? $t('slack.connecting') : $t('slack.connect') }}
              </button>
            </div>
            <details class="help">
              <summary>{{ $t('slack.howTo') }}</summary>
              <p>{{ $t('slack.help') }}</p>
              <div class="links">
                <a :href="SLACK_APPS" target="_blank" rel="noopener noreferrer">{{ $t('slack.helpLink') }} ↗</a>
              </div>
            </details>
          </form>
        </div>

        <div v-if="status.connected" class="row">
          <div class="label">{{ $t('slack.kinds') }}</div>
          <div class="kinds">
            <label v-for="k in KINDS" :key="k.key" class="kind">
              <input type="checkbox" :checked="status[k.key]" :disabled="busy" @change="setKind(k.key, $event.target.checked)" />
              {{ $t(k.msg) }}
            </label>
            <p class="note">{{ $t('slack.kindsNote') }}</p>
          </div>
        </div>
      </template>
      <div v-else class="empty">{{ $t('common.loading') }}</div>
    </div>
  </div>
</template>

<style scoped>
/* same layout as the calendar card above it */
.card { margin-bottom: 12px; }
.card-head { padding-top: 12px; }
.card-body.rows { padding: 2px 16px; }
.row { display: grid; grid-template-columns: 180px minmax(0, 1fr); gap: 6px 16px; padding: 10px 0; align-items: start; }
.row + .row { border-top: 1px solid var(--border); }
.label { font-size: 13px; color: var(--text-2); line-height: 1.4; padding-top: 7px; }
.fields { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 8px 12px; align-items: center; }
.field-label { font-size: 13px; color: var(--text-2); line-height: 1.3; }
.fields > .pw { max-width: 380px; height: 32px; }
.fields > .note, .fields > .help { grid-column: 2; margin: 0; }
.note { font-size: 12px; color: var(--text-2); line-height: 1.5; margin: 0; }
.err { color: var(--danger, #c0392b); }
.sync { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; }
.account { font-size: 13px; }
.kinds { display: flex; flex-direction: column; gap: 6px; padding-top: 6px; }
.kind { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; }
.help summary { cursor: pointer; font-size: 13px; color: var(--text-2); }
.help summary:hover { color: var(--text); }
.help p { margin: 8px 0 6px; font-size: 12px; line-height: 1.7; color: var(--text-2); }
.links { display: flex; gap: 6px 20px; flex-wrap: wrap; font-size: 12px; }
.links a { color: var(--accent); }
.links a:hover { text-decoration: underline; }

@media (max-width: 760px) {
  .row { grid-template-columns: minmax(0, 1fr); }
  .fields { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .fields > .pw { max-width: none; }
  .fields > .note, .fields > .help { grid-column: 1; }
}
</style>
