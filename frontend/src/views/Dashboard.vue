<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import { clock, confirmAction, countdown, handleBy } from '../analysis'
import CompanyLogo from '../components/CompanyLogo.vue'
import SourceIcon from '../components/SourceIcon.vue'
import StatusBadge from '../components/StatusBadge.vue'
import UnreadTags from '../components/UnreadTags.vue'
import { INTEREST_MAP, SCHEDULE_MAP, formatDateTime, isoDate, scheduleTime } from '../constants'
import { intlLocale } from '../i18n'
import { useI18n } from 'vue-i18n'

// The overview is about today and the week ahead: what is on today, what has to be handled first, then day by day what
// comes next. Everything else (news, who is being waited for, the to-dos that are far off or have no date) sits below.
const { t } = useI18n()
const stats = ref(null)

onMounted(async () => {
  try {
    stats.value = await api.stats()
  } catch (e) {
    toast(t('dashboard.loadFailed', { message: e.message }), 'err')
  }
})

const DAY = 86400000
const AHEAD_DAYS = 7 // the week the page looks ahead
const RECENT_DAYS = 7 // a to-do overdue for longer than this no longer counts as "first": it moves down to the rest
const PRIORITY_ORDER = { high: 0, medium: 1, low: 2 }
const ticking = reactive({}) // offer:todo -> being confirmed
const open = reactive({}) // which groups of the rest are unfolded

const todayIso = computed(() => isoDate(new Date(clock.value)))

// every open to-do with the day it is due (null: no deadline of its own)
const todos = computed(() =>
  (stats.value?.todos ?? []).map((a) => ({
    ...a, by: a.due ? handleBy(a) : null, day: a.due ? a.due.slice(0, 10) : null, clock: a.due?.length > 10 ? a.due.slice(11, 16) : '',
    key: `${a.offer_id}:${a.id}`, offer: { id: a.offer_id, company: a.company, logo: a.logo },
  })),
)

// 日程 and deadlines (reply deadlines, エントリーシート), as rows of a day
const events = computed(() => {
  const s = stats.value
  if (!s) return []
  return [
    ...s.agenda.map((e) => ({
      key: `s${e.id}`, day: e.start_at.slice(0, 10), to: `/offers/${e.offer_id}/schedule`, time: scheduleTime(e),
      sort: e.due || e.all_day ? '' : e.start_at.slice(11, 16), label: SCHEDULE_MAP[e.type]?.label, color: SCHEDULE_MAP[e.type]?.color,
      title: e.title, company: e.company, where: e.location, url: e.url, due: e.due,
    })),
    ...s.deadlines.map((d) => {
      const es = d.kind === 'es'
      return {
        key: `d${d.kind}${d.offer_id}${d.version_id ?? ''}`, day: d.date.slice(0, 10),
        to: es ? (d.offer_id ? `/offers/${d.offer_id}/es` : '/entry-sheets') : `/offers/${d.offer_id}`, time: t('schedule.dueDay'), sort: '',
        label: es ? t('schedule.esDeadline') : t('schedule.offerDeadline'), color: SCHEDULE_MAP.deadline.color,
        title: es ? d.name : d.company, company: es ? (d.company ?? '') : d.name, where: '', url: '', due: true,
      }
    }),
  ].sort((a, b) => a.day.localeCompare(b.day) || a.sort.localeCompare(b.sort))
})

// ---- today ----
const todayEvents = computed(() => events.value.filter((e) => e.day === todayIso.value))

// what to handle first: due today, overdue for a few days at most, and the urgent ones without a date
const first = computed(() => {
  const now = clock.value
  const rank = (a) => (a.day === todayIso.value ? 0 : a.by != null ? 1 : 2)
  return todos.value
    .filter((a) => (a.by != null ? a.day <= todayIso.value && a.by > now - RECENT_DAYS * DAY || a.day === todayIso.value : a.priority === 'high'))
    .sort((a, b) => rank(a) - rank(b) || (rank(a) === 1 ? b.by - a.by : (a.by ?? 0) - (b.by ?? 0)) || PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority])
})
const firstKeys = computed(() => new Set(first.value.map((a) => a.key)))

