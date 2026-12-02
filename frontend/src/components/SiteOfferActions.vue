<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, codeMessage } from '../api'
import { confirmDialog } from '../confirm'
import { daysUntil, formatDate, formatDateTime } from '../constants'
import { toast } from '../toast'
import Modal from './Modal.vue'

// 承認 / 辞退 of an offer that waits for an answer on its site (OfferBox). The answer is done by Chrome in the background
// (like a reply); the card shows it while it runs and what came of it, then reloads the offer for its new status.
const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['update:offer'])
const { t } = useI18n()

const info = ref(null)
const submitting = ref(false)
const declineForm = reactive({ open: false, reason: '', detail: '' })
const DAY = 24 * 3600 * 1000

const last = computed(() => info.value?.last)
const running = computed(() => ['pending', 'sending'].includes(last.value?.status))
// a finished answer stays on the card for a day; a failed one until the next try
const lastShown = computed(() => last.value && (running.value || last.value.status === 'failed'
  || (last.value.status === 'sent' && Date.now() - new Date(last.value.sent_at).getTime() < DAY)))
const shown = computed(() => info.value?.supported && (info.value.waiting || lastShown.value))
const canAnswer = computed(() => info.value?.waiting && !running.value)
const deadline = computed(() => {
  const d = props.offer.deadline
  if (!d) return ''
  const n = daysUntil(d)
  const due = n < 0 ? t('offerDetail.due.past', { n: -n }) : n === 0 ? t('offerDetail.due.today') : t('offerDetail.due.left', { n })
  return t('siteAction.deadline', { date: formatDate(d), due })
})
const reasonLabel = (value) => info.value?.reasons.find((r) => r.value === value)?.label ?? ''

function lastText() {
  const l = last.value
  const what = t(`siteAction.${l.kind}`)
  if (l.status === 'pending') return t('siteAction.state.pending', { what })
  if (l.status === 'sending') return t('siteAction.state.sending', { what, site: info.value.site })
  if (l.status === 'sent') return t('siteAction.state.done', { what, time: formatDateTime(l.sent_at) })
  return t('siteAction.state.failed', { what })
}
const lastError = computed(() => (last.value?.error ? codeMessage(last.value.error.code, last.value.error.params ?? {}) : ''))

async function load() {
  try {
    const before = info.value?.last
    info.value = await api.getSiteAction(props.offer.id)
    const now = info.value.last
    // finished while the page looked: tell, and show the offer's new status
    if (before && now && before.id === now.id && ['pending', 'sending'].includes(before.status) && before.status !== now.status) {
      if (now.status === 'sent') {
        toast(t('siteAction.doneToast', { what: t(`siteAction.${now.kind}`) }))
        emit('update:offer', await api.getOffer(props.offer.id))
      } else if (now.status === 'failed') {
        toast(t('siteAction.failedToast', { error: lastError.value }), 'err', 8000)
      }
    }
  } catch {
    // the card stays as it was
  }
}

let timer = null
watch(() => props.offer.id, () => { info.value = null; load() }, { immediate: true })
watch(running, (on) => {
  clearInterval(timer)
  timer = on ? setInterval(load, 3000) : null
})
onBeforeUnmount(() => clearInterval(timer))

async function start(data) {
  submitting.value = true
  try {
    await api.createSiteAction(props.offer.id, data)
    toast(t('siteAction.queued'))
    await load()
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  } finally {
    submitting.value = false
  }
}

async function approve() {
  const ok = await confirmDialog(t('siteAction.approveConfirm', { company: props.offer.company, site: info.value.site }), {
    title: t('siteAction.approveTitle'), okText: t('siteAction.approve'),
  })
  if (ok) await start({ action: 'approve' })
}

function openDecline() {
  Object.assign(declineForm, { open: true, reason: '', detail: '' })
}

