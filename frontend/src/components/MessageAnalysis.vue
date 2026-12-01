<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import ReplyButton from './ReplyButton.vue'
import { analyses, analyzeOffer, analyzing, confirmAction, loadAnalysis, myAddresses } from '../analysis'
import { formatDateTime, localNow } from '../constants'

// The AI 分析 of a company, shown in both the 消息 tab and the 邮件 tab (it is one analysis): AI reads the messages and the
// mails together and lists what is still to do, most urgent first, and what only waits for the company. An item points back to the
// message or mail it comes from (the other tab is opened for one that is not here) and, when it is a reply, carries the AI 回复 button.
// The analysis is saved; each to-do is confirmed (已确认) on its own, which folds its card (it can be opened again or taken back)
const props = defineProps({
  offer: { type: Object, required: true },
  tab: { type: String, required: true }, // the tab it is shown in: 'messages' | 'mail'
})
const emit = defineEmits(['goto'])
const { t } = useI18n()
const router = useRouter()

const TAB_OF = { message: 'messages', mail: 'mail' }
const messages = computed(() => props.offer.messages ?? [])
const mails = computed(() => props.offer.emails ?? [])
const mine = ref([]) // my own mail address: a mail from it is my reply

const result = computed(() => analyses[props.offer.id])
const busy = computed(() => !!analyzing[props.offer.id])
const pending = computed(() => result.value?.actions.filter((a) => !a.confirmed_at).length ?? 0)
const open = reactive({}) // confirmed cards that were opened again to read (action id -> true)
const confirming = reactive({}) // action ids whose confirmation is being saved
// messages and mails that came after the analysis was made (a sync or a fetch brings them in)
const newer = computed(() => {
  if (!result.value) return 0
  return messages.value.filter((m) => m.id > result.value.latest_message_id).length + mails.value.filter((m) => m.id > result.value.latest_mail_id).length
})
const basis = computed(() =>
  [
    result.value.message_count && t('analyze.nMessages', { n: result.value.message_count }),
    result.value.mail_count && t('analyze.nMails', { n: result.value.mail_count }),
  ].filter(Boolean).join(' + '),
)

const itemOf = (a) => (a.source === 'mail' ? mails.value : a.source === 'message' ? messages.value : []).find((m) => m.id === a.ref_id)
// a reply is written to what the company sent, not to the user's own message / mail
const canReply = (a) => {
  const m = itemOf(a)
  return a.kind === 'reply' && !!m && !(a.source === 'mail' ? mine.value.includes(m.sender_addr) : m.direction === 'out')
}
// worked out when shown: a deadline that was ahead when the analysis was made may be behind by now
const overdue = (a) => !a.confirmed_at && !!a.due && (a.due.length <= 10 ? a.due < localNow().slice(0, 10) : a.due < localNow())
const isOpen = (a) => !a.confirmed_at || !!open[a.id]

// a to-do of this tab's kind is scrolled to; one of the other tab opens that tab and scrolls there
function view(a) {
  if (TAB_OF[a.source] === props.tab) emit('goto', a.ref_id)
  else router.push({ path: `/offers/${props.offer.id}/${TAB_OF[a.source]}`, query: { focus: a.ref_id } })
}

async function setConfirmed(a, undo) {
  confirming[a.id] = true
  if (await confirmAction(props.offer.id, a.id, undo)) delete open[a.id] // confirmed: folded; taken back: open anyway
  delete confirming[a.id]
}

onMounted(async () => {
  mine.value = await myAddresses()
})

watch(
  () => props.offer.id,
  (id) => loadAnalysis(id),
  { immediate: true },
)
</script>

