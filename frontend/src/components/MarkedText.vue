<script setup>
// The text of a message or mail with web addresses as links and the passages its to-dos and 日程 rest on marked
// (mailThread.js markText); the passage of active is lit up.
defineProps({
  parts: { type: Array, required: true }, // [{ text, href, ids }]
  active: { type: String, default: '' },
})
</script>

<template>
  <div><template v-for="(s, i) in parts" :key="i"><mark v-if="s.ids" :data-ids="s.ids.join(' ')" :class="{ on: s.ids.includes(active) }"><a v-if="s.href" :href="s.href" target="_blank" rel="noopener noreferrer">{{ s.text }}</a><template v-else>{{ s.text }}</template></mark><a v-else-if="s.href" :href="s.href" target="_blank" rel="noopener noreferrer">{{ s.text }}</a><template v-else>{{ s.text }}</template></template></div>
</template>

<style scoped>
a { color: var(--accent); }
a:hover { text-decoration: underline; }
mark {
  padding: 1px 0; border-radius: 3px; color: inherit; scroll-margin: 80px;
  background: color-mix(in srgb, var(--warn) 14%, transparent); box-shadow: inset 0 -2px 0 color-mix(in srgb, var(--warn) 55%, transparent);
  transition: background .3s;
}
mark.on { background: color-mix(in srgb, var(--warn) 32%, transparent); box-shadow: inset 0 -2px 0 var(--warn); animation: pulse 1.2s ease-out 1; }
@keyframes pulse {
  from { box-shadow: 0 0 0 4px color-mix(in srgb, var(--warn) 45%, transparent), inset 0 -2px 0 var(--warn); }
}
</style>
