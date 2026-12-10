<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { markText } from '../mailThread'
import { toast } from '../toast'
import { dayAgo, dayLabel } from '../timeline'
import { aiOf, analyzeAfterSend, ensureAnalysis, marksOf } from '../analysis'
import AiDigest from './AiDigest.vue'
import MarkedText from './MarkedText.vue'
import OutboxPanel from './OutboxPanel.vue'
import ReplyButton from './ReplyButton.vue'
import ReplyDialog from './ReplyDialog.vue'

// offer.messages comes newest first and is laid out by day, like the 邮件 tab. A message the sync stored is unread until
// it is clicked (or all are read at once)
const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['update:offer'])
const { t } = useI18n()
const route = useRoute()

const unreadCount = computed(() => props.offer.messages.filter((m) => m.unread).length)

const days = computed(() => {
  const out = []
  for (const m of props.offer.messages) {
    const date = m.sent_at?.slice(0, 10) ?? ''
    if (out.at(-1)?.date !== date) out.push({ date, items: [] })
    out.at(-1).items.push(m)
  }
  return out
})

const label = (date) => dayLabel(date, t('offerCards.messages.unknownDate'))
const mine = (m) => m.direction === 'out'
// our own messages always read 我 / Me / 私 in the interface language, whatever sender was stored
const name = (m) => mine(m) ? t('offerCards.messages.me') : (m.sender || t('offerCards.messages.company'))
const initial = (m) => [...name(m)].find((c) => /[\p{L}\p{N}]/u.test(c)) ?? '?'
// a message sits under its day, so it carries only the time of day (none when the site gave a date only)
const clock = (m) => {
  const hm = m.sent_at?.slice(11, 16) ?? ''
  return hm && hm !== '00:00' ? hm : ''
}

function setUnread(ids, flag) {
  emit('update:offer', { ...props.offer, messages: props.offer.messages.map((m) => (ids.includes(m.id) ? { ...m, unread: flag } : m)) })
}

async function markRead(m) {
  if (!m.unread) return
  setUnread([m.id], false)
  try {
    await api.updateMessage(m.id, { read: true })
  } catch (e) {
    setUnread([m.id], true)
    toast(e.message, 'err')
  }
}

// a message is folded to what the AI 分析 says about it (or the start of its text, when it says nothing); 展开原文 (or a
// click anywhere on the folded AI box but its own buttons) shows it all
const expanded = reactive({}) // message id -> true while its text is shown
watch(() => props.offer.id, ensureAnalysis, { immediate: true })

function toggle(m) {
  expanded[m.id] = !expanded[m.id]
  if (expanded[m.id]) markRead(m)
  else if (active.value.msg === m.id) active.value = {}
}
function peek(m, e) {
  if (expanded[m.id]) return
  e.stopPropagation()
  toggle(m)
}

