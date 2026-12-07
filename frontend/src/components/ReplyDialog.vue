<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DatePicker from './DatePicker.vue'
import Modal from './Modal.vue'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { isoDate, localNow } from '../constants'
import { refreshOutbox } from '../outbox'
import { toast } from '../toast'

// An AI reply in two steps. First the user says what they want to answer (optional: without points the AI works out the
// answer from the conversation, both channels and the company's AI 分析). Then the draft can be edited by hand, fine-tuned by
// the AI as the user asks (the whole of it, or only the part selected in it; each change can be undone), or written again from
// changed points. Nothing goes out until the user confirms, at once or at a time they pick
const props = defineProps({
  offerId: { type: Number, required: true },
  company: { type: String, default: '' },
  kind: { type: String, required: true }, // 'mail' | 'message'
  refId: { type: Number, default: null }, // the mail / message that is answered; null = a new mail / message to the company
})
const emit = defineEmits(['close'])
const { t } = useI18n()

const draft = ref(null) // what POST /reply/draft returned; null while the first step is showing
const instruction = ref('') // what the user wants to reply
const used = ref('') // the points the current draft was written from
const form = reactive({ to: '', subject: '', body: '' })
const regenerating = ref(false)
const submitting = ref(false)
const written = ref('') // the draft as the AI wrote it, to tell whether there is work to lose
const asking = ref(null)
const bodyEl = ref(null)
const tweak = ref('') // what the user wants changed in the draft
const tweaking = ref(false)
const selection = ref('') // the part of the body selected when the fine-tune was asked for: only it is rewritten
const history = ref([]) // bodies before each AI change, newest last
const busy = computed(() => regenerating.value || tweaking.value)
const PRESETS = ['concise', 'polite', 'natural', 'confirm', 'thanks']

const mode = ref('now') // 'now' | 'later'
const when = reactive({ date: isoDate(new Date(Date.now() + 86400000)), time: '09:00' })
const sendAt = computed(() => `${when.date}T${when.time}:00`)
const past = computed(() => mode.value === 'later' && (!when.date || !when.time || sendAt.value.slice(0, 16) <= localNow()))
const leftover = computed(() => /〇〇|○○/.test(form.body)) // a blank the AI left for the user to fill
const ready = computed(() => !!form.body.trim() && (props.kind !== 'mail' || (!!form.to.trim() && !!form.subject.trim())) && !past.value)
const hasPoints = computed(() => !!instruction.value.trim())
const compose = computed(() => props.refId == null)
// the texts that differ between a reply and a new mail / message (reply.compose.*)
const tx = (key, params) => t(compose.value ? `reply.compose.${props.kind}.${key}` : `reply.${key}`, params)
const shownSelection = computed(() => (selection.value.length > 60 ? `${selection.value.slice(0, 60)}…` : selection.value))

// what the signature is made from, as the エントリーシート 基本情報 names it; the draft says which of it was not filled in.
// A site message is signed with the name only
const PROFILE_LABELS = { name: '氏名', university: '学校名', faculty: '学部・学科' }
const profileMissing = computed(() =>
  (draft.value?.profile_missing ?? []).filter((k) => props.kind === 'mail' || k === 'name').map((k) => PROFILE_LABELS[k]).join('、'),
)

onMounted(() => asking.value?.focus())

// the first call opens the draft; later ones write the body again from the points as they stand now
async function generate() {
  if (busy.value) return
  regenerating.value = true
  try {
    const next = await api.replyDraft(props.offerId, { kind: props.kind, ref_id: props.refId, instruction: instruction.value.trim() })
    if (!draft.value) Object.assign(form, { to: next.to, subject: next.subject })
    else if (form.body !== next.body) history.value.push(form.body)
    draft.value = next
    form.body = written.value = next.body
    used.value = instruction.value
    selection.value = ''
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    regenerating.value = false
  }
}

// the text selected in the body (kept while the user types the request: the textarea loses its selection on blur)
function trackSelection() {
  const el = bodyEl.value
  if (!el || document.activeElement !== el) return
  selection.value = el.selectionEnd > el.selectionStart ? form.body.slice(el.selectionStart, el.selectionEnd) : ''
}

