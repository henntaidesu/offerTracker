<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import CompanyLogo from '../components/CompanyLogo.vue'
import SourceIcon from '../components/SourceIcon.vue'
import StatusBadge from '../components/StatusBadge.vue'
import UnreadTags from '../components/UnreadTags.vue'
import { SCHEDULE_MAP, STATUSES, daysUntil, formatDate, formatDateTime, scheduleTime } from '../constants'
import { intlLocale } from '../i18n'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const stats = ref(null)
const loadError = ref('') // shown in place of 加载中… with a retry button when the stats could not be read

async function load() {
  loadError.value = ''
  try {
    stats.value = await api.stats()
  } catch (e) {
    loadError.value = t('dashboard.loadFailed', { message: e.message })
    toast(loadError.value, 'err')
  }
}
onMounted(load)

const kpis = computed(() => {
  const s = stats.value
  if (!s) return []
  const b = s.by_status
  return [
    { label: t('dashboard.kpiAll'), value: s.total, to: '/offers' },
    { label: t('dashboard.kpiActive'), value: s.active, to: '/offers?status=reviewing,interviewing,onhold,offered' },
    { label: t('dashboard.kpiInterview'), value: b.interviewing, to: '/offers?status=interviewing' },
    { label: t('dashboard.kpiOffered'), value: b.offered + b.accepted, to: '/offers?status=offered,accepted', hl: true },
    { label: t('dashboard.kpiWeek'), value: s.new_this_week, to: '/offers?sort=received' },
  ]
})

const pipeline = computed(() => {
  if (!stats.value) return []
  const max = Math.max(1, ...Object.values(stats.value.by_status))
  return STATUSES.map((s) => ({ ...s, n: stats.value.by_status[s.key], pct: (stats.value.by_status[s.key] / max) * 100 }))
})

const monthly = computed(() => {
  if (!stats.value) return []
  const max = Math.max(1, ...stats.value.monthly.map((m) => m.count))
  return stats.value.monthly.map((m) => ({ ...m, pct: (m.count / max) * 100, label: monthLabel(m.month) }))
})

// "2026-05" -> "5月" in zh/ja, "May" in en (Intl, so the axis follows the locale)
function monthLabel(month) {
  const [y, m] = month.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleString(intlLocale(), { month: 'short' })
}

const rate = (a, b) => (b ? Math.round((a / b) * 100) + '%' : '—')

function dueLabel(d) {
  const n = daysUntil(d)
  if (n == null) return ''
  if (n < 0) return t('dashboard.overdue', { n: -n }, -n)
  return n === 0 ? t('dashboard.today') : t('dashboard.inDays', { n }, n)
}
</script>

