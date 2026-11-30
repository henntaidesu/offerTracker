<script setup>
import { computed, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import { formatDateTime } from '../constants'

// offers = the companies a mail can be assigned to (the mail page); null = the mail belongs to a company already
// (its 邮件 tab), where it can only be taken out again
const props = defineProps({
  mail: { type: Object, required: true },
  offers: { type: Array, default: null },
})
const emit = defineEmits(['assign', 'ignore', 'exclude', 'unexclude', 'read'])

const open = ref(false)
const full = ref(null) // the mail with its text, read when the row is first opened
const loading = ref(false)

async function toggle() {
  open.value = !open.value
  if (open.value && props.mail.unread) emit('read') // opening a mail reads it
  if (!open.value || full.value) return
  loading.value = true
  try {
    full.value = await api.getMail(props.mail.id)
  } catch (e) {
    toast(e.message, 'err')
    open.value = false
  } finally {
    loading.value = false
  }
}

// the text is shown as text only; web addresses in it become links
const URL_RE = /(https?:\/\/[^\s<>"'()[\]（）「」『』、。，]+)/
const parts = computed(() => (full.value?.body ?? '').split(URL_RE))

const offerLabel = (o) => (o.position ? `${o.company} · ${o.position}` : o.company)
const onPick = (e) => emit('assign', e.target.value ? Number(e.target.value) : null)
</script>

<template>
  <li class="mail" :class="{ open, unread: mail.unread, ignored: mail.ignored, excluded: mail.excluded }">
    <div class="row" @click="toggle">
      <div class="main">
        <div class="from">
          <span v-if="mail.unread" class="udot" :title="$t('mail.unreadTip')" />
          <span class="name">{{ mail.sender_name || mail.sender_addr }}</span>
          <span v-if="mail.sender_name" class="addr muted">{{ mail.sender_addr }}</span>
        </div>
        <div class="subject">{{ mail.subject || $t('mail.row.noSubject') }}</div>
        <div v-if="!open" class="snippet muted">{{ mail.snippet }}</div>
      </div>
      <div class="side" @click.stop>
        <span class="when num muted">{{ formatDateTime(mail.sent_at) }}</span>
        <div class="tools">
          <!-- a mail of an excluded sender (the 已剔除 tab) can only be released again -->
          <template v-if="mail.excluded">
            <span class="tag">{{ $t('mail.tabs.excluded') }}</span>
            <button class="btn sm" @click="emit('unexclude')">{{ $t('mail.excluded.release') }}</button>
          </template>
          <template v-else-if="offers">
            <span v-if="mail.assigned_by === 'auto' && mail.offer_id" class="tag auto" :title="$t('mail.row.autoHint')">{{ $t('mail.row.auto') }}</span>
            <select class="select pick" :class="{ on: mail.offer_id }" :value="mail.offer_id ?? ''" @change="onPick">
              <option value="">{{ $t('mail.row.assignTo') }}</option>
              <option v-for="o in offers" :key="o.id" :value="o.id">{{ offerLabel(o) }}</option>
            </select>
            <RouterLink v-if="mail.offer_id" :to="`/offers/${mail.offer_id}/mail`" class="btn ghost sm" :title="$t('mail.row.openCompany')">↗</RouterLink>
            <button v-if="!mail.offer_id" class="btn ghost sm" @click="emit('ignore', !mail.ignored)">
              {{ mail.ignored ? $t('mail.row.restore') : $t('mail.row.ignore') }}
            </button>
            <button v-if="!mail.offer_id && mail.sender_addr" class="btn ghost sm" @click="emit('exclude', mail)">
              {{ $t('mail.exclude.button') }}
            </button>
          </template>
          <button v-else class="btn ghost sm" @click="emit('assign', null)">{{ $t('mail.row.unassign') }}</button>
        </div>
      </div>
    </div>

    <div v-if="open" class="detail">
      <div v-if="loading" class="muted">{{ $t('mail.row.loading') }}</div>
      <div v-else-if="full" class="body">
        <template v-if="full.body"><template v-for="(p, i) in parts" :key="i"><a v-if="i % 2" :href="p" target="_blank" rel="noopener noreferrer">{{ p }}</a><template v-else>{{ p }}</template></template></template>
        <span v-else class="muted">{{ $t('mail.row.noBody') }}</span>
      </div>
    </div>
  </li>
</template>

<style scoped>
.mail { border-top: 1px solid var(--border); }
.mail:first-child { border-top: 0; }
.row { display: flex; align-items: flex-start; gap: 14px; padding: 11px 6px; cursor: pointer; border-radius: var(--radius-sm); }
.row:hover { background: var(--surface-2); }
.main { flex: 1; min-width: 0; }
.from { display: flex; align-items: baseline; gap: 8px; font-size: 13px; min-width: 0; }
.name { color: var(--text); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.addr { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.subject { margin-top: 2px; font-size: 14px; overflow-wrap: anywhere; }
/* unread: an accent dot before the sender and a bolder subject; opening the mail clears it */
.udot { flex: none; align-self: center; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
.mail.unread .subject { font-weight: 600; }
.snippet { margin-top: 2px; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.side { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.when { font-size: 12px; }
.tools { display: flex; align-items: center; gap: 6px; }
.pick { width: 200px; height: 28px; font-size: 12.5px; }
.pick.on { border-color: var(--accent); background: var(--accent-soft); }
.auto { background: var(--accent-soft); color: var(--accent); }
.mail.ignored .subject, .mail.ignored .name, .mail.excluded .subject, .mail.excluded .name { color: var(--muted); font-weight: 400; }
.detail { padding: 4px 8px 16px 6px; }
.body { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.75; max-height: 520px; overflow-y: auto;
  background: var(--surface-2); border-radius: var(--radius-sm); padding: 12px 14px; }
.body a { color: var(--accent); }
.body a:hover { text-decoration: underline; }

@media (max-width: 760px) {
  .row { flex-direction: column; }
  .side { align-items: flex-start; width: 100%; }
  .pick { width: 100%; }
  .tools { width: 100%; }
}
</style>
