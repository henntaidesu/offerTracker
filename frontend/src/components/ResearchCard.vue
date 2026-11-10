<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import { formatDateTime, scoreColor } from '../constants'

const props = defineProps({ offer: { type: Object, required: true } })

const meta = ref(null)
const report = ref(null)
const running = ref(false)
const open = ref(false)

const CONFIDENCE = { high: '高', medium: '中', low: '低' }

async function load() {
  try {
    ;[meta.value, report.value] = await Promise.all([
      meta.value ?? api.researchMeta(),
      api.getResearch(props.offer.id),
    ])
  } catch (e) {
    toast(e.message, 'err')
  }
}
watch(() => [props.offer.id, props.offer.company], load, { immediate: true })

async function run() {
  running.value = true
  try {
    report.value = await api.runResearch(props.offer.id)
    toast('背调完成')
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    running.value = false
  }
}

const dims = computed(() =>
  (meta.value?.dimensions ?? []).map((d) => ({ ...d, ...(report.value?.scores?.[d.key] ?? { score: null, reason: '' }) })),
)
const rows = (fields, data) => (fields ?? []).map((f) => [f.label, data?.[f.key] || '未知'])
const employment = computed(() => rows(meta.value?.employment_fields, report.value?.employment))
const basics = computed(() => rows(meta.value?.basic_fields, report.value?.basics))
const lists = computed(() => [
  ['优点', report.value?.positives],
  ['风险', report.value?.risks],
  ['建议面谈时确认', report.value?.questions_to_ask],
  ['建议核实来源', report.value?.verify_at],
].filter(([, items]) => items?.length))
const texts = computed(() => [
  ['主营业务', report.value?.business],
  ['财务与融资', report.value?.financials],
  ['员工口碑', report.value?.reputation],
].filter(([, t]) => t))
</script>

<template>
  <div class="card research">
    <div class="card-head">
      <h2>公司背调</h2>
      <button class="btn sm" :disabled="running || meta?.configured === false" @click="run">
        {{ running ? '调查中…（约 30–90 秒）' : report ? '重新背调' : '开始背调' }}
      </button>
    </div>

    <div v-if="meta?.configured === false" class="card-body muted">
      未配置 DeepSeek API Key：设置环境变量 <code>DEEPSEEK_API_KEY</code>，或写入
      <code>backend/data/deepseek_api_key.txt</code> 后重启后端。
    </div>
    <div v-else-if="!report" class="card-body muted">
      {{ running ? '正在向 DeepSeek 查询公司信息…' : '还没有背调报告。点击「开始背调」，DeepSeek 会给出薪资、加班等就职信息和量化评分。' }}
    </div>

    <template v-else>
      <div class="card-body score-row">
        <div class="total" :style="{ '--c': scoreColor(report.total) }">
          <span class="num big">{{ report.total ?? '—' }}</span>
          <span class="grade">{{ report.grade ?? '' }}</span>
        </div>
        <div class="summary">
          <div v-if="report.official_name" class="oname">{{ report.official_name }}</div>
          <p>{{ report.summary }}</p>
          <div class="muted small">
            可信度 {{ CONFIDENCE[report.confidence] ?? report.confidence ?? '—' }} ·
            {{ report.model }} · {{ formatDateTime(report.created_at) }}
          </div>
        </div>
      </div>

      <div class="card-body dims">
        <div v-for="d in dims" :key="d.key" class="dim" :title="d.reason">
          <div class="dhead">
            <span>{{ d.label }} <span class="muted small">×{{ d.weight }}%</span></span>
            <span class="num">{{ d.score ?? '—' }}<span class="muted">/10</span></span>
          </div>
          <div class="bar"><i :style="{ width: (d.score ?? 0) * 10 + '%', background: scoreColor(d.score == null ? null : d.score * 10) }" /></div>
          <div v-if="d.reason" class="reason muted">{{ d.reason }}</div>
        </div>
      </div>

      <div class="card-body">
        <h3>就职信息</h3>
        <dl class="kv">
          <div v-for="[k, v] in employment" :key="k"><dt>{{ k }}</dt><dd :class="{ muted: v === '未知' }">{{ v }}</dd></div>
        </dl>
      </div>

      <button class="btn ghost sm more" @click="open = !open">{{ open ? '收起详情 ▲' : '展开公司概况、口碑与风险 ▼' }}</button>

      <div v-if="open" class="card-body">
        <h3>基本信息</h3>
        <dl class="kv">
          <div v-for="[k, v] in basics" :key="k"><dt>{{ k }}</dt><dd :class="{ muted: v === '未知' }">{{ v }}</dd></div>
        </dl>
        <template v-for="[k, t] in texts" :key="k">
          <h3>{{ k }}</h3>
          <p class="text">{{ t }}</p>
        </template>
        <template v-for="[k, items] in lists" :key="k">
          <h3>{{ k }}</h3>
          <ul><li v-for="(it, i) in items" :key="i">{{ it }}</li></ul>
        </template>
      </div>

      <p class="card-body disclaimer muted">
        以上内容由 DeepSeek 根据训练数据生成，未联网检索，数字可能过时或不准确，重要信息请到 OpenWork、有价证券报告书等来源核实。
      </p>
    </template>
  </div>
</template>

<style scoped>
.research code { font-family: var(--mono); font-size: 12px; color: var(--text-2); }
.small { font-size: 12px; }
h3 { margin: 14px 0 8px; font-size: 13px; color: var(--text-2); font-weight: 600; }
h3:first-child { margin-top: 0; }

.score-row { display: flex; gap: 16px; align-items: flex-start; }
.total {
  flex: none; width: 76px; height: 76px; border-radius: 12px; display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--c) 14%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--c) 40%, transparent);
  color: color-mix(in srgb, var(--c) 75%, white);
}
.big { font-size: 28px; font-weight: 600; line-height: 1; }
.grade { font-size: 12px; font-weight: 600; margin-top: 4px; }
.oname { font-weight: 500; }
.summary p { margin: 4px 0 6px; line-height: 1.7; color: var(--text-2); }

.dims { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 20px; padding-top: 0; }
.dhead { display: flex; justify-content: space-between; font-size: 13px; }
.bar { height: 6px; border-radius: 3px; background: var(--surface-3); margin: 6px 0 4px; overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: 3px; }
.reason { font-size: 12px; line-height: 1.5; }

.kv { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 20px; margin: 0; }
.kv dt { font-size: 12px; color: var(--muted); }
.kv dd { margin: 2px 0 0; font-size: 13px; line-height: 1.5; word-break: break-word; }

.more { margin: 0 16px; }
.text { margin: 0; line-height: 1.7; color: var(--text-2); white-space: pre-wrap; }
ul { margin: 0; padding-left: 18px; color: var(--text-2); line-height: 1.7; }
.disclaimer { margin: 0; font-size: 12px; border-top: 1px solid var(--border); }

@media (max-width: 560px) {
  .dims, .kv { grid-template-columns: 1fr; }
}
</style>
