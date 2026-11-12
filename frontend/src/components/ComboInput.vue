<script setup>
import { computed, ref } from 'vue'

// free-text input with an in-page suggestion list (the native <datalist> popup can't be styled)
const model = defineModel({ type: String, default: '' })
const props = defineProps({ options: { type: Array, default: () => [] } })

const open = ref(false)
const active = ref(-1)
const filtered = ref(false) // typing narrows the list; opening it fresh shows everything
const items = computed(() => {
  const q = model.value.trim().toLowerCase()
  return filtered.value && q ? props.options.filter((o) => o.toLowerCase().includes(q)) : props.options
})

function show(all = true) {
  filtered.value = !all
  open.value = true
  active.value = -1
}

function pick(v) {
  model.value = v
  open.value = false
}

function onInput() {
  show(false)
}

function onKey(e) {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    if (!open.value) return show()
    const n = items.value.length
    if (n) active.value = (active.value + (e.key === 'ArrowDown' ? 1 : n - 1)) % n
  } else if (e.key === 'Enter' && open.value && active.value >= 0) {
    e.preventDefault()
    pick(items.value[active.value])
  } else if (e.key === 'Escape') {
    open.value = false
  }
}
</script>

<template>
  <div class="combo">
    <input
      v-model="model" class="input" autocomplete="off"
      @focus="show()" @click="show()" @blur="open = false" @input="onInput" @keydown="onKey"
    />
    <span class="caret" :class="{ up: open }">▾</span>
    <ul v-if="open && items.length" class="menu">
      <li
        v-for="(o, i) in items" :key="o" :class="{ on: i === active, sel: o === model }"
        @mousedown.prevent="pick(o)" @mouseenter="active = i"
      >{{ o }}</li>
    </ul>
  </div>
</template>

<style scoped>
.combo { position: relative; }
.combo .input { width: 100%; padding-right: 26px; }
.caret { position: absolute; right: 10px; top: 50%; transform: translateY(-50%); color: var(--muted); font-size: 12px; pointer-events: none; transition: transform .15s; }
.caret.up { transform: translateY(-50%) rotate(180deg); }
.menu {
  position: absolute; z-index: 30; left: 0; top: calc(100% + 4px); min-width: 100%; max-height: 240px; overflow-y: auto;
  margin: 0; padding: 4px; list-style: none; background: var(--surface-2); border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm); box-shadow: 0 8px 24px rgba(0, 0, 0, .35);
}
.menu li { padding: 6px 10px; border-radius: 4px; font-size: 13px; color: var(--text-2); cursor: pointer; white-space: nowrap; }
.menu li.on { background: var(--surface-3); color: var(--text); }
.menu li.sel { color: var(--accent); }
</style>
