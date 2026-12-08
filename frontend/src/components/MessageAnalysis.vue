<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import ReplyButton from './ReplyButton.vue'
import ReplyDialog from './ReplyDialog.vue'
import AnalysisScheduleDialog from './AnalysisScheduleDialog.vue'
import { api } from '../api'
import { analyses, analyzeOffer, analyzing, confirmAction, decideSchedule, scheduleAction, globalJob, loadAnalysis, loadGlobalJob, myAddresses } from '../analysis'
import { confirmDialog } from '../confirm'
import { outbox, refreshOutbox } from '../outbox'
import { SCHEDULE_MAP, formatDate, formatDateTime, localNow, scheduleTime } from '../constants'
import { toast } from '../toast'

// The AI 分析 of a company, shown in both the 消息 tab and the 邮件 tab (it is one analysis): AI reads the messages and the
// mails together and lists what is still to do, most urgent first, and what only waits for the company. An item points back to the
// message or mail it comes from (the other tab is opened for one that is not here) and, when it is a reply, carries the AI 回复 button.
// The analysis is saved and grows: a run hands the AI only the messages and mails it has not read yet (从头分析 hands it all again).
// Each to-do is confirmed (已确认) on its own, which folds its card (it can be opened again or taken back). The 日程 the AI found
// (interviews, 说明会, deadlines ... that are still ahead) are cards of their own: 加入日程 puts one into the company's 日程, 忽略 sets it aside
const props = defineProps({
  offer: { type: Object, required: true },
  tab: { type: String, required: true }, // the tab it is shown in: 'analysis' (its own page of the company) | 'messages' | 'mail'
})
const emit = defineEmits(['goto', 'update:offer'])
const { t } = useI18n()
const router = useRouter()

const TAB_OF = { message: 'messages', mail: 'mail' }
const messages = computed(() => props.offer.messages ?? [])
const mails = computed(() => props.offer.emails ?? [])
const mine = ref([]) // my own mail address: a mail from it is my reply

