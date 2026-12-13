<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AddressInput from './AddressInput.vue'
import MailFiles from './MailFiles.vue'
import MailQuote from './MailQuote.vue'
import Modal from './Modal.vue'
import OfferFilePicker from './OfferFilePicker.vue'
import RichEditor from './RichEditor.vue'
import SendLater from './SendLater.vue'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { formatDateTime } from '../constants'
import { useMailFiles } from '../mailFiles'
import { announceQueued, followMail } from '../outbox'
import { toast } from '../toast'

// Writing a mail as in Gmail's web client: a new one, or a reply / reply to all / forward of `source`, or a saved draft
// (`saved`, an outbox row) opened again. What an answer starts with comes from the server, worked out as Gmail does
// (GET /mail/{id}/compose): it goes to the Reply-To of the mail, reply to all adds everyone it went to; the mail answered
// is quoted under the text (folded to「…」) and a forward carries its files. The text is rich text with the signature
// under it. It is kept as a draft by itself while it is written, and closing keeps it; 舍弃 throws it away. 发送 sends it
// after the 撤销发送 wait (the toast takes it back), the menu beside it at a set time
const props = defineProps({
  mode: { type: String, default: 'new' }, // 'new' | 'reply' | 'replyAll' | 'forward'
  source: { type: Object, default: null }, // the mail answered / forwarded (GET /mail/{id})
  saved: { type: Object, default: null }, // a draft opened again (its ref_id / mode say what it answers)
  from: { type: String, default: '' }, // the Gmail address it is sent from (until the server says it with the name)
  offers: { type: Array, default: () => [] },
  signature: { type: String, default: '' }, // 签名 (settings): put under the text of a new mail / answer
})
const emit = defineEmits(['close', 'sent', 'reopen', 'changed'])
const { t } = useI18n()

