<script setup>
import { computed, onBeforeUnmount, onMounted, onUnmounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import DatePicker from './DatePicker.vue'
import EsAddCard from './EsAddCard.vue'
import EsField from './EsField.vue'
import { confirmDialog } from '../confirm'
import { ES_STATUSES } from '../constants'
import { canGenerate, loadBaseSheet } from '../esSheet'
import { jaLabel } from '../jaLabels'

// The offer page's ES tab: this company's version of the エントリーシート, copied from the base version (the ES page
// edits the base only). Shown here: the その他の内容 cards shared with the base, plus cards added for this company
// alone; each box has AI 生成. 基本情報 and 学歴 are the same for every company.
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

// the その他の内容 cards in display order: [{id, name, own (this version's alone), items: [question]}]
const cards = computed(() => {
  const out = []
  for (const q of sheet.value?.questions ?? []) {
    if (!q.card_id || q.card_kind === 'education') continue
    if (q.card_version != null && q.card_version !== version.value?.id) continue // another company's card
    if (out.at(-1)?.id !== q.card_id) out.push({ id: q.card_id, name: q.group, own: q.card_version != null, items: [] })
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

async function patchVersion(changes) {
  try {
    const v = await api.updateEsVersion(sheet.value.id, version.value.id, changes)
    const i = sheet.value.versions.findIndex((x) => x.id === v.id)
    sheet.value.versions.splice(i, 1, v)
    emit('update:offer', {
      ...props.offer,
      entry_versions: (props.offer.entry_versions ?? []).map((x) => (x.id === v.id ? { ...x, status: v.status, deadline: v.deadline } : x)),
    })
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function removeVersion() {
  const v = version.value
  const ok = await confirmDialog(t('offerEs.removeMessage', { name: v.name }), { title: t('offerEs.removeTitle'), okText: t('common.delete'), danger: true })
  if (!ok) return
  try {
    await api.deleteEsVersion(sheet.value.id, v.id)
    // its own cards go with it
    sheet.value = await api.getEntrySheet(sheet.value.id)
    emit('update:offer', { ...props.offer, entry_versions: (props.offer.entry_versions ?? []).filter((x) => x.id !== v.id) })
  } catch (e) {
    toast(e.message, 'err')
  }
}

// ---------- cards of this company only ----------

async function addCard(kind, name) {
  if (!name.trim()) {
    toast(t('entrySheet.module.nameRequired'), 'err')
    return false
  }
  try {
    sheet.value.questions = (await api.createEsCard(sheet.value.id, name.trim(), kind, version.value.id)).questions
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

async function removeCard(c) {
  const ok = await confirmDialog(t('offerEs.removeCardMessage', { name: jaLabel(c.name) }), { title: t('entrySheet.module.removeTitle'), okText: t('common.delete'), danger: true })
  if (!ok) return
  try {
    sheet.value.questions = (await api.deleteEsCard(sheet.value.id, c.id)).questions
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
  if (!(k in drafts) || !v) return true
  const text = drafts[k]
  if (text === savedOf(v, qid)) {
    delete drafts[k]
    delete status[k]
    return true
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
    return true
  } catch (e) {
    if (e.status === 404) {
      // the version is gone (the offer was just deleted, which takes its ES with it): nothing left to save into
      delete drafts[k]
      delete status[k]
      return true
    }
    status[k] = 'error'
    toast(t('entrySheet.autoSave.error', { message: e.message }), 'err')
    return false
  }
}

async function flushAll(keepalive = false) {
  const results = await Promise.all(
    Object.keys(drafts).map((k) => {
      const [vid, qid] = k.split(':').map(Number)
      return persist(vid, qid, keepalive)
    }),
  )
  return results.every(Boolean)
}

// like the ES page: leaving (another tab, another page) waits for pending writes, and asks when one of them failed;
// the browser tab closing sends them with keepalive and asks when one failed
async function canLeave() {
  if (await flushAll()) return true
  return confirmDialog(t('entrySheet.leave.message'), { title: t('entrySheet.leave.title'), okText: t('entrySheet.leave.ok'), danger: true })
}
onBeforeRouteLeave(canLeave)
onBeforeRouteUpdate((to) => (to.params.tab === 'es' && String(to.params.id) === String(props.offer.id) ? true : canLeave()))
const onUnload = (e) => {
  if (!Object.keys(status).length) return
  flushAll(true)
  if (Object.values(status).includes('error')) e.preventDefault()
}
onMounted(() => window.addEventListener('beforeunload', onUnload))
onUnmounted(() => window.removeEventListener('beforeunload', onUnload))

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
          <select class="select status" :value="version.status" @change="patchVersion({ status: $event.target.value })">
            <option v-for="s in ES_STATUSES" :key="s.key" :value="s.key">{{ s.label }}</option>
          </select>
          <label class="dl">
            <span class="muted small">{{ $t('entrySheet.deadline') }}</span>
            <DatePicker :model-value="version.deadline ?? ''" @update:model-value="patchVersion({ deadline: $event || null })" />
          </label>
          <button class="btn danger sm vdel" type="button" @click="removeVersion">{{ $t('offerEs.remove') }}</button>
        </div>
      </div>

      <div class="card-body cards">
        <div v-if="!cards.length" class="muted small">{{ $t('offerEs.noCards') }}</div>
        <section v-for="c in cards" :key="c.id" class="es-card">
          <div class="es-card-head">
            <h3>{{ jaLabel(c.name) }}<span v-if="c.own" class="own">{{ $t('offerEs.own') }}</span></h3>
            <button v-if="c.own" class="btn ghost sm del" type="button" @click="removeCard(c)">{{ $t('common.delete') }}</button>
            <button v-else class="btn ghost sm" type="button" @click="showBase[c.id] = !showBase[c.id]">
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
        <!-- a field this company asks for: only this version has it -->
        <EsAddCard kind="custom" :add="addCard" />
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
.head-left { flex: 1; display: flex; align-items: center; flex-wrap: wrap; gap: 10px; min-width: 0; }
.head-left h2, .head-left .vpick { flex: 1 1 100%; margin: 0; }
.dl :deep(> *:last-child) { width: 160px; }
.vdel { margin-left: auto; }
.status { width: auto; height: 30px; }
.cards { display: flex; flex-direction: column; gap: 14px; }
.es-card { padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); display: flex; flex-direction: column; gap: 10px; }
.es-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.es-card-head h3 { margin: 0; font-size: 14px; display: flex; align-items: center; gap: 8px; }
.own { font-size: 11px; font-weight: 500; padding: 1px 6px; border-radius: 4px; background: var(--accent-soft); color: var(--accent); }
.btn.ghost.del, .btn.ghost.del:hover { color: var(--danger); } /* beats the grey of .btn.ghost */
.dl { display: flex; align-items: center; gap: 6px; }
.es-item { display: flex; flex-direction: column; gap: 6px; }
.base { padding: 8px 12px; border-left: 3px solid var(--border-strong); background: var(--surface-2); border-radius: 4px; }
.base-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--muted); }
.base-text { margin-top: 4px; white-space: pre-wrap; font-size: 13px; line-height: 1.6; color: var(--text-2); }
</style>
