<script setup>
import { nextTick, ref } from 'vue'

// The "add" control under a group of cards (学歴 or 自己PR). `add(name)` does the work and resolves true on success.
// `kind` picks the wording: entrySheet.<kind>.add / namePlaceholder / confirm.
const props = defineProps({
  kind: { type: String, required: true },
  add: { type: Function, required: true },
})

const open = ref(false)
const name = ref('')
const busy = ref(false)
const input = ref(null)

async function show() {
  open.value = true
  await nextTick()
  input.value?.focus()
}

async function submit() {
  busy.value = true
  try {
    if (await props.add(name.value)) {
      open.value = false
      name.value = ''
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="add">
    <button v-if="!open" class="btn" type="button" @click="show">{{ $t('entrySheet.' + kind + '.add') }}</button>
    <form v-else class="form" @submit.prevent="submit">
      <input
        ref="input" v-model="name" class="input" maxlength="100"
        :placeholder="$t('entrySheet.' + kind + '.namePlaceholder')"
      />
      <button class="btn primary sm" type="submit" :disabled="busy">{{ $t('entrySheet.' + kind + '.confirm') }}</button>
      <button class="btn ghost sm" type="button" @click="open = false">{{ $t('common.cancel') }}</button>
    </form>
  </div>
</template>

<style scoped>
.form { display: flex; align-items: center; gap: 8px; }
.input { max-width: 320px; }
</style>
