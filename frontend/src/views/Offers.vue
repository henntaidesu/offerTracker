<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import StatusBadge from '../components/StatusBadge.vue'
import Stars from '../components/Stars.vue'
import SyncDialog from '../components/SyncDialog.vue'
import SourceIcon from '../components/SourceIcon.vue'
import CompanyLogo from '../components/CompanyLogo.vue'
import UnreadTags from '../components/UnreadTags.vue'
import { ACTIVE_STATUSES, FINAL_STATUSES, INTERESTS, INTEREST_MAP, SCHEDULE_MAP, SOURCES, STATUSES, STATUS_MAP, daysUntil, formatDate, formatSalary, nextStatus, scheduleTime, scoreColor, swapStatus, workStyleLabel } from '../constants'

const route = useRoute()
const router = useRouter()
const { t, te } = useI18n()

const SORT_KEYS = ['received', 'updated', 'deadline', 'salary', 'rating', 'research']
const sortOptions = computed(() => SORT_KEYS.map((key) => ({ key, label: t(`offers.sort.${key}`) })))

// declined / rejected / closed offers are hidden unless the status filter is "all" or explicitly one of them
const HIDDEN_BY_DEFAULT = ['declined', 'rejected', 'closed']
const DEFAULT_STATUSES = STATUSES.map((s) => s.key).filter((k) => !HIDDEN_BY_DEFAULT.includes(k)).join(',')

const filters = ref({
  q: route.query.q ?? '',
  status: route.query.status ?? '',
  source: route.query.source ?? '',
  interest: route.query.interest ?? '',
  sort: route.query.sort ?? 'received',
})
const view = ref(readView())
const offers = ref([])
const loading = ref(true)
const syncing = ref(null) // { source, label } while the sync dialog is open

function readView() {
  try { return localStorage.getItem('offers.view') || 'table' } catch { return 'table' }
}
function setView(v) {
  view.value = v
  try { localStorage.setItem('offers.view', v) } catch {}
}

// 其他 is the stored value for "other" sources; show it translated
const sourceLabel = (s) => (s === '其他' ? t('common.other') : s)

// the status filter: the two catch-all choices, then each status under the group it belongs to
const statusGroups = computed(() =>
  [['active', ACTIVE_STATUSES], ['final', FINAL_STATUSES]].map(([key, keys]) => ({
    key,
    label: t(`offers.statusGroup.${key}`),
    options: keys.map((k) => ({ value: k, label: STATUS_MAP[k].label })),
  })),
)
// a link (e.g. from the dashboard) can filter by several statuses at once; show that combination as its own choice
const customStatus = computed(() => {
  const cur = filters.value.status
  return cur.includes(',') ? { value: cur, label: cur.split(',').map((k) => STATUS_MAP[k]?.label).join(' / ') } : null
})

let timer
async function load() {
  loading.value = true
  try {
    const params = { ...filters.value }
    // board view only knows the two "全部" modes; a single-status filter there falls back to the default
    if (params.status === 'all') delete params.status
    else if (!params.status || view.value === 'board') params.status = DEFAULT_STATUSES
    offers.value = await api.listOffers(params)
  } catch (e) {
    toast(t('offers.loadFailed', { msg: e.message }), 'err')
  } finally {
    loading.value = false
  }
}

watch(
  [filters, view],
  () => {
    const query = Object.fromEntries(Object.entries(filters.value).filter(([k, v]) => v && !(k === 'sort' && v === 'received')))
    router.replace({ query })
    clearTimeout(timer)
    timer = setTimeout(load, 200)
  },
  { deep: true, immediate: true },
)

function resetFilters() {
  filters.value = { q: '', status: '', source: '', interest: '', sort: 'received' }
}

async function changeStatus(offer, status) {
  if (offer.status === status) return
  // 选考中 <-> 暂挂 can be undone, so it needs no "cannot go back" confirmation
  if (swapStatus(offer.status) !== status) {
    const message = t('offers.confirmAdvance', { company: offer.company, status: STATUS_MAP[status].label })
    if (!(await confirmDialog(message, { title: t('offers.advanceTitle'), okText: t('offers.advance') }))) return
  }
  const prev = offer.status
  offer.status = status
  try {
    await api.updateOffer(offer.id, { status })
    toast(t('offers.statusChanged', { company: offer.company, status: STATUS_MAP[status].label }))
    if (!filters.value.status && HIDDEN_BY_DEFAULT.includes(status)) {
      offers.value = offers.value.filter((o) => o.id !== offer.id)
    }
  } catch (e) {
    offer.status = prev
    toast(e.message, 'err')
  }
}

