<script setup>
import { useRouter } from 'vue-router'
import { SCHEDULE_MAP } from '../constants'
import { countdown } from '../analysis'

// What the AI 分析 says about one message or mail (analysis.js aiOf): its one-line gist, the to-dos that come from it and the
// 日程 found in it. Shown on the folded card in the 消息 and 邮件 tabs; a click on an item opens the AI 分析 tab to act on it.
const props = defineProps({
  ai: { type: Object, required: true }, // { text, actions, schedules }
  offerId: { type: Number, required: true },
})
const router = useRouter()
const open = () => router.push(`/offers/${props.offerId}/analysis`)
const when = (iso, allDay) => `${iso.slice(5, 10).replace('-', '/')}${allDay || iso.length <= 10 ? '' : ` ${iso.slice(11, 16)}`}`
</script>

<template>
  <div class="ai">
    <p v-if="ai.text" class="gist"><span class="badge">✦ AI</span>{{ ai.text }}</p>
    <ul v-if="ai.actions.length || ai.schedules.length" class="items">
      <li v-for="a in ai.actions" :key="a.id" :class="[a.priority, { done: a.confirmed_at }]" :title="a.detail" @click.stop="open">
        <span class="dot" />
        <span class="kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
        <span class="title">{{ a.title }}</span>
        <span v-if="a.confirmed_at" class="ok">✓ {{ $t('analyze.confirmed') }}</span>
        <span v-else-if="countdown(a)" class="cd num" :class="countdown(a).level">⏱ {{ countdown(a).text }}</span>
      </li>
      <li v-for="sc in ai.schedules" :key="sc.id" :class="{ done: sc.state }" @click.stop="open">
        <span class="dot" :style="{ background: SCHEDULE_MAP[sc.type]?.color }" />
        <span class="kind">{{ SCHEDULE_MAP[sc.type]?.label ?? sc.type }}</span>
        <span class="title">{{ sc.title }}</span>
        <span class="num when">{{ when(sc.start_at, sc.all_day) }}</span>
        <span v-if="sc.state === 'added'" class="ok">✓ {{ $t('analyze.scheduleAdded') }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.ai {
  margin-top: 8px; padding: 8px 10px; border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--accent) 6%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 14%, transparent);
}
.gist { margin: 0; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.badge { display: inline-block; margin-right: 8px; padding: 0 5px; border-radius: 4px; font: 600 10px/16px var(--font); vertical-align: 1px; background: var(--accent-soft); color: var(--accent); }
.items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.gist + .items { margin-top: 6px; padding-top: 6px; border-top: 1px dashed color-mix(in srgb, var(--accent) 18%, transparent); }
.items li { display: flex; align-items: center; gap: 8px; min-width: 0; padding: 2px 4px; margin: 0 -4px; border-radius: 4px; font-size: 12.5px; line-height: 20px; cursor: pointer; }
.items li:hover { background: color-mix(in srgb, var(--accent) 8%, transparent); }
.dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--muted); }
.high .dot { background: var(--danger); }
.medium .dot { background: var(--warn); }
.low .dot { background: var(--accent); }
.kind { flex: none; font-size: 11px; color: var(--muted); }
.title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.done .title, .done .kind { opacity: .55; }
.when { flex: none; font-size: 12px; color: var(--text-2); }
.ok { flex: none; margin-left: auto; font-size: 11px; color: var(--ok); }
.cd { flex: none; margin-left: auto; padding: 0 7px; border-radius: 999px; font-size: 11px; line-height: 18px; white-space: nowrap; background: var(--surface-3); color: var(--text-2); }
.cd.soon { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.cd.urgent, .cd.over { background: var(--danger-soft); color: var(--danger); }
</style>
