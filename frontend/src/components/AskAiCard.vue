<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import { formatFullTime } from '../constants'
import { renderGuide } from '../guideMarkdown'

// 问问 AI of the offer detail page (offer_chat.py), laid out like a chat app: the conversations about this company on the
// left, the open one on the right; 新对话 starts an empty one, which is saved with its first question. The AI reads
// everything the app knows of the company with each question; its answer comes in the response of the question, which
// can take a while. Each conversation answers one question at a time, several can wait at once. The open conversation
// is in the address (?c=id), so a reload keeps it; one still being answered when it is opened is waited for.
const props = defineProps({ offer: { type: Object, required: true } })
const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const POLL_MS = 2500
const SUGGESTIONS = ['next', 'interview', 'risks', 'followUp']
const threads = ref([])
const activeId = ref(null) // the open conversation; null = a new one
const messages = ref([])
const serverRunning = ref(false) // the open conversation has a question being answered (asked elsewhere or before a reload)
const pending = reactive({}) // conversation id (or 'new') -> the question this page sent and waits for
const loading = ref(false)
const draft = ref('')
const list = ref(null)
const input = ref(null)

const key = (id) => id ?? 'new'
const waiting = computed(() => pending[key(activeId.value)] ?? null)
const busy = computed(() => waiting.value !== null || serverRunning.value)
const running = (th) => th.running || th.id in pending

// the AI writes Markdown; renderGuide escapes every piece of text, links open in a new tab
const html = (text) => renderGuide(text, { link: (href) => ({ href, external: true }), image: () => null, alert: (type) => type }).html

function when(iso) {
  const d = new Date(iso)
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  if (d.toDateString() === now.toDateString()) return `${pad(d.getHours())}:${pad(d.getMinutes())}`
  return d.getFullYear() === now.getFullYear() ? `${d.getMonth() + 1}/${d.getDate()}` : `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()}`
}

async function scrollDown() {
  await nextTick()
  if (list.value) list.value.scrollTop = list.value.scrollHeight
}

let alive = true
let timer = null
onBeforeUnmount(() => {
  alive = false
  clearTimeout(timer)
})

async function loadThreads() {
  try {
    threads.value = await api.listOfferChats(props.offer.id)
  } catch (e) {
    toast(e.message, 'err')
  }
}

// shows a conversation (null: a new one) and puts it in the address
async function open(id) {
  clearTimeout(timer)
  activeId.value = id
  serverRunning.value = false
  messages.value = []
  if (String(route.query.c ?? '') !== String(id ?? '')) router.replace({ query: { ...route.query, c: id ?? undefined } })
  if (id == null) {
    nextTick(() => input.value?.focus())
    return
  }
  loading.value = true
  await refresh(id)
  loading.value = false
}

async function refresh(id) {
  clearTimeout(timer)
  try {
    const view = await api.getOfferChat(props.offer.id, id)
    if (!alive || activeId.value !== id) return
    messages.value = view.messages
    threads.value = view.threads
    serverRunning.value = view.running && !(id in pending)
    if (serverRunning.value) timer = setTimeout(() => refresh(id), POLL_MS)
    scrollDown()
  } catch (e) {
    toast(e.message, 'err')
    if (e.status === 404) open(null)
  }
}

watch(() => props.offer.id, async () => {
  await loadThreads()
  const wanted = Number(route.query.c)
  open(threads.value.some((th) => th.id === wanted) ? wanted : null)
}, { immediate: true })

async function ask(text = draft.value) {
  const question = text.trim()
  if (!question || busy.value) return
  const from = activeId.value
  pending[key(from)] = question
  draft.value = ''
  fit()
  scrollDown()
  try {
    const view = await api.askOfferChat(props.offer.id, question, from)
    if (!alive) return
    threads.value = view.threads
    // still looking at the conversation the question was asked in: show the answer (a new one now has its id)
    if (activeId.value === from) {
      delete pending[key(from)]
      activeId.value = view.thread_id
      messages.value = view.messages
      if (from == null) router.replace({ query: { ...route.query, c: view.thread_id } })
      scrollDown()
    }
  } catch (e) {
    if (!alive) return
    toast(e.message, 'err')
    if (activeId.value === from && !draft.value) draft.value = question // the question was not kept: it is back in the box
  } finally {
    delete pending[key(from)]
    nextTick(() => {
      fit()
      input.value?.focus()
    })
  }
}

function onKey(e) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    ask()
  }
}