async function decline() {
  if (!declineForm.reason) return toast(t('siteAction.needReason'), 'err')
  const ok = await confirmDialog(t('siteAction.declineConfirm', { company: props.offer.company, site: info.value.site }), {
    title: t('siteAction.declineTitle'), okText: t('siteAction.decline'), danger: true,
  })
  if (!ok) return
  if (await start({ action: 'decline', reason: declineForm.reason, detail: declineForm.detail.trim() })) declineForm.open = false
}
</script>

<template>
  <div v-if="shown" class="card site-action" :class="{ waiting: info.waiting }">
    <div class="sa-main">
      <div class="sa-text">
        <strong>{{ info.waiting ? $t('siteAction.waitingTitle', { site: info.site }) : $t('siteAction.title', { site: info.site }) }}</strong>
        <span v-if="info.waiting && deadline" class="muted small">{{ deadline }}</span>
      </div>
      <div v-if="canAnswer" class="sa-buttons">
        <button class="btn" :disabled="submitting" @click="openDecline">{{ $t('siteAction.decline') }}</button>
        <button class="btn primary" :disabled="submitting" @click="approve">{{ $t('siteAction.approve') }}</button>
      </div>
    </div>
    <div v-if="lastShown" class="sa-last" :class="last.status">
      <span class="state">{{ lastText() }}</span>
      <span v-if="last.kind === 'decline' && last.subject" class="muted small">{{ $t('siteAction.reasonShort', { reason: reasonLabel(last.subject) }) }}</span>
      <div v-if="last.status === 'failed'" class="err">{{ lastError }}</div>
    </div>

    <Modal v-if="declineForm.open" :title="$t('siteAction.declineDialog', { company: offer.company })" width="560px" @close="declineForm.open = false">
      <p class="muted small warn">{{ $t('siteAction.declineWarn', { site: info.site }) }}</p>
      <fieldset class="reasons">
        <legend>{{ $t('siteAction.reason') }}<em>*</em></legend>
        <label v-for="r in info.reasons" :key="r.value" class="reason">
          <input v-model="declineForm.reason" type="radio" name="decline-reason" :value="r.value" />
          <span>{{ r.label }}</span>
        </label>
      </fieldset>
      <label class="field">
        <span>{{ $t('siteAction.detail') }}</span>
        <textarea v-model="declineForm.detail" class="textarea" rows="4" maxlength="2000" :placeholder="$t('siteAction.detailHint')" />
      </label>
      <template #footer>
        <button class="btn" @click="declineForm.open = false">{{ $t('common.cancel') }}</button>
        <button class="btn danger" :disabled="submitting || !declineForm.reason" @click="decline">{{ $t('siteAction.declineSubmit') }}</button>
      </template>
    </Modal>
  </div>
</template>

<style scoped>
.site-action { padding: 12px 16px; }
.site-action.waiting { border-color: color-mix(in srgb, var(--warn) 45%, var(--border)); }
.sa-main { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.sa-text { flex: 1; min-width: 0; display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.sa-buttons { display: flex; gap: 8px; }
.sa-last { margin-top: 8px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.state { padding: 0 8px; border-radius: 999px; font-size: 11.5px; line-height: 20px; background: var(--accent-soft); color: var(--accent); }
.sending .state, .pending .state { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.sent .state { background: color-mix(in srgb, var(--ok) 16%, transparent); color: var(--ok); }
.failed .state { background: var(--danger-soft); color: var(--danger); }
.err { flex-basis: 100%; font-size: 12px; line-height: 1.6; color: var(--danger); overflow-wrap: anywhere; }
.warn { margin: 0 0 12px; }
.reasons { border: 0; margin: 0 0 14px; padding: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 6px 14px; }
.reasons legend { margin-bottom: 8px; font-size: 13px; font-weight: 500; }
.reasons legend em { color: var(--danger); font-style: normal; margin-left: 2px; }
.reason { display: flex; align-items: flex-start; gap: 6px; font-size: 13px; line-height: 1.5; cursor: pointer; }
.reason input { margin-top: 3px; }
.field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; }
@media (max-width: 560px) { .reasons { grid-template-columns: 1fr; } }
</style>
