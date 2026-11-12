<script setup>
import { onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { api } from '../api'
import { toast } from '../toast'
import { ES_STATUS_MAP, formatDate, localNow } from '../constants'

const router = useRouter()
const sheets = ref([])
const loading = ref(true)
const creating = ref(false)

// one click makes the sheet (with every built-in field and a first version) and opens it, ready to fill in
async function createSheet() {
  creating.value = true
  try {
    const sheet = await api.createEntrySheet({ title: `ES ${localNow().slice(0, 10)}`, questions: [] })
    await api.createEsVersion(sheet.id, { name: '基础版' })
    router.push(`/entry-sheets/${sheet.id}`)
  } catch (e) {
    toast(e.message, 'err')
    creating.value = false
  }
}

onMounted(async () => {
  try {
    sheets.value = await api.listEntrySheets()
  } catch (e) {
    toast('加载失败：' + e.message, 'err')
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>エントリーシート</h1>
        <p>设问共用，按公司建立版本；内容自动保存，「保存全部修改」留下带时间的记录</p>
      </div>
      <button class="btn primary" type="button" :disabled="creating" @click="createSheet">
        {{ creating ? '创建中…' : '＋ 新建 ES' }}
      </button>
    </div>

    <div v-if="loading" class="empty">加载中…</div>
    <div v-else-if="!sheets.length" class="card empty">还没有 ES。点击右上角「新建 ES」，所有需要填写的内容会直接展开。</div>

    <div v-else class="grid">
      <div v-for="s in sheets" :key="s.id" class="card item">
        <RouterLink :to="`/entry-sheets/${s.id}`" class="item-title">
          <strong>{{ s.title }}</strong>
          <span class="muted">设问 {{ s.question_count }} 条 · 更新 {{ formatDate(s.updated_at) }}</span>
        </RouterLink>
        <ul class="versions">
          <li v-for="v in s.versions" :key="v.id">
            <RouterLink :to="`/entry-sheets/${s.id}?version=${v.id}`" class="ver">
              <span class="badge" :style="{ '--c': ES_STATUS_MAP[v.status].color }">{{ ES_STATUS_MAP[v.status].label }}</span>
              <span class="vname">{{ v.name }}</span>
              <span v-if="v.offer_company" class="muted vo">→ {{ v.offer_company }}</span>
              <span v-if="v.deadline" class="muted num vd">{{ formatDate(v.deadline) }}</span>
            </RouterLink>
          </li>
          <li v-if="!s.versions.length" class="muted small">还没有版本</li>
        </ul>
      </div>
    </div>
  </div>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 14px; }
.item { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.item-title { display: flex; flex-direction: column; gap: 2px; }
.item-title strong { font-size: 15px; overflow-wrap: anywhere; }
.item-title span { font-size: 12px; }
.item-title:hover strong { color: var(--accent); }
.versions { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.ver { display: flex; align-items: center; gap: 8px; padding: 6px 8px; border-radius: var(--radius-sm); font-size: 13px; }
.ver:hover { background: var(--surface-2); }
.vname { font-weight: 500; }
.vo { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.vd { margin-left: auto; font-size: 12px; }
.small { font-size: 12px; }
</style>