<template>
  <section class="analysis">
    <header>
      <h3>{{ $t('analyze.title') }}</h3>
      <span v-if="busy" class="muted hint">{{ $t('analyze.busyHint') }}</span>
      <span v-else-if="result?.actions.length" class="hint" :class="pending ? 'muted' : 'ok'">
        {{ pending ? $t('analyze.pending', { n: pending }) : $t('analyze.allConfirmed') }}
      </span>
      <span class="spacer" />
      <button type="button" class="btn sm" :class="{ primary: !result }" :disabled="busy" :title="$t('analyze.tip')" @click="analyzeOffer(offer.id)">
        {{ busy ? $t('analyze.running') : result ? $t('analyze.rerun') : $t('analyze.run') }}
      </button>
    </header>

    <p v-if="result && newer" class="stale">{{ $t('analyze.stale', { n: newer }) }}</p>

    <template v-if="result">
      <p v-if="result.summary" class="summary">{{ result.summary }}</p>

      <ol v-if="result.actions.length" class="actions">
        <li v-for="a in result.actions" :key="a.id" :class="[a.priority, { overdue: overdue(a), done: a.confirmed_at }]">
          <div class="top">
            <span class="prio">{{ $t(`analyze.priority.${a.priority}`) }}</span>
            <span class="tag kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
            <strong class="title">{{ a.title }}</strong>
            <span v-if="a.due" class="due num" :class="{ over: overdue(a) }">
              {{ formatDateTime(a.due) }}<template v-if="overdue(a)"> · {{ $t('analyze.overdue') }}</template>
            </span>
            <template v-if="a.confirmed_at">
              <span class="done-tag" :title="formatDateTime(a.confirmed_at)">✓ {{ $t('analyze.confirmed') }}</span>
              <button type="button" class="link" @click="open[a.id] = !open[a.id]">{{ open[a.id] ? $t('analyze.fold') : $t('analyze.unfold') }}</button>
            </template>
          </div>
          <template v-if="isOpen(a)">
            <p v-if="a.detail" class="detail">{{ a.detail }}</p>
            <div class="ops">
              <button v-if="itemOf(a)" type="button" class="link" @click="view(a)">{{ $t(a.source === 'mail' ? 'analyze.viewMail' : 'analyze.viewMessage') }}</button>
              <a v-if="a.url" :href="a.url" target="_blank" rel="noopener noreferrer" class="link">{{ $t('analyze.openLink') }}</a>
              <ReplyButton v-if="canReply(a)" :offer-id="offer.id" :company="offer.company" :kind="a.source" :ref-id="a.ref_id" />
              <span class="spacer" />
              <button v-if="a.confirmed_at" type="button" class="link" :disabled="confirming[a.id]" @click="setConfirmed(a, true)">{{ $t('analyze.unconfirm') }}</button>
              <button v-else type="button" class="btn sm" :disabled="confirming[a.id]" :title="$t('analyze.confirmTip')" @click="setConfirmed(a, false)">
                {{ $t('analyze.confirm') }}
              </button>
            </div>
          </template>
        </li>
      </ol>
      <p v-else class="none">{{ $t('analyze.none') }}</p>

      <div v-if="result.waiting.length" class="waiting">
        <h4>{{ $t('analyze.waiting') }}</h4>
        <ul>
          <li v-for="(w, i) in result.waiting" :key="i">{{ w }}</li>
        </ul>
      </div>

      <footer>
        <span class="muted note">{{ $t('analyze.footer', { time: formatDateTime(result.created_at), basis }) }}</span>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.analysis { margin: 8px 0 14px; padding: 10px 14px 12px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--surface); }
header { display: flex; align-items: center; gap: 10px; min-width: 0; }
h3 { margin: 0; font-size: 13px; }
h4 { margin: 0 0 4px; font-size: 12px; font-weight: 600; color: var(--text-2); }
.hint { font-size: 12px; }
.hint.ok { color: var(--ok); }
.spacer { flex: 1; }

.stale { margin: 10px 0 0; font-size: 12px; color: var(--warn); }
.summary { margin: 10px 0 0; font-size: 13px; line-height: 1.75; overflow-wrap: anywhere; }

/* one to-do per row; the edge shows how urgent it is */
.actions { list-style: none; margin: 12px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.actions > li {
  padding: 10px 12px; border: 1px solid var(--border); border-left: 3px solid var(--muted); border-radius: var(--radius-sm); background: var(--surface-2);
}
.actions > li.high, .actions > li.overdue { border-left-color: var(--danger); }
.actions > li.medium { border-left-color: var(--warn); }
.actions > li.low { border-left-color: var(--accent); }
/* a confirmed one is read: folded to its title line, quieter, no urgency colour */
.actions > li.done { border-left-color: var(--muted); }
.actions > li.done .top > :not(.link):not(.done-tag) { opacity: .6; }
.top { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-width: 0; }
.prio { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--surface-3); color: var(--text-2); }
.high .prio { background: var(--danger-soft); color: var(--danger); }
.medium .prio { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.low .prio { background: var(--accent-soft); color: var(--accent); }
.done .prio { background: var(--surface-3); color: var(--text-2); }
.kind { flex: none; font-size: 11px; padding: 0 7px; }
.title { font-size: 13px; min-width: 0; overflow-wrap: anywhere; }
.due { margin-left: auto; flex: none; font-size: 12px; color: var(--text-2); }
.due.over { color: var(--danger); }
.done-tag { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: color-mix(in srgb, var(--ok) 16%, transparent); color: var(--ok); }
.detail { margin: 6px 0 0; font-size: 12.5px; line-height: 1.7; color: var(--text-2); overflow-wrap: anywhere; white-space: pre-wrap; }
.ops { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin-top: 8px; }
.ops .btn { flex: none; }
.link { padding: 0; border: 0; background: none; color: var(--accent); font: 12px var(--font); cursor: pointer; }
.link:hover { text-decoration: underline; }
.link:disabled { opacity: .5; cursor: default; }

.none { margin: 12px 0 0; font-size: 13px; color: var(--ok); }
.waiting { margin-top: 12px; }
.waiting ul { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.7; color: var(--text-2); }
footer { display: flex; align-items: center; gap: 12px; margin-top: 12px; }
.note { flex: 1; min-width: 0; font-size: 11px; line-height: 1.6; }
</style>
