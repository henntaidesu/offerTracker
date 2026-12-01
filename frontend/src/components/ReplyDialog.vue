<script setup>
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DatePicker from './DatePicker.vue'
import Modal from './Modal.vue'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { isoDate, localNow } from '../constants'
import { refreshOutbox } from '../outbox'
import { toast } from '../toast'

// The confirm step of an AI reply: the draft can be edited, or written again from a note to the AI, and nothing goes out
// until the user confirms, at once or at a time they pick
const props = defineProps({
  offerId: { type: Number, required: true },
  company: { type: String, default: '' },
  kind: { type: String, required: true }, // 'mail' | 'message'
  refId: { type: Number, required: true }, // the mail / message that is answered
  draft: { type: Object, required: true }, // what POST /reply/draft returned
})
const emit = defineEmits(['close'])
const { t } = useI18n()

const form = reactive({ to: props.draft.to, subject: props.draft.subject, body: props.draft.body })
const instruction = ref('')
const regenerating = ref(false)
const submitting = ref(false)
const written = ref(props.draft.body) // the draft as the AI wrote it, to tell whether there is work to lose

const mode = ref('now') // 'now' | 'later'
const when = reactive({ date: isoDate(new Date(Date.now() + 86400000)), time: '09:00' })
const sendAt = computed(() => `${when.date}T${when.time}:00`)
const past = computed(() => mode.value === 'later' && (!when.date || !when.time || sendAt.value.slice(0, 16) <= localNow()))
const leftover = computed(() => /〇〇|○○/.test(form.body)) // a blank the AI left for the user to fill
const ready = computed(() => !!form.body.trim() && (props.kind !== 'mail' || !!form.to.trim()) && !past.value)

async function regenerate() {
  regenerating.value = true
  try {
    const next = await api.replyDraft(props.offerId, { kind: props.kind, ref_id: props.refId, instruction: instruction.value })
    form.body = written.value = next.body
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    regenerating.value = false
  }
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

// a click beside the dialog or Esc must not throw away an edited draft
async function close() {
  if (form.body !== written.value || instruction.value) {
    if (!(await confirmDialog(t('reply.discardConfirm'), { title: t('reply.discardTitle'), okText: t('reply.discardOk'), danger: true }))) return
  }
  emit('close')
}
</script>

<template>
  <Modal :title="$t('reply.title', { company })" width="700px" @close="close">
    <div class="form">
      <template v-if="kind === 'mail'">
        <label class="field"><span>{{ $t('reply.to') }}</span><input v-model="form.to" class="input" /></label>
        <label class="field"><span>{{ $t('reply.subject') }}</span><input v-model="form.subject" class="input" /></label>
      </template>

      <label class="field">
        <span>{{ $t('reply.body') }}</span>
        <textarea v-model="form.body" class="textarea" rows="12" />
      </label>
      <p v-if="leftover" class="warn">{{ $t('reply.placeholderLeft') }}</p>

      <div class="regen">
        <input v-model="instruction" class="input" :placeholder="$t('reply.instructionHint')" :aria-label="$t('reply.instruction')" @keydown.enter.prevent="regenerate" />
        <button type="button" class="btn" :disabled="regenerating || submitting" @click="regenerate">
          {{ regenerating ? $t('reply.regenerating') : $t('reply.regenerate') }}
        </button>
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
      <button type="button" class="btn primary" :disabled="!ready || submitting || regenerating" @click="submit">
        {{ submitting ? $t('reply.submitting') : mode === 'later' ? $t('reply.confirmLater') : $t('reply.confirmNow') }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.form { display: flex; flex-direction: column; gap: 14px; }
.warn { margin: -6px 0 0; font-size: 12px; color: var(--warn); }
.route { margin: 0; font-size: 12px; }
.regen { display: flex; gap: 8px; }
.regen .input { flex: 1; min-width: 0; }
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
