<script setup>
const props = defineProps({ modelValue: { type: Number, default: 0 }, editable: Boolean })
const emit = defineEmits(['update:modelValue'])

function pick(n) {
  if (props.editable) emit('update:modelValue', n === props.modelValue ? 0 : n)
}
</script>

<template>
  <span class="stars" :class="{ editable }" :title="$t('offerCards.stars.rating', { n: modelValue })">
    <span v-for="n in 5" :key="n" :class="{ off: n > modelValue }" @click="pick(n)">★</span>
  </span>
</template>

<style scoped>
.editable span { cursor: pointer; font-size: 18px; padding-right: 2px; }
.editable span:hover { color: var(--warn); }
</style>
