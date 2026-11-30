<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { RouterLink, onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import DatePicker from '../components/DatePicker.vue'
import EsAddCard from '../components/EsAddCard.vue'
import EsField from '../components/EsField.vue'
import { confirmDialog } from '../confirm'
import { ES_STATUSES, ES_STATUS_MAP } from '../constants'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const sheet = ref(null) // saved state from the server
const offers = ref([])
const loading = ref(true)
const versionId = ref(null)
const adding = reactive({ open: false, name: '', offerId: '' })
const drafts = reactive({}) // `${versionId}:${questionId}` -> text typed and not yet confirmed by the server

const version = computed(() => sheet.value?.versions.find((v) => v.id === versionId.value) ?? null)
// there is one ES: its first version is the base, every other version is a specialization copied from it
const baseVersion = computed(() => sheet.value?.versions[0] ?? null)
const specs = computed(() => sheet.value?.versions.slice(1) ?? [])
const isBase = computed(() => !!version.value && version.value.id === baseVersion.value?.id)

// ---------- loading ----------

function applyDetail(detail) {
  sheet.value = detail
  if (!detail.versions.some((v) => v.id === versionId.value)) {
    const wanted = Number(route.query.version)
    versionId.value = (detail.versions.find((v) => v.id === wanted) ?? detail.versions[0])?.id ?? null
  }
}

// the oldest sheet is the ES; it (and its base version) is created on first visit
async function baseSheet() {
  const sheets = await api.listEntrySheets()
  let first = sheets.reduce((a, b) => (a && a.id < b.id ? a : b), null)
  if (!first) first = await api.createEntrySheet({ title: 'ES', questions: [] })
  let detail = await api.getEntrySheet(first.id)
  if (!detail.versions.length) {
    await api.createEsVersion(detail.id, { name: t('entrySheet.base') })
    detail = await api.getEntrySheet(detail.id)
  }
  return detail
}

async function load() {
  loading.value = true
  try {
    offers.value = await api.listOffers()
    applyDetail(await baseSheet())
  } catch (e) {
    toast(t('entrySheet.loadFailed', { message: e.message }), 'err')
  } finally {
    loading.value = false
  }
}
onMounted(load)

// links from elsewhere (calendar, offer page) pick a version with ?version=
watch(() => route.query.version, (v) => {
  const id = v == null ? baseVersion.value?.id : Number(v)
  if (sheet.value?.versions.some((x) => x.id === id)) versionId.value = id
})

// ---------- answer boxes: every change is saved automatically ----------

const SAVE_DELAY = 800 // ms after the last keystroke
const key = (qid, vid = versionId.value) => `${vid}:${qid}`
const answerOf = (qid) => version.value?.answers.find((a) => a.question_id === qid)
const draftOf = (qid) => drafts[key(qid)] ?? answerOf(qid)?.text ?? ''
const timers = {}
const chains = {} // key -> promise of the latest write, so writes of one box never overlap
const status = reactive({}) // key -> 'pending' | 'saving' | 'error'; absent = saved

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

// the built-in sections that hold cards, and the card type their 添加 card creates
const CARD_SECTIONS = { 学歴: 'education', '自己PR・志望動機': 'custom' }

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

// the tab bar picks one section (index into layout)
const active = ref(0)
const currentSection = computed(() => layout.value[Math.min(active.value, layout.value.length - 1)] ?? null)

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
    if (!(await flushAll())) return toast(t('entrySheet.saveAllPending'), 'err') // the copy takes the base's saved text
    const v = await api.createEsVersion(sheet.value.id, {
      name,
      offer_id: adding.offerId ? Number(adding.offerId) : null,
      copy_from: baseVersion.value.id,
    })
    sheet.value.versions.push(v)
    selectVersion(v.id)
    Object.assign(adding, { open: false, name: '', offerId: '' })
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function removeVersion() {
  if (isBase.value) return
  const ok = await confirmDialog(t('entrySheet.removeVersion.message', { name: version.value.name }), { title: t('entrySheet.removeVersion.title'), okText: t('common.delete'), danger: true })
  if (!ok) return
  const id = version.value.id
  try {
    await api.deleteEsVersion(sheet.value.id, id)
    for (const k of Object.keys(drafts)) if (k.startsWith(`${id}:`)) delete drafts[k]
    sheet.value.versions = sheet.value.versions.filter((v) => v.id !== id)
    selectVersion(baseVersion.value?.id ?? null)
  } catch (e) {
    toast(e.message, 'err')
  }
}

function selectVersion(id) {
  versionId.value = id
  router.replace({ query: id === baseVersion.value?.id || id == null ? {} : { version: id } })
}

</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ $t('entrySheet.title') }}</h1>
      </div>
    </div>

    <div v-if="loading" class="empty">{{ $t('common.loading') }}</div>

    <template v-else>
      <template v-if="sheet">
        <div class="es-body">
          <!-- left: the base version and the specializations derived from it -->
          <aside class="card sidenav">
            <nav :aria-label="$t('entrySheet.versions')">
              <button
                v-if="baseVersion" class="navitem vitem" :class="{ on: baseVersion.id === versionId }" type="button"
                @click="selectVersion(baseVersion.id)"
              >
                <span class="navname">{{ $t('entrySheet.base') }}</span>
              </button>
              <div class="navlabel muted">{{ $t('entrySheet.specs') }}</div>
              <button
                v-for="v in specs" :key="v.id" class="navitem vitem" :class="{ on: v.id === versionId }" type="button"
                @click="selectVersion(v.id)"
              >
                <span class="vtext">
                  <span class="navname">{{ v.name }}</span>
                  <span v-if="v.offer_company" class="vsub">{{ v.offer_company }}</span>
                </span>
                <span class="badge" :style="{ '--c': ES_STATUS_MAP[v.status].color }">{{ ES_STATUS_MAP[v.status].label }}</span>
              </button>
              <div v-if="!specs.length" class="muted small nospec">{{ $t('entrySheet.noSpecs') }}</div>
            </nav>

            <form v-if="adding.open" class="adding" @submit.prevent="addVersion">
              <input v-model="adding.name" class="input" :placeholder="$t('entrySheet.versionName')" autofocus />
              <select v-model="adding.offerId" class="select">
                <option value="">{{ $t('entrySheet.noLink') }}</option>
                <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.position ? $t('entrySheet.offerWithPosition', { company: o.company, position: o.position }) : o.company }}</option>
              </select>
              <p class="muted small">{{ $t('entrySheet.specHint') }}</p>
              <div class="adding-btns">
                <button class="btn primary sm" type="submit">{{ $t('entrySheet.create') }}</button>
                <button class="btn ghost sm" type="button" @click="adding.open = false">{{ $t('common.cancel') }}</button>
              </div>
            </form>
            <button v-else-if="baseVersion" class="btn sm add" type="button" @click="adding.open = true">{{ $t('entrySheet.newSpec') }}</button>
          </aside>

          <div class="main">
            <!-- a specialization shows its settings; the base has none -->
            <section v-if="version && !isBase" class="card">
              <div class="card-body meta">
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
                  <DatePicker :model-value="version.deadline ?? ''" @update:model-value="patchVersion({ deadline: $event || null })" />
                </label>
                <div class="field vdel"><span>&nbsp;</span>
                  <div class="vlinks">
                    <RouterLink v-if="version.offer_id" :to="`/offers/${version.offer_id}`" class="btn sm">{{ $t('entrySheet.viewOffer') }}</RouterLink>
                    <button class="btn danger sm" type="button" @click="removeVersion">{{ $t('entrySheet.deleteVersion') }}</button>
                  </div>
                </div>
              </div>
            </section>

            <!-- sections of the form -->
            <div class="card tabbar">
              <nav class="tabs" :aria-label="$t('entrySheet.sections')">
                <button
                  v-for="(s, i) in layout" :key="i" class="tab" :class="{ on: active === i }" type="button"
                  @click="active = i"
                >
                  {{ s.title ? s.title.split('※')[0] : $t('common.other') }}
                  <span v-if="sectionStats(s).saving" class="navdot" :title="$t('entrySheet.savingDot')">●</span>
                  <span class="navcount num">{{ sectionStats(s).filled }}/{{ sectionStats(s).total }}</span>
                </button>
              </nav>
            </div>

          <div class="content">
            <section v-if="version && currentSection" class="card part">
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
                <EsAddCard v-if="currentSection.cards" :kind="currentSection.cards" :add="addCard" />
              </div>
            </section>
          </div>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.small { font-size: 12px; }
