<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatDate, formatSalary } from '../constants'

defineProps({ postings: { type: Array, required: true } })
const open = ref(null) // id of the expanded posting
const { t } = useI18n()

const man = (yen) => (yen ? `${formatSalary({ salary_min: yen, salary_max: yen })}${t('offerCards.postings.perMonth')}` : '—')
</script>

<template>
  <div class="card">
    <div class="card-head"><h2>{{ $t('offerCards.postings.title') }}</h2><span class="muted num">{{ postings.length }}</span></div>
    <div class="card-body">
      <ul class="list">
        <li v-for="p in postings" :key="p.id">
          <button class="row" @click="open = open === p.id ? null : p.id">
            <span class="title">{{ p.title || $t('offerCards.postings.untitled') }}</span>
            <span class="salary num">{{ man(p.salary_monthly) }}</span>
            <span class="chev" :class="{ on: open === p.id }">›</span>
          </button>
          <div v-if="open === p.id" class="detail">
            <pre>{{ p.summary }}</pre>
            <div class="meta">
              <span class="muted">{{ $t('offerCards.postings.dates', { published: formatDate(p.published_at), fetched: formatDate(p.fetched_at) }) }}</span>
              <a v-if="p.url" :href="p.url" target="_blank" rel="noopener" class="link">{{ $t('offerCards.postings.openSource') }}</a>
            </div>
          </div>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.list { list-style: none; margin: 0; padding: 0; }
.list li + li { border-top: 1px solid var(--border); }
.row {
  width: 100%; display: flex; align-items: center; gap: 10px; padding: 10px 4px;
  background: none; border: 0; color: var(--text); font: inherit; text-align: left; cursor: pointer;
}
.row:hover .title { color: var(--accent); }
.title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.salary { color: var(--ok); white-space: nowrap; }
.chev { color: var(--muted); transition: transform .15s; }
.chev.on { transform: rotate(90deg); }
.detail { padding: 0 4px 12px; }
pre {
  margin: 0; white-space: pre-wrap; word-break: break-word; font: 13px/1.7 var(--font); color: var(--text-2);
  background: var(--surface-2); border-radius: 6px; padding: 10px 12px;
}
.meta { display: flex; justify-content: space-between; gap: 8px; margin-top: 8px; font-size: 12px; flex-wrap: wrap; }
.link { color: var(--accent); }
</style>
