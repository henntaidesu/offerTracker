<script setup>
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { LOCALES, setLocale } from '../i18n'

const { t, locale } = useI18n()

const DEGREES = [
  { key: 'bachelor', msg: 'settings.degreeBachelor' },
  { key: 'master', msg: 'settings.degreeMaster' },
  { key: 'doctor', msg: 'settings.degreeDoctor' },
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
    toast(t('settings.loadFailed', { message: e.message }), 'err')
    return
  }
  loadModels()
})

async function save(patch) {
  try {
    settings.value = await api.saveSettings(patch)
    toast(t('settings.saved'))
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
        <h1>{{ $t('settings.title') }}</h1>
        <p>{{ $t('settings.subtitle') }}</p>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>{{ $t('settings.languageTitle') }}</h2></div>
      <div class="card-body">
        <p class="desc">{{ $t('settings.languageDesc') }}</p>
        <div class="options">
          <label v-for="l in LOCALES" :key="l.code" class="opt" :class="{ on: locale === l.code }">
            <input type="radio" name="locale" :value="l.code" :checked="locale === l.code"
              @change="setLocale(l.code)" />
            {{ l.label }}
          </label>
        </div>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>{{ $t('settings.degreeTitle') }}</h2></div>
      <div class="card-body">
        <p class="desc">
          {{ $t('settings.degreeDesc') }}
        </p>
        <div class="options">
          <label v-for="d in DEGREES" :key="d.key" class="opt" :class="{ on: settings.degree === d.key }">
            <input type="radio" name="degree" :value="d.key" :checked="settings.degree === d.key"
              @change="save({ degree: d.key })" />
            {{ $t(d.msg) }}
          </label>
        </div>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>{{ $t('settings.modelTitle') }}</h2></div>
      <div class="card-body">
        <p class="desc">
          {{ $t('settings.modelDesc') }}
        </p>
        <div class="model-row">
          <select class="input" :value="settings.deepseek_model" @change="save({ deepseek_model: $event.target.value })">
            <option v-if="!models.includes(settings.deepseek_model)" :value="settings.deepseek_model">
              {{ settings.deepseek_model }}
            </option>
            <option v-for="m in models" :key="m" :value="m">{{ m }}</option>
          </select>
          <button type="button" class="btn ghost" @click="loadModels">{{ $t('settings.refreshModels') }}</button>
        </div>
        <p v-if="modelsError" class="desc err">{{ modelsError }}</p>
      </div>
    </div>

    <div v-if="settings" class="card">
      <div class="card-head"><h2>{{ $t('settings.keyTitle') }}</h2></div>
      <div class="card-body">
        <p class="desc">
          {{ $t('settings.keyDesc') }}
        </p>
        <p class="desc">
          {{ $t('settings.keyCurrent') }}<span v-if="settings.deepseek_key" class="num">{{ settings.deepseek_key }}</span>
          <span v-else class="muted">{{ $t('common.notSet') }}</span>
          <template v-if="settings.deepseek_key_from_env">{{ $t('settings.keyFromEnv') }}</template>
        </p>
        <form class="key-row" @submit.prevent="keyInput.trim() && saveKey(keyInput)">
          <input v-model="keyInput" type="password" class="input" placeholder="sk-..." autocomplete="off" />
          <button class="btn primary" :disabled="!keyInput.trim()">{{ $t('common.save') }}</button>
          <button v-if="settings.deepseek_key && !settings.deepseek_key_from_env" type="button" class="btn ghost"
            @click="saveKey('')">{{ $t('settings.clearKey') }}</button>
        </form>
      </div>
    </div>
    <div v-else class="empty">{{ $t('common.loading') }}</div>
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
