<script setup>
import { reactive, ref } from 'vue'
import Modal from './Modal.vue'
import Stars from './Stars.vue'
import { api } from '../api'
import { toast } from '../toast'
import { SOURCES, WORK_STYLES, localNow } from '../constants'

const props = defineProps({ offer: { type: Object, default: null } })
const emit = defineEmits(['close', 'saved'])

const DEFAULTS = {
  company: '', position: '', source: 'TechOffer', source_url: '',
  salary_min: '', salary_max: '', location: '', work_style: '', contact: '',
  received_at: localNow().slice(0, 10), deadline: '',
  next_action: '', next_action_at: '', rating: 0, favorite: false, tags: '', notes: '',
}
const form = reactive(
  Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, props.offer ? props.offer[k] ?? '' : DEFAULTS[k]])),
)
form.favorite = !!form.favorite
const saving = ref(false)

function payload() {
  const out = { ...form }
  for (const k of ['salary_min', 'salary_max']) out[k] = out[k] === '' || out[k] == null ? null : Number(out[k])
  for (const k of ['received_at', 'deadline', 'next_action_at']) out[k] = out[k] || null
  return out
}

async function submit() {
  if (!form.company.trim()) return toast('请填写公司名', 'err')
  saving.value = true
  try {
    const saved = props.offer
      ? await api.updateOffer(props.offer.id, payload())
      : await api.createOffer(payload())
    toast(props.offer ? '已保存' : '已添加 Offer')
    emit('saved', saved)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Modal :title="offer ? '编辑 Offer' : '新增 Offer'" width="760px" @close="emit('close')">
    <form id="offer-form" class="grid" @submit.prevent="submit">
      <label class="field span2"><span>公司<em>*</em></span>
        <input v-model="form.company" class="input" placeholder="公司名" autofocus />
      </label>
      <label class="field span2"><span>职位</span>
        <input v-model="form.position" class="input" placeholder="例：Backend Engineer" />
      </label>

      <label class="field"><span>来源</span>
        <input v-model="form.source" class="input" list="source-list" />
        <datalist id="source-list"><option v-for="s in SOURCES" :key="s" :value="s" /></datalist>
      </label>
      <div class="field"><span>关注</span>
        <button type="button" class="btn fav" :class="{ on: form.favorite }" @click="form.favorite = !form.favorite">
          {{ form.favorite ? '♥ 已关注' : '♡ 关注' }}
        </button>
      </div>
      <label class="field span2"><span>Offer 链接</span>
        <input v-model="form.source_url" class="input" placeholder="https://" />
      </label>

      <label class="field"><span>最低月收（円）</span>
        <input v-model="form.salary_min" class="input" type="number" min="0" step="1000" placeholder="例：250000" />
      </label>
      <label class="field"><span>最高月收（円）</span>
        <input v-model="form.salary_max" class="input" type="number" min="0" step="1000" />
      </label>
      <label class="field"><span>工作地点</span>
        <input v-model="form.location" class="input" placeholder="例：东京" />
      </label>
      <label class="field"><span>工作方式</span>
        <select v-model="form.work_style" class="select">
          <option value="">未定</option>
          <option v-for="w in WORK_STYLES" :key="w" :value="w">{{ w }}</option>
        </select>
      </label>

      <label class="field"><span>收到日期</span>
        <input v-model="form.received_at" class="input" type="date" />
      </label>
      <label class="field"><span>回复截止</span>
        <input v-model="form.deadline" class="input" type="date" />
      </label>
      <label class="field span2"><span>联系人</span>
        <input v-model="form.contact" class="input" placeholder="HR / 招聘负责人" />
      </label>

      <label class="field span3"><span>下一步行动</span>
        <input v-model="form.next_action" class="input" placeholder="例：回复面谈时间" />
      </label>
      <label class="field"><span>行动日期</span>
        <input v-model="form.next_action_at" class="input" type="date" />
      </label>

      <label class="field span3"><span>标签（逗号分隔）</span>
        <input v-model="form.tags" class="input" placeholder="Go, SaaS, 外资" />
      </label>
      <div class="field"><span>意向度</span>
        <Stars v-model="form.rating" editable />
      </div>

      <label class="field span4"><span>备注</span>
        <textarea v-model="form.notes" class="textarea" rows="4" placeholder="Offer 内容、技术栈、印象…" />
      </label>
    </form>
    <template #footer>
      <button class="btn" type="button" @click="emit('close')">取消</button>
      <button class="btn primary" type="submit" form="offer-form" :disabled="saving">
        {{ saving ? '保存中…' : '保存' }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.span2 { grid-column: span 2; }
.span3 { grid-column: span 3; }
.span4 { grid-column: span 4; }
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span3, .span4 { grid-column: span 2; }
}
</style>
