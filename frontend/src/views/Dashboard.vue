<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import StatusBadge from '../components/StatusBadge.vue'
import { EVENT_MAP, STATUSES, daysUntil, formatDate, formatDateTime } from '../constants'

const stats = ref(null)

onMounted(async () => {
  try {
    stats.value = await api.stats()
  } catch (e) {
    toast('加载失败：' + e.message, 'err')
  }
})

const kpis = computed(() => {
  const s = stats.value
  if (!s) return []
  const b = s.by_status
  return [
    { label: '全部 Offer', value: s.total, to: '/offers' },
    { label: '进行中', value: s.active, to: '/offers?status=new,reviewing,casual,interviewing,offered' },
    { label: '面谈 / 选考中', value: b.casual + b.interviewing, to: '/offers?status=casual,interviewing' },
    { label: '内定', value: b.offered + b.accepted, to: '/offers?status=offered,accepted', hl: true },
    { label: '近 7 天新增', value: s.new_this_week, to: '/offers?sort=received' },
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
  return stats.value.monthly.map((m) => ({ ...m, pct: (m.count / max) * 100, label: Number(m.month.slice(5)) + '月' }))
})

const rate = (a, b) => (b ? Math.round((a / b) * 100) + '%' : '—')

function dueLabel(d) {
  const n = daysUntil(d)
  if (n == null) return ''
  if (n < 0) return `逾期 ${-n} 天`
  return n === 0 ? '今天' : `${n} 天后`
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1>概览</h1>
        <p>追踪来自 TechOffer、OfferBox 等平台的 Offer 进展</p>
      </div>
    </div>

    <div v-if="!stats" class="empty">加载中…</div>

    <template v-else>
      <section class="kpis">
        <RouterLink v-for="k in kpis" :key="k.label" :to="k.to" class="card kpi" :class="{ hl: k.hl }">
          <span class="kpi-label">{{ k.label }}</span>
          <span class="kpi-value num">{{ k.value }}</span>
        </RouterLink>
      </section>

      <section class="grid">
        <div class="card">
          <div class="card-head"><h2>状态分布</h2><span class="muted">点击查看</span></div>
          <div class="card-body pipeline">
            <RouterLink v-for="p in pipeline" :key="p.key" :to="`/offers?status=${p.key}`" class="prow"
              :title="`${p.label}：${p.n} 个`">
              <span class="plabel"><i :style="{ background: p.color }" />{{ p.label }}</span>
              <span class="ptrack"><span class="pbar" :style="{ width: p.n ? `max(${p.pct}%, 4px)` : '0' }" /></span>
              <span class="pnum num">{{ p.n }}</span>
            </RouterLink>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>每月收到 Offer</h2><span class="muted">近 6 个月</span></div>
          <div class="card-body">
            <div class="bars">
              <div v-for="m in monthly" :key="m.month" class="bcol" :title="`${m.month}：${m.count} 个`">
                <span class="bval num">{{ m.count || '' }}</span>
                <span class="btrack"><span class="bbar" :style="{ height: m.count ? `max(${m.pct}%, 4px)` : '0' }" /></span>
                <span class="blabel">{{ m.label }}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>来源效果</h2></div>
          <div class="card-body">
            <table v-if="stats.by_source.length" class="tbl">
              <thead>
                <tr><th>来源</th><th class="r">收到</th><th class="r">进入面谈+</th><th class="r">内定</th><th class="r">内定率</th></tr>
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
            <div v-else class="empty">还没有数据</div>
          </div>
        </div>
      </section>

      <section class="grid">
        <div class="card">
          <div class="card-head"><h2>即将到来的日程</h2></div>
          <div class="card-body">
            <ul v-if="stats.upcoming.length" class="list">
              <li v-for="e in stats.upcoming" :key="e.id">
                <RouterLink :to="`/offers/${e.offer_id}`">
                  <div class="l1"><span class="tag">{{ EVENT_MAP[e.type]?.label }}</span> {{ e.title }}</div>
                  <div class="l2"><span>{{ e.company }}</span><span class="num">{{ formatDateTime(e.happened_at) }}</span></div>
                </RouterLink>
              </li>
            </ul>
            <div v-else class="empty">暂无日程。在 Offer 详情页添加面谈 / 面试时间。</div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>回复截止</h2></div>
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
            <div v-else class="empty">没有临近截止的 Offer</div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h2>待办行动</h2></div>
          <div class="card-body">
            <ul v-if="stats.actions.length" class="list">
              <li v-for="o in stats.actions" :key="o.id">
                <RouterLink :to="`/offers/${o.id}`">
                  <div class="l1">{{ o.next_action }}</div>
                  <div class="l2">
                    <span>{{ o.company }}</span>
                    <span class="num" :class="{ urgent: o.next_action_at && daysUntil(o.next_action_at) <= 0 }">
                      {{ o.next_action_at ? `${formatDate(o.next_action_at)} · ${dueLabel(o.next_action_at)}` : '未定日期' }}
                    </span>
                  </div>
                </RouterLink>
              </li>
            </ul>
            <div v-else class="empty">没有待办</div>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 14px; }
.kpi { display: flex; flex-direction: column; gap: 6px; padding: 16px 18px; transition: border-color .15s; }
.kpi:hover { border-color: var(--border-strong); }
.kpi-label { color: var(--text-2); font-size: 12px; }
.kpi-value { font-size: 30px; font-weight: 600; line-height: 1.1; }
.kpi.hl .kpi-value { color: var(--ok); }

.grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-bottom: 14px; }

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
  .grid { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 700px) {
  .kpis { grid-template-columns: 1fr 1fr; }
  .grid { grid-template-columns: 1fr; }
}
</style>
