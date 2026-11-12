<script setup>
import { computed, ref } from 'vue'
import { formatDateTime } from '../constants'

const props = defineProps({ messages: { type: Array, required: true } })
const PAGE = 10
const shown = ref(PAGE)

// newest first; older ones behind a "show more" button
const visible = computed(() => [...props.messages].reverse().slice(0, shown.value))
</script>

<template>
  <div class="card">
    <div class="card-head"><h2>{{ $t('offerCards.messages.title') }}</h2><span class="muted num">{{ messages.length }}</span></div>
    <div class="card-body">
      <ul class="thread">
        <li v-for="m in visible" :key="m.id" :class="m.direction">
          <div class="head">
            <span class="who">{{ m.sender || (m.direction === 'out' ? $t('offerCards.messages.me') : $t('offerCards.messages.company')) }}</span>
            <span v-if="m.category" class="tag">{{ m.category }}</span>
            <span class="num muted when">{{ formatDateTime(m.sent_at) }}</span>
          </div>
          <div class="body">{{ m.body }}</div>
        </li>
      </ul>
      <button v-if="shown < messages.length" class="btn ghost sm more" @click="shown += PAGE">
        {{ $t('offerCards.messages.more', { n: messages.length - shown }) }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.thread { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.thread li { padding: 10px 12px; border-radius: 8px; background: var(--surface-2); border-left: 3px solid var(--border-strong); }
.thread li.out { background: var(--accent-soft); border-left-color: var(--accent); margin-left: 24px; }
.head { display: flex; align-items: center; gap: 8px; font-size: 12px; margin-bottom: 4px; flex-wrap: wrap; }
.who { color: var(--text-2); font-weight: 500; }
.when { margin-left: auto; }
.body { white-space: pre-wrap; word-break: break-word; font-size: 13px; line-height: 1.7; max-height: 320px; overflow-y: auto; }
.more { margin-top: 10px; width: 100%; }
</style>
