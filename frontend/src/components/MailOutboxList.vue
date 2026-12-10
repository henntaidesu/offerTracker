<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { formatDateTime } from '../constants'
import { te } from '../i18n'
import { followMail } from '../outbox'
import { toast } from '../toast'

// The 草稿 and 定时 tabs of the mail page, as Gmail's 下書き / 予定: the drafts (and mails that failed to go out), or the
// mails waiting for their time. A draft opens again to go on writing; a timed one can be taken back to the drafts (放回草稿)
defineProps({
  items: { type: Array, required: true }, // outbox rows (GET /outbox)
})
const emit = defineEmits(['edit', 'changed'])
const { t } = useI18n()
const busy = ref(new Set())

const errorText = (e) => (te(`backend.${e.code}`) ? t(`backend.${e.code}`, e.params ?? {}) : e.code)
const snippet = (i) => (i.body || '').split('\n-- \n')[0].replace(/\s+/g, ' ').trim().slice(0, 160)

async function act(item, call, done, then) {
  busy.value = new Set(busy.value).add(item.id)
  try {
    const row = await call(item.id)
    if (done) toast(done)
    if (then) then(row)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    const next = new Set(busy.value)
    next.delete(item.id)
    busy.value = next
    emit('changed')
  }
}

// 舍弃: the draft and its files are deleted for good, so it is asked first
async function discard(item) {
  const ok = await confirmDialog(t('reply.panel.deleteConfirm'), { title: t('reply.panel.deleteTitle'), okText: t('mail.compose.discard'), danger: true })
  if (ok) act(item, api.deleteOutbox, t('mail.compose.discarded'))
}
</script>

<template>
  <ul class="list">
    <li v-for="i in items" :key="i.id" class="item" :class="i.status">
      <div class="main" @click="i.status === 'draft' || i.status === 'failed' ? emit('edit', i) : null">
        <div class="who">
          <span class="tag state">{{ $t(`mail.outbox.status.${i.status}`) }}</span>
          <span class="to">{{ i.to_addr || i.cc_addr || i.bcc_addr || $t('mail.outbox.noReceiver') }}</span>
          <span v-if="i.company" class="tag co">{{ i.company }}</span>
          <span v-if="i.attachments.length" class="muted">📎 {{ i.attachments.length }}</span>
        </div>
        <div class="subject">{{ i.subject || $t('mail.row.noSubject') }}</div>
        <div class="snippet muted">{{ snippet(i) }}</div>
        <div v-if="i.status === 'failed' && i.error" class="err">{{ errorText(i.error) }}</div>
      </div>
      <div class="side">
        <span class="when num muted">
          {{ i.status === 'pending' || i.status === 'sending' ? $t('mail.outbox.at', { time: formatDateTime(i.send_at) }) : formatDateTime(i.send_at) }}
        </span>
        <div class="tools">
          <template v-if="i.status === 'draft' || i.status === 'failed'">
            <button class="btn sm" @click="emit('edit', i)">{{ $t('mail.outbox.edit') }}</button>
            <button v-if="i.status === 'failed'" class="btn sm" :disabled="busy.has(i.id)" @click="act(i, api.retryOutbox, null, followMail)">{{ $t('reply.panel.retry') }}</button>
            <button class="btn ghost sm" :disabled="busy.has(i.id)" @click="discard(i)">{{ $t('mail.compose.discard') }}</button>
          </template>
          <template v-else-if="i.status === 'pending'">
            <button class="btn primary sm" :disabled="busy.has(i.id)" @click="act(i, api.sendOutboxNow, null, followMail)">{{ $t('reply.panel.sendNow') }}</button>
            <!-- 修改: back to the drafts, opened at once to be changed -->
            <button class="btn sm" :disabled="busy.has(i.id)" @click="act(i, api.unsendOutbox, null, (row) => emit('edit', row))">{{ $t('reply.panel.editPending') }}</button>
            <button class="btn sm" :disabled="busy.has(i.id)" :title="$t('mail.outbox.cancelHint')" @click="act(i, api.unsendOutbox, $t('mail.outbox.cancelled'))">
              {{ $t('mail.outbox.cancel') }}
            </button>
          </template>
          <span v-else class="muted small">{{ $t('reply.panel.sending') }}</span>
        </div>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.list { list-style: none; margin: 0; padding: 8px 12px; }
.item { display: flex; align-items: flex-start; gap: 14px; padding: 11px 6px; border-top: 1px solid var(--border); }
.item:first-child { border-top: 0; }
.main { flex: 1; min-width: 0; cursor: pointer; }
.who { display: flex; align-items: center; gap: 8px; min-width: 0; font-size: 13px; }
.to { color: var(--text); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.state { flex: none; background: var(--surface-3); }
.failed .state { background: var(--danger-soft); color: var(--danger); }
.pending .state, .sending .state { background: var(--accent-soft); color: var(--accent); }
.co { flex: none; }
.subject { margin-top: 2px; font-size: 14px; overflow-wrap: anywhere; }
.snippet { margin-top: 2px; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.err { margin-top: 4px; font-size: 12px; color: var(--danger); overflow-wrap: anywhere; }
.side { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.when { font-size: 12px; }
.tools { display: flex; gap: 6px; }
.small { font-size: 12px; }

@media (max-width: 760px) {
  .item { flex-direction: column; }
  .side { align-items: flex-start; }
}
</style>