// the AI changes the draft as it stands (hand edits included) as the user asks; only the selected part when there is one
async function fineTune(preset) {
  const ask = preset ? t(`reply.preset.${preset}`) : tweak.value.trim()
  if (!ask || busy.value || !form.body.trim()) return
  const part = selection.value && form.body.includes(selection.value) ? selection.value : ''
  tweaking.value = true
  try {
    const next = await api.replyDraft(props.offerId, {
      kind: props.kind, ref_id: props.refId, instruction: ask, current: form.body, selection: part,
    })
    if (next.body !== form.body) {
      history.value.push(form.body)
      form.body = written.value = next.body
    }
    if (!preset) tweak.value = ''
    selection.value = ''
    toast(part ? t('reply.tweakedPart') : t('reply.tweaked'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    tweaking.value = false
  }
}

function undo() {
  if (!history.value.length) return
  form.body = written.value = history.value.pop()
  selection.value = ''
}

async function submit() {
  submitting.value = true
  try {
    await api.createOutbox(props.offerId, {
      kind: props.kind,
      ref_id: props.refId,
      to_addr: form.to.trim(),
      subject: form.subject.trim(),
      body: form.body,
      send_at: mode.value === 'later' ? sendAt.value : null,
    })
    toast(mode.value === 'later' ? t('reply.queuedLater', { time: `${when.date} ${when.time}` }) : t('reply.queuedNow'))
    await refreshOutbox(props.offerId)
    emit('close')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    submitting.value = false
  }
}

// a click beside the dialog or Esc must not throw away typed points or an edited draft
async function close() {
  const work = draft.value ? form.body !== written.value || instruction.value !== used.value : hasPoints.value
  if (work) {
    if (!(await confirmDialog(t('reply.discardConfirm'), { title: t('reply.discardTitle'), okText: t('reply.discardOk'), danger: true }))) return
  }
  emit('close')
}
</script>

<template>
  <Modal :title="tx('title', { company })" width="700px" @close="close">
    <!-- step 1: what the user wants to reply -->
    <div v-if="!draft" class="form">
      <p class="muted ask-tip">{{ tx('askTip') }}</p>
      <label class="field">
        <span>{{ tx('ask') }} <small class="muted">{{ $t('reply.optional') }}</small></span>
        <textarea
          ref="asking" v-model="instruction" class="textarea" rows="6" :placeholder="tx('instructionHint')"
          @keydown.ctrl.enter.prevent="generate" @keydown.meta.enter.prevent="generate"
        />
      </label>
    </div>

    <!-- step 2: the draft -->
    <div v-else class="form">
      <template v-if="kind === 'mail'">
        <label class="field"><span>{{ $t('reply.to') }}</span><input v-model="form.to" class="input" placeholder="name@example.co.jp" /></label>
        <label class="field"><span>{{ $t('reply.subject') }}</span><input v-model="form.subject" class="input" /></label>
      </template>

      <div class="field">
        <span class="body-head">
          {{ tx('body') }}
          <button v-if="history.length" type="button" class="btn ghost sm" :disabled="busy" @click="undo">↶ {{ $t('reply.undo') }}</button>
        </span>
        <textarea
          ref="bodyEl" v-model="form.body" class="textarea" rows="12" :readonly="busy"
          @select="trackSelection" @mouseup="trackSelection" @keyup="trackSelection"
        />
      </div>
      <p v-if="leftover" class="warn">{{ $t('reply.placeholderLeft') }}</p>
      <p v-if="profileMissing" class="warn">
        {{ $t('reply.profileMissing', { items: profileMissing }) }}
        <RouterLink to="/entry-sheets" target="_blank" class="goto">{{ $t('reply.openSheet') }}</RouterLink>
      </p>

      <div class="field tune">
        <span>✦ {{ $t('reply.tune') }}</span>
        <p v-if="selection" class="sel">
          {{ $t('reply.onlySelection') }}「{{ shownSelection }}」
          <button type="button" class="link" @click="selection = ''">{{ $t('reply.wholeDraft') }}</button>
        </p>
        <div class="presets">
          <button v-for="p in PRESETS" :key="p" type="button" class="chip" :disabled="busy || submitting" @click="fineTune(p)">
            {{ $t(`reply.presetLabel.${p}`) }}
          </button>
        </div>
        <div class="regen">
          <textarea
            v-model="tweak" class="textarea" rows="2" :placeholder="$t('reply.tuneHint')"
            @keydown.ctrl.enter.prevent="fineTune()" @keydown.meta.enter.prevent="fineTune()"
          />
          <button type="button" class="btn" :disabled="!tweak.trim() || busy || submitting" @click="fineTune()">
            {{ tweaking ? $t('reply.tuning') : $t('reply.tuneDo') }}
          </button>
        </div>
      </div>

      <div class="field">
        <span>{{ tx('instruction') }}</span>
        <div class="regen">
          <textarea
            v-model="instruction" class="textarea" rows="2" :placeholder="tx('instructionHint')"
            @keydown.ctrl.enter.prevent="generate" @keydown.meta.enter.prevent="generate"
          />
          <button type="button" class="btn" :disabled="busy || submitting" @click="generate">
            {{ regenerating ? $t('reply.regenerating') : $t('reply.regenerate') }}
          </button>
        </div>
      </div>

      <div class="field">
        <span>{{ $t('reply.when') }}</span>
        <div class="when">
          <div class="seg">
            <button type="button" :class="{ on: mode === 'now' }" @click="mode = 'now'">{{ $t('reply.now') }}</button>
            <button type="button" :class="{ on: mode === 'later' }" @click="mode = 'later'">{{ $t('reply.later') }}</button>
          </div>
          <template v-if="mode === 'later'">
            <DatePicker v-model="when.date" class="date" :clearable="false" :min="isoDate(new Date())" />
            <input v-model="when.time" type="time" class="input time" />
          </template>
        </div>
        <p v-if="past" class="warn">{{ $t('reply.pastTime') }}</p>
      </div>

      <p class="muted route">
        <template v-if="kind === 'mail'">{{ $t('reply.fromMail', { from: draft.from }) }}</template>
        <template v-else>{{ $t('reply.viaSite', { site: draft.site, company }) }}</template>
      </p>
    </div>

    <template #footer>
      <button type="button" class="btn ghost" @click="close">{{ $t('common.cancel') }}</button>
      <button v-if="!draft" type="button" class="btn primary" :disabled="regenerating" @click="generate">
        {{ regenerating ? $t('reply.drafting') : hasPoints ? tx('generate') : tx('generateAuto') }}
      </button>
      <button v-else type="button" class="btn primary" :disabled="!ready || submitting || busy" @click="submit">
        {{ submitting ? $t('reply.submitting') : mode === 'later' ? $t('reply.confirmLater') : $t('reply.confirmNow') }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.form { display: flex; flex-direction: column; gap: 14px; }
.warn { margin: -6px 0 0; font-size: 12px; color: var(--warn); }
.warn .goto { margin-left: 6px; color: var(--accent); }
.warn .goto:hover { text-decoration: underline; }
.route { margin: 0; font-size: 12px; }
.ask-tip { margin: 0; font-size: 13px; line-height: 1.6; }
.regen { display: flex; align-items: flex-end; gap: 8px; }
.regen .textarea { flex: 1; min-width: 0; }
.body-head { display: flex; align-items: center; justify-content: space-between; }
.tune { padding: 10px 12px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); }
.presets { display: flex; flex-wrap: wrap; gap: 6px; }
.chip {
  height: 26px; padding: 0 10px; border: 1px solid var(--border-strong); border-radius: 13px; background: transparent;
  color: var(--text-2); font: 12px var(--font); cursor: pointer;
}
.chip:hover:not(:disabled) { color: var(--accent); border-color: var(--accent); }
.chip:disabled { opacity: 0.5; cursor: default; }
.sel { margin: 0; font-size: 12px; color: var(--accent); word-break: break-all; }
.link { border: 0; background: none; padding: 0 0 0 6px; color: var(--text-2); font-size: 12px; cursor: pointer; text-decoration: underline; }
.when { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.when .date { width: 170px; }
.when .time { width: 110px; }
.seg { display: inline-flex; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); overflow: hidden; }
.seg button {
  height: 32px; padding: 0 14px; border: 0; background: transparent; color: var(--text-2); font: 500 13px var(--font); cursor: pointer;
}
.seg button + button { border-left: 1px solid var(--border-strong); }
.seg button:hover { color: var(--text); }
.seg button.on { background: var(--accent-soft); color: var(--accent); }
</style>