<template>
  <div class="page">
    <div v-if="!stats && loadError" class="empty load-error">
      <p>{{ loadError }}</p>
      <button class="btn" @click="load">{{ $t('dashboard.retry') }}</button>
    </div>
    <div v-else-if="!stats" class="empty">{{ $t('common.loading') }}</div>

    <template v-else>
      <!-- companies that wrote to me since I last looked, or whose AI 分析 still asks for something: shown only when there is one -->
      <section v-if="stats.unread.companies" class="card unread">
        <div class="card-head">
          <h2>{{ $t('dashboard.unreadTitle') }}</h2>
          <span class="muted">{{ $t('dashboard.unreadSummary', { companies: stats.unread.companies, messages: stats.unread.messages, mails: stats.unread.mails, todos: stats.unread.todos }) }}</span>
        </div>
        <div class="card-body">
          <div class="ucards">
            <RouterLink v-for="o in stats.unread.items" :key="o.id" :to="`/offers/${o.id}`" class="ucard">
              <CompanyLogo :offer="o" :size="36" />
              <div class="utext">
                <div class="uline">
                  <span class="uco">{{ o.company }}</span>
                  <SourceIcon :source="o.source" icon-only />
                  <StatusBadge :status="o.status" />
                </div>
                <span class="upos muted" :title="o.position">{{ o.position }}</span>
              </div>
              <div class="uside">
                <span class="utags">
                  <UnreadTags :messages="o.unread_messages" :mails="o.unread_mails" :todos="o.pending" todos-tip="todosOnlyTip" />
                </span>
                <span v-if="o.latest_at" class="num muted">{{ formatDateTime(o.latest_at) }}</span>
              </div>
            </RouterLink>
          </div>
        </div>
      </section>

      <section class="kpis">
        <RouterLink v-for="k in kpis" :key="k.label" :to="k.to" class="card kpi" :class="{ hl: k.hl }">
          <span class="kpi-label">{{ k.label }}</span>
          <span class="kpi-value num">{{ k.value }}</span>
        </RouterLink>
      </section>

      <section class="grid">
        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.pipelineTitle') }}</h2><span class="muted">{{ $t('dashboard.pipelineHint') }}</span></div>
          <div class="card-body pipeline">
            <RouterLink v-for="p in pipeline" :key="p.key" :to="`/offers?status=${p.key}`" class="prow"
              :title="$t('dashboard.pipelineTip', { label: p.label, n: p.n })">
              <span class="plabel"><i :style="{ background: p.color }" />{{ p.label }}</span>
              <span class="ptrack"><span class="pbar" :style="{ width: p.n ? `max(${p.pct}%, 4px)` : '0' }" /></span>
              <span class="pnum num">{{ p.n }}</span>
            </RouterLink>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.monthlyTitle') }}</h2><span class="muted">{{ $t('dashboard.monthlyHint') }}</span></div>
          <div class="card-body">
            <div class="bars">
              <div v-for="m in monthly" :key="m.month" class="bcol" :title="$t('dashboard.monthTip', { month: m.month, count: m.count })">
                <span class="bval num">{{ m.count || '' }}</span>
                <span class="btrack"><span class="bbar" :style="{ height: m.count ? `max(${m.pct}%, 4px)` : '0' }" /></span>
                <span class="blabel">{{ m.label }}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.sourceTitle') }}</h2></div>
          <div class="card-body">
            <table v-if="stats.by_source.length" class="tbl">
              <thead>
                <tr><th>{{ $t('dashboard.colSource') }}</th><th class="r">{{ $t('dashboard.colReceived') }}</th><th class="r">{{ $t('dashboard.colProgressed') }}</th><th class="r">{{ $t('dashboard.colOffered') }}</th><th class="r">{{ $t('dashboard.colRate') }}</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in stats.by_source" :key="s.source">
                  <td><RouterLink :to="`/offers?source=${encodeURIComponent(s.source)}`">{{ s.source }}</RouterLink></td>
                  <td class="r num">{{ s.total }}</td>
                  <td class="r num">{{ s.progressed }}</td>
                  <td class="r num">{{ s.offered }}</td>
                  <td class="r num">{{ rate(s.offered, s.total) }}</td>
                </tr>
              </tbody>
            </table>
            <div v-else class="empty">{{ $t('common.noData') }}</div>
          </div>
        </div>
      </section>

      <section class="grid">
        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.upcomingTitle') }}</h2></div>
          <div class="card-body">
            <ul v-if="stats.upcoming.length" class="list">
              <li v-for="s in stats.upcoming" :key="s.id">
                <RouterLink :to="`/offers/${s.offer_id}/schedule`">
                  <div class="l1"><span class="tag">{{ SCHEDULE_MAP[s.type]?.label ?? s.type }}</span> {{ s.title }}</div>
                  <div class="l2"><span>{{ s.company }}</span><span class="num">{{ formatDate(s.start_at) }} {{ scheduleTime(s) }}</span></div>
                </RouterLink>
              </li>
            </ul>
            <div v-else class="empty">{{ $t('dashboard.upcomingEmpty') }}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.deadlineTitle') }}</h2></div>
          <div class="card-body">
            <ul v-if="stats.deadlines.length" class="list">
              <li v-for="o in stats.deadlines" :key="o.id">
                <RouterLink :to="`/offers/${o.id}`">
                  <div class="l1">{{ o.company }} <span class="muted">{{ o.position }}</span></div>
                  <div class="l2">
                    <StatusBadge :status="o.status" />
                    <span class="num" :class="{ urgent: daysUntil(o.deadline) <= 3 }">
                      {{ formatDate(o.deadline) }} · {{ dueLabel(o.deadline) }}
                    </span>
                  </div>
                </RouterLink>
              </li>
            </ul>
            <div v-else class="empty">{{ $t('dashboard.deadlineEmpty') }}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>{{ $t('dashboard.actionsTitle') }}</h2></div>
          <div class="card-body">
            <ul v-if="stats.actions.length" class="list">
              <li v-for="o in stats.actions" :key="o.id">
                <RouterLink :to="`/offers/${o.id}`">
                  <div class="l1">{{ o.next_action }}</div>
                  <div class="l2">
                    <span>{{ o.company }}</span>
                    <span class="num" :class="{ urgent: o.next_action_at && daysUntil(o.next_action_at) <= 0 }">
                      {{ o.next_action_at ? `${formatDate(o.next_action_at)} · ${dueLabel(o.next_action_at)}` : $t('dashboard.dateUnset') }}
                    </span>
                  </div>
                </RouterLink>
              </li>
            </ul>
            <div v-else class="empty">{{ $t('dashboard.actionsEmpty') }}</div>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.unread { margin-bottom: 14px; border-color: var(--accent); }