// the box grows with its text, up to a limit
function fit() {
  const el = input.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 200)}px`
}

async function remove(th) {
  if (!(await confirmDialog(t('offerDetail.ask.deleteConfirm', { title: th.title }), { title: t('offerDetail.ask.delete'), okText: t('common.delete'), danger: true }))) return
  try {
    threads.value = await api.deleteOfferChat(props.offer.id, th.id)
    if (activeId.value === th.id) open(null)
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text)
    toast(t('offerDetail.ask.copied'))
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="card ask">
    <aside class="side">
      <button class="btn new" type="button" :class="{ on: activeId == null }" @click="open(null)">
        <span aria-hidden="true">＋</span> {{ $t('offerDetail.ask.new') }}
      </button>
      <div class="side-label muted">{{ $t('offerDetail.ask.history') }}</div>
      <p v-if="!threads.length && pending.new === undefined" class="muted none">{{ $t('offerDetail.ask.noHistory') }}</p>
      <nav class="threads">
        <!-- a new conversation is saved with its answer; till then its question stands here -->
        <div
          v-if="pending.new !== undefined" class="item" :class="{ on: activeId == null }" role="button" tabindex="0"
          :title="pending.new" @click="open(null)" @keydown.enter="open(null)"
        >
          <span class="spin sm" :title="$t('offerDetail.ask.thinking')" />
          <span class="item-title">{{ pending.new }}</span>
        </div>
        <div
          v-for="th in threads" :key="th.id" class="item" :class="{ on: th.id === activeId }" role="button" tabindex="0"
          :title="th.title" @click="open(th.id)" @keydown.enter="open(th.id)"
        >
          <span v-if="running(th)" class="spin sm" :title="$t('offerDetail.ask.thinking')" />
          <span class="item-title">{{ th.title }}</span>
          <span class="item-time muted num">{{ when(th.updated_at) }}</span>
          <button class="del" type="button" :title="$t('offerDetail.ask.delete')" :aria-label="$t('offerDetail.ask.delete')" @click.stop="remove(th)">✕</button>
        </div>
      </nav>
    </aside>

    <section class="main">
      <div ref="list" class="thread">
        <div v-if="activeId == null && waiting === null" class="welcome">
          <span class="avatar big" aria-hidden="true">✦</span>
          <h3>{{ $t('offerDetail.ask.title') }}</h3>
          <p class="muted">{{ $t('offerDetail.ask.welcome', { company: offer.company }) }}</p>
          <div class="chips">
            <button v-for="k in SUGGESTIONS" :key="k" class="chip" type="button" @click="ask($t(`offerDetail.ask.suggest.${k}`))">
              {{ $t(`offerDetail.ask.suggest.${k}`) }}
            </button>
          </div>
        </div>

        <div v-else class="column">
          <div v-if="loading" class="muted small">…</div>
          <template v-for="m in messages" :key="m.id">
            <div v-if="m.role === 'user'" class="msg me"><div class="bubble">{{ m.content }}</div></div>
            <div v-else class="msg ai">
              <span class="avatar" aria-hidden="true">✦</span>
              <div class="answer">
                <!-- eslint-disable-next-line vue/no-v-html -- renderGuide escapes all text -->
                <div class="md" v-html="html(m.content)" />
                <div class="meta muted">
                  <span>{{ m.model }} · {{ formatFullTime(m.created_at) }}</span>
                  <button class="link" type="button" @click="copy(m.content)">{{ $t('offerDetail.ask.copy') }}</button>
                </div>
              </div>
            </div>
          </template>
          <div v-if="waiting !== null" class="msg me"><div class="bubble">{{ waiting }}</div></div>
          <div v-if="busy" class="msg ai">
            <span class="avatar" aria-hidden="true">✦</span>
            <div class="answer thinking"><span class="spin" aria-hidden="true" />{{ $t('offerDetail.ask.thinking') }}</div>
          </div>
        </div>
      </div>

      <form class="composer" @submit.prevent="ask()">
        <div class="box">
          <textarea
            ref="input" v-model="draft" rows="1" maxlength="4000" :placeholder="$t('offerDetail.ask.placeholder')"
            @keydown="onKey" @input="fit"
          />
          <button class="send" :disabled="busy || !draft.trim()" :title="$t('offerDetail.ask.send')" :aria-label="$t('offerDetail.ask.send')">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 19V5" /><path d="M5 12l7-7 7 7" />
            </svg>
          </button>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.ask { display: grid; grid-template-columns: 248px minmax(0, 1fr); height: max(480px, calc(100vh - 290px)); overflow: hidden; }
.small { font-size: 12px; }

/* conversations */
.side { display: flex; flex-direction: column; gap: 4px; min-height: 0; padding: 12px 10px; border-right: 1px solid var(--border); background: var(--surface-2); }
.new { justify-content: flex-start; gap: 6px; width: 100%; }
.new.on { border-color: var(--accent); }
.side-label { margin: 12px 8px 4px; font-size: 11px; letter-spacing: .04em; }
.none { margin: 4px 8px; font-size: 12px; }
.threads { display: flex; flex-direction: column; gap: 2px; overflow-y: auto; min-height: 0; }
.item {
  position: relative; display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: var(--radius-sm);
  color: var(--text-2); font-size: 13px; cursor: pointer;
}
.item:hover { background: var(--surface-3); color: var(--text); }
.item.on { background: var(--accent-soft); color: var(--text); }
.item-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.item-time { flex: none; font-size: 11px; }
.del { display: none; flex: none; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 4px; background: none; color: var(--muted); font-size: 11px; cursor: pointer; }
.del:hover { color: var(--danger); background: var(--danger-soft); }
.item:hover .item-time { display: none; }
.item:hover .del { display: block; }

/* the open conversation */
.main { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.thread { flex: 1; min-height: 0; overflow-y: auto; padding: 24px 24px 8px; }
.column { display: flex; flex-direction: column; gap: 20px; max-width: 820px; margin: 0 auto; }
.welcome { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; height: 100%; text-align: center; padding: 0 16px; }
.welcome h3 { margin: 4px 0 0; font-size: 18px; }
.welcome p { margin: 0 0 8px; max-width: 560px; font-size: 13px; line-height: 1.7; }
.chips { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; max-width: 720px; }
.chip {
  padding: 7px 14px; border: 1px solid var(--border-strong); border-radius: 999px; background: var(--surface-2);
  color: var(--text-2); font: 13px var(--font); cursor: pointer;
}
.chip:hover { color: var(--text); border-color: var(--accent); }

.msg { display: flex; gap: 12px; align-items: flex-start; }
.msg.me { justify-content: flex-end; }
.bubble {
  max-width: 80%; padding: 9px 14px; border-radius: 14px; background: var(--surface-3); border: 1px solid var(--border);
  font-size: 14px; line-height: 1.65; white-space: pre-wrap; overflow-wrap: anywhere;
}
.answer { flex: 1; min-width: 0; padding-top: 3px; font-size: 14px; line-height: 1.75; overflow-wrap: anywhere; }
.avatar { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 50%; background: var(--accent); color: #fff; font-size: 13px; }
.avatar.big { width: 40px; height: 40px; font-size: 18px; }
.meta { display: flex; gap: 12px; align-items: center; margin-top: 8px; font-size: 11px; }
.link { border: 0; background: none; padding: 0; color: var(--text-2); font: inherit; cursor: pointer; }
.link:hover { color: var(--text); text-decoration: underline; }
.thinking { display: flex; align-items: center; gap: 8px; color: var(--text-2); }
.spin { flex: none; width: 12px; height: 12px; border: 2px solid var(--border-strong); border-top-color: var(--accent); border-radius: 50%; animation: spin .8s linear infinite; }
.spin.sm { width: 10px; height: 10px; }
@keyframes spin { to { transform: rotate(360deg); } }

.md :deep(> :first-child) { margin-top: 0; }
.md :deep(> :last-child) { margin-bottom: 0; }
.md :deep(h1), .md :deep(h2), .md :deep(h3), .md :deep(h4) { margin: 16px 0 6px; font-size: 15px; font-weight: 600; }
.md :deep(p) { margin: 6px 0; }
.md :deep(ul), .md :deep(ol) { margin: 6px 0; padding-left: 22px; }
.md :deep(li) { margin: 3px 0; }
.md :deep(code) { padding: 1px 5px; border-radius: 4px; background: var(--surface-3); font: 12.5px var(--mono); }
.md :deep(pre) { padding: 10px 12px; border-radius: var(--radius-sm); background: var(--bg); overflow-x: auto; white-space: pre-wrap; }
.md :deep(pre code) { padding: 0; background: none; }
.md :deep(blockquote) { margin: 6px 0; padding-left: 12px; border-left: 3px solid var(--border-strong); color: var(--text-2); }
.md :deep(table) { border-collapse: collapse; margin: 8px 0; font-size: 13px; }
.md :deep(th), .md :deep(td) { border: 1px solid var(--border); padding: 4px 10px; text-align: left; }
.md :deep(a) { color: var(--accent); }
.md :deep(hr) { border: 0; border-top: 1px solid var(--border); margin: 12px 0; }

/* the question box, under the conversation */
.composer { padding: 8px 24px 18px; }
.box {
  display: flex; align-items: flex-end; gap: 8px; max-width: 820px; margin: 0 auto; padding: 8px 8px 8px 14px;
  border: 1px solid var(--border-strong); border-radius: 14px; background: var(--bg);
}
.box:focus-within { border-color: var(--accent); }
.box textarea {
  flex: 1; min-height: 24px; max-height: 200px; padding: 4px 0; border: 0; outline: 0; resize: none; background: none;
  color: var(--text); font: 14px/1.6 var(--font);
}
.send {
  flex: none; display: grid; place-items: center; width: 32px; height: 32px; border: 0; border-radius: 50%;
  background: var(--accent); color: #fff; cursor: pointer;
}
.send:disabled { background: var(--surface-3); color: var(--muted); cursor: default; }

@media (max-width: 760px) {
  .ask { grid-template-columns: 1fr; grid-template-rows: auto minmax(0, 1fr); }
  .side { max-height: 180px; border-right: 0; border-bottom: 1px solid var(--border); }
}
</style>
