<script setup>
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import EsField from './EsField.vue'
import { ES_STATUSES } from '../constants'
import { canGenerate, loadBaseSheet } from '../esSheet'

// The offer page's ES tab: this company's version of the エントリーシート, copied from the base version. Only the
// 自己PR・志望動機 cards are shown here (基本情報 and 学歴 are the same for every company), each box with AI 生成.
const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['update:offer'])
const { t } = useI18n()

const sheet = ref(null)
const loading = ref(true)
const creating = ref(false)
const pickedId = ref(null)
const showBase = reactive({}) // card id -> the base version's text is shown under each box

const base = computed(() => sheet.value?.versions[0] ?? null)
const linked = computed(() => sheet.value?.versions.filter((v) => v.offer_id === props.offer.id && v.id !== base.value?.id) ?? [])
const version = computed(() => linked.value.find((v) => v.id === pickedId.value) ?? linked.value[0] ?? null)

// the 自己PR・志望動機 cards in display order: [{id, name, items: [question]}]
const cards = computed(() => {
  const out = []
  for (const q of sheet.value?.questions ?? []) {
    if (!q.card_id || q.card_kind === 'education') continue
    if (out.at(-1)?.id !== q.card_id) out.push({ id: q.card_id, name: q.group, items: [] })
    out.at(-1).items.push(q)
  }
  return out
})

async function load() {
  loading.value = true
  try {
    sheet.value = await loadBaseSheet()
  } catch (e) {
    toast(t('entrySheet.loadFailed', { message: e.message }), 'err')
  } finally {
    loading.value = false
  }
}
load()

async function create() {
  creating.value = true
  try {
    const name = props.offer.position ? `${props.offer.company}（${props.offer.position}）` : props.offer.company
    const v = await api.createEsVersion(sheet.value.id, { name, offer_id: props.offer.id, copy_from: base.value.id })
    sheet.value.versions.push(v)
    pickedId.value = v.id
    const entry = { id: v.id, name: v.name, status: v.status, deadline: v.deadline, sheet_id: sheet.value.id, sheet_title: sheet.value.title }
    emit('update:offer', { ...props.offer, entry_versions: [...(props.offer.entry_versions ?? []), entry] })
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    creating.value = false
  }
}

async function setStatus(status) {
  try {
    const v = await api.updateEsVersion(sheet.value.id, version.value.id, { status })
    const i = sheet.value.versions.findIndex((x) => x.id === v.id)
    sheet.value.versions.splice(i, 1, v)
    emit('update:offer', {
      ...props.offer,
      entry_versions: (props.offer.entry_versions ?? []).map((x) => (x.id === v.id ? { ...x, status: v.status } : x)),
    })
  } catch (e) {
    toast(e.message, 'err')
  }
}

// ---------- answers: saved automatically a moment after the last keystroke ----------

const SAVE_DELAY = 800
const drafts = reactive({}) // `${versionId}:${questionId}` -> text not yet confirmed by the server
const status = reactive({}) // same key -> 'pending' | 'saving' | 'error'
const timers = {}
const chains = {}
const key = (qid, vid = version.value?.id) => `${vid}:${qid}`
const savedOf = (v, qid) => v?.answers.find((a) => a.question_id === qid)?.text ?? ''
const textOf = (qid) => drafts[key(qid)] ?? savedOf(version.value, qid)
const baseOf = (qid) => savedOf(base.value, qid)

function setDraft(q, text) {
  const vid = version.value.id
  const k = key(q.id, vid)
  drafts[k] = text
  status[k] = 'pending'
  clearTimeout(timers[k])
  timers[k] = setTimeout(() => persist(vid, q.id), SAVE_DELAY)
}

function persist(vid, qid, keepalive = false) {
  const k = key(qid, vid)
  clearTimeout(timers[k])
  delete timers[k]
  chains[k] = (chains[k] ?? Promise.resolve()).then(() => write(vid, qid, keepalive))
  return chains[k]
}

async function write(vid, qid, keepalive) {
  const k = key(qid, vid)
  const v = sheet.value?.versions.find((x) => x.id === vid)
  if (!(k in drafts) || !v) return
  const text = drafts[k]
  if (text === savedOf(v, qid)) {
    delete drafts[k]
    delete status[k]
    return
  }
  status[k] = 'saving'
  try {
    const saved = await api.saveEsAnswer(sheet.value.id, vid, qid, text, keepalive)
    const i = v.answers.findIndex((a) => a.question_id === qid)
    if (i >= 0) v.answers.splice(i, 1, saved)
    else v.answers.push(saved)
    if (drafts[k] === text) {
      delete drafts[k]
      delete status[k]
    } else {
      status[k] = 'pending'
    }
  } catch (e) {
    status[k] = 'error'
    toast(t('entrySheet.autoSave.error', { message: e.message }), 'err')
  }
}

