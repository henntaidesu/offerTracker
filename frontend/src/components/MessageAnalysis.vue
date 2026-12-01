<script setup>
import { computed } from 'vue'
import ReplyButton from './ReplyButton.vue'
import { analyses, analyzeMessages, analyzing } from '../analysis'
import { formatDateTime } from '../constants'

// The AI 分析 of the 消息 tab: AI reads the messages and lists what is still to do, most urgent first, and what only waits for
// the company. An item points back to the message it comes from and, when it is a reply, carries the AI 回复 button
const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['goto'])

const result = computed(() => analyses[props.offer.id])
const busy = computed(() => !!analyzing[props.offer.id])
// messages that came after the analysis was made (a sync brings them in)
const newer = computed(() => (result.value ? props.offer.messages.filter((m) => m.id > result.value.latest_message_id).length : 0))
// a reply is written to what the company sent, not to the user's own message
const canReply = (a) => a.kind === 'reply' && props.offer.messages.some((m) => m.id === a.message_id && m.direction !== 'out')
</script>

<template>
  <section class="analysis">
    <header>
      <h3>{{ $t('analyze.title') }}</h3>
      <span v-if="!result && !busy" class="muted hint">{{ $t('analyze.hint') }}</span>
      <span v-if="busy" class="muted hint">{{ $t('analyze.busyHint') }}</span>
      <span class="spacer" />
      <button type="button" class="btn sm" :class="{ primary: !result }" :disabled="busy" :title="$t('analyze.tip')" @click="analyzeMessages(offer.id)">
        {{ busy ? $t('analyze.running') : result ? $t('analyze.rerun') : $t('analyze.run') }}
      </button>
    </header>

    <template v-if="result">
      <p v-if="newer" class="stale">{{ $t('analyze.stale', { n: newer }) }}</p>
      <p v-if="result.summary" class="summary">{{ result.summary }}</p>

      <ol v-if="result.actions.length" class="actions">
        <li v-for="(a, i) in result.actions" :key="i" :class="[a.priority, { overdue: a.overdue }]">
          <div class="top">
            <span class="prio">{{ $t(`analyze.priority.${a.priority}`) }}</span>
            <span class="tag kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
            <strong class="title">{{ a.title }}</strong>
            <span v-if="a.due" class="due num" :class="{ over: a.overdue }">
              {{ formatDateTime(a.due) }}<template v-if="a.overdue"> · {{ $t('analyze.overdue') }}</template>
            </span>
          </div>
          <p v-if="a.detail" class="detail">{{ a.detail }}</p>
          <div v-if="a.message_id || a.url || canReply(a)" class="ops">
            <button v-if="a.message_id" type="button" class="link" @click="emit('goto', a.message_id)">{{ $t('analyze.viewMessage') }}</button>
            <a v-if="a.url" :href="a.url" target="_blank" rel="noopener noreferrer" class="link">{{ $t('analyze.openLink') }}</a>
            <ReplyButton v-if="canReply(a)" :offer-id="offer.id" :company="offer.company" kind="message" :ref-id="a.message_id" />
          </div>
        </li>
      </ol>
      <p v-else class="none">{{ $t('analyze.none') }}</p>

      <div v-if="result.waiting.length" class="waiting">
        <h4>{{ $t('analyze.waiting') }}</h4>
        <ul>
          <li v-for="(w, i) in result.waiting" :key="i">{{ w }}</li>
        </ul>
      </div>

      <footer class="muted">{{ $t('analyze.footer', { time: formatDateTime(result.created_at), n: result.message_count }) }}</footer>
    </template>
  </section>
</template>

<style scoped>
.analysis { margin: 8px 0 14px; padding: 10px 14px 12px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--surface); }
header { display: flex; align-items: center; gap: 10px; min-width: 0; }
h3 { margin: 0; font-size: 13px; }
h4 { margin: 0 0 4px; font-size: 12px; font-weight: 600; color: var(--text-2); }
.hint { font-size: 12px; }
.spacer { flex: 1; }

.stale { margin: 10px 0 0; font-size: 12px; color: var(--warn); }
.summary { margin: 10px 0 0; font-size: 13px; line-height: 1.75; overflow-wrap: anywhere; }

/* one to-do per row; the edge shows how urgent it is */
.actions { list-style: none; margin: 12px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.actions > li {
  padding: 10px 12px; border: 1px solid var(--border); border-left: 3px solid var(--muted); border-radius: var(--radius-sm); background: var(--surface-2);
}
.actions > li.high { border-left-color: var(--danger); }
.actions > li.medium { border-left-color: var(--warn); }
.actions > li.low { border-left-color: var(--accent); }
.top { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-width: 0; }
.prio { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--surface-3); color: var(--text-2); }
.high .prio { background: var(--danger-soft); color: var(--danger); }
.medium .prio { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.low .prio { background: var(--accent-soft); color: var(--accent); }
.kind { flex: none; font-size: 11px; padding: 0 7px; }
.title { font-size: 13px; min-width: 0; overflow-wrap: anywhere; }
.due { margin-left: auto; flex: none; font-size: 12px; color: var(--text-2); }
.due.over { color: var(--danger); }
.detail { margin: 6px 0 0; font-size: 12.5px; line-height: 1.7; color: var(--text-2); overflow-wrap: anywhere; white-space: pre-wrap; }
.ops { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin-top: 8px; }
.link { padding: 0; border: 0; background: none; color: var(--accent); font: 12px var(--font); cursor: pointer; }
.link:hover { text-decoration: underline; }

.none { margin: 12px 0 0; font-size: 13px; color: var(--ok); }
.waiting { margin-top: 12px; }
.waiting ul { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.7; color: var(--text-2); }
footer { margin-top: 12px; font-size: 11px; line-height: 1.6; }
</style>
