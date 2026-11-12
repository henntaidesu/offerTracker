<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import OfferForm from '../components/OfferForm.vue'
import MessagesCard from '../components/MessagesCard.vue'
import PostingsCard from '../components/PostingsCard.vue'
import ResearchCard from '../components/ResearchCard.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Stars from '../components/Stars.vue'
import SourceIcon from '../components/SourceIcon.vue'
import {
  ES_STATUS_MAP, EVENT_MAP, EVENT_TYPES, FINAL_STATUSES, STATUS_FLOW, STATUS_MAP,
  daysUntil, eventTitle, nextStatus, formatDate, formatDateTime, formatSalary, localNow, workStyleLabel,
} from '../constants'

const props = defineProps({ id: { type: String, required: true }, tab: { type: String, default: '' } })
const router = useRouter()
const { t, te } = useI18n()

const offer = ref(null)
const editing = ref(false)
const ev = reactive({ type: 'interview', title: '', happened_at: localNow(), note: '' })
const addingEvent = ref(false)

const notesDraft = ref('')
const savingNotes = ref(false)

async function load() {
  try {
    offer.value = await api.getOffer(props.id)
    notesDraft.value = offer.value.notes
  } catch (e) {
    toast(e.message, 'err')
    router.replace('/offers')
  }
}
watch(() => props.id, load, { immediate: true })

const tabs = computed(() => [
  { key: '', label: t('offerDetail.tabs.overview'), count: offer.value.events.length },
  { key: 'research', label: t('offerDetail.tabs.research') },
  { key: 'notes', label: t('offerDetail.tabs.notes'), dot: !!offer.value.notes },
  { key: 'messages', label: t('offerDetail.tabs.messages'), count: offer.value.messages?.length ?? 0 },
])
const tabTo = (key) => `/offers/${props.id}${key ? '/' + key : ''}`

