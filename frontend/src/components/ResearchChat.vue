<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { toast } from '../toast'
import { aiProviderName } from '../constants'

// AI exchanges of a research run as a chat: what was sent, how the model reasoned, what it answered.
// calls are Trace calls (research.py): saved ones carry messages; live ones carry prompt_preview and loadPrompt fetches the rest.
const props = defineProps({
  calls: { type: Array, required: true },
  loadPrompt: { type: Function, default: null }, // (call) => Promise<messages>
  follow: { type: Boolean, default: false }, // keep scrolled to the newest text, as while it is being written
  maxHeight: { type: String, default: '640px' },
})
const { t, te } = useI18n()

const SUMMARY = 'research.stage_summarize'
// initials on the answer's avatar, by the AI that wrote it (aiProviderName)
const AVATAR = { DeepSeek: 'DS', ChatGPT: 'GPT', Gemini: 'GM', AI: 'AI' }
const filter = ref('all')
const prompts = reactive({}) // call id -> full messages, once expanded
const promptOpen = reactive({})
const thinkOpen = reactive({}) // call id -> bool; unset = default (open while thinking, and for the summary)

function backendText(code, params) {
  if (!code) return ''
  const key = `backend.${code}`
  return te(key) ? t(key, params ?? {}) : code
}

