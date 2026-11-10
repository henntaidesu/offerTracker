<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'

const DEGREES = [
  { key: 'bachelor', label: '学士（学部卒）' },
  { key: 'master', label: '修士（大学院 修士了）' },
  { key: 'doctor', label: '博士（大学院 博士了）' },
]

const settings = ref(null)

onMounted(async () => {
  try {
    settings.value = await api.getSettings()
  } catch (e) {
    toast('加载失败：' + e.message, 'err')
  }
})

async function save(patch) {
  try {
    settings.value = await api.saveSettings(patch)
    toast('已保存')
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>设置</h1>
        <p>影响同步时读取的数据</p>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>学历</h2></div>
      <div class="card-body">
        <p class="desc">
          同步 OfferBox 时，会从企业「募集要項」的初任給中选取与你学历对应的薪资，写入 Offer 的「年收」字段。
        </p>
        <div class="options">
          <label v-for="d in DEGREES" :key="d.key" class="opt" :class="{ on: settings.degree === d.key }">
            <input type="radio" name="degree" :value="d.key" :checked="settings.degree === d.key"
              @change="save({ degree: d.key })" />
            {{ d.label }}
          </label>
        </div>
      </div>
    </div>
    <div v-else class="empty">加载中…</div>
  </div>
</template>

<style scoped>
.card { max-width: 640px; }
.desc { margin: 0 0 14px; color: var(--text-2); font-size: 13px; line-height: 1.7; }
.options { display: flex; flex-direction: column; gap: 8px; }
.opt {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
}
.opt:hover { border-color: var(--border-strong); }
.opt.on { border-color: var(--accent); background: var(--accent-soft); }
.opt input { accent-color: var(--accent); margin: 0; }
</style>
