<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import Modal from '../components/Modal.vue'
import QuestionForm from '../components/QuestionForm.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const questions = ref(null)
const offers = ref([])

async function load() {
  try {
    const [qs, os] = await Promise.all([api.listQuestions(), api.listOffers()])
    questions.value = qs
    offers.value = os.sort((a, b) => a.company.localeCompare(b.company))
  } catch (e) {
    toast(e.message, 'err')
  }
}
load()

// ?offer= picks the scope: '' = everything, 'general' = only the ones for any company,
// an offer id = the ones for any company + that company's own (preparing for its 面談)
const scope = computed(() => route.query.offer ?? '')
const scopeOffer = computed(() => (scope.value && scope.value !== 'general' ? Number(scope.value) : null))
const scopeCompany = computed(() => offers.value.find((o) => o.id === scopeOffer.value)?.company ?? '')
function setScope(v) {
  router.replace({ query: { ...route.query, offer: v || undefined } })
}

const search = ref('')
const starredOnly = ref(false)

const visible = computed(() => {
  const q = search.value.trim().toLowerCase()
  return (questions.value ?? []).filter((x) => {
    if (scope.value === 'general' && x.offer_id != null) return false
    if (scopeOffer.value && x.offer_id != null && x.offer_id !== scopeOffer.value) return false
    if (starredOnly.value && !x.starred) return false
    return !q || [x.question, x.note, x.category, x.company ?? ''].some((s) => s.toLowerCase().includes(q))
  })
})

// categories in the order they were first used; uncategorized ones last
const groups = computed(() => {
  const map = new Map()
  for (const x of visible.value) {
    if (!map.has(x.category)) map.set(x.category, [])
    map.get(x.category).push(x)
  }
  const list = [...map].map(([name, items]) => ({ name, items }))
  return [...list.filter((g) => g.name), ...list.filter((g) => !g.name)]
})
const categories = computed(() => [...new Set((questions.value ?? []).map((x) => x.category).filter(Boolean))])

// editing: null = form closed, 'new' = adding, an id = editing that question in place
const editing = ref(null)
const form = reactive({ category: '', question: '', note: '', offer_id: null, starred: false })
const saving = ref(false)

function openNew(category = '') {
  Object.assign(form, { category, question: '', note: '', offer_id: scopeOffer.value, starred: false })
  editing.value = 'new'
}

function openEdit(x) {
  Object.assign(form, { category: x.category, question: x.question, note: x.note, offer_id: x.offer_id, starred: x.starred })
  editing.value = x.id
}

const replace = (q) => {
  questions.value = questions.value.map((x) => (x.id === q.id ? q : x))
}

