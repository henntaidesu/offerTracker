<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { toast } from '../toast'
import { buildTimeline } from '../mailThread'
import { parseSchedules } from '../parseSchedule'
import { dayAgo, dayLabel } from '../timeline'
import MailMessage from './MailMessage.vue'
import MessageAnalysis from './MessageAnalysis.vue'
import OutboxPanel from './OutboxPanel.vue'
import ReplyDialog from './ReplyDialog.vue'

const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['update:offer'])
const { t } = useI18n()
const route = useRoute()

const PAGE = 200
const mails = ref(null) // the company's mails with their text; null until loaded
const mine = ref([]) // my own address: a message from it is mine, not the company's
let seq = 0 // a slow answer for another company must not overwrite this one

async function load() {
  const id = props.offer.id
  const mark = ++seq
  mails.value = null
  try {
    const all = []
    for (;;) {
      const res = await api.listMail({ view: 'assigned', offer_id: id, full: 1, limit: PAGE, offset: all.length })
      all.push(...res.items)
      if (!res.items.length || all.length >= res.total) break
    }
    if (mark === seq) {
      mails.value = all
      focusFromRoute()
    }
  } catch (e) {
    if (mark !== seq) return
    toast(e.message, 'err')
    mails.value = props.offer.emails.map((m) => ({ ...m, body: m.snippet })) // the list still shows, with the start of each mail
  }
}

onMounted(async () => {
  load()
  try {
    mine.value = [(await api.getSettings()).logins?.gmail?.email]
  } catch {
    // without it nothing is marked as mine
  }
})
watch(() => props.offer.id, load)

const days = computed(() => (mails.value ? buildTimeline(mails.value, mine.value) : []))
const cutCount = computed(() => days.value.reduce((n, d) => n + d.nodes.reduce((k, x) => k + x.children.length, 0), 0))

// a mail stored by a fetch after the first one is unread until it is opened (clicked) here or on the mail page
const unreadCount = computed(() => mails.value?.filter((m) => m.unread).length ?? 0)

function setUnread(ids, flag) {
  for (const m of mails.value) if (ids.includes(m.id)) m.unread = flag
  emit('update:offer', { ...props.offer, emails: props.offer.emails.map((m) => (ids.includes(m.id) ? { ...m, unread: flag } : m)) })
}

async function markRead(mailId) {
  if (!mails.value.find((m) => m.id === mailId)?.unread) return
  setUnread([mailId], false)
  try {
    await api.updateMail(mailId, { read: true })
  } catch (e) {
    setUnread([mailId], true)
    toast(e.message, 'err')
  }
}

// the other way round: a mail that was read is marked unread again, to come back to it later
async function markUnread(mailId) {
  if (mails.value.find((m) => m.id === mailId)?.unread !== false) return
  setUnread([mailId], true)
  try {
    await api.updateMail(mailId, { read: false })
  } catch (e) {
    setUnread([mailId], false)
    toast(e.message, 'err')
  }
}

