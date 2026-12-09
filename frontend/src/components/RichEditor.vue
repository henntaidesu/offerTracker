<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

// The text of a mail as rich text, with Gmail's formatting bar. v-model is the HTML; text() gives the same as plain text
// (the text/plain part of the mail, and what drafts are listed by). The server keeps only safe formatting (clean_html)
const html = defineModel({ type: String, default: '' })
defineProps({ placeholder: { type: String, default: '' } })
const { t } = useI18n()

const box = ref(null)
const color = ref('#d93025')

// the selection in the text, kept while the color picker / size menu / link prompt have the focus, and put back before a format
let saved = null
function remember() {
  const sel = window.getSelection()
  if (sel.rangeCount && box.value?.contains(sel.getRangeAt(0).commonAncestorContainer)) saved = sel.getRangeAt(0).cloneRange()
}
function restore() {
  if (!saved) return
  const sel = window.getSelection()
  sel.removeAllRanges()
  sel.addRange(saved)
}

onMounted(() => {
  box.value.innerHTML = html.value
  document.addEventListener('selectionchange', remember)
})
onBeforeUnmount(() => document.removeEventListener('selectionchange', remember))
// a draft loaded after the editor opened: shown, unless it is what the editor itself just reported
watch(html, (v) => {
  if (box.value && v !== box.value.innerHTML) box.value.innerHTML = v
})

const sync = () => (html.value = box.value.innerHTML)

function run(command, value = null) {
  box.value.focus()
  restore()
  document.execCommand('styleWithCSS', false, command === 'foreColor')
  document.execCommand(command, false, value)
  sync()
}

function link() {
  const url = window.prompt(t('mail.editor.linkPrompt'), 'https://')
  if (url && /^(https?:|mailto:)/i.test(url.trim())) run('createLink', url.trim())
}

const SIZES = [{ v: '2', k: 'small' }, { v: '3', k: 'normal' }, { v: '5', k: 'large' }, { v: '6', k: 'huge' }]

// Ctrl+B / I / U as in Gmail (the browser does them too, the bar only has to learn of the change)
function onKey(e) {
  if ((e.ctrlKey || e.metaKey) && ['b', 'i', 'u'].includes(e.key.toLowerCase())) queueMicrotask(sync)
}

defineExpose({
  text: () => (box.value?.innerText ?? '').replace(/ /g, ' ').replace(/\n{3,}/g, '\n\n'),
  focus: (atStart = false) => {
    box.value?.focus()
    if (atStart && box.value) {
      saved = document.createRange()
      saved.setStart(box.value, 0)
      saved.collapse(true)
      restore()
    }
  },
})
</script>

<template>
  <div class="rich">
    <div ref="box" class="area" contenteditable="true" :data-placeholder="placeholder" @input="sync" @keydown="onKey" @blur="sync" />
    <div class="bar" @mousedown.prevent>
      <button type="button" :title="$t('mail.editor.bold')" @click="run('bold')"><b>B</b></button>
      <button type="button" :title="$t('mail.editor.italic')" @click="run('italic')"><i>I</i></button>
      <button type="button" :title="$t('mail.editor.underline')" @click="run('underline')"><u>U</u></button>
      <button type="button" :title="$t('mail.editor.strike')" @click="run('strikeThrough')"><s>S</s></button>
      <span class="sep" />
      <select class="size" :title="$t('mail.editor.size')" @change="run('fontSize', $event.target.value); $event.target.value = ''">
        <option value="" hidden>{{ $t('mail.editor.size') }}</option>
        <option v-for="s in SIZES" :key="s.v" :value="s.v">{{ $t(`mail.editor.sizes.${s.k}`) }}</option>
      </select>
      <label class="color" :title="$t('mail.editor.color')">
        <span class="swatch" :style="{ borderBottomColor: color }">A</span>
        <input v-model="color" type="color" @change="run('foreColor', color)" />
      </label>
      <span class="sep" />
      <button type="button" :title="$t('mail.editor.numbered')" @click="run('insertOrderedList')">1.</button>
      <button type="button" :title="$t('mail.editor.bulleted')" @click="run('insertUnorderedList')">•</button>
      <button type="button" :title="$t('mail.editor.outdent')" @click="run('outdent')">⇤</button>
      <button type="button" :title="$t('mail.editor.indent')" @click="run('indent')">⇥</button>
      <button type="button" :title="$t('mail.editor.quote')" @click="run('formatBlock', 'blockquote')">❝</button>
      <span class="sep" />
      <button type="button" :title="$t('mail.editor.link')" @click="link">🔗</button>
      <button type="button" :title="$t('mail.editor.clear')" @click="run('removeFormat')">T̸</button>
    </div>
  </div>
</template>

<style scoped>
.rich { display: flex; flex-direction: column; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--surface); }
.rich:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.area {
  min-height: 240px; max-height: 52vh; overflow-y: auto; padding: 10px 12px; outline: 0;
  font-size: 13.5px; line-height: 1.7; color: var(--text); overflow-wrap: anywhere;
}
.area:empty::before { content: attr(data-placeholder); color: var(--muted); }
.area :deep(blockquote) { margin: 0 0 0 .8ex; padding-left: 1ex; border-left: 2px solid var(--border-strong); color: var(--text-2); }
.area :deep(a) { color: var(--accent); }
.area :deep(ul), .area :deep(ol) { margin: 4px 0; padding-left: 26px; }
.bar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 2px; padding: 4px 6px;
  border-top: 1px solid var(--border); background: var(--surface-2); border-radius: 0 0 var(--radius-sm) var(--radius-sm);
}
.bar button, .size, .color {
  height: 26px; min-width: 28px; padding: 0 6px; border: 0; border-radius: 4px; background: transparent;
  color: var(--text-2); font: 13px var(--font); cursor: pointer;
}
.bar button:hover, .size:hover, .color:hover { background: var(--surface-3); color: var(--text); }
.size { width: auto; }
.color { position: relative; display: inline-flex; align-items: center; justify-content: center; }
.swatch { font-weight: 700; border-bottom: 3px solid; line-height: 1.1; }
.color input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.sep { width: 1px; height: 16px; margin: 0 4px; background: var(--border-strong); }
</style>
