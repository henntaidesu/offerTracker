<script setup>
import { computed } from 'vue'

// Renders report text, turning [n] markers into links to the n-th web source.
const props = defineProps({
  text: { type: String, default: '' },
  sources: { type: Array, default: () => [] },
})

const byN = computed(() => Object.fromEntries(props.sources.map((s) => [s.n, s])))
const parts = computed(() =>
  String(props.text ?? '')
    .split(/(\[\d+\])/)
    .filter(Boolean)
    .map((p) => {
      const m = p.match(/^\[(\d+)\]$/)
      const src = m && byN.value[m[1]]
      return src ? { n: m[1], src } : { text: p }
    }),
)
</script>

<template>
  <span><template v-for="(p, i) in parts" :key="i"><a
    v-if="p.src" :href="p.src.url" target="_blank" rel="noopener" class="cite" :class="{ official: p.src.official }"
    :title="p.src.official ? $t('offerCards.cite.official', { title: p.src.title }) : p.src.title"
  >{{ p.n }}</a><template v-else>{{ p.text }}</template></template></span>
</template>

<style scoped>
.cite {
  display: inline-block; min-width: 16px; height: 16px; padding: 0 4px; margin: 0 1px; border-radius: 4px;
  font: 600 10px/16px var(--mono); text-align: center; vertical-align: 2px;
  background: var(--accent-soft); color: var(--accent);
}
.cite.official { background: color-mix(in srgb, var(--ok) 16%, transparent); color: var(--ok); }
.cite:hover { filter: brightness(1.25); }
</style>