.head-right { display: flex; align-items: center; gap: 12px; }
.sec { margin: 22px 0 12px; padding: 8px 12px; background: var(--accent-soft); border-left: 3px solid var(--accent); border-radius: 4px; font-size: 14px; }
.es-body { display: grid; grid-template-columns: 230px minmax(0, 1fr); gap: 16px; align-items: start; }
.sidenav { position: sticky; top: 12px; padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.sidenav nav { display: flex; flex-direction: column; gap: 2px; }
.navitem { display: flex; align-items: center; gap: 6px; height: 34px; padding: 0 10px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--text-2); font: 500 13px var(--font); cursor: pointer; text-align: left; }
.navitem:hover { background: var(--surface-2); color: var(--text); }
.navitem.on { background: var(--accent-soft); color: var(--text); }
.navname { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.navdot { color: var(--warn); font-size: 10px; }
.navcount { font-size: 11px; color: var(--muted); }
.navlabel { padding: 10px 10px 4px; font-size: 11px; font-weight: 600; letter-spacing: .04em; }
.vitem { height: auto; min-height: 34px; padding: 6px 10px; }
.vtext { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.vtext .navname { flex: none; }
.vsub { font-size: 11px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nospec { padding: 4px 10px 6px; }
.adding { display: flex; flex-direction: column; gap: 8px; padding: 10px 6px 4px; border-top: 1px solid var(--border); }
.adding p { margin: 0; }
.adding-btns { display: flex; gap: 8px; }
.sidenav .add { margin: 2px 4px 4px; }
.main { min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.main > .card + .card { margin-top: 0; }
.tabbar { padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.tabs { display: flex; flex-wrap: wrap; gap: 4px; }
.tab { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 12px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--text-2); font: 500 13px var(--font); cursor: pointer; white-space: nowrap; }
.tab:hover { background: var(--surface-2); color: var(--text); }
.tab.on { background: var(--accent-soft); color: var(--text); }
.content { min-width: 0; }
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

.section + .section, .card + .card { margin-top: 16px; }
.empty { color: var(--muted); text-align: center; padding: 28px 12px; font-size: 13px; }
.spacer { flex: 1; }

.meta { display: grid; grid-template-columns: 1.2fr 1.6fr 1fr 1fr auto; gap: 10px 12px; align-items: end; padding: 10px 14px 12px; }
.vlinks { display: flex; gap: 8px; }


@media (max-width: 900px) {
  .meta { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 900px) {
  .es-body { grid-template-columns: 1fr; }
  .sidenav { position: static; }
  .sidenav nav { flex-direction: row; overflow-x: auto; }
  .navitem { white-space: nowrap; flex-shrink: 0; }
  .navlabel, .nospec { display: none; }
}
</style>