const result = computed(() => analyses[props.offer.id])
const own = computed(() => !!analyzing[props.offer.id]) // a run of this page is going
// the global 分析 is working on this company
const byAll = computed(() => globalJob.value?.state === 'running' && globalJob.value.running.some((o) => o.id === props.offer.id))
const busy = computed(() => own.value || byAll.value)
const schedules = computed(() => result.value?.schedules ?? [])
// to confirm: the to-dos not confirmed yet and the 日程 not decided on (one that is in the 日程 already needs nothing)
const pending = computed(() => (result.value?.actions.filter((a) => !a.confirmed_at).length ?? 0) + schedules.value.filter((s) => !s.state && !s.duplicate).length)
const open = reactive({}) // confirmed cards that were opened again to read (action id -> true)
const confirming = reactive({}) // action ids whose confirmation is being saved
const deciding = reactive({}) // ids of the 日程 whose adding / ignoring is being saved
// messages and mails the AI has not read yet (an analysis lists the ids it has read; a sync or a fetch brings in new ones)
const newer = computed(() => {
  const read = result.value?.analyzed
  const seen = { message: new Set(read?.message), mail: new Set(read?.mail) }
  return messages.value.filter((m) => !seen.message.has(m.id)).length + mails.value.filter((m) => !seen.mail.has(m.id)).length
})
const basis = computed(() =>
  [
    result.value.analyzed?.message?.length && t('analyze.nMessages', { n: result.value.analyzed.message.length }),
    result.value.analyzed?.mail?.length && t('analyze.nMails', { n: result.value.analyzed.mail.length }),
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
// a to-do that is done by writing to the company (主动联系, or one a video asked for) gets an AI mail of its own
const canMail = (a) => !canReply(a) && (a.kind === 'contact' || (a.source === 'media' && a.kind === 'reply'))
const mailing = ref(null) // the to-do the AI mail dialog is open for
// a draft saved for a to-do (its 关联待办), or for the mail / message a reply to-do answers: opened again, not written anew
const draftOf = (a) =>
  (outbox[props.offer.id] ?? []).find((i) => i.status === 'draft' && i.draft?.action_id === a.id) ??
  (canReply(a) ? (outbox[props.offer.id] ?? []).find((i) => i.status === 'draft' && i.kind === a.source && i.ref_id === a.ref_id) : undefined)
const editing = ref(null) // the saved draft opened to go on writing
function closeDraft() {
  editing.value = null
  refreshOutbox(props.offer.id)
}
function closeMail() {
  mailing.value = null
  refreshOutbox(props.offer.id) // a draft saved in the dialog shows on its to-do
}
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

// 加入日程 (a to-do with a date, or a 日程 the AI found) first shows what the AI made of it, to check and correct:
// { id, draft, add(body) } while the dialog is open
const checking = ref(null)

function toCalendar(a) {
  checking.value = { id: a.id, draft: a.draft, add: (body) => scheduleAction(props.offer.id, a.id, body) }
}

// a 日程 the AI found: added to the company's 日程 (after the check), ignored, or taken back from ignored
async function decide(sc, op) {
  if (op === 'add') {
    checking.value = { id: sc.id, draft: sc, add: (body) => decideSchedule(props.offer.id, sc.id, 'add', body) }
    return
  }
  deciding[sc.id] = true
  await decideSchedule(props.offer.id, sc.id, op)
  delete deciding[sc.id]
}

// the dialog's 加入日程: saved as checked; false keeps the dialog open
async function addChecked(body) {
  const { id, add } = checking.value
  deciding[id] = true
  const ok = await add(body)
  if (ok) {
    checking.value = null
    await refreshSchedules()
  }
  delete deciding[id]
  return ok
}

// the company's 日程 and 进展 as they are now, so the 日程 tab counts the one just added
async function refreshSchedules() {
  const offerId = props.offer.id
  try {
    const { schedules: list, events } = await api.getOffer(offerId)
    if (props.offer.id === offerId) emit('update:offer', { ...props.offer, schedules: list, events })
  } catch (e) {
    toast(e.message, 'err')
  }
}

// 从头分析 sends everything to the AI again, so it asks first
async function runFull() {
  if (!(await confirmDialog(t('analyze.fullConfirm'), { title: t('analyze.fullTitle'), okText: t('analyze.runFull') }))) return
  analyzeOffer(props.offer.id, { full: true })
}

onMounted(async () => {
  if (!globalJob.value) loadGlobalJob() // a global run that started before this page was opened
  mine.value = await myAddresses()
})

watch(
  () => props.offer.id,
  (id) => {
    loadAnalysis(id)
    refreshOutbox(id)
  },
  { immediate: true },
)
</script>

<template>
  <section class="analysis">
    <AnalysisScheduleDialog v-if="checking" :draft="checking.draft" :add="addChecked" @close="checking = null" />
    <ReplyDialog v-if="mailing" :offer-id="offer.id" :company="offer.company" kind="mail" :action-id="mailing" @close="closeMail" />
    <ReplyDialog
      v-if="editing" :offer-id="offer.id" :company="offer.company" :kind="editing.kind" :ref-id="editing.ref_id" :saved="editing"
      @close="closeDraft"
    />
    <header>
      <h3>{{ $t('analyze.title') }}</h3>
      <span v-if="own" class="muted hint">{{ $t('analyze.busyHint') }}</span>
      <span v-else-if="byAll" class="muted hint">{{ $t('analyze.busyAll') }}</span>
      <span v-else-if="result && (result.actions.length || schedules.length)" class="hint" :class="pending ? 'muted' : 'ok'">
        {{ pending ? $t('analyze.pending', { n: pending }) : $t('analyze.allConfirmed') }}
      </span>
      <span class="spacer" />
      <button v-if="result" type="button" class="btn ghost sm" :disabled="busy" :title="$t('analyze.fullTip')" @click="runFull">{{ $t('analyze.runFull') }}</button>
      <button v-if="!result" type="button" class="btn primary sm" :disabled="busy" :title="$t('analyze.tip')" @click="analyzeOffer(offer.id)">
        {{ busy ? $t('analyze.running') : $t('analyze.run') }}
      </button>
      <button v-else type="button" class="btn sm" :disabled="busy || !newer" :title="newer ? $t('analyze.tip') : $t('analyze.noNew')" @click="analyzeOffer(offer.id)">
        {{ busy ? $t('analyze.running') : $t('analyze.runNew', { n: newer }) }}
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
            <template v-if="a.on_calendar === 'added'">
              <span class="done-tag">✓ {{ $t('analyze.scheduleAdded') }}</span>
              <RouterLink :to="`/offers/${offer.id}/schedule`" class="link">{{ $t('analyze.viewSchedule') }}</RouterLink>
            </template>
            <span v-else-if="a.on_calendar === 'exists'" class="dup-tag" :title="$t('analyze.scheduleExistsTip')">{{ $t('analyze.scheduleExists') }}</span>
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
              <RouterLink v-if="a.source === 'media'" :to="`/offers/${offer.id}/images`" class="link">{{ $t('analyze.viewVideo') }}</RouterLink>
              <button v-if="draftOf(a)" type="button" class="btn primary sm" :title="formatDateTime(draftOf(a).send_at)" @click="editing = draftOf(a)">
                ✎ {{ $t('analyze.editDraft') }}
              </button>
              <ReplyButton v-else-if="canReply(a)" :offer-id="offer.id" :company="offer.company" :kind="a.source" :ref-id="a.ref_id" />
              <button v-else-if="canMail(a)" type="button" class="btn primary sm" @click="mailing = a.id">✦ {{ $t('analyze.writeMail') }}</button>
              <span class="spacer" />
              <button
                v-if="a.draft" type="button" class="btn sm" :disabled="deciding[a.id]" :title="$t('analyze.addScheduleTip')"
                @click="toCalendar(a)"
              >📅 {{ $t('analyze.addSchedule') }}</button>
              <button v-if="a.confirmed_at" type="button" class="link" :disabled="confirming[a.id]" @click="setConfirmed(a, true)">{{ $t('analyze.unconfirm') }}</button>
              <button v-else type="button" class="btn sm" :disabled="confirming[a.id]" :title="$t('analyze.confirmTip')" @click="setConfirmed(a, false)">
                {{ $t('analyze.confirm') }}
              </button>
            </div>
          </template>
        </li>
      </ol>
      <p v-else-if="!pending" class="none">{{ $t('analyze.none') }}</p>

      <div v-if="schedules.length" class="schedules">
        <h4>{{ $t('analyze.schedules') }}</h4>
        <ol class="actions sched-list">
          <li v-for="sc in schedules" :key="sc.id" :class="{ folded: sc.state }" :style="{ '--c': SCHEDULE_MAP[sc.type]?.color ?? 'var(--muted)' }">
            <div class="top">
              <span class="stype">{{ SCHEDULE_MAP[sc.type]?.label ?? sc.type }}</span>
              <strong class="title">{{ sc.title }}</strong>
              <span class="when num">🕒 {{ formatDate(sc.start_at) }} {{ scheduleTime(sc) }}</span>
              <span v-if="sc.location" class="where muted">📍 {{ sc.location }}</span>
              <template v-if="sc.state === 'added'">
                <span class="done-tag">✓ {{ $t('analyze.scheduleAdded') }}</span>
                <RouterLink :to="`/offers/${offer.id}/schedule`" class="link">{{ $t('analyze.viewSchedule') }}</RouterLink>
              </template>
              <template v-else-if="sc.state === 'ignored'">
                <span class="muted ignored">{{ $t('analyze.scheduleIgnored') }}</span>
                <button type="button" class="link" :disabled="deciding[sc.id]" @click="decide(sc, 'restore')">{{ $t('analyze.restoreSchedule') }}</button>
              </template>
              <span v-else-if="sc.duplicate" class="dup-tag" :title="$t('analyze.scheduleExistsTip')">{{ $t('analyze.scheduleExists') }}</span>
            </div>
            <template v-if="!sc.state">
              <p v-if="sc.quote" class="quote" :title="sc.quote">{{ $t('analyze.quote', { quote: sc.quote }) }}</p>
              <div class="ops">
                <button v-if="itemOf(sc)" type="button" class="link" @click="view(sc)">{{ $t(sc.source === 'mail' ? 'analyze.viewMail' : 'analyze.viewMessage') }}</button>
                <a v-if="sc.url" :href="sc.url" target="_blank" rel="noopener noreferrer" class="link">{{ $t('analyze.openLink') }}</a>
                <span class="spacer" />
                <button type="button" class="link" :disabled="deciding[sc.id]" @click="decide(sc, 'ignore')">{{ $t('analyze.ignoreSchedule') }}</button>
                <button v-if="!sc.duplicate" type="button" class="btn primary sm" :disabled="deciding[sc.id]" :title="$t('analyze.addScheduleTip')" @click="decide(sc, 'add')">
                  {{ $t('analyze.addSchedule') }}
                </button>
              </div>
            </template>
          </li>
        </ol>
      </div>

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

/* the 日程 the AI found: cards like the to-dos, the edge in the colour of the kind of 日程 */
.schedules { margin-top: 14px; }
.sched-list { margin-top: 4px; }
.sched-list > li { border-left-color: var(--c); }
.stype { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: color-mix(in srgb, var(--c) 16%, transparent); color: var(--c); }
.when { flex: none; font-size: 12px; color: var(--text-2); }
.where { min-width: 0; font-size: 12px; overflow-wrap: anywhere; }
.dup-tag { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.ignored { flex: none; font-size: 12px; }
.sched-list > li.folded .stype, .sched-list > li.folded .title, .sched-list > li.folded .when, .sched-list > li.folded .where { opacity: .6; }
.quote {
  margin: 6px 0 0; font-size: 12px; line-height: 1.6; color: var(--muted); overflow-wrap: anywhere;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
}

.none { margin: 12px 0 0; font-size: 13px; color: var(--ok); }
.waiting { margin-top: 12px; }
.waiting ul { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.7; color: var(--text-2); }
footer { display: flex; align-items: center; gap: 12px; margin-top: 12px; }
.note { flex: 1; min-width: 0; font-size: 11px; line-height: 1.6; }
</style>