async function readAll() {
  const ids = mails.value.filter((m) => m.unread).map((m) => m.id)
  try {
    await api.readMail({ view: 'assigned', offer_id: props.offer.id })
    setUnread(ids, false)
    toast(t('mail.readAllDone', { n: ids.length }))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// 解析日程: the interview / 说明会 times in a mail (its own text, not what it quotes) are added to the 日程 tab
const parsing = ref('') // key of the mail being read

async function parseSchedule(node) {
  const offerId = props.offer.id
  parsing.value = node.key
  const patch = await parseSchedules(props.offer, { text: node.text || node.raw, subject: node.subject, sentAt: node.at })
  parsing.value = ''
  if (patch && props.offer.id === offerId) emit('update:offer', { ...props.offer, ...patch })
}

// a reply that was sent is one of the company's mails now, and is on the 进展 timeline
async function onReplySent() {
  load()
  try {
    const { events, emails } = await api.getOffer(props.offer.id)
    emit('update:offer', { ...props.offer, events, emails })
  } catch (e) {
    toast(e.message, 'err')
  }
}

// a quoted message that is shown elsewhere already points to that card
const flash = ref('')
async function goto(key) {
  flash.value = key
  await nextTick()
  document.getElementById(`mail-${key}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  setTimeout(() => { if (flash.value === key) flash.value = '' }, 1600)
}

// the AI 分析 on the 消息 tab sends here with ?focus=<mail id>: scroll to that mail once the list is on screen
function focusFromRoute() {
  const id = Number(route.query.focus)
  if (id) goto(`m${id}`)
}

const label = (date) => dayLabel(date, t('mail.card.unknownDate'))

// 写邮件: a new mail to the company (not an answer to one), drafted by the AI on request, queued like a reply
const composing = ref(false)
</script>

<template>
  <div class="mail-tab">
    <div class="bar">
      <h2>{{ $t('mail.card.title') }}</h2>
      <span class="muted num">{{ offer.emails.length }}</span>
      <span v-if="unreadCount" class="new num">{{ unreadCount }} {{ $t('mail.card.unread') }}</span>
      <span v-if="cutCount" class="muted small">· {{ $t('mail.card.cutCount', { n: cutCount }) }}</span>
      <span class="actions">
        <button v-if="unreadCount" type="button" class="btn ghost sm" @click="readAll">{{ $t('mail.card.readAll') }}</button>
        <button type="button" class="btn primary sm" :title="$t('reply.compose.newMailTip')" @click="composing = true">✉ {{ $t('reply.compose.newMail') }}</button>
      </span>
    </div>
    <ReplyDialog v-if="composing" :offer-id="offer.id" :company="offer.company" kind="mail" @close="composing = false" />

    <MessageAnalysis v-if="offer.emails.length" tab="mail" :offer="offer" @goto="(id) => goto(`m${id}`)" @update:offer="(o) => emit('update:offer', o)" />

    <OutboxPanel :offer-id="offer.id" kind="mail" @sent="onReplySent" />

    <div v-if="!offer.emails.length" class="card empty">
      <p>{{ $t('mail.card.empty') }}</p>
      <RouterLink to="/mail" class="btn">{{ $t('mail.card.openPage') }}</RouterLink>
    </div>
    <div v-else-if="!mails" class="empty">{{ $t('mail.row.loading') }}</div>
    <template v-else>
      <p v-if="cutCount" class="hint muted">{{ $t('mail.card.cutHint') }}</p>
      <ol class="tl">
        <template v-for="d in days" :key="d.date">
          <li class="day">
            <span class="date">{{ label(d.date) }}</span>
            <span class="ago muted">{{ dayAgo(d.date) }}</span>
          </li>
          <MailMessage
            v-for="n in d.nodes" :key="n.key" :node="n" :flash="flash" :parsing="parsing"
            @goto="goto" @read="markRead(n.mailId)" @unread="markUnread(n.mailId)" @parse="parseSchedule(n)"
          />
        </template>
      </ol>
    </template>
  </div>
</template>

<style scoped>
.bar { display: flex; align-items: baseline; gap: 8px; margin-bottom: 4px; }
.small { font-size: 12px; }
.new { padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--accent); color: #fff; }
.actions { margin-left: auto; align-self: center; display: flex; gap: 6px; }
.hint { margin: 0 0 4px; font-size: 12px; line-height: 1.6; }
.empty p { margin: 0 0 10px; }

/* the rail runs through every day; a ring marks each day, a dot each message (see MailMessage) */
.tl { list-style: none; margin: 0; padding: 0 0 0 28px; position: relative; }
.tl::before { content: ''; position: absolute; left: 8px; top: 18px; bottom: 0; width: 2px; background: var(--border-strong); border-radius: 1px; }
.day { position: relative; display: flex; align-items: baseline; gap: 10px; margin: 18px 0 10px; font-size: 13px; }
.day:first-child { margin-top: 12px; }
.day::before {
  content: ''; position: absolute; left: -26px; top: 3px; width: 14px; height: 14px; border-radius: 50%;
  background: var(--bg); border: 2px solid var(--accent); box-shadow: 0 0 0 3px var(--bg);
}
.date { font-weight: 600; }
.ago { font-size: 12px; }

@media (max-width: 760px) {
  .tl { padding-left: 22px; }
  .tl::before { left: 5px; }
  .day::before { left: -23px; }
  .tl :deep(.dot) { left: -21px; }
}
</style>