.ucards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; container-type: inline-size; }
.ucard {
  min-width: 0; display: flex; align-items: center; gap: 12px; padding: 10px 12px; background: var(--surface-2);
  border: 1px solid var(--border); border-radius: 8px; transition: border-color .15s;
}
.ucard:hover { border-color: var(--accent); }
.utext { flex: 1; display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.uline { display: flex; align-items: center; gap: 6px; min-width: 0; }
.uline > :not(.uco) { flex: none; }
.uco, .upos { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.uco { font-size: 13px; font-weight: 600; }
.upos { font-size: 12px; }
.uside { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 4px; font-size: 12px; }
.utags { display: flex; gap: 4px; }
/* narrow two-column cards: tighter padding, smaller logo gap, date under the tags stays */
@container (max-width: 900px) {
  .ucard { gap: 8px; padding: 8px 10px; }
  .uside { font-size: 11px; }
}

.kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 14px; }
.kpi { display: flex; flex-direction: column; gap: 6px; padding: 16px 18px; transition: border-color .15s; }
.kpi:hover { border-color: var(--border-strong); }
.kpi-label { color: var(--text-2); font-size: 12px; }
.kpi-value { font-size: 30px; font-weight: 600; line-height: 1.1; }
.kpi.hl .kpi-value { color: var(--ok); }

.load-error p { margin: 0 0 12px; }
/* minmax(0, 1fr): a long job title in 回复截止 is cut off instead of widening its column and pushing 待办行动 off screen */
.grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 14px; }

.pipeline { display: flex; flex-direction: column; gap: 2px; }
.prow { display: grid; grid-template-columns: 76px 1fr 28px; align-items: center; gap: 10px; padding: 5px 6px; border-radius: 5px; }
.prow:hover { background: var(--surface-2); }
.plabel { display: flex; align-items: center; gap: 8px; color: var(--text-2); font-size: 13px; }
.plabel i { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
.ptrack { height: 10px; }
.pbar { display: block; height: 100%; background: var(--accent); border-radius: 0 4px 4px 0; transition: width .4s; }
.pnum { text-align: right; color: var(--text); }

.bars { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; height: 236px; }
.bcol { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; }
.bval { font-size: 12px; color: var(--text-2); height: 16px; }
.btrack { flex: 1; width: 100%; display: flex; align-items: flex-end; justify-content: center; border-bottom: 1px solid var(--border-strong); }
.bbar { width: min(28px, 70%); background: var(--accent); border-radius: 4px 4px 0 0; transition: height .4s; }
.bcol:hover .bbar { background: #7aa2ff; }
.blabel { font-size: 12px; color: var(--muted); }

.tbl { width: 100%; border-collapse: collapse; font-size: 13px; }
.tbl th { text-align: left; font-weight: 500; color: var(--muted); font-size: 12px; padding: 6px 4px; border-bottom: 1px solid var(--border); }
.tbl td { padding: 8px 4px; border-bottom: 1px solid var(--border); }
.tbl tr:last-child td { border-bottom: 0; }
.tbl a:hover { color: var(--accent); }
.r { text-align: right !important; }

.list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.list li + li { border-top: 1px solid var(--border); }
.list a { display: block; padding: 9px 6px; border-radius: 5px; }
.list a:hover { background: var(--surface-2); }
.l1 { font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.l2 { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 4px; font-size: 12px; color: var(--muted); }
.urgent { color: var(--warn); }

@media (max-width: 1100px) {
  .kpis { grid-template-columns: repeat(3, 1fr); }
  .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 560px) {
  .ucards { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .kpis { grid-template-columns: 1fr 1fr; }
  .grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
