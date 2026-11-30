<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({ source: String, iconOnly: Boolean })
const { t } = useI18n()

// Platform favicons live in public/sources/; unknown sources fall back to a text tag.
const ICONS = { OfferBox: 'offerbox.png', TechOffer: 'techoffer.png' }
const icon = computed(() => ICONS[props.source])
// 其他 is the stored value for "other" sources; show it translated
const label = computed(() => (props.source === '其他' ? t('common.other') : props.source))
</script>

<template>
  <span v-if="icon" class="source" :title="iconOnly ? source : undefined">
    <img :src="`/sources/${icon}`" :alt="iconOnly ? source : ''" />{{ iconOnly ? '' : source }}
  </span>
  <span v-else-if="source" class="tag">{{ label }}</span>
</template>

<style scoped>
.source { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.source img { width: 16px; height: 16px; border-radius: 3px; flex: none; }
</style>
