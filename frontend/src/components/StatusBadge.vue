<script setup>
import { computed } from 'vue'
import { STATUS_MAP } from '../constants'

const props = defineProps({ status: { type: String, required: true } })
const s = computed(() => STATUS_MAP[props.status] ?? { label: props.status, color: '#8b95a7' })
</script>

<template>
  <span class="badge" :style="{ '--c': s.color }">{{ s.label }}</span>
</template>