async function setInterest(offer, interest) {
  const prev = offer.interest
  offer.interest = interest
  try {
    await api.updateOffer(offer.id, { interest })
    if (filters.value.interest && filters.value.interest !== interest) {
      offers.value = offers.value.filter((o) => o.id !== offer.id)
    }
  } catch (e) {
    offer.interest = prev
    toast(e.message, 'err')
  }
}

// ---- board drag & drop ----
const columns = computed(() =>
  STATUSES.filter((s) => filters.value.status === 'all' || !HIDDEN_BY_DEFAULT.includes(s.key))
    .map((s) => ({ ...s, items: offers.value.filter((o) => o.status === s.key) })),
)
const dragId = ref(null)
const overCol = ref(null)

// a card can only be dropped on its next step's column (or its 选考中 / 暂挂 counterpart), or on declined / rejected / closed while it is still open
function canDrop(offer, key) {
  const next = nextStatus(offer.status)
  return !!next && (key === next || key === swapStatus(offer.status) || key === 'declined' || key === 'rejected' || key === 'closed')
}

const dragged = computed(() => offers.value.find((o) => o.id === dragId.value))

function onDrop(statusKey) {
  const offer = dragged.value
  overCol.value = dragId.value = null
  if (!offer || offer.status === statusKey) return
  if (canDrop(offer, statusKey)) changeStatus(offer, statusKey)
  else toast(t('offers.onlyForward'), 'err')
}

// ---- batch research (with the AI chosen on the settings page) ----
const batch = ref({ running: false, done: 0, total: 0, current: '' })
const aiName = ref('AI')
let poller

// the batch status carries a code + params for its stage; without a translation the bare code is shown
const batchStage = computed(() => {
  const b = batch.value
  if (!b.code) return b.stage
  const key = `backend.${b.code}`
  return te(key) ? t(key, b.params ?? {}) : b.code
})

// a failed company: "<company>: <message>", the message translated from its code
function batchErrorText(e) {
  const key = `backend.${e.code}`
  const message = te(key) ? t(key, e.params ?? {}) : e.code
  return e.company ? `${e.company}: ${message}` : message
}

