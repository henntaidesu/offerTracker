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
const keyInput = ref('')
const models = ref([])
const modelsError = ref('')

// the model list comes from DeepSeek itself (GET /models), so it follows whatever the account offers
async function loadModels() {
  try {
    models.value = (await api.researchModels()).models
    modelsError.value = ''
  } catch (e) {
    models.value = []
    modelsError.value = e.message
  }
}

onMounted(async () => {
  try {
    settings.value = await api.getSettings()
  } catch (e) {
    toast('加载失败：' + e.message, 'err')
    return
  }
  loadModels()
})

async function save(patch) {
  try {
    settings.value = await api.saveSettings(patch)
    toast('已保存')
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

async function saveKey(key) {
  if (await save({ deepseek_api_key: key })) keyInput.value = ''
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>设置</h1>
        <p>同步与背调相关的配置</p>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>学历</h2></div>
      <div class="card-body">
        <p class="desc">
          同步 OfferBox 时，会从企业「募集要項」的初任給中选取与你学历对应的薪资，写入 Offer 的「月收」字段。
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

    <div v-if="settings" class="card">
      <div class="card-head"><h2>DeepSeek 模型</h2></div>
      <div class="card-body">
        <p class="desc">
          公司背调使用的模型。切换后，之后新做的背调使用所选模型；已有报告保留生成时的模型记录。
        </p>
        <div class="model-row">
          <select class="input" :value="settings.deepseek_model" @change="save({ deepseek_model: $event.target.value })">
            <option v-if="!models.includes(settings.deepseek_model)" :value="settings.deepseek_model">
              {{ settings.deepseek_model }}
            </option>
            <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
          </select>
          <button type="button" class="btn ghost" @click="loadModels">刷新列表</button>
        </div>
        <p v-if="modelsError" class="desc err">{{ modelsError }}</p>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>DeepSeek API Key</h2></div>
      <div class="card-body">
        <p class="desc">
          公司背调使用 DeepSeek 接口。Key 保存在本机数据库中，页面不会回显完整 Key。
        </p>
        <p class="desc">
          当前：<span v-if="settings.deepseek_key" class="num">{{ settings.deepseek_key }}</span>
          <span v-else class="muted">未设置</span>
          <template v-if="settings.deepseek_key_from_env">（来自环境变量 DEEPSEEK_API_KEY，优先于此处设置）</template>
        </p>
        <form class="key-row" @submit.prevent="keyInput.trim() && saveKey(keyInput)">
          <input v-model="keyInput" type="password" class="input" placeholder="sk-..." autocomplete="off" />
          <button class="btn primary" :disabled="!keyInput.trim()">保存</button>
          <button v-if="settings.deepseek_key && !settings.deepseek_key_from_env" type="button" class="btn ghost"
            @click="saveKey('')">清除</button>
        </form>
      </div>
    </div>
    <div v-else class="empty">加载中…</div>
  </div>
</template>

<style scoped>
.card { max-width: 640px; margin-bottom: 16px; }
.key-row { display: flex; gap: 8px; }
.key-row .input { flex: 1; }
.desc { margin: 0 0 14px; color: var(--text-2); font-size: 13px; line-height: 1.7; }
.options { display: flex; flex-direction: column; gap: 8px; }
.opt {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
}
.opt:hover { border-color: var(--border-strong); }
.opt.on { border-color: var(--accent); background: var(--accent-soft); }
.opt input { accent-color: var(--accent); margin: 0; }
.model-row { display: flex; gap: 8px; }
.model-row .input { flex: 1; }
.err { color: var(--danger, #c0392b); }
</style>
