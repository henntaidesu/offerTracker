<script setup>
import { computed, nextTick, ref } from 'vue'
import { ES_CARD_KINDS } from '../constants'

// The dashed "add" module at the bottom of a section that holds cards (学歴, 自己PR・志望動機): the whole card is the
// button, and clicking it turns it into a small form. A section with several card types shows a type picker.
// `add(kind, name)` does the work and resolves true on success.
const props = defineProps({
  kinds: { type: Array, required: true }, // card types this section can hold
  add: { type: Function, required: true },
})

// wording: entrySheet.education.* for the 学歴 section, entrySheet.module.* for the mixed one
const prefix = computed(() => (props.kinds.length === 1 && props.kinds[0] === 'education' ? 'education' : 'module'))
const defaultName = (k) => ES_CARD_KINDS[k].defaultName

const open = ref(false)
const kind = ref(props.kinds[0])
const name = ref('')
const busy = ref(false)
const input = ref(null)

async function show() {
  kind.value = props.kinds[0]
  name.value = defaultName(kind.value)
  open.value = true
  await nextTick()
  input.value?.focus()
  input.value?.select()
}

// switching type swaps in the new type's name unless the user already typed their own
function pick(k) {
  if (!name.value.trim() || name.value === defaultName(kind.value)) name.value = defaultName(k)
  kind.value = k
  input.value?.focus()
}

function close() {
  open.value = false
}

async function submit() {
  busy.value = true
  try {
    if (await props.add(kind.value, name.value)) close()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="addcard" :class="{ open }">
    <button v-if="!open" class="trigger" type="button" @click="show">{{ $t(`entrySheet.${prefix}.add`) }}</button>
    <form v-else class="form" @submit.prevent="submit" @keydown.esc="close">
      <div v-if="kinds.length > 1" class="kinds" role="radiogroup" :aria-label="$t('entrySheet.module.pickType')">
        <button
          v-for="k in kinds" :key="k" type="button" class="kind" :class="{ on: kind === k }"
          role="radio" :aria-checked="kind === k" @click="pick(k)"
        >{{ ES_CARD_KINDS[k].label }}</button>
      </div>
      <div class="row">
        <input
          ref="input" v-model="name" class="input" maxlength="100"
          :placeholder="$t(`entrySheet.${prefix}.namePlaceholder`)"
        />
        <button class="btn primary sm" type="submit" :disabled="busy">{{ $t(`entrySheet.${prefix}.confirm`) }}</button>
        <button class="btn ghost sm" type="button" @click="close">{{ $t('common.cancel') }}</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.addcard {
  border: 2px dashed var(--border-strong); border-radius: var(--radius-sm);
  transition: border-color .15s, background .15s;
}
.addcard:hover, .addcard.open { border-color: var(--accent); }
.addcard:hover:not(.open) { background: var(--accent-soft); }
.trigger {
  display: block; width: 100%; padding: 22px 12px;
  border: 0; background: none; color: var(--text-2); font: 500 14px var(--font); cursor: pointer;
}
.addcard:hover .trigger { color: var(--text); }
.form { display: flex; flex-direction: column; gap: 10px; padding: 14px 12px; }
.kinds { display: flex; flex-wrap: wrap; gap: 6px; }
.kind {
  height: 28px; padding: 0 12px; border: 1px solid var(--border-strong); border-radius: 999px;
  background: transparent; color: var(--text-2); font: 500 13px var(--font); cursor: pointer;
}
.kind:hover { color: var(--text); }
.kind.on { background: var(--accent-soft); border-color: var(--accent); color: var(--text); }
.row { display: flex; align-items: center; gap: 8px; }
.input { max-width: 560px; }
</style>
