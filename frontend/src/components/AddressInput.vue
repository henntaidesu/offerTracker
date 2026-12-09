<script setup>
import { computed, ref, watch } from 'vue'

// The receivers of a mail as chips, like a mail program: typing an address and pressing Enter / comma / leaving the field
// makes it a chip, Backspace in the empty field takes the last one back, a double click edits one. While typing, the
// addresses the user wrote to or got mail from are suggested. The value is the list as text ('Name <a@b>, c@d'), the
// address still being typed included
const props = defineProps({
  modelValue: { type: String, default: '' },
  contacts: { type: Array, default: () => [] }, // [{name, addr}] from GET /mail/contacts, the most used first
  placeholder: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const ADDRESS_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

// 'a@b, "Sato, Ken" <k@x>' -> ['a@b', '"Sato, Ken" <k@x>']: commas inside quotes or <> do not split
function split(text) {
  const out = []
  let cur = ''
  let quoted = false
  let angle = false
  for (const ch of text) {
    if (ch === '"') quoted = !quoted
    else if (ch === '<' && !quoted) angle = true
    else if (ch === '>' && !quoted) angle = false
    if (!quoted && !angle && /[,;\n]/.test(ch)) {
      if (cur.trim()) out.push(cur.trim())
      cur = ''
    } else cur += ch
  }
  if (cur.trim()) out.push(cur.trim())
  return out
}

const addrOf = (entry) => (entry.match(/<([^>]*)>/)?.[1] ?? entry).trim().toLowerCase()
const nameOf = (entry) => (entry.includes('<') ? entry.slice(0, entry.indexOf('<')).trim().replace(/^"|"$/g, '') : '')
const valid = (entry) => ADDRESS_RE.test(addrOf(entry))
const format = (c) => (!c.name ? c.addr : /[,;<>"]/.test(c.name) ? `"${c.name.replace(/"/g, '')}" <${c.addr}>` : `${c.name} <${c.addr}>`)

const chips = ref(split(props.modelValue))
const text = ref('')
const inputEl = ref(null)
const open = ref(false)
const active = ref(0)

const current = () => [...chips.value, text.value.trim()].filter(Boolean).join(', ')
watch(() => props.modelValue, (v) => {
  if (v !== current()) {
    chips.value = split(v)
    text.value = ''
  }
})
const sync = () => emit('update:modelValue', current())

const chosen = computed(() => new Set(chips.value.map(addrOf)))
const suggestions = computed(() => {
  const q = text.value.trim().toLowerCase()
  if (!q) return []
  return props.contacts
    .filter((c) => !chosen.value.has(c.addr) && (c.addr.includes(q) || c.name.toLowerCase().includes(q)))
    .slice(0, 8)
})
watch(suggestions, () => (active.value = 0))

function commit() {
  const parts = split(text.value)
  if (parts.length) chips.value = [...chips.value, ...parts.filter((p) => !chosen.value.has(addrOf(p)) || !valid(p))]
  text.value = ''
  sync()
}

function pick(c) {
  if (!chosen.value.has(c.addr)) chips.value = [...chips.value, format(c)]
  text.value = ''
  open.value = false
  sync()
  inputEl.value?.focus()
}

function remove(i) {
  chips.value = chips.value.filter((_, j) => j !== i)
  sync()
}

function edit(i) {
  if (text.value.trim()) commit()
  text.value = chips.value[i]
  remove(i)
  inputEl.value?.focus()
}

function onInput() {
  open.value = true
  if (/[,;\n]/.test(text.value) && split(text.value).length) commit() // a pasted list, or a typed comma
  else sync()
}

function onKey(e) {
  const list = suggestions.value
  if (open.value && list.length && e.key === 'ArrowDown') {
    e.preventDefault()
    active.value = (active.value + 1) % list.length
  } else if (open.value && list.length && e.key === 'ArrowUp') {
    e.preventDefault()
    active.value = (active.value - 1 + list.length) % list.length
  } else if ((e.key === 'Enter' || e.key === 'Tab') && open.value && list.length) {
    e.preventDefault()
    pick(list[active.value])
  } else if (e.key === 'Enter' && text.value.trim()) {
    e.preventDefault()
    commit()
  } else if (e.key === 'Backspace' && !text.value && chips.value.length) {
    e.preventDefault()
    edit(chips.value.length - 1)
  } else if (e.key === 'Escape' && open.value && list.length) {
    e.stopPropagation() // closes the list, not the dialog
    open.value = false
  }
}

function onBlur() {
  open.value = false
  if (text.value.trim()) commit()
}

defineExpose({ focus: () => inputEl.value?.focus() })
</script>

<template>
  <div class="addr-input input" @click="inputEl?.focus()">
    <span
      v-for="(c, i) in chips" :key="i + c" class="chip" :class="{ bad: !valid(c) }" :title="c"
      @dblclick.stop="edit(i)"
    >
      <span class="label">{{ nameOf(c) || addrOf(c) }}</span>
      <button type="button" class="x" tabindex="-1" :aria-label="$t('common.delete')" @click.stop="remove(i)">✕</button>
    </span>
    <input
      ref="inputEl" v-model="text" class="raw" type="text" autocomplete="off" spellcheck="false"
      :placeholder="chips.length ? '' : placeholder"
      @input="onInput" @keydown="onKey" @blur="onBlur" @focus="open = true"
    />
    <ul v-if="open && suggestions.length" class="suggest" @mousedown.prevent>
      <li v-for="(c, i) in suggestions" :key="c.addr" :class="{ on: i === active }" @click="pick(c)" @mouseenter="active = i">
        <span class="s-name">{{ c.name || c.addr }}</span>
        <span v-if="c.name" class="s-addr muted">{{ c.addr }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.addr-input {
  position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 4px;
  height: auto; min-height: 34px; padding: 3px 6px; cursor: text;
}
.addr-input:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.chip {
  display: inline-flex; align-items: center; gap: 2px; max-width: 100%; height: 24px; padding: 0 2px 0 9px;
  border-radius: 12px; background: var(--surface-3); color: var(--text); font-size: 12.5px;
}
.chip.bad { background: color-mix(in srgb, var(--danger) 18%, transparent); color: var(--danger); }
.chip .label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chip .x {
  flex: none; width: 18px; height: 18px; border: 0; border-radius: 50%; background: transparent; color: var(--muted);
  font-size: 10px; cursor: pointer; padding: 0;
}
.chip .x:hover { background: var(--surface-2); color: var(--text); }
.raw { flex: 1; min-width: 140px; height: 26px; border: 0; outline: 0; background: transparent; color: var(--text); font: inherit; padding: 0 4px; }
.suggest {
  position: absolute; z-index: 5; top: calc(100% + 4px); left: 0; right: 0; max-height: 280px; overflow-y: auto;
  list-style: none; margin: 0; padding: 4px; background: var(--surface); border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm); box-shadow: 0 10px 28px rgba(0, 0, 0, .35);
}
.suggest li { display: flex; align-items: baseline; gap: 8px; padding: 6px 8px; border-radius: 4px; cursor: pointer; min-width: 0; }
.suggest li.on { background: var(--accent-soft); }
.s-name { font-size: 13px; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.s-addr { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
