<script setup>
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import ResearchCard from '../components/ResearchCard.vue'

const { t } = useI18n()
const company = ref(null) // the benchmark company from settings; '' = not set

onMounted(async () => {
  try {
    company.value = (await api.getSettings()).benchmark_company
  } catch (e) {
    toast(t('settings.loadFailed', { message: e.message }), 'err')
  }
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <RouterLink to="/settings" class="back">← {{ $t('settings.title') }}</RouterLink>
        <h1>{{ company || $t('settings.benchmarkTitle') }}</h1>
      </div>
    </div>
    <div v-if="company === null" class="empty">{{ $t('common.loading') }}</div>
    <div v-else-if="!company" class="card empty">{{ $t('settings.benchmarkNotSet') }}</div>
    <!-- the benchmark need not be an offer: the card reads the benchmark endpoints, id is never used -->
    <ResearchCard v-else :offer="{ id: null, company }" benchmark />
  </div>
</template>

<style scoped>
.back { display: inline-block; color: var(--muted); font-size: 13px; margin-bottom: 6px; }
.back:hover { color: var(--text-2); }
.empty { color: var(--muted); text-align: center; padding: 28px 12px; font-size: 13px; }
</style>
