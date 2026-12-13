<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import EsAddCard from '../components/EsAddCard.vue'
import EsField from '../components/EsField.vue'
import EsFiles from '../components/EsFiles.vue'
import { confirmDialog } from '../confirm'
import { loadBaseSheet } from '../esSheet'
import { jaLabel } from '../jaLabels'

const { t } = useI18n()

const sheet = ref(null) // saved state from the server
const files = ref([]) // 其他资料: images / documents uploaded on the last tab
const loading = ref(true)
const drafts = reactive({}) // `${versionId}:${questionId}` -> text typed and not yet confirmed by the server

// this page edits the base (通用版) only; each company's version is edited on its offer's ES tab
const version = computed(() => sheet.value?.versions[0] ?? null)
const versionId = computed(() => version.value?.id ?? null)

// ---------- loading ----------

async function load() {
  loading.value = true
  try {
    [sheet.value, files.value] = await Promise.all([loadBaseSheet(), api.listEsFiles()])
  } catch (e) {
    toast(t('entrySheet.loadFailed', { message: e.message }), 'err')
  } finally {
    loading.value = false
  }
}
onMounted(load)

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
const CARD_SECTIONS = { 学歴: 'education', その他の内容: 'custom' }

const layout = computed(() => {
  const sections = []
  let cur = { title: '', blocks: [] }
  sections.push(cur)
  for (const q of sheet.value?.questions ?? []) {
    if (q.card_version != null) continue // a card of one company's version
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

// ---------- cards (学歴 entries, その他の内容 entries): add, rename, delete, drag to reorder ----------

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
  const shown = jaLabel(b.group) // a built-in card name is stored in Japanese and shown in the interface language
  const name = e.target.value.trim()
  if (!name) return (e.target.value = shown)
  if (name === shown || name === b.group) return
  if (!(await applyCards(api.renameEsCard(sheet.value.id, b.card, name)))) e.target.value = shown
}

async function removeCard(b) {
  const message = cardText(b.cardKind, 'removeMessage', { name: jaLabel(b.group) })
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

// the tab bar picks one section (index into layout), or FILES: the 其他资料 uploads after the last section
const FILES = 'files'
const active = ref(0)
const currentSection = computed(() =>
  active.value === FILES ? null : (layout.value[Math.min(active.value, layout.value.length - 1)] ?? null),
)

function sectionStats(section) {
  const items = section.blocks.flatMap((b) => b.items)
  return {
    total: items.length,
    filled: items.filter((q) => draftOf(q.id).trim()).length,
    saving: items.some((q) => key(q.id) in status),
  }
}

</script>

<template>
  <div class="page">
    <div v-if="loading" class="empty">{{ $t('common.loading') }}</div>

    <template v-else>
      <template v-if="sheet">
        <div class="es-body">
          <div class="main">
            <!-- sections of the form -->
            <div class="card tabbar">
              <nav class="tabs" :aria-label="$t('entrySheet.sections')">
                <button
                  v-for="(s, i) in layout" :key="i" class="tab" :class="{ on: active === i }" type="button"
                  @click="active = i"
                >
                  {{ s.title ? jaLabel(s.title).split('※')[0] : $t('common.other') }}
                  <span v-if="sectionStats(s).saving" class="navdot" :title="$t('entrySheet.savingDot')">●</span>
                  <span class="navcount num">{{ sectionStats(s).filled }}/{{ sectionStats(s).total }}</span>
                </button>
                <button class="tab" :class="{ on: active === FILES }" type="button" @click="active = FILES">
                  {{ $t('entrySheet.files.tab') }}
                  <span class="navcount num">{{ files.length }}</span>
                </button>
              </nav>
            </div>

          <div class="content">
            <EsFiles v-if="active === FILES" v-model:files="files" />
            <section v-else-if="version && currentSection" class="card part">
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
                          class="input cardname" :value="jaLabel(b.group)" :aria-label="cardText(b.cardKind, 'nameAria')"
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
                      <template v-else>{{ jaLabel(b.group) }}</template>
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
.es-body { max-width: 1080px; } /* long Japanese lines stay readable on wide screens */
.navdot { color: var(--warn); font-size: 10px; }
.navcount { font-size: 11px; color: var(--muted); }
.main { min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.main > .card + .card { margin-top: 0; }
.tabbar { padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.tabs { display: flex; flex-wrap: wrap; gap: 4px; }
.tab { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 12px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--text-2); font: 500 13px var(--font); cursor: pointer; white-space: nowrap; }
.tab:hover { background: var(--surface-2); color: var(--text); }
.tab.on { background: var(--accent-soft); color: var(--text); }
.content { min-width: 0; }
.part { padding: 16px; }
.blocks { display: flex; flex-direction: column; gap: 14px; }
/* the section and the cards already frame the fields: a field is just its label over its box */
.part :deep(.cell) { padding: 0; background: none; border: 0; }
.grouplabel { margin-bottom: 8px; font-size: 13px; font-weight: 600; line-height: 1.4; color: var(--text); overflow-wrap: anywhere; }
.tiles { display: flex; flex-direction: column; gap: 10px; }
.fieldrow.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.fieldrow > * { min-width: 0; }
@media (max-width: 560px) {
  .fieldrow.pair { grid-template-columns: 1fr; }
}
.blockrow.group .tiles { padding-left: 14px; border-left: 2px solid var(--border); }
.blockrow.card { padding: 12px 14px 14px; background: var(--surface-2); border: 1px solid var(--border); border-radius: var(--radius-sm); }
.blockrow.card .grouplabel { margin-bottom: 10px; }
.blockrow.card .tiles { padding-left: 0; border-left: 0; }
.blockrow.card.dragging { opacity: .45; }
.blockrow.card.over { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.cardhead { display: flex; align-items: center; gap: 8px; }
.trash { display: grid; place-items: center; width: 32px; height: 32px; margin-left: auto; border: 0; border-radius: var(--radius-sm); background: none; color: var(--danger); cursor: pointer; }
.trash:hover { background: var(--danger-soft); }
.handle { padding: 2px 4px; color: var(--muted); letter-spacing: -2px; cursor: grab; user-select: none; }
.handle:active { cursor: grabbing; }
/* the card's name reads as its title; the input border shows only when pointing at or editing it */
.cardname { flex: 1; min-width: 0; height: 32px; padding: 0 8px; font-size: 14px; font-weight: 600; background: none; border-color: transparent; text-overflow: ellipsis; }
.cardname:hover { border-color: var(--border); }
.cardname:focus { border-color: var(--accent); background: var(--bg); }

.section + .section, .card + .card { margin-top: 16px; }
.empty { color: var(--muted); text-align: center; padding: 28px 12px; font-size: 13px; }
.spacer { flex: 1; }

</style>
