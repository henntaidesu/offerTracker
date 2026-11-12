<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

// One answer box of an エントリーシート. The parent owns the text and saves it automatically; this only draws it.
const props = defineProps({
  q: { type: Object, required: true },
  text: { type: String, default: '' },
  state: { type: String, default: '' }, // '' = saved, 'pending' / 'saving' = on its way, 'error' = failed
})
const emit = defineEmits(['input'])

const count = computed(() => [...props.text].length)

// 多选 answers are the chosen options joined by newlines, kept in option order
const chosen = computed(() => props.text.split('\n').filter(Boolean))
function toggle(option) {
  const set = new Set(chosen.value)
  if (!set.delete(option)) set.add(option)
  emit('input', props.q.options.filter((o) => set.has(o)).join('\n'))
}

// 长文本 grows with its content: never shorter than the CSS min-height, never an inner scrollbar
const area = ref(null)
function fit() {
  const el = area.value
  if (!el) return
  const borders = el.offsetHeight - el.clientHeight
  el.style.height = 'auto'
  el.style.height = `${el.scrollHeight + borders}px`
}
watch(() => props.text, () => nextTick(fit)) // typing, switching version, restoring a record
onMounted(() => {
  fit()
  window.addEventListener('resize', fit) // a narrower box wraps into more lines
})
onUnmounted(() => window.removeEventListener('resize', fit))
</script>

<template>
  <div class="cell" :class="q.kind">
    <div class="label">
      <span class="name" :title="q.question">{{ q.question || $t('esField.unnamed') }}</span>
      <span v-if="state" class="state" :class="state">{{ state === 'error' ? $t('esField.failed') : $t('esField.saving') }}</span>
    </div>

    <input v-if="q.kind === 'text'" class="input" :value="text" @input="emit('input', $event.target.value)" />
    <textarea
      v-else-if="q.kind === 'textarea'" ref="area" class="textarea" :placeholder="$t('esField.placeholder')"
      :value="text" @input="emit('input', $event.target.value)"
    />
    <div v-else-if="q.kind === 'choice'" class="opts">
      <label v-for="o in q.options" :key="o" class="opt">
        <input type="radio" :name="`q${q.id}`" :checked="text === o" @change="emit('input', o)" /> {{ o }}
      </label>
    </div>
    <div v-else class="opts">
      <label v-for="o in q.options" :key="o" class="opt">
        <input type="checkbox" :checked="chosen.includes(o)" @change="toggle(o)" /> {{ o }}
      </label>
    </div>

    <div v-if="q.kind === 'textarea'" class="foot">
      <span class="count num">{{ $t('esField.count', { count }) }}</span>
    </div>
  </div>
</template>

<style scoped>
.cell {
  display: flex; flex-direction: column; gap: 5px; min-width: 0;
  padding: 10px 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius-sm);
}
.label { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; min-height: 18px; }
.name { font-size: 13px; font-weight: 600; color: var(--text-2); overflow-wrap: anywhere; line-height: 1.4; }
.state { font-size: 11px; color: var(--muted); white-space: nowrap; }
.state.error { color: var(--danger); }
.input { height: 36px; background: var(--surface); }
.textarea { min-height: 150px; background: var(--surface); resize: none; overflow-y: hidden; }
.opts { display: flex; flex-wrap: wrap; gap: 4px 18px; }
.opt { display: flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
.foot { display: flex; justify-content: flex-end; }
.count { font-size: 12px; color: var(--muted); }
</style>