async function saveNotes() {
  savingNotes.value = true
  try {
    offer.value = await api.updateOffer(offer.value.id, { notes: notesDraft.value })
    notesDraft.value = offer.value.notes
    toast(t('offerDetail.notesSaved'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    savingNotes.value = false
  }
}

const tags = computed(() => (offer.value?.tags || '').split(/[,，、]/).map((s) => s.trim()).filter(Boolean))
const now = localNow()
const isFuture = (e) => e.happened_at.slice(0, 16) > now

const info = computed(() => {
  const o = offer.value
  return [
    [t('offerDetail.info.salary'), formatSalary(o)],
    [t('offerDetail.info.location'), o.location || '—'],
    [t('offerDetail.info.workStyle'), o.work_style ? workStyleLabel(o.work_style) : '—'],
    [t('offerDetail.info.contact'), o.contact || '—'],
    [t('offerDetail.info.received'), formatDate(o.received_at)],
    [t('offerDetail.info.deadline'), o.deadline ? t('offerDetail.deadlineValue', { date: formatDate(o.deadline), due: dueText(o.deadline) }) : '—'],
    [t('offerDetail.info.created'), formatDateTime(o.created_at)],
    [t('offerDetail.info.updated'), formatDateTime(o.updated_at)],
  ]
})

function dueText(d) {
  const n = daysUntil(d)
  return n < 0 ? t('offerDetail.due.past', { n: -n }) : n === 0 ? t('offerDetail.due.today') : t('offerDetail.due.left', { n })
}

const next = computed(() => nextStatus(offer.value.status))
const open = computed(() => !FINAL_STATUSES.includes(offer.value.status))
// stepper shows the main flow; an accepted / declined / closed offer additionally shows where it ended
const steps = computed(() => {
  const cur = offer.value.status
  const flow = STATUS_FLOW.includes(cur) ? STATUS_FLOW : [...STATUS_FLOW, cur]
  const at = flow.indexOf(cur)
  return flow.map((k, i) => ({ ...STATUS_MAP[k], done: i < at, on: i === at }))
})

async function setStatus(status) {
  const label = STATUS_MAP[status].label
  if (!(await confirmDialog(t('offerDetail.confirmAdvance', { status: label }), { title: t('offerDetail.advanceTitle'), okText: t('offerDetail.advance') }))) return
  try {
    offer.value = await api.updateOffer(offer.value.id, { status })
    toast(t('offerDetail.statusUpdated', { status: STATUS_MAP[status].label }))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function toggleFavorite() {
  try {
    offer.value = await api.updateOffer(offer.value.id, { favorite: !offer.value.favorite })
    toast(offer.value.favorite ? t('offerDetail.followed') : t('offerDetail.unfollowed'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function setRating(rating) {
  try {
    offer.value = await api.updateOffer(offer.value.id, { rating })
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function remove() {
  if (!(await confirmDialog(t('offerDetail.confirmDeleteOffer', { company: offer.value.company }), { title: t('offerDetail.deleteOfferTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteOffer(offer.value.id)
    toast(t('offerDetail.deleted'))
    router.push('/offers')
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function addEvent() {
  if (!ev.title.trim()) return toast(t('offerDetail.titleRequired'), 'err')
  addingEvent.value = true
  try {
    offer.value = await api.addEvent(offer.value.id, { ...ev })
    Object.assign(ev, { title: '', note: '', happened_at: localNow() })
    toast(t('offerDetail.recordAdded'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    addingEvent.value = false
  }
}

async function removeEvent(e) {
  if (!(await confirmDialog(t('offerDetail.deleteRecordConfirm'), { title: t('offerDetail.deleteRecordTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteEvent(e.id)
    offer.value.events = offer.value.events.filter((x) => x.id !== e.id)
  } catch (err) {
    toast(err.message, 'err')
  }
}

function onSaved(o) {
  offer.value = o
  notesDraft.value = o.notes
  editing.value = false
}
</script>

<template>
  <div v-if="offer" class="page wide">
    <RouterLink to="/offers" class="back">{{ $t('offerDetail.backToList') }}</RouterLink>

    <div class="page-head">
      <div class="title">
        <div class="t1">
          <h1>
            <a v-if="offer.source_url" :href="offer.source_url" target="_blank" rel="noopener" class="co-link" :title="$t('offerDetail.openSource')">{{ offer.company }}</a>
            <template v-else>{{ offer.company }}</template>
          </h1>
          <StatusBadge :status="offer.status" />
        </div>
        <p>
          {{ offer.position || $t('offerDetail.noPosition') }} ·
          <SourceIcon :source="offer.source" />
        </p>
      </div>
      <div class="actions">
        <button class="btn fav" :class="{ on: offer.favorite }" @click="toggleFavorite">
          {{ offer.favorite ? $t('offerDetail.favorited') : $t('offerDetail.favorite') }}
        </button>
        <button class="btn" @click="editing = true">{{ $t('common.edit') }}</button>
        <template v-if="open">
          <button class="btn" @click="setStatus('declined')">{{ $t('offerDetail.decline') }}</button>
          <button class="btn" @click="setStatus('closed')">{{ $t('offerDetail.end') }}</button>
        </template>
        <button class="btn danger" @click="remove">{{ $t('common.delete') }}</button>
      </div>
    </div>

    <div class="card stepper">
      <div class="steps">
        <span
          v-for="s in steps" :key="s.key" class="step" :class="{ on: s.on, done: s.done }"
          :style="{ '--c': s.color }"
        >{{ s.done ? '✓ ' : '' }}{{ s.label }}</span>
      </div>
      <div v-if="next" class="step-actions">
        <button class="btn primary" @click="setStatus(next)">{{ $t('offerDetail.nextStep', { status: STATUS_MAP[next].label }) }}</button>
      </div>
    </div>

    <nav class="tabs">
      <RouterLink
        v-for="t in tabs" :key="t.key" :to="tabTo(t.key)" replace class="tab" :class="{ on: (tab || '') === t.key }"
      >
        {{ t.label }}
        <span v-if="t.count" class="num cnt">{{ t.count }}</span>
        <span v-else-if="t.dot" class="tdot" />
      </RouterLink>
    </nav>

    <ResearchCard v-if="tab === 'research'" :offer="offer" />

    <div v-else-if="tab === 'notes'" class="card">
      <div class="card-head">
        <h2>{{ $t('offerDetail.notes') }}</h2>
        <span v-if="notesDraft !== offer.notes" class="muted small">{{ $t('offerDetail.unsaved') }}</span>
      </div>
      <form class="card-body notes-form" @submit.prevent="saveNotes">
        <textarea
          v-model="notesDraft" class="textarea notes-input" :placeholder="$t('offerDetail.notesPlaceholder')"
          @keydown.ctrl.enter="saveNotes"
        />
        <div class="notes-actions">
          <span class="muted small">{{ $t('offerDetail.saveHint') }}</span>
          <button class="btn ghost" type="button" :disabled="notesDraft === offer.notes" @click="notesDraft = offer.notes">{{ $t('offerDetail.revert') }}</button>
          <button class="btn primary" :disabled="savingNotes || notesDraft === offer.notes">{{ $t('common.save') }}</button>
        </div>
      </form>
    </div>

    <template v-else-if="tab === 'messages'">
      <MessagesCard v-if="offer.messages?.length" :messages="offer.messages" />
      <div v-else class="card"><div class="empty">{{ $t('offerDetail.noMessages') }}</div></div>
    </template>

    <div v-else class="layout">
      <div class="left">
        <div class="card">
          <div class="card-head"><h2>{{ $t('offerDetail.basics') }}</h2><Stars :model-value="offer.rating" editable @update:model-value="setRating" /></div>
          <dl class="card-body info">
            <div v-for="[k, v] in info" :key="k"><dt>{{ k }}</dt><dd class="num">{{ v }}</dd></div>
          </dl>
          <div v-if="tags.length" class="card-body tags">
            <span v-for="tg in tags" :key="tg" class="tag">{{ tg }}</span>
          </div>
        </div>

        <div class="card next" :class="{ unset: !offer.next_action }">
          <div class="card-body">
            <div class="label">{{ $t('offerDetail.nextAction') }}</div>
            <div v-if="offer.next_action" class="next-text">
              {{ offer.next_action }}
              <span v-if="offer.next_action_at" class="num muted">· {{ formatDate(offer.next_action_at) }}</span>
            </div>
            <div v-else class="muted">{{ $t('offerDetail.nextUnset') }}</div>
          </div>
        </div>

        <PostingsCard v-if="offer.postings?.length" :postings="offer.postings" />

        <div v-if="offer.entry_versions?.length" class="card">
          <div class="card-head"><h2>{{ $t('offerDetail.entrySheets') }}</h2><span class="muted num">{{ offer.entry_versions.length }}</span></div>
          <ul class="card-body es-list">
            <li v-for="v in offer.entry_versions" :key="v.id">
              <RouterLink :to="`/entry-sheets/${v.sheet_id}?version=${v.id}`" class="es-link">
                <span class="badge" :style="{ '--c': ES_STATUS_MAP[v.status].color }">{{ ES_STATUS_MAP[v.status].label }}</span>
                <span>{{ v.sheet_title }} · {{ v.name }}</span>
                <span v-if="v.deadline" class="muted num es-dl">{{ formatDate(v.deadline) }}</span>
              </RouterLink>
            </li>
          </ul>
        </div>

      </div>

      <div class="card right">
        <div class="card-head"><h2>{{ $t('offerDetail.events') }}</h2><span class="muted num">{{ offer.events.length }}</span></div>
        <form class="card-body evform" @submit.prevent="addEvent">
          <div class="row">
            <select v-model="ev.type" class="select">
              <option v-for="et in EVENT_TYPES.filter((x) => x.key !== 'status')" :key="et.key" :value="et.key">{{ et.label }}</option>
            </select>
            <input v-model="ev.happened_at" type="datetime-local" class="input" />
          </div>
          <input v-model="ev.title" class="input" :placeholder="$t('offerDetail.evTitlePlaceholder')" />
          <textarea v-model="ev.note" class="textarea" rows="2" :placeholder="$t('offerDetail.evNotePlaceholder')" />
          <button class="btn primary" :disabled="addingEvent">{{ $t('offerDetail.addEvent') }}</button>
          <p class="hint muted">{{ $t('offerDetail.evHint') }}</p>
        </form>

        <ol class="timeline">
          <li v-for="e in offer.events" :key="e.id" :class="[e.type, { future: isFuture(e) }]">
            <span class="dot" />
            <div class="ehead">
              <span class="etype">{{ EVENT_MAP[e.type]?.label ?? e.type }}</span>
              <span class="num muted">{{ formatDateTime(e.happened_at) }}</span>
              <span v-if="isFuture(e)" class="soon">{{ $t('offerDetail.upcoming') }}</span>
              <button class="btn ghost sm del" :title="$t('common.delete')" @click="removeEvent(e)">✕</button>
            </div>
            <div class="etitle">{{ eventTitle(e) }}</div>
            <div v-if="e.note" class="enote">{{ e.note }}</div>
          </li>
        </ol>
      </div>
    </div>

    <OfferForm v-if="editing" :offer="offer" @close="editing = false" @saved="onSaved" />
  </div>
  <div v-else class="page"><div class="empty">{{ $t('common.loading') }}</div></div>
</template>

<style scoped>
.es-list { list-style: none; margin: 0; padding: 14px 8px 8px; }
.es-link { display: flex; align-items: center; gap: 8px; padding: 6px 8px; border-radius: var(--radius-sm); }
.es-link:hover { background: var(--surface-2); }
.es-dl { margin-left: auto; font-size: 12px; }
.back { display: inline-block; color: var(--muted); font-size: 13px; margin-bottom: 14px; }
.back:hover { color: var(--text); }
.t1 { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.title p { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: var(--text-2); font-size: 14px; }
.co-link { color: inherit; }
.co-link:hover { color: var(--accent); text-decoration: underline; }
.actions { display: flex; gap: 8px; }

.stepper { display: flex; align-items: center; gap: 10px; padding: 6px; margin-bottom: 14px; flex-wrap: wrap; }
.steps { flex: 1; display: flex; gap: 4px; overflow-x: auto; }
.step {
  flex: 1; min-width: 72px; height: 32px; border-radius: 6px; display: grid; place-items: center;
  color: var(--muted); font: 500 13px var(--font); white-space: nowrap;
}
.step.done { color: var(--text-2); }
.step-actions { display: flex; gap: 6px; }
.step.on { background: color-mix(in srgb, var(--c) 18%, transparent); color: color-mix(in srgb, var(--c) 70%, white); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--c) 45%, transparent); }

.layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 14px; align-items: start; }
.left { display: flex; flex-direction: column; gap: 14px; }

.info { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 20px; margin: 0; }
.info dt { font-size: 12px; color: var(--muted); }
.info dd { margin: 2px 0 0; font-family: var(--font); }
.tags { display: flex; gap: 6px; flex-wrap: wrap; padding-top: 0; }

.next { border-left: 3px solid var(--accent); }
.next.unset { border-left-color: var(--border-strong); }
.next .label { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.next-text { font-size: 15px; font-weight: 500; }

.small { font-size: 12px; }

.tabs { display: flex; gap: 2px; margin-bottom: 14px; border-bottom: 1px solid var(--border); overflow-x: auto; }
.tab {
  display: inline-flex; align-items: center; gap: 6px; height: 38px; padding: 0 16px; margin-bottom: -1px;
  color: var(--muted); font-size: 14px; font-weight: 500; white-space: nowrap; border-bottom: 2px solid transparent;
}
.tab:hover { color: var(--text); }
.tab.on { color: var(--text); border-bottom-color: var(--accent); }
.cnt { font-size: 11px; padding: 0 6px; border-radius: 999px; background: var(--surface-3); color: var(--text-2); }
.tdot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }

.notes-form { display: flex; flex-direction: column; gap: 10px; }
.notes-input { min-height: calc(100vh - 420px); font-size: 14px; line-height: 1.8; }
.notes-actions { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
.notes-actions .muted { margin-right: auto; }

.evform { display: flex; flex-direction: column; gap: 8px; border-bottom: 1px solid var(--border); }
.evform .row { display: grid; grid-template-columns: 1fr 1.3fr; gap: 8px; }
.evform .btn { align-self: flex-start; }
.hint { margin: 0; font-size: 12px; }

.timeline { list-style: none; margin: 0; padding: 16px 16px 8px 34px; position: relative; }
.timeline::before { content: ''; position: absolute; left: 21px; top: 22px; bottom: 22px; width: 1px; background: var(--border-strong); }
.timeline li { position: relative; padding-bottom: 18px; }
.dot { position: absolute; left: -18px; top: 6px; width: 9px; height: 9px; border-radius: 50%; background: var(--muted); box-shadow: 0 0 0 3px var(--surface); }
li.interview .dot, li.casual .dot, li.test .dot { background: var(--accent); }
li.offer .dot { background: var(--ok); }
li.status .dot { background: var(--surface-3); border: 1px solid var(--border-strong); }
li.future .dot { background: var(--warn); }
.ehead { display: flex; align-items: center; gap: 10px; font-size: 12px; }
.etype { color: var(--text-2); font-weight: 500; }
.soon { color: var(--warn); }
.del { margin-left: auto; opacity: 0; height: 22px; padding: 0 6px; }
li:hover .del { opacity: 1; }
.etitle { margin-top: 2px; }
li.status .etitle { color: var(--text-2); font-size: 13px; }
.enote { margin-top: 4px; color: var(--text-2); font-size: 13px; white-space: pre-wrap; }

@media (max-width: 980px) {
  .layout { grid-template-columns: 1fr; }
}
</style>
