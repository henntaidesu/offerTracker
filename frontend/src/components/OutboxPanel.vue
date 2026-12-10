<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { formatDateTime, localNow } from '../constants'
import { te } from '../i18n'
import { confirmDialog } from '../confirm'
import { followMail, outbox, refreshOutbox, reportFailed } from '../outbox'
import { toast } from '../toast'
import MailCompose from './MailCompose.vue'
import ReplyDialog from './ReplyDialog.vue'

// The replies of this offer (mails or messages) saved as drafts (opened again to go on writing), that wait for their time, are being sent or just were: a waiting one can be
// cancelled, a finished one cleared. It keeps looking while something is waiting, and tells when a reply went out or failed.
const props = defineProps({
  offerId: { type: Number, required: true },
  kind: { type: String, required: true }, // 'mail' | 'message'
  company: { type: String, default: '' },
})
const emit = defineEmits(['sent'])
const { t } = useI18n()

const editing = ref(null) // the saved draft opened to go on writing
const DAY = 24 * 3600 * 1000
const items = computed(() => (outbox[props.offerId] ?? []).filter((i) => i.kind === props.kind))
// a reply that went out stays on the list for a day
const shown = computed(() => items.value.filter((i) => i.status !== 'sent' || Date.now() - new Date(i.sent_at).getTime() < DAY))
const busy = computed(() => items.value.some((i) => i.status === 'pending' || i.status === 'sending'))

function errorText(item) {
  const e = item.error
  if (!e) return ''
  return te(`backend.${e.code}`) ? t(`backend.${e.code}`, e.params ?? {}) : e.code
}

const dueNow = (item) => item.send_at.slice(0, 16) <= localNow()

function state(item) {
  if (item.status === 'draft') return t('reply.panel.draft', { time: formatDateTime(item.send_at) })
  if (item.status === 'pending') return dueNow(item) ? t('reply.panel.due') : t('reply.panel.waiting', { time: formatDateTime(item.send_at) })
  if (item.status === 'sending') return t('reply.panel.sending')
  if (item.status === 'sent') return t('reply.panel.sent', { time: formatDateTime(item.sent_at) })
  return t('reply.panel.failed')
}

// 放回草稿: a waiting one goes back to the drafts, nothing is lost (also within the 撤销发送 wait)
async function unsend(item) {
  try {
    await api.unsendOutbox(item.id)
  } catch (e) {
    toast(e.message, 'err')
  }
  refreshOutbox(props.offerId)
}

// 修改: a waiting one goes back to the drafts and opens to be changed; sent again (or timed again) from there
async function edit(item) {
  try {
    editing.value = await api.unsendOutbox(item.id)
  } catch (e) {
    toast(e.message, 'err')
  }
  refreshOutbox(props.offerId)
}

const sendingNow = ref(new Set())
async function sendNow(item) {
  sendingNow.value = new Set(sendingNow.value).add(item.id)
  try {
    await api.sendOutboxNow(item.id)
    followMail(item) // a failure is told after leaving this page, too
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    const next = new Set(sendingNow.value)
    next.delete(item.id)
    sendingNow.value = next
  }
  refreshOutbox(props.offerId)
}

// 删除 (a draft) / 清除 (a sent or failed one off the list): asked first, nothing brings it back
async function remove(item) {
  const draft = item.status === 'draft'
  const ok = await confirmDialog(t(draft ? 'reply.panel.deleteConfirm' : 'reply.panel.clearConfirm'), {
    title: t(draft ? 'reply.panel.deleteTitle' : 'reply.panel.clearTitle'),
    okText: draft ? t('reply.panel.deleteDraft') : t('reply.panel.clear'),
    danger: true,
  })
  if (!ok) return
  try {
    await api.deleteOutbox(item.id)
  } catch (e) {
    toast(e.message, 'err')
  }
  refreshOutbox(props.offerId)
}

const expanded = ref(new Set()) // replies shown in full instead of their first lines
function toggle(item) {
  const next = new Set(expanded.value)
  if (!next.delete(item.id)) next.add(item.id)
  expanded.value = next
}

const long = (item) => !!item.body && (item.body.split('\n').length > 3 || item.body.length > 200)

const retrying = ref(new Set())
async function retry(item) {
  retrying.value = new Set(retrying.value).add(item.id)
  try {
    await api.retryOutbox(item.id)
    followMail(item) // a failure is told again, also after leaving this page
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    const next = new Set(retrying.value)
    next.delete(item.id)
    retrying.value = next
  }
  refreshOutbox(props.offerId)
}

// whoever refreshed the list, a reply that changed from waiting to sent / failed is reported once
watch(items, (now, before) => {
  const was = new Map((before ?? []).map((i) => [i.id, i.status]))
  for (const item of now) {
    const prev = was.get(item.id)
    if (!prev || prev === item.status) continue
    if (item.status === 'sent') {
      toast(t('reply.panel.sentToast'))
      emit('sent', item)
    } else if (item.status === 'failed') {
      reportFailed(item)
    }
  }
})