// ---- the week ahead: one block per day that holds something ----
const days = computed(() => {
  const out = []
  for (let i = 1; i <= AHEAD_DAYS; i++) {
    const date = isoDate(new Date(clock.value + i * DAY))
    const dayEvents = events.value.filter((e) => e.day === date)
    const dayTodos = todos.value.filter((a) => a.day === date && !firstKeys.value.has(a.key))
      .sort((a, b) => (a.clock || '99').localeCompare(b.clock || '99') || PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority])
    if (dayEvents.length || dayTodos.length) out.push({ date, n: i, label: dayLabel(date, i), events: dayEvents, todos: dayTodos })
  }
  return out
})
const lastDay = computed(() => isoDate(new Date(clock.value + AHEAD_DAYS * DAY)))

function dayLabel(date, n) {
  const text = new Date(`${date}T00:00:00`).toLocaleDateString(intlLocale(), { month: 'numeric', day: 'numeric', weekday: 'short' })
  return n === 1 ? `${t('dashboard.tomorrow')} · ${text}` : text
}

// ---- the rest: not for today, not for this week ----
const rest = computed(() => {
  const left = todos.value.filter((a) => !firstKeys.value.has(a.key) && !(a.day > todayIso.value && a.day <= lastDay.value))
  const groups = {
    later: left.filter((a) => a.day > lastDay.value).sort((a, b) => a.by - b.by),
    undated: left.filter((a) => a.by == null).sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || (a.created_at ?? '').localeCompare(b.created_at ?? '')),
    stale: left.filter((a) => a.by != null && a.day <= todayIso.value).sort((a, b) => b.by - a.by),
  }
  return Object.entries(groups).map(([key, items]) => ({ key, items })).filter((g) => g.items.length)
})
const laterEvents = computed(() => events.value.filter((e) => e.day > lastDay.value).length)

// 已确认 straight from the overview: the to-do leaves the page
async function tick(a) {
  if (ticking[a.key]) return
  ticking[a.key] = true
  if (await confirmAction(a.offer_id, a.id)) {
    stats.value.todos = stats.value.todos.filter((x) => !(x.offer_id === a.offer_id && x.id === a.id))
    for (const o of stats.value.unread.items) if (o.id === a.offer_id && o.todos) o.todos = o.todos.filter((x) => x.id !== a.id)
  }
  delete ticking[a.key]
}

const todoLink = (a) => (a.manual ? `/offers/${a.offer_id}` : `/offers/${a.offer_id}/analysis`)
const headDate = computed(() => new Date(clock.value).toLocaleDateString(intlLocale(), { month: 'long', day: 'numeric', weekday: 'long' }))

// ---- what got stuck: only what there is ----
const stuck = computed(() => {
  const s = stats.value?.stuck
  if (!s) return []
  const names = (rows) => [...new Set(rows.map((r) => r.company))].join('、')
  const tab = (r) => `/offers/${r.offer_id}/${r.kind === 'mail' ? 'mail' : 'messages'}`
  return [
    s.failed.length && { key: 'failed', level: 'danger', text: t('dashboard.stuckFailed', { n: s.failed.length }), sub: names(s.failed), to: tab(s.failed[0]) },
    s.unassigned_unread && { key: 'mails', level: 'warn', text: t('dashboard.stuckMails', { n: s.unassigned_unread }), sub: '', to: '/mail' },
    s.drafts.length && { key: 'drafts', level: '', text: t('dashboard.stuckDrafts', { n: s.drafts.length }), sub: names(s.drafts), to: tab(s.drafts[0]) },
    s.unanalyzed.length && { key: 'unanalyzed', level: '', text: t('dashboard.stuckUnanalyzed', { n: s.unanalyzed.length }), sub: names(s.unanalyzed), to: `/offers/${s.unanalyzed[0].offer_id}/analysis` },
  ].filter(Boolean)
})

// a week without a word: worth a nudge
const NUDGE_DAYS = 7
</script>