const shown = computed(() => {
  const list = [...props.calls].sort((a, b) => a.id - b.id)
  if (filter.value === 'summary') return list.filter((c) => c.stage === SUMMARY)
  if (filter.value === 'extract') return list.filter((c) => c.stage !== SUMMARY)
  if (filter.value === 'error') return list.filter((c) => c.error)
  return list
})
const isDone = (c) => c.done ?? c.seconds != null
const preview = (c) => c.prompt_preview ?? (c.messages?.find((m) => m.role === 'user')?.content ?? '').slice(0, 300)
const promptChars = (c) => c.prompt_chars ?? (c.messages ?? []).reduce((n, m) => n + m.content.length, 0)
const thinking = (c) => !isDone(c) && !c.content
const isThinkOpen = (c) => thinkOpen[c.id] ?? (thinking(c) || c.stage === SUMMARY)
const sec = (s) => (s == null ? '' : s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m${String(Math.round(s % 60)).padStart(2, '0')}s`)

// the answer is JSON: indent it once it is complete
function answer(c) {
  if (!c.content || !isDone(c)) return c.content
  try {
    return JSON.stringify(JSON.parse(c.content.replace(/^```(?:json)?\s*|\s*```$/g, '')), null, 2)
  } catch {
    return c.content
  }
}

async function togglePrompt(c) {
  promptOpen[c.id] = !promptOpen[c.id]
  if (!promptOpen[c.id] || prompts[c.id]) return
  if (c.messages) {
    prompts[c.id] = c.messages
  } else if (props.loadPrompt) {
    try {
      prompts[c.id] = await props.loadPrompt(c)
    } catch (e) {
      promptOpen[c.id] = false
      toast(e.message, 'err')
    }
  }
}

const box = ref(null)
watch(
  () => props.calls.reduce((n, c) => n + (c.reasoning?.length ?? 0) + (c.content?.length ?? 0), props.calls.length),
  async () => {
    if (!props.follow) return
    const el = box.value
    const atBottom = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 80
    await nextTick()
    if (atBottom && box.value) box.value.scrollTop = box.value.scrollHeight
  },
)
</script>

<template>
  <div class="chat-wrap">
    <div class="filters">
      <button v-for="f in ['all', 'summary', 'extract', 'error']" :key="f" class="btn sm" :class="{ ghost: filter !== f }" @click="filter = f">
        {{ $t(`researchCard.log.filter.${f}`) }}
      </button>
    </div>
    <div ref="box" class="chat" :style="{ maxHeight }">
      <div v-if="!shown.length" class="muted small">{{ $t('researchCard.log.noCalls') }}</div>
      <div v-for="c in shown" :key="c.id" class="turn">
        <div class="divider small">
          <span class="tag" :class="{ sum: c.stage === SUMMARY }">{{ backendText(c.stage) }}</span>
          <span class="dlabel">#{{ c.id }} {{ c.label }}</span>
        </div>

        <!-- what was sent -->
        <div class="msg user">
          <div class="bubble">
            <div class="who small">{{ $t('researchCard.chat.sent', { provider: aiProviderName(c.model) }) }}</div>
            <div v-if="!promptOpen[c.id]" class="ptext">{{ preview(c) }}<template v-if="promptChars(c) > preview(c).length">…</template></div>
            <template v-else-if="prompts[c.id]">
              <div v-for="(m, i) in prompts[c.id]" :key="i" class="pmsg">
                <div class="role small">{{ m.role }}</div>
                <pre>{{ m.content }}</pre>
              </div>
            </template>
            <div v-else class="muted small">{{ $t('researchCard.log.loading') }}</div>
            <button class="linkbtn small" @click="togglePrompt(c)">
              {{ promptOpen[c.id] ? $t('researchCard.chat.collapse') : $t('researchCard.chat.expandPrompt', { n: promptChars(c).toLocaleString() }) }}
            </button>
          </div>
        </div>

        <!-- how it reasoned -->
        <div class="msg ai">
          <div class="avatar" :title="aiProviderName(c.model)">{{ AVATAR[aiProviderName(c.model)] }}</div>
          <div class="body">
            <div v-if="c.reasoning || thinking(c)" class="think">
              <button class="thead small" @click="thinkOpen[c.id] = !isThinkOpen(c)">
                <span v-if="thinking(c)" class="dot" />
                {{ thinking(c) ? $t('researchCard.chat.thinking') : $t('researchCard.chat.thought', { t: sec(c.seconds) }) }}
                <span class="caret">{{ isThinkOpen(c) ? '▾' : '▸' }}</span>
              </button>
              <div v-if="isThinkOpen(c) && c.reasoning" class="ttext">{{ c.reasoning }}</div>
            </div>

            <!-- what came back -->
            <div v-if="c.content" class="answer">
              <pre>{{ answer(c) }}</pre>
            </div>
            <div v-else-if="isDone(c) && !c.error" class="muted small">{{ $t('researchCard.chat.empty') }}</div>
            <div v-if="c.error" class="err small">{{ backendText(c.error.code, c.error.params) }}</div>
            <div class="foot small muted">
              {{ c.model }}<template v-if="isDone(c)"> · {{ sec(c.seconds) }}</template>
              <template v-if="c.finish_reason && c.finish_reason !== 'stop'"> · finish_reason: {{ c.finish_reason }}</template>
              <template v-if="!isDone(c) && c.content"> · {{ $t('researchCard.chat.writing') }}</template>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.small { font-size: 12px; }
.filters { display: flex; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }
.chat { overflow-y: auto; padding: 4px 4px 4px 0; display: flex; flex-direction: column; gap: 18px; }
.turn { display: flex; flex-direction: column; gap: 10px; }
.divider { display: flex; align-items: center; gap: 8px; color: var(--muted); min-width: 0; }
.divider::after { content: ''; flex: 1; height: 1px; background: var(--border); min-width: 20px; }
.dlabel { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; max-width: 70%; }
.tag { flex: none; font-size: 11px; padding: 0 6px; border-radius: 4px; background: var(--surface-3); color: var(--muted); }
.tag.sum { background: var(--accent-soft); color: var(--accent); }

.msg { display: flex; gap: 10px; min-width: 0; }
.msg.user { justify-content: flex-end; }
.msg.user .bubble {
  max-width: min(78%, 760px); min-width: 0; padding: 10px 14px; border-radius: 14px 14px 4px 14px;
  background: var(--accent-soft); border: 1px solid color-mix(in srgb, var(--accent) 25%, transparent);
}
.who { color: var(--accent); margin-bottom: 4px; }
.ptext { font-size: 13px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; color: var(--text-2); }
.pmsg + .pmsg { margin-top: 8px; }
.role { color: var(--muted); font-family: var(--mono); margin-bottom: 2px; }
.linkbtn { background: none; border: 0; padding: 0; margin-top: 6px; color: var(--accent); cursor: pointer; }
.linkbtn:hover { text-decoration: underline; }

.avatar {
  flex: none; width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center;
  font-size: 11px; font-weight: 700; background: var(--surface-3); color: var(--accent); border: 1px solid var(--border);
}
.body { flex: 1; min-width: 0; max-width: 900px; display: flex; flex-direction: column; gap: 8px; }
.think { min-width: 0; }
.thead {
  display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 8px; cursor: pointer;
  background: var(--surface-2); border: 1px solid var(--border); color: var(--text-2);
}
.caret { color: var(--muted); }
.ttext {
  margin-top: 8px; padding: 2px 0 2px 12px; border-left: 2px solid var(--border-strong);
  color: var(--muted); font-size: 13px; line-height: 1.7; white-space: pre-wrap; word-break: break-word;
}
.answer pre, .pmsg pre {
  margin: 0; padding: 8px 10px; max-height: 420px; overflow: auto; border-radius: 6px;
  background: var(--surface-2); border: 1px solid var(--border); font-family: var(--mono); font-size: 12px;
  line-height: 1.55; white-space: pre-wrap; word-break: break-word; color: var(--text-2);
}
.pmsg pre { background: var(--surface); max-height: 300px; }
.err { color: var(--danger); }
.foot { margin-top: -2px; }
.dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); animation: pulse 1.2s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: .3; } }
@media (max-width: 560px) {
  .msg.user .bubble { max-width: 92%; }
}
</style>
