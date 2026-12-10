<script setup>
import { computed } from 'vue'

// What the company sent that is not opened yet: "新消息 2" and "新邮件 1", and what its AI 分析 still asks for: "待办 5", each
// only when there is something. With an id each tag links to its tab of the company; without one (inside a link already) they
// are plain labels.
const props = defineProps({
  id: { type: Number, default: null },
  messages: { type: Number, default: 0 },
  mails: { type: Number, default: 0 },
  todos: { type: Number, default: 0 },
  // the hover text of the 待办 tag: the offer list counts to-dos and undecided 日程, the overview to-dos only (todosOnlyTip)
  todosTip: { type: String, default: 'todosTip' },
})

const tags = computed(() => [
  { key: 'messages', n: props.messages, tab: 'messages' },
  { key: 'mails', n: props.mails, tab: 'mail' },
  { key: 'todos', n: props.todos, tab: 'analysis' },
].filter((tag) => tag.n > 0))

// a tag with its own link must not also trigger the row it sits in; a plain label leaves the click to its parent
function onClick(e) {
  if (props.id) e.stopPropagation()
}
</script>

<template>
  <component
    :is="id ? 'RouterLink' : 'span'" v-for="tag in tags" :key="tag.key" :to="id ? `/offers/${id}/${tag.tab}` : undefined"
    class="utag" :class="{ todo: tag.key === 'todos' }" :title="$t(`offers.unread.${tag.key === 'todos' ? todosTip : tag.key + 'Tip'}`, { n: tag.n }, tag.n)" @click="onClick"
  >
    {{ $t(`offers.unread.${tag.key}`) }} <b class="num">{{ tag.n }}</b>
  </component>
</template>

<style scoped>
/* the same accent pill as the unread counts on the offer page tabs */
.utag { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; font-weight: 500; line-height: 18px; white-space: nowrap; background: var(--accent); color: #fff; }
.utag b { font-weight: 600; }
a.utag:hover { background: #4a7cf0; }
/* the to-dos in their own colour */
.utag.todo { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
a.utag.todo:hover { background: color-mix(in srgb, var(--warn) 26%, transparent); }
</style>
