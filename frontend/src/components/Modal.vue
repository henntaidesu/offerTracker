<script setup>
import { onMounted, onUnmounted } from 'vue'

defineProps({ title: String, width: { type: String, default: '640px' } })
const emit = defineEmits(['close'])

// dialogs open on top of each other (an AI mail from the video viewer): Esc closes only the top one
const stack = (window.__modalStack ??= [])
const me = {}
const onKey = (e) => e.key === 'Escape' && stack.at(-1) === me && emit('close')
onMounted(() => {
  stack.push(me)
  window.addEventListener('keydown', onKey)
})
onUnmounted(() => {
  stack.splice(stack.indexOf(me), 1)
  window.removeEventListener('keydown', onKey)
})
</script>

<template>
  <Teleport to="body">
    <div class="overlay" @mousedown.self="emit('close')">
      <div class="dialog" :style="{ maxWidth: width }" role="dialog" aria-modal="true">
        <header>
          <h2>{{ title }}</h2>
          <button class="btn ghost sm" :aria-label="$t('common.close')" @click="emit('close')">✕</button>
        </header>
        <div class="content"><slot /></div>
        <footer v-if="$slots.footer"><slot name="footer" /></footer>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.overlay {
  position: fixed; inset: 0; z-index: 50;
  background: rgba(0, 0, 0, .65);
  backdrop-filter: blur(3px);
  display: flex; align-items: flex-start; justify-content: center;
  padding: 6vh 16px; overflow-y: auto;
}
.dialog {
  width: 100%;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, .6);
}
header { display: flex; align-items: center; justify-content: space-between; padding: 16px 18px; border-bottom: 1px solid var(--border); }
.content { padding: 18px; }
/* a dialog taller than the window keeps its buttons in view (the overlay scrolls) */
footer {
  display: flex; justify-content: flex-end; gap: 8px; padding: 14px 18px; border-top: 1px solid var(--border);
  position: sticky; bottom: 0; z-index: 1; background: var(--surface); border-radius: 0 0 12px 12px;
}
</style>
