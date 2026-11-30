<script setup>
import { computed, ref, watch } from 'vue'

// The company's logo (a small PNG the backend makes from the address the sync stored); without one, or when it cannot be
// loaded, a letter on a color taken from the company name.
const props = defineProps({
  offer: { type: Object, required: true }, // { id, company, logo }
  size: { type: Number, default: 36 },
})

const failed = ref(false)
watch(() => [props.offer.id, props.offer.logo], () => (failed.value = false))

const showImg = computed(() => !!props.offer.logo && !failed.value)
// the first character of the name, not of its legal form: "株式会社ぐるなび" -> ぐ
const initial = computed(() => {
  const name = (props.offer.company || '').replace(/^\s*(株式会社|有限会社|合同会社|[(（]株[)）])\s*/, '')
  return [...name].find((c) => /[\p{L}\p{N}]/u.test(c)) ?? '?'
})
// the same name always gets the same hue
const hue = computed(() => [...(props.offer.company || '')].reduce((h, c) => (h * 31 + c.codePointAt(0)) % 360, 7))
</script>

<template>
  <span class="logo" :style="{ '--s': size + 'px', '--h': hue }" :class="{ letter: !showImg }">
    <img v-if="showImg" :src="`/api/offers/${offer.id}/logo`" alt="" loading="lazy" decoding="async" @error="failed = true" />
    <template v-else>{{ initial }}</template>
  </span>
</template>

<style scoped>
.logo {
  flex: none; width: var(--s); height: var(--s); border-radius: calc(var(--s) * .22); overflow: hidden;
  display: inline-grid; place-items: center; vertical-align: middle;
}
.logo img { width: 100%; height: 100%; object-fit: contain; }
.logo.letter {
  background: hsl(var(--h) 38% 26%); color: hsl(var(--h) 75% 82%);
  font: 600 calc(var(--s) * .42) var(--font);
}
</style>
