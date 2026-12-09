<script setup>
import { ref } from 'vue'

// What goes under the text of an answer / forward, as Gmail puts it there: always sent, folded to「…」like Gmail's
// compose window and shown on a click
defineProps({
  quote: { type: String, required: true },
})
const open = ref(false)
</script>

<template>
  <div class="quote">
    <button type="button" class="dots" :class="{ on: open }" :title="open ? $t('mail.compose.quoteHide') : $t('mail.compose.quoteShow')"
      @click="open = !open">···</button>
    <pre v-if="open" class="text">{{ quote }}</pre>
  </div>
</template>

<style scoped>
.quote { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }
.dots {
  height: 18px; padding: 0 8px; border: 1px solid var(--border-strong); border-radius: 4px; background: var(--surface-2);
  color: var(--text-2); font-size: 12px; line-height: 1; letter-spacing: 1px; cursor: pointer;
}
.dots:hover, .dots.on { border-color: var(--accent); color: var(--accent); }
.text {
  align-self: stretch; margin: 0; max-height: 260px; overflow: auto; padding: 10px 12px; border-left: 2px solid var(--border-strong);
  background: var(--surface-2); border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  font: 12.5px/1.65 var(--font); color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere;
}
</style>