let timer = null
onMounted(() => {
  refreshOutbox(props.offerId)
  timer = setInterval(() => busy.value && refreshOutbox(props.offerId), 5000)
})
onBeforeUnmount(() => clearInterval(timer))
watch(() => props.offerId, () => refreshOutbox(props.offerId))
</script>

<template>
  <section v-if="shown.length" class="outbox">
    <header>
      <h3>{{ $t('reply.panel.title') }}</h3>
      <span class="muted num">{{ shown.length }}</span>
    </header>
    <ul>
      <li v-for="i in shown" :key="i.id" :class="i.status">
        <div class="row">
          <span class="state">{{ state(i) }}</span>
          <span class="to muted">
            {{ i.kind === 'mail' ? $t('reply.panel.toMail', { to: i.to_addr || i.cc_addr || i.bcc_addr }) : $t('reply.panel.toMessage') }}
            <template v-if="i.cc_addr && i.to_addr"> · {{ $t('mail.compose.cc') }} {{ i.cc_addr }}</template>
            <template v-if="i.attachments?.length"> · 📎 {{ i.attachments.length }}</template>
          </span>
          <button v-if="i.status === 'draft' || i.status === 'failed'" type="button" class="btn sm" @click="editing = i">{{ i.status === 'failed' ? $t('reply.panel.editFailed') : $t('reply.panel.edit') }}</button>
          <button v-if="i.status === 'failed'" type="button" class="btn sm" :disabled="retrying.has(i.id)" @click="retry(i)">{{ $t('reply.panel.retry') }}</button>
          <template v-if="i.status === 'pending'">
            <button type="button" class="btn primary sm" :disabled="sendingNow.has(i.id)" @click="sendNow(i)">{{ $t('reply.panel.sendNow') }}</button>
            <button type="button" class="btn sm" @click="edit(i)">{{ i.kind === 'mail' ? $t('reply.panel.editPending') : $t('reply.panel.editFailed') }}</button>
            <button type="button" class="btn sm" :title="$t('mail.outbox.cancelHint')" @click="unsend(i)">{{ $t('mail.outbox.cancel') }}</button>
          </template>
          <!-- a waiting one is deleted from the drafts, after 放回草稿 -->
          <button v-if="i.status !== 'sending' && i.status !== 'pending'" type="button" class="btn ghost sm" @click="remove(i)">
            {{ i.status === 'draft' ? $t('reply.panel.deleteDraft') : $t('reply.panel.clear') }}
          </button>
        </div>
        <div v-if="i.subject" class="subject">{{ i.subject }}</div>
        <div class="body" :class="{ full: expanded.has(i.id) }">{{ i.body }}</div>
        <button v-if="long(i)" type="button" class="more" @click="toggle(i)">
          {{ expanded.has(i.id) ? $t('reply.panel.collapse') : $t('reply.panel.expand') }}
        </button>
        <div v-if="i.status === 'failed'" class="err">{{ errorText(i) }}</div>
      </li>
    </ul>
    <!-- a mail written on the mail page (rich text) goes on there; an AI reply in its own dialog -->
    <MailCompose
      v-if="editing?.html" :saved="editing" :offers="[{ id: offerId, company }]"
      @changed="refreshOutbox(offerId)" @sent="refreshOutbox(offerId)" @reopen="refreshOutbox(offerId)" @close="editing = null"
    />
    <ReplyDialog
      v-else-if="editing" :offer-id="offerId" :company="company" :kind="editing.kind" :ref-id="editing.ref_id" :saved="editing"
      @close="editing = null"
    />
  </section>
</template>

<style scoped>
.outbox { margin: 8px 0 14px; padding: 10px 12px 6px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--surface); }
header { display: flex; align-items: baseline; gap: 8px; }
h3 { margin: 0; font-size: 13px; }
ul { list-style: none; margin: 0; padding: 0; }
li { padding: 8px 0; border-top: 1px solid var(--border); }
li:first-child { border-top: 0; }
.row { display: flex; align-items: center; gap: 10px; min-width: 0; }
.state { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--accent-soft); color: var(--accent); }
.sending .state { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.sent .state { background: color-mix(in srgb, var(--ok) 16%, transparent); color: var(--ok); }
.draft .state { background: var(--surface-3); color: var(--text-2); }
.failed .state { background: var(--danger-soft); color: var(--danger); }
.to { flex: 1; min-width: 0; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.subject { margin-top: 4px; font-size: 13px; font-weight: 500; overflow-wrap: anywhere; }
.body {
  margin-top: 4px; font-size: 12.5px; line-height: 1.6; color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
}
.body.full { display: block; -webkit-line-clamp: unset; overflow: visible; }
.more { margin-top: 2px; padding: 0; border: 0; background: none; font-size: 12px; color: var(--accent); cursor: pointer; }
.more:hover { text-decoration: underline; }
.err { margin-top: 4px; font-size: 12px; line-height: 1.6; color: var(--danger); overflow-wrap: anywhere; }
</style>