const ADDRESS_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const AUTOSAVE = 2000 // ms after the last change
const entries = (text) => (text || '').match(/("[^"]*"|<[^>]*>|[^,;])+/g)?.map((s) => s.trim()).filter(Boolean) ?? []
const addrOf = (entry) => (entry.match(/<([^>]*)>/)?.[1] ?? entry).trim().toLowerCase()
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
const textHtml = (s) => esc(s).replace(/\n/g, '<br>')

const saved = props.saved
const refId = ref(saved?.ref_id ?? props.source?.id ?? null) // the mail answered / forwarded
const mode = ref(saved ? (saved.mode === 'forward' ? 'forward' : saved.ref_id != null && saved.mode !== 'new' ? 'reply' : 'new') : props.mode)
const info = ref(null) // GET /mail/{id}/compose
const loading = ref(refId.value != null && !saved)
// 写邮件 (a new mail) can be linked to a mail: it then goes out in that mail's thread, the mail quoted under it
const writing = mode.value === 'new'
const linkable = ref([])
const form = reactive({
  to: saved?.to_addr ?? '', cc: saved?.cc_addr ?? '', bcc: saved?.bcc_addr ?? '', subject: saved?.subject ?? '',
  offerId: saved ? saved.offer_id ?? '' : props.source?.offer_id ?? '',
})
// Gmail puts the signature under a new text, '-- ' above it
const sig = props.signature.trim() ? `<br><br>-- <br>${textHtml(props.signature.trim())}` : ''
const html = ref(saved ? saved.html || textHtml(saved.body || '') : sig)
const forwardFiles = ref(saved?.forward_files ?? true)
const showCc = ref(!!form.cc)
const showBcc = ref(!!form.bcc)
const contacts = ref([])
const sending = ref(false)
const fileEl = ref(null)
const picking = ref(false) // the files of the company's 图片 / 视频 / 文件 tab (关联公司) are being picked from
const toEl = ref(null)
const editor = ref(null)
const { files, total, tooBig, add, remove, payload, dragging, drop } = useMailFiles(saved?.attachments ?? [])

const draftId = ref(saved?.id ?? null)
const savedAt = ref(saved ? saved.send_at : null) // when the draft was last kept
const saving = ref(false)
const snapshot = () => JSON.stringify([form, html.value, refId.value, forwardFiles.value, files.value.map((f) => `${f.name}/${f.size}`)])
let lastSaved = snapshot() // what is kept (or, before the first save, what the dialog opened with)
const changed = () => snapshot() !== lastSaved

const hasReceiver = computed(() => [form.to, form.cc, form.bcc].some((v) => v.trim()))
const ready = computed(() => hasReceiver.value && !tooBig.value && !sending.value && !loading.value)
const originals = computed(() => (mode.value === 'forward' ? info.value?.attachments ?? [] : []))

// To / Cc / subject from what the server worked out; a switch between 回复 and 全部回复 changes only the receivers
async function load(next, fill = true) {
  loading.value = true
  try {
    const res = await api.mailCompose(refId.value, next)
    const first = !info.value
    info.value = res
    if (fill) {
      Object.assign(form, { to: res.to, cc: res.cc }, first ? { subject: res.subject } : {})
      showCc.value = showCc.value || !!res.cc
      if (first) lastSaved = snapshot() // what the answer starts with is no change to keep
    }
    mode.value = next
  } catch (e) {
    toast(e.message, 'err')
    if (!info.value && !saved) emit('close')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  api.mailContacts().then((c) => (contacts.value = c)).catch(() => {}) // no suggestions: the field still works
  if (refId.value != null) await load(mode.value === 'forward' ? 'forward' : mode.value === 'new' ? 'reply' : mode.value, !saved && !writing)
  if (writing) loadLinkable()
  await nextTick()
  if (mode.value === 'new' || mode.value === 'forward') toEl.value?.focus()
  else editor.value?.focus(true)
})

// ---- 关联邮件 (写邮件): the mails of the company picked, else the latest ones ----

async function loadLinkable() {
  try {
    const res = await api.listMail({ view: 'all', offer_id: form.offerId === '' ? null : Number(form.offerId), limit: 100 })
    linkable.value = res.items
  } catch {} // nothing to link: the mail is written as it is
}
if (writing) watch(() => form.offerId, loadLinkable)

// a mail linked: its quote shows, and what is still empty (receivers, subject, company) comes from answering it
async function onLink() {
  if (refId.value == null) return (info.value = null)
  loading.value = true
  try {
    const res = await api.mailCompose(refId.value, 'reply')
    info.value = res
    if (!form.to.trim()) form.to = res.to
    if (!form.cc.trim() && res.cc) {
      form.cc = res.cc
      showCc.value = true
    }
    if (!form.subject.trim()) form.subject = res.subject
    const mail = linkable.value.find((m) => m.id === refId.value)
    if (form.offerId === '' && mail?.offer_id) form.offerId = mail.offer_id
  } catch (e) {
    toast(e.message, 'err')
    refId.value = null
  } finally {
    loading.value = false
  }
}
const mailLabel = (m) => `${formatDateTime(m.sent_at)}  ${m.sent ? t('mail.card.mine') : m.sender_name || m.sender_addr} · ${m.subject || t('mail.row.noSubject')}`

// ---- the draft, kept by itself as Gmail does ----

const draftData = async () => ({
  kind: 'mail', ref_id: refId.value,
  mode: mode.value === 'forward' ? 'forward' : mode.value === 'new' && refId.value == null ? 'new' : 'reply',
  to_addr: form.to, cc_addr: form.cc, bcc_addr: form.bcc, subject: form.subject,
  body: editor.value?.text() ?? '', html: html.value, forward_files: forwardFiles.value,
  offer_id: form.offerId === '' ? null : Number(form.offerId), ...(await payload()),
})

let again = false
async function saveDraft() {
  if (saving.value) return (again = true)
  if (!changed() || sending.value) return
  saving.value = true
  const state = snapshot()
  try {
    const data = await draftData()
    const row = draftId.value ? await api.updateDraft(draftId.value, data) : await api.saveMailDraft(data)
    draftId.value = row.id
    savedAt.value = row.send_at
    // the files are kept by the server now: not sent again (the ones added meanwhile stay new)
    const fresh = files.value.filter((f) => !f.saved && !row.attachments.some((a) => a.name === f.name && a.size === f.size))
    files.value = [...row.attachments.map((f) => ({ ...f, saved: true })), ...fresh]
    lastSaved = state // a change made while it was being kept is kept by the next save
    emit('changed')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
    if (again) {
      again = false
      saveDraft()
    }
  }
}

let timer
watch([form, html, refId, forwardFiles, () => files.value.length], () => {
  clearTimeout(timer)
  timer = setTimeout(saveDraft, AUTOSAVE)
}, { deep: true })
onBeforeUnmount(() => clearTimeout(timer))

// closing keeps what was written as a draft (Gmail); a mail nobody wrote anything in leaves nothing behind
async function close() {
  if (sending.value) return
  clearTimeout(timer)
  if (changed()) {
    await saveDraft()
    if (changed()) return // could not be kept: the dialog stays open with the error shown
    toast(t('mail.compose.keptDraft'))
  }
  emit('close')
}

async function discard() {
  clearTimeout(timer)
  if (draftId.value) {
    try {
      await api.deleteOutbox(draftId.value)
    } catch (e) {
      return toast(e.message, 'err')
    }
  }
  toast(t('mail.compose.discarded'))
  emit('changed')
  emit('close')
}

// ---- sending ----

const onPick = (e) => {
  add(e.target.files)
  e.target.value = '' // the same file can be picked again after it was removed
}

async function send(at = null) {
  if (!ready.value) return
  const bad = [form.to, form.cc, form.bcc].flatMap(entries).find((e) => !ADDRESS_RE.test(addrOf(e)))
  if (bad) return toast(t('mail.compose.badAddress', { addr: bad }), 'err')
  if (!form.subject.trim() && !(await confirmDialog(t('mail.compose.noSubjectConfirm'), { title: t('mail.compose.noSubjectTitle'), okText: t('mail.compose.sendAnyway') }))) return
  const text = editor.value?.text() ?? ''
  const carried = forwardFiles.value && originals.value.length > 0
  if (!files.value.length && !carried && /附件|添付|attach/i.test(text.split('\n-- \n')[0])
    && !(await confirmDialog(t('mail.compose.forgotConfirm'), { title: t('mail.compose.forgotTitle'), okText: t('mail.compose.sendAnyway') }))) return
  clearTimeout(timer)
  sending.value = true
  try {
    const row = await api.queueMail({ ...(await draftData()), send_at: at, draft_id: draftId.value })
    if (at) {
      toast(t('mail.compose.scheduled', { time: formatDateTime(at) }))
      followMail(row) // a timed one that fails is told too
    } else announceQueued(row, (draft) => emit('reopen', draft))
    emit('sent', row)
    emit('close')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    sending.value = false
  }
}

const offerLabel = (o) => (o.position ? `${o.company} · ${o.position}` : o.company)
// a draft of a company that is not among the companies listed (a company page opened it) keeps it as a choice
const offerChoices = computed(() => (saved?.offer_id && !props.offers.some((o) => o.id === saved.offer_id)
  ? [{ id: saved.offer_id, company: saved.company || `#${saved.offer_id}` }, ...props.offers] : props.offers))
const title = computed(() => t(`mail.compose.title.${saved && mode.value === 'new' ? 'draft' : mode.value}`))
</script>

<template>
  <Modal :title="title" width="800px" @close="close">
    <div class="compose" v-on="drop" @keydown.ctrl.enter.prevent="send()" @keydown.meta.enter.prevent="send()">
      <!-- Gmail's arrow menu: an answer can be turned into 全部回复 and back, when that reaches more people -->
      <div v-if="info?.reply_all && mode !== 'forward' && mode !== 'new'" class="seg modes">
        <button type="button" :class="{ on: mode === 'reply' }" :disabled="loading" @click="load('reply')">↩ {{ $t('mail.row.reply') }}</button>
        <button type="button" :class="{ on: mode === 'replyAll' }" :disabled="loading" @click="load('replyAll')">↩↩ {{ $t('mail.row.replyAll') }}</button>
      </div>
      <div class="line">
        <span class="lbl">{{ $t('mail.compose.from') }}</span>
        <span class="from">{{ info?.from || from }}</span>
      </div>
      <div class="line">
        <span class="lbl">{{ $t('mail.compose.to') }}</span>
        <AddressInput ref="toEl" v-model="form.to" :contacts="contacts" class="grow" />
        <span class="toggles">
          <button v-if="!showCc" type="button" class="link" @click="showCc = true">{{ $t('mail.compose.cc') }}</button>
          <button v-if="!showBcc" type="button" class="link" @click="showBcc = true">{{ $t('mail.compose.bcc') }}</button>
        </span>
      </div>
      <div v-if="showCc" class="line">
        <span class="lbl">{{ $t('mail.compose.cc') }}</span>
        <AddressInput v-model="form.cc" :contacts="contacts" class="grow" />
      </div>
      <div v-if="showBcc" class="line">
        <span class="lbl">{{ $t('mail.compose.bcc') }}</span>
        <AddressInput v-model="form.bcc" :contacts="contacts" class="grow" />
      </div>
      <div class="line">
        <span class="lbl">{{ $t('mail.compose.subject') }}</span>
        <input v-model="form.subject" class="input grow" />
      </div>
      <div class="line">
        <span class="lbl">{{ $t('mail.compose.company') }}</span>
        <select v-model="form.offerId" class="select grow" :title="$t('mail.compose.companyHint')">
          <option value="">{{ $t('mail.compose.noCompany') }}</option>
          <option v-for="o in offerChoices" :key="o.id" :value="o.id">{{ offerLabel(o) }}</option>
        </select>
      </div>

      <div v-if="writing" class="line">
        <span class="lbl">{{ $t('mail.compose.linkMail') }}</span>
        <select v-model="refId" class="select grow" :title="$t('mail.compose.linkMailHint')" @change="onLink">
          <option :value="null">{{ $t('mail.compose.noLinkMail') }}</option>
          <option v-for="m in linkable" :key="m.id" :value="m.id">{{ mailLabel(m) }}</option>
        </select>
      </div>

      <RichEditor ref="editor" v-model="html" :placeholder="loading ? $t('common.loading') : ''" />
      <MailQuote v-if="info?.quote && refId != null" :quote="info.quote" />

      <label v-if="originals.length" class="carry">
        <input v-model="forwardFiles" type="checkbox" />
        {{ $t('mail.compose.forwardFiles', { names: originals.map((f) => f.name).join('、') }) }}
      </label>
      <MailFiles :files="files" :total="total" :too-big="tooBig" :dragging="dragging" @remove="remove" />
    </div>

    <template #footer>
      <input ref="fileEl" type="file" multiple hidden @change="onPick" />
      <button type="button" class="btn ghost" :disabled="sending" @click="fileEl.click()">📎 {{ $t('mail.compose.attach') }}</button>
      <button
        type="button" class="btn ghost" :disabled="sending || form.offerId === ''"
        :title="form.offerId === '' ? $t('mail.compose.fromCompanyNone') : $t('mail.compose.fromCompanyHint')" @click="picking = true"
      >
        🗂 {{ $t('mail.compose.fromCompany') }}
      </button>
      <button type="button" class="btn ghost" :disabled="sending" :title="$t('mail.compose.discardHint')" @click="discard">🗑 {{ $t('mail.compose.discard') }}</button>
      <span class="spacer" />
      <span class="muted small state">
        {{ saving ? $t('mail.compose.saving') : savedAt && draftId ? $t('mail.compose.savedAt', { time: formatDateTime(savedAt).slice(-5) }) : $t('mail.compose.shortcut') }}
      </span>
      <div class="send">
        <button type="button" class="btn primary go" :disabled="!ready" @click="send()">
          {{ sending ? $t('mail.compose.sending') : $t('mail.compose.send') }}
        </button>
        <SendLater :disabled="!ready" @pick="send" />
      </div>
    </template>
    <OfferFilePicker v-if="picking" :offer-id="Number(form.offerId)" :files="files" @pick="add" @close="picking = false" />
  </Modal>
</template>

<style scoped>
.compose { position: relative; display: flex; flex-direction: column; gap: 8px; }
.modes { align-self: flex-start; margin-bottom: 4px; }
.line { display: flex; align-items: center; gap: 10px; min-width: 0; }
.lbl { flex: none; width: 64px; font-size: 12.5px; color: var(--text-2); }
.grow { flex: 1; min-width: 0; }
.from { font-size: 13px; color: var(--text); overflow-wrap: anywhere; }
.toggles { flex: none; display: flex; gap: 8px; }
.link { border: 0; background: none; padding: 0; color: var(--text-2); font-size: 12.5px; cursor: pointer; }
.link:hover { color: var(--accent); text-decoration: underline; }
.carry { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-2); cursor: pointer; overflow-wrap: anywhere; }
.carry input { accent-color: var(--accent); margin: 0; flex: none; }
.spacer { flex: 1; }
.small { font-size: 12px; }
.state { align-self: center; }
.send { display: inline-flex; }
.go { border-top-right-radius: 0; border-bottom-right-radius: 0; }

@media (max-width: 560px) {
  .line { flex-wrap: wrap; gap: 4px; }
  .lbl { width: 100%; }
  .state { display: none; }
}
</style>