<template>
  <div class="page">
    <div v-if="!stats" class="empty">{{ $t('common.loading') }}</div>

    <template v-else>
      <!-- today: what is on, and what to handle first -->
      <section class="card hero">
        <header class="hhead">
          <div>
            <span class="hkicker">{{ $t('dashboard.today') }}</span>
            <h1>{{ headDate }}</h1>
          </div>
          <div class="hlinks">
            <a v-if="stats.unread.companies" href="#unread" class="hlink news">{{ $t('dashboard.headNews', { n: stats.unread.companies }) }}</a>
            <component :is="s.to ? 'RouterLink' : 'span'" v-for="s in stuck" :key="s.key" :to="s.to || undefined" class="hlink" :class="s.level" :title="s.sub">{{ s.text }}</component>
          </div>
        </header>
        <div class="hcols">
          <div class="hcol">
            <h2>{{ $t('dashboard.todayEvents') }} <span class="num gcount">{{ todayEvents.length }}</span></h2>
            <div v-if="!todayEvents.length" class="none">{{ $t('dashboard.todayNoEvents') }}</div>
            <div v-for="e in todayEvents" :key="e.key" class="erow big" :style="{ '--c': e.color }">
              <RouterLink :to="e.to" class="elink">
                <span class="etime num" :class="{ due: e.due }">{{ e.time }}</span>
                <span class="ebody">
                  <span class="e1"><span class="etype">{{ e.label }}</span><span class="ttitle" :title="e.title">{{ e.title }}</span></span>
                  <span class="e2 muted" :title="e.company">{{ e.company }}<template v-if="e.where"> · {{ e.where }}</template></span>
                </span>
              </RouterLink>
              <a v-if="e.url" :href="e.url" target="_blank" rel="noopener" class="join">{{ $t('dashboard.join') }}</a>
            </div>
          </div>
          <div class="hcol">
            <h2>{{ $t('dashboard.firstTitle') }} <span class="num gcount" :class="{ hot: first.length }">{{ first.length }}</span></h2>
            <div v-if="!first.length" class="none">{{ $t('dashboard.firstEmpty') }}</div>
            <ul class="todos">
              <li v-for="a in first" :key="a.key" class="todo" :class="[a.priority, countdown(a)?.level]">
                <button v-if="!a.manual" type="button" class="tick" :disabled="ticking[a.key]" :title="$t('dashboard.tickTip')" :aria-label="$t('dashboard.tickTip')" @click="tick(a)" />
                <span v-else class="tick manual" :title="$t('dashboard.manualTip')" />
                <RouterLink :to="todoLink(a)" class="tmain">
                  <span class="t1">
                    <span v-if="!a.manual" class="kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
                    <span class="ttitle" :title="a.title">{{ a.title }}</span>
                  </span>
                  <span class="t2 muted">
                    <CompanyLogo :offer="a.offer" :size="16" />
                    <span class="tco">{{ a.company }}</span>
                    <i v-if="INTEREST_MAP[a.interest]" class="interest" :style="{ color: INTEREST_MAP[a.interest].color }">{{ INTEREST_MAP[a.interest].label }}</i>
                  </span>
                </RouterLink>
                <span class="tside">
                  <span v-if="a.priority === 'high'" class="prio">{{ $t('analyze.priority.high') }}</span>
                  <span v-if="countdown(a)" class="dl num" :title="$t('analyze.countdown.tip')">{{ countdown(a).text }}</span>
                </span>
              </li>
            </ul>
          </div>
        </div>
      </section>

      <!-- the week ahead, day by day: appointments first, then what is due that day -->
      <section class="card week">
        <div class="card-head">
          <h2>{{ $t('dashboard.weekTitle') }}</h2>
          <RouterLink to="/calendar" class="muted more">{{ laterEvents ? $t('dashboard.weekLater', { n: laterEvents }) : $t('dashboard.agendaAll') }}</RouterLink>
        </div>
        <div class="card-body">
          <div v-if="!days.length" class="empty">{{ $t('dashboard.weekEmpty') }}</div>
          <div v-for="d in days" :key="d.date" class="day">
            <div class="dhead">
              <span class="dname">{{ d.label }}</span>
              <span v-if="d.n > 1" class="muted num">{{ $t('dashboard.inDays', { n: d.n }) }}</span>
            </div>
            <div class="drows">
              <RouterLink v-for="e in d.events" :key="e.key" :to="e.to" class="erow elink" :style="{ '--c': e.color }">
                <span class="etime num" :class="{ due: e.due }">{{ e.time }}</span>
                <span class="ebody">
                  <span class="e1"><span class="etype">{{ e.label }}</span><span class="ttitle" :title="e.title">{{ e.title }}</span></span>
                  <span class="e2 muted" :title="e.company">{{ e.company }}<template v-if="e.where"> · {{ e.where }}</template></span>
                </span>
              </RouterLink>
              <div v-for="a in d.todos" :key="a.key" class="todo inday" :class="a.priority">
                <span class="etime num muted">{{ a.clock || $t('dashboard.dueThatDay') }}</span>
                <button v-if="!a.manual" type="button" class="tick" :disabled="ticking[a.key]" :title="$t('dashboard.tickTip')" :aria-label="$t('dashboard.tickTip')" @click="tick(a)" />
                <span v-else class="tick manual" :title="$t('dashboard.manualTip')" />
                <RouterLink :to="todoLink(a)" class="tmain">
                  <span class="t1">
                    <span v-if="!a.manual" class="kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
                    <span class="ttitle" :title="a.title">{{ a.title }}</span>
                  </span>
                  <span class="t2 muted">
                    <span class="tco">{{ a.company }}</span>
                    <i v-if="INTEREST_MAP[a.interest]" class="interest" :style="{ color: INTEREST_MAP[a.interest].color }">{{ INTEREST_MAP[a.interest].label }}</i>
                  </span>
                </RouterLink>
                <span v-if="a.priority === 'high'" class="prio">{{ $t('analyze.priority.high') }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- companies that wrote to me since I last looked: shown only when there is something unread -->
      <section v-if="stats.unread.companies" id="unread" class="card unread">
        <div class="card-head">
          <h2>{{ $t('dashboard.unreadTitle') }}</h2>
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
                  <UnreadTags :messages="o.unread_messages" :mails="o.unread_mails" />
                  <!-- the to-dos of its AI 分析 not confirmed yet -->
                  <span v-if="o.todos?.length" class="utodo" :title="$t('dashboard.todoTip', { n: o.todos.length })">
                    {{ $t('dashboard.todo') }} <b class="num">{{ o.todos.length }}</b>
                  </span>
                </span>
                <span v-if="o.latest_at" class="num muted">{{ formatDateTime(o.latest_at) }}</span>
              </div>
            </RouterLink>
          </div>
        </div>
      </section>

      <section class="cols">
        <!-- the ball is on their side -->
        <div class="card">
          <div class="card-head">
            <h2>{{ $t('dashboard.waitingTitle') }}</h2>
            <span class="muted">{{ $t('dashboard.waitingHint') }}</span>
          </div>
          <div class="card-body">
            <div v-if="!stats.waiting.length" class="empty">{{ $t('dashboard.waitingEmpty') }}</div>
            <RouterLink v-for="w in stats.waiting" :key="w.offer_id" :to="`/offers/${w.offer_id}/analysis`" class="witem">
              <CompanyLogo :offer="{ id: w.offer_id, company: w.company, logo: w.logo }" :size="28" />
              <span class="wbody">
                <span class="w1">
                  <span class="uco">{{ w.company }}</span>
                  <i v-if="INTEREST_MAP[w.interest]" class="interest" :style="{ color: INTEREST_MAP[w.interest].color }">{{ INTEREST_MAP[w.interest].label }}</i>
                </span>
                <span class="w2 muted" :title="w.waiting.join('\n')">{{ w.waiting[0] ?? $t('dashboard.waitingReply') }}</span>
              </span>
              <span v-if="w.days != null" class="wdays num" :class="{ nudge: w.days >= NUDGE_DAYS }" :title="w.days >= NUDGE_DAYS ? $t('dashboard.nudgeTip') : ''">
                {{ w.days ? $t('dashboard.silentDays', { n: w.days }) : $t('dashboard.today') }}
              </span>
            </RouterLink>
          </div>
        </div>

        <!-- the to-dos that are neither for today nor for this week: folded -->
        <div class="card">
          <div class="card-head">
            <h2>{{ $t('dashboard.restTitle') }}</h2>
            <span class="muted">{{ $t('dashboard.restHint') }}</span>
          </div>
          <div class="card-body">
            <div v-if="!rest.length" class="empty">{{ $t('dashboard.restEmpty') }}</div>
            <div v-for="g in rest" :key="g.key" class="tgroup">
              <button type="button" class="ghead" @click="open[g.key] = !open[g.key]">
                <span class="caret" :class="{ open: open[g.key] }">▸</span>
                <span class="gname">{{ $t(`dashboard.group.${g.key}`) }}</span>
                <span class="num gcount">{{ g.items.length }}</span>
              </button>
              <ul v-if="open[g.key]" class="todos">
                <li v-for="a in g.items" :key="a.key" class="todo" :class="[a.priority, a.by != null ? countdown(a)?.level : '']">
                  <button v-if="!a.manual" type="button" class="tick" :disabled="ticking[a.key]" :title="$t('dashboard.tickTip')" :aria-label="$t('dashboard.tickTip')" @click="tick(a)" />
                  <span v-else class="tick manual" :title="$t('dashboard.manualTip')" />
                  <RouterLink :to="todoLink(a)" class="tmain">
                    <span class="t1">
                      <span v-if="!a.manual" class="kind">{{ $t(`analyze.kind.${a.kind}`) }}</span>
                      <span class="ttitle" :title="a.title">{{ a.title }}</span>
                    </span>
                    <span class="t2 muted"><span class="tco">{{ a.company }}</span></span>
                  </RouterLink>
                  <span class="tside">
                    <span v-if="a.due" class="num muted">{{ formatDateTime(a.due).slice(5) }}</span>
                    <span v-else class="prio soft">{{ $t(`analyze.priority.${a.priority}`) }}</span>
                  </span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
/* today */
.hero { margin-bottom: 14px; border-color: var(--border-strong); }
.hhead { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px 20px; flex-wrap: wrap; padding: 16px 18px 12px; border-bottom: 1px solid var(--border); }
.hkicker { font-size: 12px; font-weight: 600; color: var(--accent); letter-spacing: .04em; }
.hhead h1 { margin: 2px 0 0; font-size: 22px; font-weight: 600; line-height: 1.2; }
.hlinks { display: flex; flex-wrap: wrap; gap: 6px; }
.hlink { padding: 2px 10px; border-radius: 999px; font-size: 12px; line-height: 20px; background: var(--surface-3); color: var(--text-2); white-space: nowrap; }
a.hlink:hover { color: var(--text); }
.hlink.news { background: var(--accent-soft); color: var(--accent); }
.hlink.danger { background: var(--danger-soft); color: var(--danger); }
.hlink.warn { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.hcols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.hcol { min-width: 0; padding: 14px 18px 16px; }
.hcol + .hcol { border-left: 1px solid var(--border); }
.hcol h2 { display: flex; align-items: center; gap: 8px; margin: 0 0 8px; font-size: 13px; font-weight: 600; color: var(--text-2); }
.none { padding: 18px 0; color: var(--muted); font-size: 13px; }
.gcount { padding: 0 7px; border-radius: 999px; background: var(--surface-3); font-size: 11px; font-weight: 400; line-height: 17px; }
.gcount.hot { background: var(--danger-soft); color: var(--danger); }

/* an appointment or deadline: the edge has the colour of its kind */
.erow { display: flex; align-items: center; gap: 10px; min-width: 0; margin-top: 4px; border-left: 3px solid var(--c, var(--border-strong)); border-radius: 0 6px 6px 0; }
.erow:hover { background: var(--surface-2); }
.elink { flex: 1; min-width: 0; display: flex; gap: 10px; padding: 7px 6px 7px 10px; }
.erow.elink { flex: none; }
.etime { flex: none; width: 88px; font-size: 12px; color: var(--text-2); line-height: 19px; }
.etime.due { color: var(--danger); }
.ebody { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.e1 { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: 13px; }
.etype { flex: none; font-size: 11px; color: var(--c, var(--text-2)); }
.e2 { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.big .etime { font-size: 14px; font-weight: 600; color: var(--text); }
.big .e1 { font-size: 14px; }
.join { flex: none; margin-right: 8px; padding: 3px 12px; border-radius: 6px; font-size: 12px; background: var(--accent); color: #fff; }
.join:hover { filter: brightness(1.1); }

/* to-dos: the circle confirms, the pill on the right counts down (analysis.js) */
.ttitle { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.interest { flex: none; font-style: normal; font-size: 11px; }
.todos { list-style: none; margin: 0; padding: 0; }
.todo { display: flex; align-items: center; gap: 10px; min-width: 0; padding: 7px 6px; border-radius: 6px; }
.todos .todo + .todo { border-top: 1px solid var(--border); }
.todo:hover { background: var(--surface-2); }
.tick {
  flex: none; width: 16px; height: 16px; padding: 0; border-radius: 50%; border: 1.5px solid var(--border-strong);
  background: none; cursor: pointer; transition: border-color .15s, background .15s;
}
button.tick:hover { border-color: var(--ok); background: color-mix(in srgb, var(--ok) 25%, transparent); }
button.tick:disabled { opacity: .4; cursor: default; }
.tick.manual { border-style: dashed; cursor: default; }
.tmain { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.tmain:hover .ttitle { color: var(--accent); }
.t1 { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: 13px; }
.kind { flex: none; padding: 0 6px; border-radius: 4px; font-size: 11px; line-height: 17px; background: var(--surface-3); color: var(--text-2); }
.t2 { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: 12px; }
.tco { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.tside { flex: none; display: flex; align-items: center; gap: 6px; font-size: 11px; }
.prio { flex: none; padding: 0 7px; border-radius: 999px; font-size: 11px; line-height: 17px; background: var(--danger-soft); color: var(--danger); }
.prio.soft { background: var(--surface-3); color: var(--text-2); }
.high .prio.soft { background: var(--danger-soft); color: var(--danger); }
.dl { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 17px; white-space: nowrap; background: var(--surface-3); color: var(--text-2); }
.soon .dl { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.urgent .dl, .over .dl { background: var(--danger-soft); color: var(--danger); }
.over .dl { font-weight: 600; }

/* the week ahead: the day on the left, its rows on the right */
.week { margin-bottom: 14px; }
.more:hover { color: var(--accent); }
.day { display: grid; grid-template-columns: 132px minmax(0, 1fr); gap: 12px; padding: 10px 0; }
.day + .day { border-top: 1px solid var(--border); }
.day:first-child { padding-top: 0; }
.day:last-child { padding-bottom: 0; }
.dhead { display: flex; flex-direction: column; gap: 2px; padding-top: 7px; font-size: 13px; }
.dname { font-weight: 600; }
.dhead .muted { font-size: 11px; }
.drows { min-width: 0; display: flex; flex-direction: column; }
.drows .erow { margin-top: 0; }
.drows > * + * { margin-top: 2px; }
.todo.inday { padding: 7px 6px 7px 13px; }
.todo.inday .etime { width: 88px; }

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
/* a pill like the unread ones next to it, in the colour of the to-dos */
.utodo {
  flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; font-weight: 500; line-height: 18px; white-space: nowrap;
  background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn);
}
.utodo b { font-weight: 600; }
/* narrow two-column cards: tighter padding, smaller logo gap, date under the tags stays */
@container (max-width: 900px) {
  .ucard { gap: 8px; padding: 8px 10px; }
  .uside { font-size: 11px; }
}

.cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14px; align-items: start; }

/* the rest of the to-dos, folded */
.tgroup + .tgroup { margin-top: 6px; }
.ghead {
  display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 2px; background: none; border: 0; cursor: pointer;
  color: var(--text-2); font: inherit; font-size: 13px; text-align: left;
}
.ghead:hover { color: var(--text); }
.caret { display: inline-block; width: 10px; color: var(--muted); transition: transform .15s; }
.caret.open { transform: rotate(90deg); }

/* waiting for them */
.witem { display: flex; align-items: center; gap: 10px; min-width: 0; padding: 8px 6px; border-radius: 6px; }
.witem + .witem { border-top: 1px solid var(--border); }
.witem:hover { background: var(--surface-2); }
.wbody { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.w1 { display: flex; align-items: center; gap: 6px; min-width: 0; }
.w2 { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wdays { flex: none; padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 19px; background: var(--surface-3); color: var(--text-2); }
.wdays.nudge { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }

@media (max-width: 900px) {
  .hcols, .cols { grid-template-columns: minmax(0, 1fr); }
  .hcol + .hcol { border-left: 0; border-top: 1px solid var(--border); }
}
@media (max-width: 560px) {
  .ucards { grid-template-columns: 1fr; }
  .day { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .dhead { flex-direction: row; justify-content: space-between; align-items: baseline; padding-top: 0; }
}
</style>
