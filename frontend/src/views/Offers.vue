<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import StatusBadge from '../components/StatusBadge.vue'
import Stars from '../components/Stars.vue'
import SyncDialog from '../components/SyncDialog.vue'
import SourceIcon from '../components/SourceIcon.vue'
import { SOURCES, STATUSES, STATUS_MAP, daysUntil, formatDate, formatSalary, nextStatus, scoreColor } from '../constants'

const route = useRoute()
const router = useRouter()

const SORT_OPTIONS = [
  { key: 'received', label: '收到日期' },
  { key: 'updated', label: '最近更新' },
  { key: 'deadline', label: '截止日期' },
  { key: 'salary', label: '月收' },
  { key: 'rating', label: '意向度' },
  { key: 'research', label: '背调评分' },
]

// declined / closed offers are hidden unless the status filter is "all" or explicitly one of them
const HIDDEN_BY_DEFAULT = ['declined', 'closed']
const DEFAULT_STATUSES = STATUSES.map((s) => s.key).filter((k) => !HIDDEN_BY_DEFAULT.includes(k)).join(',')

const filters = ref({
  q: route.query.q ?? '',
  status: route.query.status ?? '',
  source: route.query.source ?? '',
  favorite: route.query.favorite ?? '',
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

const statusOptions = computed(() => {
  const opts = STATUSES.map((s) => ({ value: s.key, label: s.label }))
  const cur = filters.value.status
  if (cur.includes(',')) opts.unshift({ value: cur, label: cur.split(',').map((k) => STATUS_MAP[k]?.label).join(' / ') })
  return opts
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
    toast('加载失败：' + e.message, 'err')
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
  filters.value = { q: '', status: '', source: '', favorite: '', sort: 'received' }
}

async function changeStatus(offer, status) {
  if (offer.status === status) return
  const message = `${offer.company}：推进到「${STATUS_MAP[status].label}」？推进后不能退回。`
  if (!(await confirmDialog(message, { title: '推进状态', okText: '推进' }))) return
  const prev = offer.status
  offer.status = status
  try {
    await api.updateOffer(offer.id, { status })
    toast(`${offer.company} → ${STATUS_MAP[status].label}`)
    if (!filters.value.status && HIDDEN_BY_DEFAULT.includes(status)) {
      offers.value = offers.value.filter((o) => o.id !== offer.id)
    }
  } catch (e) {
    offer.status = prev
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

// a card can only be dropped on its next step's column, or on declined / closed while it is still open
function canDrop(offer, key) {
  const next = nextStatus(offer.status)
  return !!next && (key === next || key === 'declined' || key === 'closed')
}

const dragged = computed(() => offers.value.find((o) => o.id === dragId.value))

function onDrop(statusKey) {
  const offer = dragged.value
  overCol.value = dragId.value = null
  if (!offer || offer.status === statusKey) return
  if (canDrop(offer, statusKey)) changeStatus(offer, statusKey)
  else toast('状态只能推进到下一步，不能退回', 'err')
}

// ---- batch DeepSeek research ----
const batch = ref({ running: false, done: 0, total: 0, current: '' })
let poller

async function pollBatch() {
  try {
    const prevDone = batch.value.done
    batch.value = await api.batchResearchStatus()
    if (batch.value.done !== prevDone) load()
    if (batch.value.running) {
      poller = setTimeout(pollBatch, 3000)
    } else if (batch.value.finished_at) {
      const errs = batch.value.errors
      toast(errs.length ? `背调结束，${errs.length} 个失败：${errs[0]}` : `背调完成，共 ${batch.value.done} 家`, errs.length ? 'err' : 'ok')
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

async function cancelBatch() {
  try {
    await api.cancelBatchResearch()
  } catch (e) {
    toast(e.message, 'err')
  }
}

api.batchResearchStatus().then((s) => { batch.value = s; if (s.running) pollBatch() }).catch(() => {})
onUnmounted(() => clearTimeout(poller))

function deadlineClass(o) {
  const n = daysUntil(o.deadline)
  if (n == null || !['new', 'reviewing', 'casual', 'interviewing', 'offered'].includes(o.status)) return ''
  return n < 0 ? 'overdue' : n <= 3 ? 'soon' : ''
}
</script>

<template>
  <div class="page wide">
    <div class="page-head">
      <div>
        <h1>Offer 列表</h1>
        <p>{{ loading ? '加载中…' : `共 ${offers.length} 条` }}</p>
      </div>
      <div class="head-actions">
        <button v-if="batch.running" class="btn" @click="cancelBatch">
          背调中 {{ batch.done }}/{{ batch.total }}{{ batch.current ? `：${batch.current}` : '' }}{{ batch.stage ? `（${batch.stage}）` : '' }} · 停止
        </button>
        <button v-else class="btn" title="用 DeepSeek 对进行中、尚未背调的公司逐个背调" @click="startBatch">批量背调</button>
        <button class="btn" @click="syncing = { source: 'offerbox', label: 'OfferBox' }">⟳ 从 OfferBox 同步</button>
        <button class="btn" @click="syncing = { source: 'techoffer', label: 'TechOffer' }">⟳ 从 TechOffer 同步</button>
        <div class="seg">
          <button :class="{ on: view === 'table' }" @click="setView('table')">表格</button>
          <button :class="{ on: view === 'board' }" @click="setView('board')">看板</button>
        </div>
      </div>
    </div>

    <div class="filters">
      <input v-model="filters.q" class="input search" placeholder="搜索公司、职位、标签、备注…" />
      <select v-model="filters.status" class="select">
        <option value="">进行中（不含已拒绝 / 已结束）</option>
        <option value="all">全部（含已拒绝 / 已结束）</option>
        <template v-if="view === 'table'">
          <option v-for="s in statusOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
        </template>
      </select>
      <select v-model="filters.source" class="select">
        <option value="">全部来源</option>
        <option v-for="s in SOURCES" :key="s" :value="s">{{ s }}</option>
        <option v-if="filters.source && !SOURCES.includes(filters.source)" :value="filters.source">{{ filters.source }}</option>
      </select>
      <button class="btn fav" :class="{ on: filters.favorite }" @click="filters.favorite = filters.favorite ? '' : '1'">
        {{ filters.favorite ? '♥ 只看关注' : '♡ 只看关注' }}
      </button>
      <select v-model="filters.sort" class="select">
        <option v-for="s in SORT_OPTIONS" :key="s.key" :value="s.key">排序：{{ s.label }}</option>
      </select>
      <button v-if="filters.q || filters.status || filters.source || filters.favorite" class="btn ghost" @click="resetFilters">清除筛选</button>
    </div>

    <!-- table -->
    <div v-if="view === 'table'" class="card table-wrap">
      <table class="tbl">
        <thead>
          <tr>
            <th>公司</th>
            <th>来源</th>
            <th>状态</th>
            <th class="r">月收</th>
            <th>地点</th>
            <th>收到</th>
            <th>截止</th>
            <th>意向</th>
            <th class="r">背调</th>
            <th>下一步</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="o in offers" :key="o.id" @click="router.push(`/offers/${o.id}`)">
            <td class="co">
              <div class="company"><span v-if="o.favorite" class="heart" title="已关注">♥</span>{{ o.company }}</div>
            </td>
            <td><SourceIcon :source="o.source" /></td>
            <td @click.stop>
              <div class="status-cell">
                <StatusBadge :status="o.status" />
                <button
                  v-if="nextStatus(o.status)" class="btn ghost sm step-next"
                  :title="`下一步：${STATUS_MAP[nextStatus(o.status)].label}`" @click="changeStatus(o, nextStatus(o.status))"
                >→</button>
              </div>
            </td>
            <td class="r num">{{ formatSalary(o) }}</td>
            <td class="text-2">{{ [o.location, o.work_style].filter(Boolean).join(' · ') || '—' }}</td>
            <td class="num text-2">{{ formatDate(o.received_at) }}</td>
            <td class="num" :class="deadlineClass(o)">{{ formatDate(o.deadline) }}</td>
            <td><Stars :model-value="o.rating" /></td>
            <td class="r num score" :style="{ color: scoreColor(o.research_score) }">
              <span v-if="o.research_dispatch === 1" class="dispatch-tag" title="背调判定为派遣 / SES 客先常驻">派遣</span>
              {{ o.research_score ?? '—' }}
            </td>
            <td class="next text-2">{{ o.next_action || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!loading && !offers.length" class="empty">没有符合条件的 Offer</div>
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
          <div class="company"><span v-if="o.favorite" class="heart" title="已关注">♥</span>{{ o.company }}</div>
          <div class="kmeta">
            <SourceIcon :source="o.source" />
            <span class="num text-2">{{ formatSalary(o) }}</span>
          </div>
          <div v-if="o.deadline || o.rating" class="kmeta">
            <span class="num" :class="deadlineClass(o)">{{ o.deadline ? '截止 ' + formatDate(o.deadline) : '' }}</span>
            <Stars v-if="o.rating" :model-value="o.rating" />
          </div>
        </RouterLink>
        <div v-if="!col.items.length" class="col-empty">拖到这里</div>
      </div>
    </div>

    <SyncDialog v-if="syncing" :source="syncing.source" :label="syncing.label"
      @close="syncing = null" @synced="load" />
  </div>
</template>

<style scoped>
.head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.score { font-weight: 600; }
.dispatch-tag { font: 600 11px var(--font); padding: 0 6px; margin-right: 4px; border-radius: 4px; background: var(--danger-soft); color: var(--danger); }
.filters { display: flex; gap: 10px; margin-bottom: 14px; flex-wrap: wrap; }
.filters .search { flex: 1 1 260px; }
.filters .select { width: auto; min-width: 130px; }

.table-wrap { overflow-x: auto; }
.tbl { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 980px; }
.tbl th {
  text-align: left; font-weight: 500; font-size: 12px; color: var(--muted);
  padding: 11px 12px; border-bottom: 1px solid var(--border); white-space: nowrap;
}
.tbl td { padding: 11px 12px; border-bottom: 1px solid var(--border); vertical-align: middle; white-space: nowrap; }
.tbl tbody tr { cursor: pointer; transition: background .1s; }
.tbl tbody tr:hover { background: var(--surface-2); }
.tbl tbody tr:last-child td { border-bottom: 0; }
.r { text-align: right !important; }
.co { max-width: 260px; }
.company { font-weight: 600; overflow: hidden; text-overflow: ellipsis; }
.next { max-width: 200px; overflow: hidden; text-overflow: ellipsis; }
.overdue { color: var(--danger); }
.soon { color: var(--warn); }

.status-cell { display: inline-flex; align-items: center; gap: 4px; }
.step-next { height: 22px; padding: 0 7px; opacity: 0; }
tr:hover .step-next { opacity: 1; }
.heart { color: var(--danger); margin-right: 5px; }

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
.kmeta { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-top: 8px; font-size: 12px; }
.col-empty { color: var(--muted); font-size: 12px; text-align: center; padding: 18px 0; border: 1px dashed var(--border); border-radius: 8px; }
</style>