async function pollBatch() {
  clearTimeout(poller)
  try {
    const prevDone = batch.value.done
    batch.value = await api.batchResearchStatus()
    if (batch.value.done !== prevDone) load()
    if (batch.value.running) {
      poller = setTimeout(pollBatch, 3000)
    } else if (batch.value.finished_at) {
      const errs = batch.value.errors
      toast(
        errs.length ? t('offers.batchFailed', { n: errs.length, first: batchErrorText(errs[0]) }) : t('offers.batchDone', { n: batch.value.done }),
        errs.length ? 'err' : 'ok',
      )
    }
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function startBatch() {
  try {
    batch.value = await api.startBatchResearch()
    pollBatch()
  } catch (e) {
    toast(e.message, 'err')
  }
}

// per-row research: joins the same queue as the batch, so clicked companies run one after another
async function enqueueResearch(offer) {
  try {
    batch.value = await api.enqueueResearch(offer.id)
    pollBatch()
  } catch (e) {
    toast(e.message, 'err')
  }
}

// a row's place in the research queue: 0 = being researched, n = n-th waiting, -1 = not queued
function queuePos(o) {
  if (!batch.value.running) return -1
  if (batch.value.current_id === o.id) return 0
  const i = batch.value.queued?.indexOf(o.id) ?? -1
  return i < 0 ? -1 : i + 1
}

async function cancelBatch() {
  try {
    await api.cancelBatchResearch()
  } catch (e) {
    toast(e.message, 'err')
  }
}

api.batchResearchStatus().then((s) => { batch.value = s; if (s.running) pollBatch() }).catch(() => {})
api.researchMeta().then((m) => { aiName.value = m.provider_name }).catch(() => {})
onUnmounted(() => clearTimeout(poller))

// ---- site syncs: run in the background, the button shows the progress; the dialog only opens for a manual login or on click ----
const SYNC_SOURCES = [{ source: 'offerbox', label: 'OfferBox' }, { source: 'techoffer', label: 'TechOffer' }]
const SYNC_RUNNING = ['starting', 'waiting_login', 'fetching', 'saving']
const syncJobs = ref({}) // source -> latest status, while followed
const syncTimers = {}

const syncRunning = (source) => SYNC_RUNNING.includes(syncJobs.value[source]?.state)
const syncMessage = (job) => (job?.code && te(`backend.${job.code}`) ? t(`backend.${job.code}`, job.params ?? {}) : '')

async function pollSync(s) {
  clearTimeout(syncTimers[s.source])
  const prev = syncJobs.value[s.source]
  let job
  try {
    job = await api.syncStatus(s.source)
  } catch (e) {
    toast(e.message, 'err')
    delete syncJobs.value[s.source]
    return
  }
  syncJobs.value[s.source] = job
  if (SYNC_RUNNING.includes(job.state)) {
    // logging in by hand needs the Chrome window and its hint, so bring the dialog up once
    if (job.state === 'waiting_login' && prev?.state !== 'waiting_login' && !syncing.value) syncing.value = s
    syncTimers[s.source] = setTimeout(() => pollSync(s), 1500)
    return
  }
  delete syncJobs.value[s.source]
  if (!prev) return // nothing was running when this page started following it
  if (job.state === 'done') load()
  if (job.state !== 'cancelled') toast(`${s.label} ${syncMessage(job)}`, job.state === 'done' ? 'ok' : 'err', 6000)
}

async function startSync(s) {
  if (syncRunning(s.source)) {
    syncing.value = s // already running: show its progress
    return
  }
  try {
    syncJobs.value[s.source] = await api.syncStart(s.source)
  } catch (e) {
    // "already running" (e.g. a scheduled sync) is not an error: follow it
    const status = await api.syncStatus(s.source).catch(() => null)
    if (!status || !SYNC_RUNNING.includes(status.state)) {
      toast(e.message, 'err')
      return
    }
    syncJobs.value[s.source] = status
  }
  pollSync(s)
}

// a sync started elsewhere (another tab, the scheduler) is followed too
for (const s of SYNC_SOURCES) {
  api.syncStatus(s.source).then((job) => {
    if (SYNC_RUNNING.includes(job.state)) { syncJobs.value[s.source] = job; pollSync(s) }
  }).catch(() => {})
}
onUnmounted(() => Object.values(syncTimers).forEach(clearTimeout))

// hover text of the latest-progress cell: next step with its type, date and note
function nextActionTitle(o) {
  if (!o.next_action) return undefined
  return [o.next_action_type, o.next_action, o.next_action_at && formatDate(o.next_action_at), o.next_action_note].filter(Boolean).join(' · ')
}

// the schedule cell: every upcoming schedule from the calendar, one line each, as "今天 14:00" / "12/08 13:00" + its title
function scheduleDay(sc) {
  const n = daysUntil(sc.start_at)
  if (n <= 0) return t('offers.scheduleToday') // started earlier and still running counts as today
  if (n === 1) return t('offers.scheduleTomorrow')
  return sc.start_at.slice(5, 10).replace('-', '/')
}
function scheduleWhen(sc) {
  return `${scheduleDay(sc)} ${sc.due ? scheduleTime(sc) : sc.all_day ? t('schedule.allDay') : sc.start_at.slice(11, 16)}`
}
function scheduleClass(sc) {
  const n = daysUntil(sc.start_at)
  return n <= 1 ? 'overdue' : n <= 3 ? 'soon' : ''
}
function scheduleHint(sc) {
  const lines = [`${SCHEDULE_MAP[sc.type]?.label ?? sc.type} · ${formatDate(sc.start_at)} ${scheduleTime(sc)}`, sc.title, sc.location]
  return lines.filter(Boolean).join('\n')
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ $t('offers.title') }}</h1>
        <p>{{ loading ? $t('common.loading') : $t('offers.count', { n: offers.length }) }}</p>
      </div>
      <div class="head-actions">
        <button v-if="batch.running" class="btn" @click="cancelBatch">
          {{ $t('offers.researching', { done: batch.done, total: batch.total }) }}{{ batch.current ? $t('offers.researchingCurrent', { current: batch.current }) : '' }}{{ batchStage ? $t('offers.researchingStage', { stage: batchStage }) : '' }} · {{ $t('offers.stop') }}
        </button>
        <button v-else class="btn" :title="$t('offers.batchResearchTitle', { provider: aiName })" @click="startBatch">{{ $t('offers.batchResearch') }}</button>
        <button v-for="s in SYNC_SOURCES" :key="s.source" class="btn" :class="{ busy: syncRunning(s.source) }"
          :title="syncMessage(syncJobs[s.source]) || undefined" @click="startSync(s)">
          {{ syncRunning(s.source) ? $t('offers.syncing', { source: s.label }) : $t('offers.syncFrom', { source: s.label }) }}
        </button>
        <div class="seg">
          <button :class="{ on: view === 'table' }" @click="setView('table')">{{ $t('offers.table') }}</button>
          <button :class="{ on: view === 'board' }" @click="setView('board')">{{ $t('offers.board') }}</button>
        </div>
      </div>
    </div>

    <div class="filters">
      <input v-model="filters.q" class="input search" :placeholder="$t('offers.searchPlaceholder')" />
      <select v-model="filters.status" class="select" :title="$t('offers.statusHint')">
        <option value="">{{ $t('offers.statusActive') }}</option>
        <option value="all">{{ $t('offers.statusAll') }}</option>
        <template v-if="view === 'table'">
          <option v-if="customStatus" :value="customStatus.value">{{ customStatus.label }}</option>
          <optgroup v-for="g in statusGroups" :key="g.key" :label="g.label">
            <option v-for="s in g.options" :key="s.value" :value="s.value">{{ s.label }}</option>
          </optgroup>
        </template>
      </select>
      <select v-model="filters.source" class="select">
        <option value="">{{ $t('offers.allSources') }}</option>
        <option v-for="s in SOURCES" :key="s" :value="s">{{ s }}</option>
        <option v-if="filters.source && !SOURCES.includes(filters.source)" :value="filters.source">{{ sourceLabel(filters.source) }}</option>
      </select>
      <select v-model="filters.interest" class="select">
        <option value="">{{ $t('offers.allInterests') }}</option>
        <option v-for="s in INTERESTS" :key="s.key" :value="s.key">{{ s.label }}</option>
      </select>
      <select v-model="filters.sort" class="select">
        <option v-for="s in sortOptions" :key="s.key" :value="s.key">{{ $t('offers.sortBy', { label: s.label }) }}</option>
      </select>
      <button v-if="filters.q || filters.status || filters.source || filters.interest" class="btn ghost" @click="resetFilters">{{ $t('offers.clearFilters') }}</button>
    </div>

    <!-- table -->
    <div v-if="view === 'table'" class="card table-wrap">
      <table class="tbl">
        <thead>
          <tr>
            <th>{{ $t('offers.col.company') }}</th>
            <th>{{ $t('offers.col.status') }}</th>
            <th class="r">{{ $t('offers.col.salary') }}</th>
            <th>{{ $t('offers.col.location') }}</th>
            <th>{{ $t('offers.col.received') }}</th>
            <th>{{ $t('offers.col.schedule') }}</th>
            <th>{{ $t('offers.col.rating') }}</th>
            <th class="r">{{ $t('offers.col.research') }}</th>
            <th>{{ $t('offers.col.progress') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="o in offers" :key="o.id" @click="router.push(`/offers/${o.id}`)">
            <td class="co">
              <div class="co-line">
                <CompanyLogo :offer="o" :size="36" />
                <SourceIcon :source="o.source" icon-only />
                <div class="co-text">
                  <span class="company">{{ o.company }}</span>
                  <div v-if="o.unread_messages || o.unread_mails" class="co-tags">
                    <UnreadTags :id="o.id" :messages="o.unread_messages" :mails="o.unread_mails" />
                  </div>
                </div>
              </div>
            </td>
            <td @click.stop>
              <div class="status-cell">
                <StatusBadge :status="o.status" />
              </div>
            </td>
            <td class="r num">{{ formatSalary(o) }}</td>
            <td class="text-2">{{ [o.location, workStyleLabel(o.work_style)].filter(Boolean).join(' · ') || '—' }}</td>
            <td class="num text-2">{{ formatDate(o.received_at) }}</td>
            <td class="sched">
              <div v-if="o.upcoming_schedules.length" class="sched-list">
                <div v-for="sc in o.upcoming_schedules" :key="sc.id" class="sched-line" :title="scheduleHint(sc)">
                  <span class="sched-dot" :style="{ background: SCHEDULE_MAP[sc.type]?.color }" />
                  <span class="num sched-when" :class="scheduleClass(sc)">{{ scheduleWhen(sc) }}</span>
                  <span class="sched-title">{{ sc.title }}</span>
                </div>
              </div>
              <span v-else class="text-2">—</span>
            </td>
            <td @click.stop>
              <select
                class="select interest-select cell-select" :class="{ on: o.interest }" :style="{ '--c': INTEREST_MAP[o.interest]?.color }"
                :value="o.interest" @change="setInterest(o, $event.target.value)"
              >
                <option value="">—</option>
                <option v-for="s in INTERESTS" :key="s.key" :value="s.key">{{ s.label }}</option>
              </select>
            </td>
            <td class="r num score" :style="{ color: scoreColor(o.research_score) }"
              :title="o.research_relative != null ? $t('offers.rawScore', { total: o.research_score }) : undefined">
              <span v-if="o.research_dispatch === 1" class="dispatch-tag" :title="$t('offers.dispatchTitle')">{{ $t('offers.dispatch') }}</span>
              <template v-if="o.research_score != null">{{ o.research_relative ?? o.research_score }}</template>
              <span v-else-if="queuePos(o) === 0" class="queue-tag">{{ $t('offers.rowResearching') }}</span>
              <span v-else-if="queuePos(o) > 0" class="queue-tag">{{ $t('offers.rowQueued', { n: queuePos(o) }) }}</span>
              <button v-else class="btn sm research-btn" @click.stop="enqueueResearch(o)">{{ $t('offers.rowResearch') }}</button>
            </td>
            <td class="progress text-2" :title="nextActionTitle(o)">{{ o.next_action || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!loading && !offers.length" class="empty">{{ $t('offers.empty') }}</div>
    </div>

    <!-- board -->
    <div v-else class="board">
      <div
        v-for="col in columns" :key="col.key" class="col" :class="{ over: overCol === col.key, blocked: dragged && dragged.status !== col.key && !canDrop(dragged, col.key) }"
        @dragover.prevent="overCol = col.key" @dragleave.self="overCol = null" @drop.prevent="onDrop(col.key)"
      >
        <div class="col-head">
          <StatusBadge :status="col.key" />
          <span class="num muted">{{ col.items.length }}</span>
        </div>
        <RouterLink
          v-for="o in col.items" :key="o.id" :to="`/offers/${o.id}`" class="kcard"
          draggable="true" @dragstart="dragId = o.id" @dragend="dragId = overCol = null"
        >
          <div class="company kco">
            <CompanyLogo :offer="o" :size="28" />
            <span class="kname"><span v-if="INTEREST_MAP[o.interest]" class="interest-tag" :style="{ '--c': INTEREST_MAP[o.interest].color }">{{ INTEREST_MAP[o.interest].label }}</span> {{ o.company }}</span>
          </div>
          <div class="kmeta">
            <SourceIcon :source="o.source" />
            <span class="num text-2">{{ formatSalary(o) }}</span>
          </div>
          <div v-if="o.unread_messages || o.unread_mails" class="kmeta ktags">
            <UnreadTags :messages="o.unread_messages" :mails="o.unread_mails" />
          </div>
          <div v-for="sc in o.upcoming_schedules" :key="sc.id" class="kmeta ksched" :title="scheduleHint(sc)">
            <span class="sched-dot" :style="{ background: SCHEDULE_MAP[sc.type]?.color }" />
            <span class="num sched-when" :class="scheduleClass(sc)">{{ scheduleWhen(sc) }}</span>
            <span class="sched-title">{{ sc.title }}</span>
          </div>
          <div v-if="o.rating" class="kmeta">
            <Stars :model-value="o.rating" />
          </div>
        </RouterLink>
        <div v-if="!col.items.length" class="col-empty">{{ $t('offers.dropHere') }}</div>
      </div>
    </div>

    <SyncDialog v-if="syncing" :source="syncing.source" :label="syncing.label"
      @close="syncing = null" @started="(job) => { syncJobs[syncing.source] = job; pollSync(syncing) }" />
  </div>
</template>

<style scoped>
.head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.head-actions .btn.busy { border-color: var(--accent); }
.score { font-weight: 600; }
.dispatch-tag { font: 600 11px var(--font); padding: 0 6px; margin-right: 4px; border-radius: 4px; background: var(--danger-soft); color: var(--danger); }
.research-btn { height: 24px; padding: 0 10px; font-size: 12px; font-weight: 500; }
.queue-tag { font: 500 12px var(--font); color: var(--muted); }
.filters { display: flex; gap: 10px; margin-bottom: 14px; flex-wrap: wrap; }
.filters .search { flex: 1 1 260px; }
.filters .select { width: auto; min-width: 130px; }

.table-wrap { overflow-x: auto; }
.tbl { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 900px; }
.tbl th {
  text-align: left; font-weight: 500; font-size: 12px; color: var(--muted);
  padding: 11px 12px; border-bottom: 1px solid var(--border); white-space: nowrap;
}
.tbl td { height: 56px; padding: 8px 12px; border-bottom: 1px solid var(--border); vertical-align: middle; white-space: nowrap; }
.tbl tbody tr { cursor: pointer; transition: background .1s; }
.tbl tbody tr:hover { background: var(--surface-2); }
.tbl tbody tr:last-child td { border-bottom: 0; }
.r { text-align: right !important; }
.co { max-width: 300px; }
.co-line { display: flex; align-items: center; gap: 10px; }
.co-text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.co-tags, .ktags { display: flex; justify-content: flex-start; flex-wrap: wrap; gap: 4px; }
.company { font-weight: 600; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.progress { max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
.sched { max-width: 240px; }
.sched-line, .ksched { display: flex; align-items: center; gap: 6px; min-width: 0; }
.ksched { justify-content: flex-start; }
.sched-dot { flex: none; width: 7px; height: 7px; border-radius: 50%; }
.sched-when { flex: none; font-weight: 600; }
.sched-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; color: var(--text-2, inherit); }
.sched-list { display: flex; flex-direction: column; gap: 3px; }
.overdue { color: var(--danger); }
.soon { color: var(--warn); }

.status-cell { display: inline-flex; align-items: center; gap: 4px; }
.cell-select { width: auto; height: 26px; padding: 0 6px; font-size: 12px; }

.board { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(230px, 1fr); gap: 12px; overflow-x: auto; padding-bottom: 8px; }
.col {
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 10px; display: flex; flex-direction: column; gap: 8px; min-height: 420px;
  transition: border-color .15s, background .15s;
}
.col.over { border-color: var(--accent); background: var(--accent-soft); }
.col.blocked { opacity: .45; }
.col.blocked.over { border-color: var(--border); background: var(--surface); }
.col-head { display: flex; justify-content: space-between; align-items: center; padding: 2px 4px 6px; }
.kcard {
  display: block; padding: 10px 12px; background: var(--surface-2);
  border: 1px solid var(--border); border-radius: 8px; cursor: grab;
  transition: border-color .15s, transform .1s;
}
.kcard:hover { border-color: var(--border-strong); }
.kcard:active { cursor: grabbing; }
.kco { display: flex; align-items: center; gap: 8px; }
.kname { min-width: 0; overflow-wrap: anywhere; }
.kmeta { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-top: 8px; font-size: 12px; }
.col-empty { color: var(--muted); font-size: 12px; text-align: center; padding: 18px 0; border: 1px dashed var(--border); border-radius: 8px; }
</style>
