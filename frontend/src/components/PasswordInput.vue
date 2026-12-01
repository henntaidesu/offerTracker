<script setup>
import { ref } from 'vue'

defineProps({ id: String, placeholder: String })
const model = defineModel({ type: String, default: '' })
const emit = defineEmits(['change'])
const shown = ref(false) // dots until the eye is pressed; reset when the page is left
</script>

<template>
  <div class="pw">
    <input :id="id" v-model="model" :type="shown ? 'text' : 'password'" class="input" :placeholder="placeholder"
      autocomplete="new-password" spellcheck="false" @change="emit('change')" @keyup.enter="$event.target.blur()" />
    <button type="button" class="eye" :aria-pressed="shown" :title="shown ? $t('settings.hidePassword') : $t('settings.showPassword')"
      :aria-label="shown ? $t('settings.hidePassword') : $t('settings.showPassword')" @click="shown = !shown">
      <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M1.5 8s2.3-4.5 6.5-4.5S14.5 8 14.5 8s-2.3 4.5-6.5 4.5S1.5 8 1.5 8Z" />
        <circle cx="8" cy="8" r="2" />
        <path v-if="shown" d="m2.5 13.5 11-11" />
      </svg>
    </button>
  </div>
</template>

<style scoped>
.pw { position: relative; flex: 1 1 180px; min-width: 0; }
.pw .input { height: 32px; padding-right: 34px; }
.eye {
  position: absolute; top: 50%; right: 4px; transform: translateY(-50%);
  display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 26px; padding: 0;
  background: transparent; border: 0; border-radius: var(--radius-sm); color: var(--muted); cursor: pointer;
}
.eye:hover, .eye[aria-pressed="true"] { color: var(--text); }
.eye:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