async function save() {
  if (!form.question.trim()) return toast(t('questions.needQuestion'), 'err')
  saving.value = true
  try {
    if (editing.value === 'new') questions.value.push(await api.createQuestion({ ...form }))
    else replace(await api.updateQuestion(editing.value, { ...form }))
    editing.value = null
    toast(t('questions.saved'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

async function toggleStar(x) {
  try {
    replace(await api.updateQuestion(x.id, { starred: !x.starred }))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function remove(x) {
  if (!(await confirmDialog(t('questions.deleteConfirm'), { title: t('questions.deleteTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteQuestion(x.id)
    questions.value = questions.value.filter((q) => q.id !== x.id)
    toast(t('questions.deleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function copy(x) {
  try {
    await navigator.clipboard.writeText(x.question)
    toast(t('questions.copied'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// ✦ 根据背调生成: DeepSeek writes candidates for the picked company; the ticked ones are added as its own questions
const generating = ref(false)
const candidates = ref(null) // null = dialog closed
const picked = ref(new Set()) // indexes into candidates
const adding = ref(false)

async function generate() {
  const offerId = scopeOffer.value
  generating.value = true
  try {
    const { questions: list } = await api.generateQuestions(offerId)
    if (scopeOffer.value !== offerId) return // the company was switched while waiting
    if (!list.length) {
      candidates.value = null
      return toast(t('questions.generatedNone'))
    }
    candidates.value = list
    picked.value = new Set(list.keys())
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    generating.value = false
  }
}

function togglePick(i) {
  const next = new Set(picked.value)
  next.has(i) ? next.delete(i) : next.add(i)
  picked.value = next
}

async function addPicked() {
  adding.value = true
  let n = 0
  try {
    for (const i of [...picked.value].sort((a, b) => a - b)) {
      questions.value.push(await api.createQuestion({ ...candidates.value[i], offer_id: scopeOffer.value }))
      n++
    }
    candidates.value = null
    toast(t('questions.added', { n }, n))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    adding.value = false
  }
}

const suggesting = ref(false)
async function addSuggested() {
  suggesting.value = true
  try {
    const res = await api.addSuggestedQuestions()
    questions.value = res.questions
    toast(res.added ? t('questions.suggested', { n: res.added }, res.added) : t('questions.suggestedNone'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    suggesting.value = false
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div class="head-actions">
        <button class="btn" :disabled="suggesting" @click="addSuggested">{{ $t('questions.suggest') }}</button>
        <button class="btn primary" @click="openNew()">+ {{ $t('questions.add') }}</button>
      </div>
    </div>

    <div class="toolbar">
      <select class="select scope" :value="scope" @change="setScope($event.target.value)">
        <option value="">{{ $t('questions.scopeAll') }}</option>
        <option value="general">{{ $t('questions.scopeGeneral') }}</option>
        <optgroup v-if="offers.length" :label="$t('questions.scopeCompanies')">
          <option v-for="o in offers" :key="o.id" :value="String(o.id)">{{ o.company }}</option>
        </optgroup>
      </select>
      <input v-model="search" class="input search" :placeholder="$t('questions.search')" />
      <div class="seg">
        <button :class="{ on: !starredOnly }" @click="starredOnly = false">{{ $t('questions.all') }}</button>
        <button :class="{ on: starredOnly }" @click="starredOnly = true">{{ $t('questions.starredOnly') }}</button>
      </div>
      <span class="muted small count">{{ $t('questions.count', { n: visible.length }, visible.length) }}</span>
    </div>
    <div v-if="scopeCompany" class="scope-bar">
      <span class="muted small">{{ $t('questions.scopeHint', { company: scopeCompany }) }}</span>
      <RouterLink :to="`/offers/${scopeOffer}`" class="link small">{{ $t('questions.openCompany') }} ↗</RouterLink>
      <button class="btn sm gen" :disabled="generating" @click="generate">
        {{ generating ? $t('questions.generating') : $t('questions.generate') }}
      </button>
    </div>

    <Modal
      v-if="candidates" :title="$t('questions.generatedTitle', { company: scopeCompany })" width="760px"
      @close="adding || (candidates = null)"
    >
      <p class="muted small gen-hint">{{ $t('questions.generatedHint') }}</p>
      <ul class="cands">
        <li v-for="(c, i) in candidates" :key="i" :class="{ off: !picked.has(i) }">
          <label>
            <input type="checkbox" :checked="picked.has(i)" @change="togglePick(i)" />
            <div>
              <div class="q-text"><span v-if="c.category" class="tag">{{ c.category }}</span> {{ c.question }}</div>
              <div v-if="c.note" class="q-note">{{ c.note }}</div>
            </div>
          </label>
        </li>
      </ul>
      <template #footer>
        <button class="btn" :disabled="generating || adding" @click="generate">
          {{ generating ? $t('questions.generating') : $t('questions.regenerate') }}
        </button>
        <button class="btn primary" :disabled="!picked.size || adding || generating" @click="addPicked">
          {{ $t('questions.addSelected', { n: picked.size }) }}
        </button>
      </template>
    </Modal>

    <div v-if="editing === 'new'" class="card new-card">
      <div class="card-body">
        <QuestionForm :form="form" :offers="offers" :categories="categories" :saving="saving" @save="save" @cancel="editing = null" />
      </div>
    </div>

    <div v-if="!questions" class="empty">{{ $t('common.loading') }}</div>
    <div v-else-if="!questions.length" class="card">
      <div class="empty">
        <p>{{ $t('questions.empty') }}</p>
        <p>{{ $t('questions.emptyHint') }}</p>
        <button class="btn primary" :disabled="suggesting" @click="addSuggested">{{ $t('questions.suggest') }}</button>
      </div>
    </div>
    <div v-else-if="!visible.length" class="card"><div class="empty">{{ $t('questions.noMatch') }}</div></div>

    <div v-else class="groups">
      <div v-for="g in groups" :key="g.name" class="card">
        <div class="card-head">
          <h2>{{ g.name || $t('questions.uncategorized') }} <span class="muted num cnt">{{ g.items.length }}</span></h2>
          <button class="btn ghost sm" :title="$t('questions.addTo')" @click="openNew(g.name)">+</button>
        </div>
        <ul class="card-body list">
          <li v-for="x in g.items" :key="x.id" class="q" :class="{ starred: x.starred, editing: editing === x.id }">
            <QuestionForm
              v-if="editing === x.id" :form="form" :offers="offers" :categories="categories" :saving="saving"
              @save="save" @cancel="editing = null"
            />
            <template v-else>
              <button class="star" :class="{ on: x.starred }" :title="x.starred ? $t('questions.unstar') : $t('questions.star')" @click="toggleStar(x)">
                {{ x.starred ? '★' : '☆' }}
              </button>
              <div class="q-main" @dblclick="openEdit(x)">
                <div class="q-text"><span v-if="x.asked" class="tag asked">{{ $t('questions.asked') }}</span>{{ x.question }}</div>
                <div v-if="x.note" class="q-note">{{ x.note }}</div>
              </div>
              <RouterLink v-if="x.offer_id" :to="`/offers/${x.offer_id}`" class="tag co">{{ x.company }}</RouterLink>
              <div class="q-tools">
                <button class="btn ghost sm" :title="$t('questions.copy')" @click="copy(x)">⧉</button>
                <button class="btn ghost sm" :title="$t('common.edit')" @click="openEdit(x)">✎</button>
                <button class="btn ghost sm" :title="$t('common.delete')" @click="remove(x)">✕</button>
              </div>
            </template>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>

<style scoped>
.head-actions { display: flex; gap: 8px; }
.toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.scope { width: 220px; }
.search { width: 260px; }
.count { margin-left: auto; }
.small { font-size: 12px; }
.scope-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin: 0 0 12px; }
.gen { margin-left: auto; }
.gen-hint { margin: 0 0 12px; }
.cands { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.cands label { display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); cursor: pointer; }
.cands label:hover { border-color: var(--border-strong); }
.cands input { margin-top: 4px; }
.cands .off { opacity: .5; }
.cands .tag { margin-right: 4px; }
.link { color: var(--accent); }
.link:hover { text-decoration: underline; }
.new-card { margin-bottom: 14px; border-color: var(--accent); }
.empty p { margin: 0 0 8px; }
.empty .btn { margin-top: 6px; }

.groups { display: flex; flex-direction: column; gap: 14px; margin-top: 4px; }
.cnt { font-size: 13px; font-weight: 400; margin-left: 4px; }
.list { list-style: none; margin: 0; padding-top: 8px; }
.q { display: flex; align-items: flex-start; gap: 10px; padding: 10px 4px; border-top: 1px solid var(--border); }
.q:first-child { border-top: 0; }
.q.editing { display: block; padding: 12px 4px; }
.star { border: 0; background: none; padding: 0; width: 20px; font-size: 16px; line-height: 22px; color: var(--muted); cursor: pointer; }
.star.on { color: var(--warn); }
.q-main { flex: 1; min-width: 0; }
.q-text { font-size: 14px; line-height: 22px; white-space: pre-wrap; }
.q.starred .q-text { font-weight: 500; }
.asked { margin-right: 6px; color: var(--ok); }
.q-note { margin-top: 3px; font-size: 12.5px; color: var(--text-2); white-space: pre-wrap; }
.co { flex: none; margin-top: 2px; }
.co:hover { color: var(--text); }
.q-tools { display: flex; gap: 2px; flex: none; opacity: 0; }
.q:hover .q-tools, .q-tools:focus-within { opacity: 1; }

@media (max-width: 760px) {
  .scope, .search { width: 100%; }
  .q-tools { opacity: 1; }
}
</style>
