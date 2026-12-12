<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, onUnmounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import EsAddCard from './EsAddCard.vue'
import EsField from './EsField.vue'
import { confirmDialog } from '../confirm'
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
const creating = ref(null) // 'base' | 'blank' while a version is being created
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
    if (q.card_version == null && version.value?.blank) continue // started from scratch: no shared cards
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

// from = 'base' copies the base version's answers; 'blank' starts with every box empty
async function create(from) {
  creating.value = from
  try {
    const name = props.offer.position ? `${props.offer.company}（${props.offer.position}）` : props.offer.company
    const copy = from === 'base' ? { copy_from: base.value.id } : { blank: true }
    const v = await api.createEsVersion(sheet.value.id, { name, offer_id: props.offer.id, ...copy })
    sheet.value.versions.push(v)
    pickedId.value = v.id
    const entry = { id: v.id, name: v.name, status: v.status, deadline: v.deadline, sheet_id: sheet.value.id, sheet_title: sheet.value.title }
    emit('update:offer', { ...props.offer, entry_versions: [...(props.offer.entry_versions ?? []), entry] })
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    creating.value = null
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

// ---------- the points of a card of this company: 志望動機書 -> 志望理由, 志望職種, ... each with its own box ----------

// a point named 本文 / 内容 is the card's plain body: its name box shows empty
const pointName = (q) => (BODY_FIELDS.has(q.question) ? '' : q.question)

async function addField(c) {
  try {
    const before = new Set(c.items.map((q) => q.id))
    sheet.value.questions = (await api.createEsField(sheet.value.id, c.id)).questions
    const added = sheet.value.questions.find((q) => q.card_id === c.id && !before.has(q.id))
    await nextTick()
    if (added) document.querySelector(`[data-point="${added.id}"]`)?.focus()
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function renameField(c, q, name) {
  if (name.trim() === pointName(q)) return
  try {
    sheet.value.questions = (await api.renameEsField(sheet.value.id, c.id, q.id, name)).questions
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function removeField(c, q) {
  if (textOf(q.id).trim()) {
    const name = pointName(q) || jaLabel(q.question)
    const ok = await confirmDialog(t('offerEs.removePointMessage', { name }), { title: t('offerEs.removePointTitle'), okText: t('common.delete'), danger: true })
    if (!ok) return
  }
  try {
    sheet.value.questions = (await api.deleteEsField(sheet.value.id, c.id, q.id)).questions
  } catch (e) {
    toast(e.message, 'err')
  }
}

// ---------- answers: saved automatically a moment after the last keystroke ----------

// the body box of a card needs no 本文 label: the card's name is right above it
const BODY_FIELDS = new Set(['本文', '内容'])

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

    <!-- no version for this company yet: start one from the base, or from nothing -->
    <div v-else-if="!version" class="card-body start">
      <button class="btn primary" :disabled="!!creating || !base" @click="create('base')">
        {{ creating === 'base' ? $t('offerEs.creating') : $t('offerEs.create') }}
      </button>
      <button class="btn" :disabled="!!creating || !sheet" @click="create('blank')">
        {{ creating === 'blank' ? $t('offerEs.creating') : $t('offerEs.createBlank') }}
      </button>
    </div>

    <template v-else>
      <!-- another version tied to this company (linked on the ES page): pick which one to edit -->
      <div v-if="linked.length > 1" class="card-head">
        <select class="select vpick" :value="version.id" @change="pickedId = Number($event.target.value)">
          <option v-for="v in linked" :key="v.id" :value="v.id">{{ v.name }}</option>
        </select>
      </div>

      <div class="card-body cards">
        <div v-if="!cards.length && !version.blank" class="muted small">{{ $t('offerEs.noCards') }}</div>
        <section v-for="c in cards" :key="c.id" class="es-card">
          <div class="es-card-head">
            <h3>{{ jaLabel(c.name) }}</h3>
            <button v-if="c.own" class="trash" type="button" :title="$t('common.delete')" :aria-label="$t('common.delete')" @click="removeCard(c)">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M3 6h18" /><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
                <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" /><path d="M10 11v6M14 11v6" />
              </svg>
            </button>
            <button v-else class="btn ghost sm" type="button" @click="showBase[c.id] = !showBase[c.id]">
              {{ showBase[c.id] ? $t('offerEs.hideBase') : $t('offerEs.showBase') }}
            </button>
          </div>
          <div v-for="q in c.items" :key="q.id" class="es-item">
            <!-- a point of this company's card: the user writes what it asks -->
            <div v-if="c.own" class="point">
              <input
                class="input point-name" :data-point="q.id" :value="pointName(q)" maxlength="500"
                @change="renameField(c, q, $event.target.value)"
              />
              <button
                v-if="c.items.length > 1" class="trash" type="button" :title="$t('offerEs.removePointTitle')"
                :aria-label="$t('offerEs.removePointTitle')" @click="removeField(c, q)"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <path d="M3 6h18" /><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
                  <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" /><path d="M10 11v6M14 11v6" />
                </svg>
              </button>
            </div>
            <EsField :q="q" ai-in-box :hide-name="c.own || BODY_FIELDS.has(q.question)" :text="textOf(q.id)" :state="status[key(q.id)]" :generate="aiFor(q)" @input="(x) => setDraft(q, x)" />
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
          <button v-if="c.own" class="add-point" type="button" @click="addField(c)">{{ $t('offerEs.addPoint') }}</button>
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
.start { display: flex; flex-wrap: wrap; gap: 10px; padding: 24px 20px; }
.vpick { width: auto; max-width: 100%; }
.cards { display: flex; flex-direction: column; gap: 24px; }
.es-card { display: flex; flex-direction: column; gap: 12px; }
/* no box around each card and field here: the outer card is frame enough, only the input boxes stay */
.es-item :deep(.cell) { padding: 0; border: 0; background: none; }
.es-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.es-card-head h3 { margin: 0; font-size: 14px; display: flex; align-items: center; gap: 8px; }
/* grey at rest, red only under the pointer */
.trash { display: grid; place-items: center; width: 32px; height: 32px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--muted); cursor: pointer; }
.trash:hover { background: var(--danger-soft); color: var(--danger); }
.es-item { display: flex; flex-direction: column; gap: 6px; }
.point { display: flex; align-items: center; gap: 6px; }
/* the point's heading: a visible box, so an empty one can still be found and filled in */
.point-name { flex: 1; height: 34px; background: var(--surface); font-size: 13px; font-weight: 600; color: var(--text); }
.point .trash { width: 28px; height: 28px; flex-shrink: 0; }
.add-point {
  align-self: flex-start; padding: 4px 0; border: 0; background: none;
  color: var(--accent); font: 500 13px var(--font); cursor: pointer;
}
.add-point:hover { text-decoration: underline; }
.base { padding: 8px 12px; border-left: 3px solid var(--border-strong); background: var(--surface-2); border-radius: 4px; }
.base-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--muted); }
.base-text { margin-top: 4px; white-space: pre-wrap; font-size: 13px; line-height: 1.6; color: var(--text-2); }
</style>
