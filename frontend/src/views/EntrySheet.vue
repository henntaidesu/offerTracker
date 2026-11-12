<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { RouterLink, onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import EsAddCard from '../components/EsAddCard.vue'
import EsField from '../components/EsField.vue'
import EsSnapshots from '../components/EsSnapshots.vue'
import { confirmDialog } from '../confirm'
import { ES_KINDS, ES_PRESET_QUESTIONS, ES_STATUSES, formatFullTime } from '../constants'

const props = defineProps({ id: { type: String, required: true } })
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const form = reactive({ title: '' })
const qform = ref([]) // custom questions being edited: { uid, id?, kind, group, question, optionsText }
const stdForm = ref([]) // built-in questions every sheet carries (shown read-only)
const sheet = ref(null) // saved state from the server
const offers = ref([])
const loading = ref(true)
const saving = ref(false)
const versionId = ref(null)
const adding = reactive({ open: false, name: '', copy: true })
const drafts = reactive({}) // `${versionId}:${questionId}` -> text typed and not yet confirmed by the server
let uid = 0

const version = computed(() => sheet.value?.versions.find((v) => v.id === versionId.value) ?? null)

// ---------- loading ----------

function toForm(q) {
  return {
    uid: ++uid, id: q.id, builtin: !!q.builtin, kind: q.kind ?? 'textarea', group: q.group ?? '', question: q.question ?? '',
    optionsText: (q.options ?? []).join('\n'),
  }
}

function applyDetail(detail) {
  sheet.value = detail
  form.title = detail.title
  stdForm.value = detail.questions.filter((q) => q.builtin).map(toForm)
  qform.value = detail.questions.filter((q) => !q.builtin && !q.card_id).map(toForm) // 学歴 cards are edited on their own
  if (!detail.versions.some((v) => v.id === versionId.value)) {
    const wanted = Number(route.query.version)
    versionId.value = (detail.versions.find((v) => v.id === wanted) ?? detail.versions[0])?.id ?? null
  }
}

async function load() {
  loading.value = true
  try {
    offers.value = await api.listOffers()
    applyDetail(await api.getEntrySheet(props.id))
  } catch (e) {
    toast(t('entrySheet.loadFailed', { message: e.message }), 'err')
    router.replace('/entry-sheets')
  } finally {
    loading.value = false
  }
}
watch(() => props.id, load, { immediate: true })

// ---------- answer boxes: every change is saved automatically ----------

const SAVE_DELAY = 800 // ms after the last keystroke
const key = (qid, vid = versionId.value) => `${vid}:${qid}`
const answerOf = (qid) => version.value?.answers.find((a) => a.question_id === qid)
const draftOf = (qid) => drafts[key(qid)] ?? answerOf(qid)?.text ?? ''
const timers = {}
const chains = {} // key -> promise of the latest write, so writes of one box never overlap
const status = reactive({}) // key -> 'pending' | 'saving' | 'error'; absent = saved
const lastSavedAt = ref('')

function setDraft(q, text) {
  const k = key(q.id)
  const vid = versionId.value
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
  const answer = v.answers.find((a) => a.question_id === qid)
  if (text === (answer?.text ?? '')) {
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
    lastSavedAt.value = saved.saved_at
    if (drafts[k] === text) {
      delete drafts[k]
      delete status[k]
    } else {
      status[k] = 'pending' // typed more while this one was in flight; its own timer is already running
    }
    return true
  } catch (e) {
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

const unsaved = computed(() => Object.keys(status).length > 0)
const hasError = computed(() => Object.values(status).includes('error'))
const saveStatus = computed(() =>
  hasError.value ? t('entrySheet.autoSave.failed')
    : unsaved.value ? t('entrySheet.autoSave.saving')
      : lastSavedAt.value ? t('entrySheet.autoSave.saved', { time: lastSavedAt.value.slice(11, 19) }) : t('entrySheet.autoSave.idle'),
)

// leaving the page waits for pending writes; the tab closing sends them with keepalive
onBeforeRouteLeave(async () => {
  if (await flushAll()) return true
  return confirmDialog(t('entrySheet.leave.message'), { title: t('entrySheet.leave.title'), okText: t('entrySheet.leave.ok'), danger: true })
})
const onUnload = (e) => {
  if (!unsaved.value) return
  flushAll(true)
  if (hasError.value) e.preventDefault()
}
onMounted(() => window.addEventListener('beforeunload', onUnload))
onUnmounted(() => window.removeEventListener('beforeunload', onUnload))

function replaceVersion(v) {
  const i = sheet.value.versions.findIndex((x) => x.id === v.id)
  sheet.value.versions.splice(i, 1, v)
}

const answerable = computed(() => (sheet.value?.questions ?? []).filter((q) => q.kind !== 'section'))
const filledCount = computed(() => answerable.value.filter((q) => draftOf(q.id).trim()).length)

// 保存全部修改: make sure everything is written, then keep a timestamped copy of this version's answers
const creatingSnapshot = ref(false)
const snapshotTick = ref(0) // bumps to reload the 保存记录 list
async function saveAll() {
  creatingSnapshot.value = true
  try {
    if (!(await flushAll())) return toast(t('entrySheet.saveAllPending'), 'err')
    const snapshot = await api.createEsSnapshot(sheet.value.id, version.value.id)
    version.value.snapshot_count++
    snapshotTick.value++
    toast(t('entrySheet.saveAllDone', { time: formatFullTime(snapshot.created_at) }))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    creatingSnapshot.value = false
  }
}

function onRestored(v) {
  for (const k of Object.keys(drafts)) if (k.startsWith(`${v.id}:`)) delete drafts[k]
  for (const k of Object.keys(status)) if (k.startsWith(`${v.id}:`)) delete status[k]
  replaceVersion(v)
  snapshotTick.value++
}

// sections of flat blocks: fields of one group form a row, textareas tile side by side, the rest tile as short fields
// Short fields that belong together share one line: school name + subject (大学名 / 専攻・学科名, ...) and
// 入学年月 + 卒業年月. Every other field is one long bar per line.
const isSchoolName = (q) => q.kind === 'text' && /(学校名|大学名|大学院名)$/.test(q.question)
const isSubject = (q) => q.kind === 'text' && /学科|専攻/.test(q.question)
const isYearMonth = (q) => q.kind === 'text' && q.question.includes('年月')
function rowsOf(items) {
  const rows = []
  for (const q of items) {
    const last = rows.at(-1)
    const joins =
      last?.length === 1 && ((isYearMonth(q) && isYearMonth(last[0])) || (isSubject(q) && isSchoolName(last[0])))
    if (joins) last.push(q)
    else rows.push([q])
  }
  return rows
}

// the built-in sections that hold cards, and which card types they take
const CARD_SECTIONS = { 学歴: ['education'], '自己PR・志望動機': ['pr', 'research', 'motivation', 'skills'] }

const layout = computed(() => {
  const sections = []
  let cur = { title: '', blocks: [] }
  sections.push(cur)
  for (const q of sheet.value?.questions ?? []) {
    if (q.kind === 'section') {
      cur = { title: q.question, blocks: [], cards: q.builtin ? CARD_SECTIONS[q.question] : undefined } // cards: kind it holds
      sections.push(cur)
      continue
    }
    const type = q.group ? 'group' : q.kind === 'textarea' ? 'areas' : 'fields'
    const last = cur.blocks.at(-1)
    if (last && last.type === type && last.group === q.group && last.card === q.card_id) last.items.push(q)
    else cur.blocks.push({ type, group: q.group, card: q.card_id, cardKind: q.card_kind, items: [q] })
  }
  return sections.filter((x) => x.blocks.length || x.cards)
})

// ---------- cards (学歴 entries, extra 自己PR entries): add, rename, delete, drag to reorder ----------

const armedId = ref(null) // card whose handle is held down; only then is the card draggable (its inputs stay selectable)
const dragId = ref(null)
const overId = ref(null)
const disarm = () => (armedId.value = null)
onMounted(() => window.addEventListener('mouseup', disarm))
onUnmounted(() => window.removeEventListener('mouseup', disarm))

// every card call answers with the sheet's full question list in display order
async function applyCards(call) {
  try {
    sheet.value.questions = (await call).questions
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

// wording of a card: 学歴 cards have their own, every other type shares the "module" wording
const cardText = (kind, key, params) => t(`entrySheet.${kind === 'education' ? 'education' : 'module'}.${key}`, params)

function addCard(kind, name) {
  if (!name.trim()) {
    toast(cardText(kind, 'nameRequired'), 'err')
    return false
  }
  return applyCards(api.createEsCard(sheet.value.id, name.trim(), kind))
}

async function renameCard(b, e) {
  const name = e.target.value.trim()
  if (!name) return (e.target.value = b.group)
  if (name === b.group) return
  if (!(await applyCards(api.renameEsCard(sheet.value.id, b.card, name)))) e.target.value = b.group
}

async function removeCard(b) {
  const message = cardText(b.cardKind, 'removeMessage', { name: b.group })
  const title = cardText(b.cardKind, 'removeTitle')
  if (!(await confirmDialog(message, { title, okText: t('common.delete'), danger: true }))) return
  const gone = new Set(b.items.map((q) => q.id))
  if (!(await applyCards(api.deleteEsCard(sheet.value.id, b.card)))) return
  for (const k of [...Object.keys(drafts), ...Object.keys(status)]) {
    if (!gone.has(Number(k.split(':')[1]))) continue
    clearTimeout(timers[k])
    delete drafts[k]
    delete status[k]
  }
}

function onDragStart(b, e) {
  dragId.value = b.card
  e.dataTransfer.effectAllowed = 'move'
  e.dataTransfer.setData('text/plain', String(b.card))
}

function onDragOver(b, e) {
  if (dragId.value == null) return
  e.preventDefault()
  overId.value = b.card
}

function onDragEnd() {
  dragId.value = null
  overId.value = null
  armedId.value = null
}

// the dragged card takes the place of the one it is dropped on
async function onDrop(b) {
  const from = dragId.value
  onDragEnd()
  if (from == null || from === b.card) return
  const ids = currentSection.value.blocks.filter((x) => x.card).map((x) => x.card)
  const fromAt = ids.indexOf(from)
  const toAt = ids.indexOf(b.card)
  ids.splice(fromAt, 1)
  ids.splice(toAt, 0, from)
  await applyCards(api.orderEsCards(sheet.value.id, ids))
}

// the left navigation picks one section (index into layout), the 保存记录 list, or the question setup
const active = ref(0)
const inSection = computed(() => typeof active.value === 'number')
const currentSection = computed(() =>
  inSection.value ? layout.value[Math.min(active.value, layout.value.length - 1)] ?? null : null,
)

function sectionStats(section) {
  const items = section.blocks.flatMap((b) => b.items)
  return {
    total: items.length,
    filled: items.filter((q) => draftOf(q.id).trim()).length,
    saving: items.some((q) => key(q.id) in status),
  }
}

// ---------- versions ----------

async function patchVersion(changes) {
  try {
    replaceVersion(await api.updateEsVersion(sheet.value.id, version.value.id, changes))
  } catch (e) {
    toast(e.message, 'err')
  }
}

function renameVersion(e) {
  const name = e.target.value.trim()
  if (!name) return (e.target.value = version.value.name)
  if (name !== version.value.name) patchVersion({ name })
}

async function addVersion() {
  const name = adding.name.trim()
  if (!name) return toast(t('entrySheet.versionNameRequired'), 'err')
  try {
    const v = await api.createEsVersion(sheet.value.id, {
      name,
      copy_from: adding.copy && version.value ? version.value.id : null,
    })
    sheet.value.versions.push(v)
    versionId.value = v.id
    Object.assign(adding, { open: false, name: '' })
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function removeVersion() {
  const ok = await confirmDialog(t('entrySheet.removeVersion.message', { name: version.value.name }), { title: t('entrySheet.removeVersion.title'), okText: t('common.delete'), danger: true })
  if (!ok) return
  const id = version.value.id
  try {
    await api.deleteEsVersion(sheet.value.id, id)
    for (const k of Object.keys(drafts)) if (k.startsWith(`${id}:`)) delete drafts[k]
    sheet.value.versions = sheet.value.versions.filter((v) => v.id !== id)
    versionId.value = sheet.value.versions[0]?.id ?? null
  } catch (e) {
    toast(e.message, 'err')
  }
}

function selectVersion(id) {
  versionId.value = id
}

// ---------- sheet setup: title + custom questions (the built-in ones come from the backend) ----------

function addQuestion(def = {}) {
  qform.value.push(toForm(def))
}

function moveQuestion(i, delta) {
  const j = i + delta
  if (j < 0 || j >= qform.value.length) return
  const list = qform.value
  ;[list[i], list[j]] = [list[j], list[i]]
}

async function removeQuestion(i) {
  const q = qform.value[i]
  const message = q.id ? t('entrySheet.removeQuestion.withAnswers') : t('entrySheet.removeQuestion.message')
  if (!(await confirmDialog(message, { title: t('entrySheet.removeQuestion.title'), okText: t('common.delete'), danger: true }))) return
  qform.value.splice(i, 1)
}

const questionPayload = (q) => ({
  id: q.id,
  kind: q.kind,
  group: q.group.trim(),
  question: q.question.trim(),
  options: q.optionsText.split('\n').map((o) => o.trim()).filter(Boolean),
})

async function saveSetup() {
  saving.value = true
  try {
    const questions = [...stdForm.value, ...qform.value].map(questionPayload)
    applyDetail(await api.updateEntrySheet(props.id, { title: sheet.value.title, questions }))
    toast(t('entrySheet.saved'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

// the title sits in the page header; renaming saves right away and leaves unsaved question edits alone
async function renameSheet() {
  const title = form.title.trim()
  if (!title) return (form.title = sheet.value.title)
  if (title === sheet.value.title) return
  try {
    const questions = sheet.value.questions.filter((q) => !q.card_id).map(toForm).map(questionPayload)
    sheet.value.title = (await api.updateEntrySheet(sheet.value.id, { title, questions })).title
    toast(t('entrySheet.renamed'))
  } catch (e) {
    form.title = sheet.value.title
    toast(e.message, 'err')
  }
}

async function removeSheet() {
  const ok = await confirmDialog(t('entrySheet.removeSheet.message', { title: sheet.value.title }), { title: t('entrySheet.removeSheet.title'), okText: t('common.delete'), danger: true })
  if (!ok) return
  try {
    await api.deleteEntrySheet(sheet.value.id)
    for (const k of Object.keys(drafts)) delete drafts[k]
    toast(t('entrySheet.deleted'))
    router.push('/entry-sheets')
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="page wide es-page">
    <div class="page-head">
      <div>
        <RouterLink to="/entry-sheets" class="back">{{ $t('entrySheet.backLink') }}</RouterLink>
        <input v-if="sheet" v-model="form.title" class="input title-input" :aria-label="$t('entrySheet.ariaName')" @change="renameSheet" />
      </div>
      <button v-if="sheet" class="btn danger" type="button" @click="removeSheet">{{ $t('entrySheet.deleteSheet') }}</button>
    </div>

    <div v-if="loading" class="empty">{{ $t('common.loading') }}</div>

    <template v-else>
      <template v-if="sheet">
        <!-- versions -->
        <section class="card">
          <div class="card-body vbar">
            <button
              v-for="v in sheet.versions" :key="v.id" type="button" class="vchip" :class="{ on: v.id === versionId }"
              @click="selectVersion(v.id)"
            >
              {{ v.name }}
              <span v-if="v.offer_company" class="vsub">{{ v.offer_company }}</span>
            </button>
            <button type="button" class="btn sm" @click="adding.open = !adding.open">{{ $t('entrySheet.newVersion') }}</button>
          </div>

          <form v-if="adding.open" class="card-body adding" @submit.prevent="addVersion">
            <input v-model="adding.name" class="input" :placeholder="$t('entrySheet.versionName')" autofocus />
            <label v-if="version" class="check">
              <input v-model="adding.copy" type="checkbox" /> {{ $t('entrySheet.copyFrom', { name: version.name }) }}
            </label>
            <button class="btn primary sm" type="submit">{{ $t('entrySheet.create') }}</button>
            <button class="btn ghost sm" type="button" @click="adding.open = false">{{ $t('common.cancel') }}</button>
          </form>

          <div v-if="version" class="card-body meta">
            <label class="field"><span>{{ $t('entrySheet.versionName') }}</span>
              <input :value="version.name" class="input" @change="renameVersion" />
            </label>
            <label class="field"><span>{{ $t('entrySheet.linkedOffer') }}</span>
              <select :value="version.offer_id ?? ''" class="select"
                @change="patchVersion({ offer_id: $event.target.value ? Number($event.target.value) : null })">
                <option value="">{{ $t('entrySheet.noLink') }}</option>
                <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.position ? $t('entrySheet.offerWithPosition', { company: o.company, position: o.position }) : o.company }}</option>
              </select>
            </label>
            <label class="field"><span>{{ $t('entrySheet.status') }}</span>
              <select :value="version.status" class="select" @change="patchVersion({ status: $event.target.value })">
                <option v-for="s in ES_STATUSES" :key="s.key" :value="s.key">{{ s.label }}</option>
              </select>
            </label>
            <label class="field"><span>{{ $t('entrySheet.deadline') }}</span>
              <input :value="version.deadline ?? ''" class="input" type="date"
                @change="patchVersion({ deadline: $event.target.value || null })" />
            </label>
            <div class="field vdel"><span>&nbsp;</span>
              <div class="vlinks">
                <RouterLink v-if="version.offer_id" :to="`/offers/${version.offer_id}`" class="btn sm">{{ $t('entrySheet.viewOffer') }}</RouterLink>
                <button class="btn danger sm" type="button" @click="removeVersion">{{ $t('entrySheet.deleteVersion') }}</button>
              </div>
            </div>
          </div>
        </section>

        <!-- left navigation: only the picked section is shown -->
        <div class="es-body">
          <aside class="card sidenav">
            <nav :aria-label="$t('entrySheet.sections')">
              <button
                v-for="(s, i) in layout" :key="i" class="navitem" :class="{ on: active === i }" type="button"
                @click="active = i"
              >
                <span class="navname">{{ s.title ? s.title.split('※')[0] : $t('common.other') }}</span>
                <span v-if="sectionStats(s).saving" class="navdot" :title="$t('entrySheet.savingDot')">●</span>
                <span class="navcount num">{{ sectionStats(s).filled }}/{{ sectionStats(s).total }}</span>
              </button>
              <button
                v-if="version" class="navitem" :class="{ on: active === 'snapshots' }" type="button"
                @click="active = 'snapshots'"
              >
                <span class="navname">{{ $t('entrySheet.snapshots') }}</span>
                <span class="navcount num">{{ version.snapshot_count }}</span>
              </button>
              <button class="navitem" :class="{ on: active === 'setup' }" type="button" @click="active = 'setup'">
                <span class="navname">{{ $t('entrySheet.setup') }}</span>
              </button>
            </nav>
            <div v-if="version" class="navfoot">
              <div class="muted small">{{ $t('entrySheet.filledProgress', { name: version.name, filled: filledCount, total: answerable.length }) }}</div>
              <div class="small status" :class="{ err: hasError }">{{ saveStatus }}</div>
              <button class="btn primary sm" type="button" :disabled="creatingSnapshot" @click="saveAll">{{ $t('entrySheet.saveAll') }}</button>
            </div>
          </aside>

          <div class="content">
            <section v-if="inSection && version && currentSection" class="card part">
              <h3 class="sec">{{ currentSection.title || $t('common.other') }}</h3>
              <div class="blocks">
                <template v-for="(b, bi) in currentSection.blocks" :key="bi">
                  <div
                    class="blockrow"
                    :class="[b.type, { card: b.card, dragging: b.card && dragId === b.card, over: b.card && overId === b.card && dragId !== b.card }]"
                    :draggable="!!b.card && armedId === b.card"
                    @dragstart="b.card && onDragStart(b, $event)" @dragover="b.card && onDragOver(b, $event)"
                    @drop.prevent="b.card && onDrop(b)" @dragend="onDragEnd"
                  >
                    <div v-if="b.type === 'group'" class="grouplabel" :class="{ cardhead: b.card }">
                      <template v-if="b.card">
                        <span class="handle" :title="cardText(b.cardKind, 'dragTitle')" @mousedown="armedId = b.card">⋮⋮</span>
                        <input
                          class="input cardname" :value="b.group" :aria-label="cardText(b.cardKind, 'nameAria')"
                          maxlength="100" @change="renameCard(b, $event)"
                        />
                        <button
                          class="trash" type="button" :title="$t('common.delete')" :aria-label="$t('common.delete')"
                          @click="removeCard(b)"
                        >
                          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                            <path d="M3 6h18" /><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
                            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" /><path d="M10 11v6M14 11v6" />
                          </svg>
                        </button>
                      </template>
                      <template v-else>{{ b.group }}</template>
                    </div>
                    <div class="tiles">
                      <div v-for="(row, ri) in rowsOf(b.items)" :key="ri" class="fieldrow" :class="{ pair: row.length > 1 }">
                        <EsField
                          v-for="q in row" :key="q.id" :q="q" :text="draftOf(q.id)" :state="status[key(q.id)]"
                          @input="(t) => setDraft(q, t)"
                        />
                      </div>
                    </div>
                  </div>
                </template>
                <!-- one "add" module at the very bottom of a section that holds cards -->
                <EsAddCard v-if="currentSection.cards" :kinds="currentSection.cards" :add="addCard" />
              </div>
            </section>
            <div v-else-if="inSection && !version" class="card empty">{{ $t('entrySheet.noVersion') }}</div>

      <!-- sheet setup -->
      <EsSnapshots
              v-if="active === 'snapshots' && version" :key="`${version.id}:${snapshotTick}`" :sheet-id="sheet.id"
              :version="version" :questions="sheet.questions" @restored="onRestored" @deleted="version.snapshot_count--"
            />

            <section v-if="active === 'setup'" class="card">
        <div class="card-head">
          <h2>{{ $t('entrySheet.questions') }}</h2>
        </div>
        <div class="card-body">
          <h3 class="sub">{{ $t('entrySheet.customHeading') }}</h3>
          <p class="muted small hint">{{ $t('entrySheet.setupHint') }}</p>
          <div class="presets">
            <span class="muted small">{{ $t('entrySheet.presets') }}</span>
            <button v-for="p in ES_PRESET_QUESTIONS" :key="p" class="btn sm" type="button"
              @click="addQuestion({ question: p })">＋ {{ p }}</button>
          </div>

          <div v-for="(q, i) in qform" :key="q.uid" class="qedit" :class="{ section: q.kind === 'section' }">
            <div class="qedit-row">
              <span class="num q-no">{{ i + 1 }}</span>
              <select v-model="q.kind" class="select kind">
                <option v-for="k in ES_KINDS" :key="k.key" :value="k.key">{{ k.label }}</option>
              </select>
              <input v-model="q.question" class="input" :placeholder="q.kind === 'section' ? $t('entrySheet.sectionTitle') : $t('entrySheet.questionName')" />
              <button class="btn ghost sm" type="button" :disabled="i === 0" @click="moveQuestion(i, -1)">↑</button>
              <button class="btn ghost sm" type="button" :disabled="i === qform.length - 1" @click="moveQuestion(i, 1)">↓</button>
              <button class="btn ghost sm danger-text" type="button" @click="removeQuestion(i)">✕</button>
            </div>
            <div v-if="q.kind !== 'section'" class="qedit-row sub-row">
              <input v-model="q.group" class="input" :placeholder="$t('entrySheet.groupPlaceholder')" />
            </div>
            <div v-if="q.kind === 'choice' || q.kind === 'multi'" class="qedit-row sub-row">
              <textarea v-model="q.optionsText" class="textarea" rows="3" :placeholder="$t('entrySheet.optionsPlaceholder')" />
            </div>
          </div>
          <button class="btn add" type="button" @click="addQuestion()">{{ $t('entrySheet.addQuestion') }}</button>

          <details v-if="stdForm.length" class="std">
            <summary>{{ $t('entrySheet.stdSummary', { count: stdForm.length }) }}</summary>
            <div v-for="q in stdForm" :key="q.uid" class="std-row" :class="{ section: q.kind === 'section' }">
              <span class="std-label"><template v-if="q.group">{{ q.group }} / </template>{{ q.question }}</span>
            </div>
          </details>

          <div class="setup-foot">
            <button class="btn primary" type="button" :disabled="saving" @click="saveSetup">
              {{ saving ? $t('entrySheet.savingSetup') : $t('entrySheet.saveSetup') }}
            </button>
          </div>
        </div>
      </section>
          </div>
        </div>
      </template>

    </template>
  </div>
</template>

<style scoped>
.back { display: inline-block; color: var(--muted); font-size: 13px; margin-bottom: 6px; }
.back:hover { color: var(--text-2); }
.small { font-size: 12px; }
.head-right { display: flex; align-items: center; gap: 12px; }
.hint { margin: 0 0 12px; }
.sec { margin: 22px 0 12px; padding: 8px 12px; background: var(--accent-soft); border-left: 3px solid var(--accent); border-radius: 4px; font-size: 14px; }
.es-page { max-width: 1280px; }
.es-body { display: grid; grid-template-columns: 230px minmax(0, 1fr); gap: 16px; align-items: start; margin-top: 16px; }
.sidenav { position: sticky; top: 12px; padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.sidenav nav { display: flex; flex-direction: column; gap: 2px; }
.navitem { display: flex; align-items: center; gap: 6px; height: 34px; padding: 0 10px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--text-2); font: 500 13px var(--font); cursor: pointer; text-align: left; }
.navitem:hover { background: var(--surface-2); color: var(--text); }
.navitem.on { background: var(--accent-soft); color: var(--text); }
.navname { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.navdot { color: var(--warn); font-size: 10px; }
.navcount { font-size: 11px; color: var(--muted); }
.status { color: var(--muted); }
.status.err { color: var(--danger); }
.navfoot { display: flex; flex-direction: column; gap: 8px; padding: 10px 6px 4px; border-top: 1px solid var(--border); }
.content { min-width: 0; max-width: 1000px; }
.part { padding: 12px 14px 14px; }
.sec { margin: 0 0 10px; font-size: 13px; color: var(--accent); }
.blocks { display: flex; flex-direction: column; gap: 12px; }
.grouplabel { margin-bottom: 8px; font-size: 13px; font-weight: 600; line-height: 1.4; color: var(--text); overflow-wrap: anywhere; }
.tiles { display: flex; flex-direction: column; gap: 10px; }
.fieldrow.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.fieldrow > * { min-width: 0; }
@media (max-width: 560px) {
  .fieldrow.pair { grid-template-columns: 1fr; }
}
.blockrow.group .tiles { padding-left: 14px; border-left: 2px solid var(--border); }
.blockrow.card { padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-sm); }
.blockrow.card .tiles { padding-left: 0; border-left: 0; }
.blockrow.card.dragging { opacity: .45; }
.blockrow.card.over { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.cardhead { display: flex; align-items: center; gap: 8px; }
.trash { display: grid; place-items: center; width: 32px; height: 32px; margin-left: auto; border: 0; border-radius: var(--radius-sm); background: none; color: var(--danger); cursor: pointer; }
.trash:hover { background: var(--danger-soft); }
.handle { padding: 2px 4px; color: var(--muted); letter-spacing: -2px; cursor: grab; user-select: none; }
.handle:active { cursor: grabbing; }
.cardname { flex: 1; max-width: 640px; height: 30px; padding: 0 8px; font-weight: 600; background: var(--bg); }
.cardname:hover { border-color: var(--accent); }
.qedit { border: 1px solid var(--border); border-radius: var(--radius-sm); padding: 8px; margin-bottom: 8px; background: var(--bg); }
.qedit.section { border-left: 3px solid var(--accent); }
.qedit-row { display: flex; align-items: center; gap: 8px; }
.sub-row { margin-top: 6px; padding-left: 36px; }
.kind { width: 110px; flex-shrink: 0; }

.section + .section, .card + .card { margin-top: 16px; }
.empty { color: var(--muted); text-align: center; padding: 28px 12px; font-size: 13px; }
.danger-text { color: var(--danger); }
.spacer { flex: 1; }

.vbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 14px; }
.vchip {
  display: inline-flex; align-items: baseline; gap: 6px; height: 32px; padding: 0 14px; align-items: center;
  border: 1px solid var(--border-strong); border-radius: 999px; background: var(--surface-2);
  color: var(--text-2); font: 500 13px var(--font); cursor: pointer;
}
.vchip:hover { color: var(--text); }
.vchip.on { background: var(--accent-soft); border-color: var(--accent); color: var(--text); }
.vsub { font-size: 11px; color: var(--muted); }
.adding { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; border-top: 1px solid var(--border); }
.adding .input { max-width: 240px; }
.check { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text-2); }
.meta { display: grid; grid-template-columns: 1.2fr 1.6fr 1fr 1fr auto; gap: 10px 12px; align-items: end; border-top: 1px solid var(--border); padding: 10px 14px 12px; }
.vlinks { display: flex; gap: 8px; }

.title-input { width: min(520px, 100%); height: 40px; font-size: 20px; font-weight: 600; background: transparent; border-color: transparent; padding: 0 8px; margin-left: -8px; }
.title-input:hover { border-color: var(--border-strong); }
.title-input:focus { background: var(--bg); }
.std { margin-top: 22px; border-top: 1px solid var(--border); padding-top: 12px; }
.std summary { cursor: pointer; color: var(--text-2); font-size: 13px; }
.std-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 5px 0; border-bottom: 1px solid var(--border); font-size: 13px; color: var(--text-2); }
.std-row.section { margin-top: 8px; color: var(--accent); font-weight: 600; }
.std-label { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.sub { margin: 22px 0 10px; font-size: 14px; }
.presets { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 12px; }
.q-no { color: var(--accent); font-weight: 600; width: 28px; flex-shrink: 0; text-align: right; }
.add { width: 100%; margin-top: 4px; border-style: dashed; background: transparent; color: var(--text-2); }
.setup-foot { display: flex; justify-content: flex-end; margin-top: 18px; }

@media (max-width: 900px) {
  .meta { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 900px) {
  .es-body { grid-template-columns: 1fr; }
  .sidenav { position: static; }
  .sidenav nav { flex-direction: row; overflow-x: auto; }
  .navitem { white-space: nowrap; flex-shrink: 0; }
}
@media (max-width: 760px) {
  .qedit-row { flex-wrap: wrap; }
}
</style>
