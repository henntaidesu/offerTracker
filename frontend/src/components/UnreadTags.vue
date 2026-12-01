<script setup>
import { computed } from 'vue'

// What the company sent that is not opened yet: "新消息 2" and "新邮件 1", each only when there is something. With an id each
// tag links to its tab of the company; without one (inside a link already) they are plain labels.
const props = defineProps({
  id: { type: Number, default: null },
  messages: { type: Number, default: 0 },
  mails: { type: Number, default: 0 },
})

const tags = computed(() => [
  { key: 'messages', n: props.messages, tab: 'messages' },
  { key: 'mails', n: props.mails, tab: 'mail' },
].filter((tag) => tag.n > 0))

// a tag with its own link must not also trigger the row it sits in; a plain label leaves the click to its parent
function onClick(e) {
  if (props.id) e.stopPropagation()
}
</script>

<template>
  <component
    :is="id ? 'RouterLink' : 'span'" v-for="tag in tags" :key="tag.key" :to="id ? `/offers/${id}/${tag.tab}` : undefined"
    class="utag" :title="$t(`offers.unread.${tag.key}Tip`, { n: tag.n })" @click="onClick"
  >
    {{ $t(`offers.unread.${tag.key}`) }} <b class="num">{{ tag.n }}</b>
  </component>
</template>

<style scoped>
/* the same accent pill as the unread counts on the offer page tabs */
.utag { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; font-weight: 500; line-height: 18px; white-space: nowrap; background: var(--accent); color: #fff; }
.utag b { font-weight: 600; }
a.utag:hover { background: #4a7cf0; }
</style>
