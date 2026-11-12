<script setup>
import { computed, nextTick, ref } from 'vue'

// The dashed "add" card at the bottom of a section that holds cards (学歴, 自己PR・志望動機): the whole card is the
// button, and clicking it turns it into a name field. Nothing is preset; the user writes the name.
// `add(kind, name)` does the work and resolves true on success.
const props = defineProps({
  kind: { type: String, required: true }, // card type to create: education / custom
  add: { type: Function, required: true },
})

// wording: entrySheet.education.* for 学歴, entrySheet.module.* for everything else
const prefix = computed(() => (props.kind === 'education' ? 'education' : 'module'))

const open = ref(false)
const name = ref('')
const busy = ref(false)
const input = ref(null)

async function show() {
  name.value = ''
  open.value = true
  await nextTick()
  input.value?.focus()
}

function close() {
  open.value = false
}

async function submit() {
  busy.value = true
  try {
    if (await props.add(props.kind, name.value)) close()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="addcard" :class="{ open }">
    <button v-if="!open" class="trigger" type="button" @click="show">{{ $t(`entrySheet.${prefix}.add`) }}</button>
    <form v-else class="form" @submit.prevent="submit" @keydown.esc="close">
      <input
        ref="input" v-model="name" class="input" maxlength="100"
        :placeholder="$t(`entrySheet.${prefix}.namePlaceholder`)"
      />
      <button class="btn primary sm" type="submit" :disabled="busy">{{ $t(`entrySheet.${prefix}.confirm`) }}</button>
      <button class="btn ghost sm" type="button" @click="close">{{ $t('common.cancel') }}</button>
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
.form { display: flex; align-items: center; gap: 8px; padding: 14px 12px; }
.input { flex: 1; max-width: 720px; }
</style>