// what the AI says about each message, and its text with the passages its to-dos and 日程 rest on marked; a click on one of
// them in the AI box opens the message and scrolls to its passage
const ais = computed(() => Object.fromEntries(props.offer.messages.map((m) => [m.id, aiOf(props.offer.id, 'message', m.id)])))
const bodies = computed(() => Object.fromEntries(props.offer.messages.map((m) => [m.id, markText(m.body, marksOf(ais.value[m.id]))])))
const active = ref({}) // { msg, id }: the passage looked for last
async function pick(m, id) {
  if (!expanded[m.id]) toggle(m)
  active.value = { msg: m.id, id }
  await nextTick()
  document.querySelector(`#msg-${m.id} mark[data-ids~="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

// the AI 分析 points at the message a to-do comes from: open it, scroll to it and light it up for a moment
const flashing = ref(null)
let flashTimer = null

async function reveal(id) {
  expanded[id] = true
  flashing.value = id
  await nextTick()
  document.getElementById(`msg-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  clearTimeout(flashTimer)
  flashTimer = setTimeout(() => (flashing.value = null), 1800)
}

// the AI 分析 on the 邮件 tab sends here with ?focus=<message id>
onMounted(() => {
  const id = Number(route.query.focus)
  if (id) reveal(id)
})

// a reply that was sent is in the thread and on the 进展 timeline now (the next sync swaps in the site's own copy), and
// the AI 分析 reads it: the to-do it answers is done
async function onReplySent() {
  analyzeAfterSend(props.offer.id)
  try {
    const { events, messages } = await api.getOffer(props.offer.id)
    emit('update:offer', { ...props.offer, events, messages })
  } catch (e) {
    toast(e.message, 'err')
  }
}

// 发消息: a new message in the company's chat on its site (only an offer that came from OfferBox / TechOffer has one)
const SITES = ['offerbox', 'techoffer']
const canMessage = computed(() => SITES.includes(props.offer.external_source) && !!props.offer.external_id)
const composing = ref(false)

async function readAll() {
  const ids = props.offer.messages.filter((m) => m.unread).map((m) => m.id)
  try {
    await api.readMessages(props.offer.id)
    setUnread(ids, false)
    toast(t('offerCards.messages.readAllDone', { n: ids.length }, ids.length))
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="msg-tab">
    <div class="bar">
      <h2>{{ $t('offerCards.messages.title') }}</h2>
      <span class="muted num">{{ offer.messages.length }}</span>
      <span v-if="unreadCount" class="new num">{{ unreadCount }} {{ $t('offerCards.messages.unread') }}</span>
      <span class="actions">
        <button v-if="unreadCount" type="button" class="btn ghost sm" @click="readAll">{{ $t('offerCards.messages.readAll') }}</button>
        <button v-if="canMessage" type="button" class="btn primary sm" :title="$t('reply.compose.newMessageTip')" @click="composing = true">
          ✎ {{ $t('reply.compose.newMessage') }}
        </button>
      </span>
    </div>
    <ReplyDialog v-if="composing" :offer-id="offer.id" :company="offer.company" kind="message" @close="composing = false" />

    <OutboxPanel :offer-id="offer.id" :company="offer.company" kind="message" @sent="onReplySent" />

    <ol class="tl">
      <template v-for="d in days" :key="d.date">
        <li class="day">
          <span class="date">{{ label(d.date) }}</span>
          <span class="ago muted">{{ dayAgo(d.date) }}</span>
        </li>
        <li v-for="m in d.items" :id="`msg-${m.id}`" :key="m.id" class="msg" :class="{ mine: mine(m), unread: m.unread, flash: flashing === m.id }">
          <!-- the entry on the timeline: the dot on the rail and when it was sent -->
          <div class="stamp">
            <span class="dot" />
            <span v-if="clock(m)" class="num muted">{{ clock(m) }}</span>
          </div>
          <article class="card box" @click="markRead(m)">
            <header class="head">
              <span class="avatar">{{ initial(m) }}</span>
              <span class="name">{{ name(m) }}</span>
              <span v-if="m.category" class="tag kind">{{ m.category }}</span>
              <button v-if="m.unread" type="button" class="unread-tag" :title="$t('offerCards.messages.markRead')" @click.stop="markRead(m)">
                {{ $t('offerCards.messages.unread') }}
              </button>
              <span class="spacer" />
              <button type="button" class="btn sm fold" :class="{ on: expanded[m.id] }" @click.stop="toggle(m)">
                {{ expanded[m.id] ? `▴ ${$t('analyze.hideOriginal')}` : `▾ ${$t('analyze.showOriginal')}` }}
              </button>
              <ReplyButton v-if="!mine(m)" :offer-id="offer.id" :company="offer.company" kind="message" :ref-id="m.id" />
            </header>
            <!-- folded, the AI box's items and its link keep their own clicks (they stop it); a click on the rest opens it -->
            <div :class="{ peek: !expanded[m.id] }" :title="expanded[m.id] ? '' : $t('analyze.showOriginal')" @click="peek(m, $event)">
              <AiDigest
                v-if="ais[m.id]" :ai="ais[m.id]" :offer-id="offer.id" :marked="bodies[m.id].found"
                :active="expanded[m.id] && active.msg === m.id ? active.id : ''" @pick="pick(m, $event)"
              />
              <div v-if="!expanded[m.id] && !ais[m.id]" class="text preview">{{ m.body }}</div>
            </div>
            <MarkedText v-if="expanded[m.id]" class="text" :parts="bodies[m.id].parts" :active="active.msg === m.id ? active.id : ''" />
          </article>
        </li>
      </template>
    </ol>
  </div>
</template>

<style scoped>
.bar { display: flex; align-items: baseline; gap: 8px; margin-bottom: 4px; }
.new { padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--accent); color: #fff; }
.actions { margin-left: auto; align-self: center; display: flex; gap: 6px; }

/* the rail runs through every day; a ring marks each day, a dot each message (same as the 邮件 tab) */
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

.msg { position: relative; margin-bottom: 10px; }
.box { padding: 12px 14px; outline: 3px solid transparent; transition: border-color .3s, outline-color .3s; }
.stamp { position: relative; display: flex; align-items: center; gap: 8px; min-height: 20px; margin-bottom: 6px; font-size: 12px; }
.dot {
  position: absolute; left: -24px; top: 5px; width: 10px; height: 10px; border-radius: 50%;
  background: var(--text-2); box-shadow: 0 0 0 3px var(--bg);
}
.msg.mine > .stamp > .dot { background: var(--accent); }
.msg.mine > .box { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); background: color-mix(in srgb, var(--accent) 5%, var(--surface)); }
.msg.flash > .box { border-color: var(--accent); outline: 3px solid var(--accent-soft); }

/* unread: an accent edge on the card, a filled accent dot on the rail and an "unread" pill; a click on the card clears it */
.msg.unread > .box { box-shadow: inset 3px 0 0 var(--accent); cursor: pointer; }
.msg.unread > .stamp > .dot { background: var(--accent); box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--accent-soft); }
.unread-tag {
  flex: none; height: 18px; padding: 0 8px; border: 0; border-radius: 999px; background: var(--accent); color: #fff;
  font: 600 11px var(--font); cursor: pointer;
}
.unread-tag:hover { background: #4a7cf0; }

.head { display: flex; align-items: center; gap: 10px; min-width: 0; }
.avatar {
  flex: none; width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center;
  background: var(--surface-3); color: var(--text-2); font: 600 12px var(--font);
}
.msg.mine > .box .avatar { background: var(--accent-soft); color: var(--accent); }
.name { font-size: 13px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.kind { flex: none; font-size: 11px; padding: 0 7px; }
.spacer { flex: 1; }
.text { margin-top: 8px; font-size: 13px; line-height: 1.75; white-space: pre-wrap; overflow-wrap: anywhere; }
/* folded with nothing from the AI: the first lines of the text */
.preview { color: var(--text-2); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.peek { cursor: pointer; }

@media (max-width: 760px) {
  .tl { padding-left: 22px; }
  .tl::before { left: 5px; }
  .day::before { left: -23px; }
  .dot { left: -21px; }
}
</style>
