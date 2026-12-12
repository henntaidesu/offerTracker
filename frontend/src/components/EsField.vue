<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { toast } from '../toast'
import { jaLabel } from '../jaLabels'

// One answer box of an エントリーシート. The parent owns the text and saves it automatically; this only draws it.
const props = defineProps({
  q: { type: Object, required: true },
  text: { type: String, default: '' },
  state: { type: String, default: '' }, // '' = saved, 'pending' / 'saving' = on its way, 'error' = failed
  // set = the box has an AI 生成 button: (current text, extra wish) -> Promise of a text written for the company
  generate: { type: Function, default: null },
  hideName: { type: Boolean, default: false }, // the box's label is left out
  aiInBox: { type: Boolean, default: false }, // the AI 生成 button, the count and the save state sit in the box's bottom-right corner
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

// AI 生成: the button opens a panel where the user says what to change (指导) and starts it; the text comes back as a
// suggestion under the box and replaces the answer only when adopted
const ai = ref({ open: false, busy: false, text: '', wish: '' })
async function runAi() {
  if (ai.value.busy) return
  ai.value.busy = true
  try {
    ai.value.text = await props.generate(props.text, ai.value.wish)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    ai.value.busy = false
  }
}
function closeAi() {
  ai.value = { open: false, busy: false, text: '', wish: ai.value.wish } // the guidance stays for the next time
}
function adopt() {
  emit('input', ai.value.text)
  closeAi()
}
const aiCount = computed(() => [...ai.value.text].length)
const toggleAi = () => (ai.value.open ? closeAi() : (ai.value.open = true))
const inBox = computed(() => props.aiInBox && (props.q.kind === 'text' || props.q.kind === 'textarea'))
</script>

<template>
  <div class="cell" :class="q.kind">
    <div v-if="!(aiInBox && hideName)" class="label">
      <span v-if="!hideName" class="name" :title="jaLabel(q.question)">{{ jaLabel(q.question) || $t('esField.unnamed') }}</span>
      <span v-else />
      <span v-if="!aiInBox" class="right">
        <span v-if="state" class="state" :class="state">{{ state === 'error' ? $t('esField.failed') : $t('esField.saving') }}</span>
        <button
          v-if="generate" class="btn ghost sm ai-btn" :class="{ on: ai.open }" type="button" :title="$t('esField.aiTitle')"
          @click="toggleAi"
        >{{ $t('esField.ai') }}</button>
      </span>
    </div>

    <div v-if="q.kind === 'text' || q.kind === 'textarea'" class="box" :class="{ 'in-box': inBox }">
      <input v-if="q.kind === 'text'" class="input" :value="text" @input="emit('input', $event.target.value)" />
      <textarea
        v-else ref="area" class="textarea" :placeholder="aiInBox ? '' : $t('esField.placeholder')"
        :value="text" @input="emit('input', $event.target.value)"
      />
      <div v-if="inBox" class="corner">
        <span v-if="state" class="state" :class="state">{{ state === 'error' ? $t('esField.failed') : $t('esField.saving') }}</span>
        <span v-if="q.kind === 'textarea'" class="count num">{{ $t('esField.count', { count }, count) }}</span>
        <button
          v-if="generate" class="btn ghost sm ai-btn" :class="{ on: ai.open }" type="button" :title="$t('esField.aiTitle')"
          @click="toggleAi"
        >{{ $t('esField.ai') }}</button>
      </div>
    </div>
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

    <div v-if="q.kind === 'textarea' && !inBox" class="foot">
      <span class="count num">{{ $t('esField.count', { count }, count) }}</span>
    </div>

    <div v-if="ai.open" class="ai-panel">
      <label class="ai-head" :for="`ai-wish-${q.id}`">{{ $t('esField.aiGuide') }}</label>
      <textarea
        :id="`ai-wish-${q.id}`" v-model="ai.wish" class="textarea ai-wish" rows="2" maxlength="1000"
        :placeholder="aiInBox ? '' : $t('esField.aiWish')" @keydown.ctrl.enter.prevent="runAi"
      />
      <template v-if="ai.text">
        <div class="ai-head">
          <span>{{ $t('esField.aiSuggestion') }}</span>
          <span class="count num">{{ $t('esField.count', { count: aiCount }, aiCount) }}</span>
        </div>
        <div class="ai-text">{{ ai.text }}</div>
      </template>
      <div class="ai-actions">
        <button v-if="ai.text" class="btn primary sm" type="button" :disabled="ai.busy" @click="adopt">{{ $t('esField.aiAdopt') }}</button>
        <button class="btn sm" :class="{ primary: !ai.text }" type="button" :disabled="ai.busy" @click="runAi">
          <span v-if="ai.busy" class="spinner" />{{ ai.busy ? $t('esField.aiBusy') : ai.text ? $t('esField.aiRetry') : $t('esField.aiStart') }}
        </button>
        <button class="btn ghost sm" type="button" :disabled="ai.busy" @click="closeAi">{{ ai.text ? $t('esField.aiDiscard') : $t('common.cancel') }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cell {
  display: flex; flex-direction: column; gap: 5px; min-width: 0;
  padding: 10px 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius-sm);
}
.label { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 18px; }
.right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.ai-btn {
  height: 24px; padding: 0 10px; font-size: 12px; font-weight: 600; gap: 6px;
  color: var(--accent); border: 1px solid var(--accent-soft); border-radius: 999px;
}
.ai-btn:hover { background: var(--accent-soft); color: var(--accent); }
.box { position: relative; }
.corner { position: absolute; right: 8px; bottom: 8px; display: flex; align-items: center; gap: 10px; }
.corner .ai-btn { background: var(--surface); }
.corner .ai-btn:hover, .corner .ai-btn.on { background: var(--accent-soft); }
.box.in-box .textarea { padding-bottom: 40px; }
.box.in-box .input { padding-right: 160px; }
.box:has(.input) .corner { top: 50%; bottom: auto; transform: translateY(-50%); }
.ai-panel {
  display: flex; flex-direction: column; gap: 8px; margin-top: 4px; padding: 10px 12px;
  border: 1px dashed var(--accent); border-radius: var(--radius-sm); background: var(--accent-soft);
}
.ai-head { display: flex; justify-content: space-between; font-size: 12px; font-weight: 600; color: var(--accent); }
.ai-text { white-space: pre-wrap; font-size: 13px; line-height: 1.7; color: var(--text); }
.textarea.ai-wish { min-height: 60px; height: 60px; background: var(--surface); resize: vertical; overflow-y: auto; }
.ai-btn.on { background: var(--accent-soft); color: var(--accent); }
.ai-actions .btn { gap: 6px; }
.ai-actions { display: flex; gap: 8px; }
.spinner {
  width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0;
  border: 2px solid var(--surface-3); border-top-color: var(--accent); animation: spin .8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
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