// leaving the tab sends what is still waiting
onBeforeUnmount(() => {
  for (const k of Object.keys(timers)) {
    const [vid, qid] = k.split(':').map(Number)
    persist(vid, qid, true)
  }
})

function aiFor(q) {
  if (!canGenerate(q)) return null
  const vid = version.value.id
  return async (current, instruction) =>
    (await api.generateEsAnswer(sheet.value.id, vid, q.id, { current, instruction })).text
}
</script>

<template>
  <div class="card">
    <div v-if="loading" class="empty">{{ $t('common.loading') }}</div>

    <!-- no version for this company yet: start one from the base -->
    <div v-else-if="!version" class="card-body start">
      <h2>{{ $t('offerEs.startTitle') }}</h2>
      <p class="muted">{{ $t('offerEs.startHint', { company: offer.company }) }}</p>
      <button class="btn primary" :disabled="creating || !base" @click="create">
        {{ creating ? $t('offerEs.creating') : $t('offerEs.create') }}
      </button>
    </div>

    <template v-else>
      <div class="card-head head">
        <div class="head-left">
          <select v-if="linked.length > 1" class="select vpick" :value="version.id" @change="pickedId = Number($event.target.value)">
            <option v-for="v in linked" :key="v.id" :value="v.id">{{ v.name }}</option>
          </select>
          <h2 v-else>{{ version.name }}</h2>
          <select class="select status" :value="version.status" @change="setStatus($event.target.value)">
            <option v-for="s in ES_STATUSES" :key="s.key" :value="s.key">{{ s.label }}</option>
          </select>
        </div>
        <RouterLink :to="`/entry-sheets?version=${version.id}`" class="btn sm">{{ $t('offerEs.openFull') }}</RouterLink>
      </div>
      <p class="card-body muted small hint">{{ $t('offerEs.hint') }}</p>

      <div class="card-body cards">
        <div v-if="!cards.length" class="muted small">{{ $t('offerEs.noCards') }}</div>
        <section v-for="c in cards" :key="c.id" class="es-card">
          <div class="es-card-head">
            <h3>{{ c.name }}</h3>
            <button class="btn ghost sm" type="button" @click="showBase[c.id] = !showBase[c.id]">
              {{ showBase[c.id] ? $t('offerEs.hideBase') : $t('offerEs.showBase') }}
            </button>
          </div>
          <div v-for="q in c.items" :key="q.id" class="es-item">
            <EsField :q="q" :text="textOf(q.id)" :state="status[key(q.id)]" :generate="aiFor(q)" @input="(x) => setDraft(q, x)" />
            <div v-if="showBase[c.id]" class="base">
              <div class="base-head">
                <span>{{ $t('offerEs.baseLabel') }}</span>
                <button
                  v-if="baseOf(q.id) && baseOf(q.id) !== textOf(q.id)" class="btn ghost sm" type="button"
                  @click="setDraft(q, baseOf(q.id))"
                >{{ $t('offerEs.useBase') }}</button>
              </div>
              <div class="base-text">{{ baseOf(q.id) || $t('offerEs.baseEmpty') }}</div>
            </div>
          </div>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.small { font-size: 12px; }
.empty { color: var(--muted); text-align: center; padding: 28px 12px; font-size: 13px; }
.start { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; padding: 24px 20px; }
.start h2 { margin: 0; }
.start p { margin: 0; }
.head { gap: 12px; flex-wrap: wrap; }
.head-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
.vpick { max-width: 360px; }
.status { width: auto; height: 30px; }
.hint { margin: 0; padding-bottom: 0; }
.cards { display: flex; flex-direction: column; gap: 14px; }
.es-card { padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); display: flex; flex-direction: column; gap: 10px; }
.es-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.es-card-head h3 { margin: 0; font-size: 14px; }
.es-item { display: flex; flex-direction: column; gap: 6px; }
.base { padding: 8px 12px; border-left: 3px solid var(--border-strong); background: var(--surface-2); border-radius: 4px; }
.base-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--muted); }
.base-text { margin-top: 4px; white-space: pre-wrap; font-size: 13px; line-height: 1.6; color: var(--text-2); }
</style>
