<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AddressInput from './AddressInput.vue'
import Modal from './Modal.vue'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { formatDateTime } from '../constants'
import { toast } from '../toast'

// Writing a mail on the mail page, like a mail program: a new one, or a reply / reply to all / forward of `source` (the
// mail with its text, GET /mail/{id}). It goes out at once through Gmail; the sent mail lands in 已发送 and in its company
const props = defineProps({
  mode: { type: String, default: 'new' }, // 'new' | 'reply' | 'replyAll' | 'forward'
  source: { type: Object, default: null },
  from: { type: String, default: '' }, // the Gmail address it is sent from
  offers: { type: Array, default: () => [] },
})
const emit = defineEmits(['close', 'sent'])
const { t } = useI18n()

const LIMIT = 25 * 1024 * 1024 // Gmail's limit for the files of one mail (ATTACH_LIMIT on the server)
const ADDRESS_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

const mine = props.from.trim().toLowerCase()
const src = props.source
const sender = (m) => (m.sender_name ? `${m.sender_name} <${m.sender_addr}>` : m.sender_addr)
// the entries of a To / Cc header ('Name <a@b>, c@d'), commas inside quotes or <> kept
const entries = (text) => (text || '').match(/("[^"]*"|<[^>]*>|[^,])+/g)?.map((s) => s.trim()).filter(Boolean) ?? []
const addrOf = (entry) => (entry.match(/<([^>]*)>/)?.[1] ?? entry).trim().toLowerCase()
const prefixed = (subject, re, prefix) => (re.test(subject || '') ? subject : `${prefix} ${subject || ''}`.trim())

// what the dialog opens with, worked out from the mail answered / forwarded
function initial() {
  if (!src) return { to: '', cc: '', subject: '', body: '' }
  const when = formatDateTime(src.sent_at)
  if (props.mode === 'forward') {
    const head = [
      t('mail.compose.forwardHeader'),
      `${t('mail.compose.from')}: ${sender(src)}`,
      `${t('mail.compose.date')}: ${when}`,
      `${t('mail.compose.subject')}: ${src.subject}`,
      src.to_addr && `${t('mail.compose.to')}: ${src.to_addr}`,
      src.cc_addr && `${t('mail.compose.cc')}: ${src.cc_addr}`,
    ].filter(Boolean)
    return { to: '', cc: '', subject: prefixed(src.subject, /^\s*(fwd?|转发|転送)\s*[:：]/i, 'Fwd:'), body: `\n\n${head.join('\n')}\n\n${src.body || ''}` }
  }
  // answering my own sent mail writes to its receivers again, as Gmail does
  let to = src.sent ? entries(src.to_addr) : [sender(src)]
  let cc = []
  if (props.mode === 'replyAll') {
    const seen = new Set([mine, ...to.map(addrOf)])
    const keep = (e) => !seen.has(addrOf(e)) && seen.add(addrOf(e))
    if (!src.sent) to = [...to, ...entries(src.to_addr).filter(keep)]
    cc = entries(src.cc_addr).filter(keep)
  }
  const quoted = (src.body || '').split('\n').map((l) => (l.startsWith('>') ? `>${l}` : `> ${l}`)).join('\n')
  const header = t('mail.compose.quoteHeader', { time: when, from: src.sent ? src.sender_addr : sender(src) })
  return {
    to: to.join(', '), cc: cc.join(', '),
    subject: prefixed(src.subject, /^\s*(re|返信|回复)\s*[:：]/i, 'Re:'),
    body: `\n\n${header}\n${quoted}`,
  }
}

const start = initial()
const form = reactive({ ...start, bcc: '', offerId: src?.offer_id ?? '' })
const showCc = ref(!!form.cc)
const showBcc = ref(false)
const files = ref([]) // [{name, type, size, file}]
const contacts = ref([])
const sending = ref(false)
const dragging = ref(false)
const fileEl = ref(null)
const toEl = ref(null)
const bodyEl = ref(null)

const total = computed(() => files.value.reduce((n, f) => n + f.size, 0))
const tooBig = computed(() => total.value > LIMIT)
const hasReceiver = computed(() => [form.to, form.cc, form.bcc].some((v) => v.trim()))
const ready = computed(() => hasReceiver.value && !tooBig.value && !sending.value)
const dirty = computed(() => form.to !== start.to || form.cc !== start.cc || !!form.bcc.trim() || form.subject !== start.subject
  || form.body !== start.body || files.value.length > 0)
const lostFiles = computed(() => props.mode === 'forward' && (src?.attachments?.length ?? 0) > 0)

onMounted(async () => {
  await nextTick()
  if (props.mode === 'new' || props.mode === 'forward') toEl.value?.focus()
  else if (bodyEl.value) {
    bodyEl.value.focus()
    bodyEl.value.setSelectionRange(0, 0) // the answer goes above the quote
    bodyEl.value.scrollTop = 0
  }
  try {
    contacts.value = await api.mailContacts()
  } catch {} // no suggestions, the field still works
})

const size = (n) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`)

function addFiles(list) {
  for (const file of list) {
    if (!files.value.some((f) => f.name === file.name && f.size === file.size)) {
      files.value.push({ name: file.name, type: file.type, size: file.size, file })
    }
  }
}

function onPick(e) {
  addFiles(e.target.files)
  e.target.value = '' // the same file can be picked again after it was removed
}

function onDrop(e) {
  dragging.value = false
  if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files)
}

// dragover fires on every child: leaving the dialog is when the pointer is outside it
function onDragLeave(e) {
  if (!e.currentTarget.contains(e.relatedTarget)) dragging.value = false
}

const base64 = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
  reader.onerror = () => reject(reader.error)
  reader.readAsDataURL(file)
})

// what the user wrote, without the quoted / forwarded mail below it
const ownText = () => {
  const cut = start.body.trim() ? form.body.indexOf(start.body.trim()) : -1
  return cut >= 0 ? form.body.slice(0, cut) : form.body
}

async function send() {
  if (!ready.value) return
  const bad = [form.to, form.cc, form.bcc].flatMap(entries).find((e) => !ADDRESS_RE.test(addrOf(e)))
  if (bad) return toast(t('mail.compose.badAddress', { addr: bad }), 'err')
  if (!form.subject.trim() && !(await confirmDialog(t('mail.compose.noSubjectConfirm'), { title: t('mail.compose.noSubjectTitle'), okText: t('mail.compose.sendAnyway') }))) return
  if (!files.value.length && /附件|添付|attach/i.test(ownText())
    && !(await confirmDialog(t('mail.compose.forgotConfirm'), { title: t('mail.compose.forgotTitle'), okText: t('mail.compose.sendAnyway') }))) return
  sending.value = true
  try {
    const attachments = await Promise.all(files.value.map(async (f) => ({ name: f.name, type: f.type, data: await base64(f.file) })))
    const res = await api.sendMail({
      to: form.to, cc: form.cc, bcc: form.bcc, subject: form.subject.trim(), body: form.body,
      mode: props.mode === 'forward' ? 'forward' : props.mode === 'new' ? 'new' : 'reply',
      ref_id: src?.id ?? null, offer_id: form.offerId === '' ? null : Number(form.offerId), attachments,
    })
    toast(res.mail.company ? t('mail.compose.sentTo', { company: res.mail.company }) : t('mail.compose.sent'))
    emit('sent', res)
    emit('close')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    sending.value = false
  }
}

// a click beside the dialog or Esc must not throw away what was written
async function close() {
  if (sending.value) return
  if (dirty.value && !(await confirmDialog(t('mail.compose.discardConfirm'), { title: t('mail.compose.discardTitle'), okText: t('mail.compose.discardOk'), danger: true }))) return
  emit('close')
}

const title = computed(() => t(`mail.compose.title.${props.mode}`))
const offerLabel = (o) => (o.position ? `${o.company} · ${o.position}` : o.company)
</script>

<template>
  <Modal :title="title" width="760px" @close="close">
    <div
      class="compose" :class="{ dragging }"
      @dragenter.prevent="dragging = true" @dragover.prevent @dragleave="onDragLeave" @drop.prevent="onDrop"
      @keydown.ctrl.enter.prevent="send" @keydown.meta.enter.prevent="send"
    >
      <div class="line">
        <span class="lbl">{{ $t('mail.compose.from') }}</span>
        <span class="from">{{ from }}</span>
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
          <option v-for="o in offers" :key="o.id" :value="o.id">{{ offerLabel(o) }}</option>
        </select>
      </div>

      <textarea ref="bodyEl" v-model="form.body" class="textarea body" rows="16" />

      <p v-if="lostFiles" class="warn">{{ $t('mail.compose.forwardNoFiles', { n: src.attachments.length }) }}</p>
      <ul v-if="files.length" class="files">
        <li v-for="(f, i) in files" :key="f.name + f.size" class="file">
          <span class="clip">📎</span>
          <span class="fname" :title="f.name">{{ f.name }}</span>
          <span class="muted num">{{ size(f.size) }}</span>
          <button type="button" class="x" :aria-label="$t('common.delete')" @click="files.splice(i, 1)">✕</button>
        </li>
      </ul>
      <p v-if="files.length" class="muted small" :class="{ over: tooBig }">
        {{ tooBig ? $t('mail.compose.tooBig', { size: size(total) }) : $t('mail.compose.attachTotal', { n: files.length, size: size(total) }) }}
      </p>
      <div v-if="dragging" class="drop">{{ $t('mail.compose.dropHint') }}</div>
    </div>

    <template #footer>
      <input ref="fileEl" type="file" multiple hidden @change="onPick" />
      <button type="button" class="btn ghost attach" :disabled="sending" @click="fileEl.click()">📎 {{ $t('mail.compose.attach') }}</button>
      <span class="spacer" />
      <span class="muted small hint">{{ $t('mail.compose.shortcut') }}</span>
      <button type="button" class="btn ghost" :disabled="sending" @click="close">{{ $t('common.cancel') }}</button>
      <button type="button" class="btn primary" :disabled="!ready" @click="send">
        {{ sending ? $t('mail.compose.sending') : $t('mail.compose.send') }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.compose { position: relative; display: flex; flex-direction: column; gap: 8px; }
.line { display: flex; align-items: center; gap: 10px; min-width: 0; }
.lbl { flex: none; width: 64px; font-size: 12.5px; color: var(--text-2); }
.grow { flex: 1; min-width: 0; }
.from { font-size: 13px; color: var(--text); overflow-wrap: anywhere; }
.toggles { flex: none; display: flex; gap: 8px; }
.link { border: 0; background: none; padding: 0; color: var(--text-2); font-size: 12.5px; cursor: pointer; }
.link:hover { color: var(--accent); text-decoration: underline; }
.body { margin-top: 4px; min-height: 300px; font-size: 13.5px; line-height: 1.7; }
.warn { margin: 0; font-size: 12px; color: var(--warn); }
.files { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.file {
  display: flex; align-items: center; gap: 6px; max-width: 100%; padding: 4px 4px 4px 10px;
  border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--surface-2); font-size: 12.5px;
}
.fname { max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.x { width: 20px; height: 20px; border: 0; border-radius: 50%; background: transparent; color: var(--muted); font-size: 10px; cursor: pointer; padding: 0; }
.x:hover { background: var(--surface-3); color: var(--text); }
.small { margin: 0; font-size: 12px; }
.over { color: var(--danger); }
.drop {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; pointer-events: none;
  border: 2px dashed var(--accent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--accent) 12%, var(--surface));
  color: var(--accent); font-size: 14px; font-weight: 600;
}
.spacer { flex: 1; }
.hint { align-self: center; }

@media (max-width: 560px) {
  .line { flex-wrap: wrap; gap: 4px; }
  .lbl { width: 100%; }
  .hint { display: none; }
}
</style>
