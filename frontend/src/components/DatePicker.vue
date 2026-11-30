<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { intlLocale } from '../i18n'
import { isoDate } from '../constants'

// themed stand-in for <input type="date">: v-model is "YYYY-MM-DD" ('' = empty); weeks start on Monday like the 日程 calendar
const model = defineModel({ type: String, default: '' })
const props = defineProps({
  min: { type: String, default: '' },
  max: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  clearable: { type: Boolean, default: true },
})

const POP_W = 280
const POP_H = 340 // height before the first measure; the grid always has 6 weeks, so it barely changes

const open = ref(false)
const mode = ref('day') // 'day' | 'month' (the month grid of one year)
const view = ref({ y: 0, m: 0 }) // the shown month, m = 0..11
const cursor = ref('') // the day keyboard navigation is on
const kb = ref(false) // the cursor ring only shows after a key press
const todayIso = ref(isoDate(new Date()))
const trigger = ref(null)
const pop = ref(null)
const pos = ref({})

function parse(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s ?? '')
  return m ? { y: +m[1], m: +m[2] - 1, d: +m[3] } : null
}

const isDisabled = (iso) => (!!props.min && iso < props.min) || (!!props.max && iso > props.max)

const days = computed(() => {
  const { y, m } = view.value
  const first = new Date(y, m, 1)
  const start = new Date(y, m, 1 - ((first.getDay() + 6) % 7))
  return Array.from({ length: 42 }, (_, i) => {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    return { iso: isoDate(d), day: d.getDate(), out: d.getMonth() !== m }
  })
})

// 2024-01-01 was a Monday
const weekdays = computed(() =>
  Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(intlLocale(), { weekday: 'short' })),
)
const months = computed(() =>
  Array.from({ length: 12 }, (_, m) => ({ m, label: new Date(2024, m, 1).toLocaleDateString(intlLocale(), { month: 'short' }) })),
)
const title = computed(() =>
  new Date(view.value.y, view.value.m, 1).toLocaleDateString(intlLocale(), mode.value === 'day' ? { year: 'numeric', month: 'long' } : { year: 'numeric' }),
)
const selected = computed(() => parse(model.value))
const thisMonth = computed(() => parse(todayIso.value))

// ---- open / close ----
function place() {
  const el = trigger.value
  if (!el) return
  const r = el.getBoundingClientRect()
  const h = pop.value?.offsetHeight || POP_H
  let top = r.bottom + 6
  if (top + h > window.innerHeight - 8 && r.top - h - 6 > 8) top = r.top - h - 6 // no room below: open upwards
  const left = Math.min(Math.max(8, r.left), Math.max(8, window.innerWidth - POP_W - 8))
  pos.value = { top: `${top}px`, left: `${left}px` }
}

function onDocDown(e) {
  if (!pop.value?.contains(e.target) && !trigger.value?.contains(e.target)) close()
}

function listen(on) {
  const f = on ? 'addEventListener' : 'removeEventListener'
  document[f]('mousedown', onDocDown, true)
  window[f]('resize', place)
  window[f]('scroll', place, true) // the dialog / page scrolls under the fixed popup
}

function show() {
  todayIso.value = isoDate(new Date())
  const base = parse(model.value) ?? parse(todayIso.value)
  setCursor(new Date(base.y, base.m, base.d))
  mode.value = 'day'
  kb.value = false
  place()
  open.value = true
  listen(true)
  nextTick(place)
}

function close() {
  if (!open.value) return
  open.value = false
  listen(false)
}

onBeforeUnmount(() => listen(false))

// ---- navigation ----
function setCursor(dt) {
  cursor.value = isoDate(dt)
  view.value = { y: dt.getFullYear(), m: dt.getMonth() }
}

// n months from the cursor; a 31st lands on the last day of a shorter month
function moveMonth(n) {
  const c = parse(cursor.value)
  const last = new Date(c.y, c.m + n + 1, 0).getDate()
  setCursor(new Date(c.y, c.m + n, Math.min(c.d, last)))
}

function moveDays(n) {
  const c = parse(cursor.value)
  setCursor(new Date(c.y, c.m, c.d + n))
}

const shift = (n) => moveMonth(mode.value === 'day' ? n : n * 12)

function pickMonth(m) {
  moveMonth(m - view.value.m)
  mode.value = 'day'
}

function pick(iso) {
  if (isDisabled(iso)) return
  model.value = iso
  close()
}

function clear() {
  model.value = ''
  close()
}

function onKey(e) {
  if (!open.value) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      show()
    }
    return
  }
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key]
  if (e.key === 'Escape') {
    e.stopPropagation() // do not close the dialog around the picker
    close()
  } else if (mode.value !== 'day') {
    return
  } else if (step) {
    e.preventDefault()
    kb.value = true
    moveDays(step)
  } else if (e.key === 'PageUp' || e.key === 'PageDown') {
    e.preventDefault()
    kb.value = true
    moveMonth(e.key === 'PageUp' ? -1 : 1)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    pick(cursor.value)
  }
}
</script>

<template>
  <div class="dp">
    <button
      ref="trigger" type="button" class="input dp-field" :class="{ empty: !model, open }"
      aria-haspopup="dialog" :aria-expanded="open"
      @click="open ? close() : show()" @keydown="onKey" @blur="close"
    >
      <span class="dp-text">{{ model || placeholder }}</span>
      <svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <rect x="2" y="3" width="12" height="11" rx="2" /><path d="M2 6.5h12M5.5 1.5v3M10.5 1.5v3" />
      </svg>
    </button>

    <Teleport to="body">
      <div v-if="open" ref="pop" class="dp-pop" :style="pos" role="dialog" @mousedown.prevent>
        <div class="dp-head">
          <button type="button" class="dp-nav" :aria-label="$t('common.prev')" @click="shift(-1)">
            <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3 5 8l5 5" /></svg>
          </button>
          <button type="button" class="dp-title" @click="mode = mode === 'day' ? 'month' : 'day'">
            {{ title }}
            <svg class="chev" :class="{ up: mode === 'month' }" viewBox="0 0 16 16" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 5 5 5-5" /></svg>
          </button>
          <button type="button" class="dp-nav" :aria-label="$t('common.next')" @click="shift(1)">
            <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m6 3 5 5-5 5" /></svg>
          </button>
        </div>

        <template v-if="mode === 'day'">
          <div class="dp-week"><span v-for="w in weekdays" :key="w">{{ w }}</span></div>
          <div class="dp-days" @mousemove="kb = false">
            <button
              v-for="d in days" :key="d.iso" type="button" class="dp-day"
              :class="{ out: d.out, sel: d.iso === model, today: d.iso === todayIso, cur: kb && d.iso === cursor }"
              :disabled="isDisabled(d.iso)" @click="pick(d.iso)"
            >{{ d.day }}</button>
          </div>
        </template>
        <div v-else class="dp-months">
          <button
            v-for="mo in months" :key="mo.m" type="button" class="dp-month"
            :class="{ sel: selected?.y === view.y && selected?.m === mo.m, today: thisMonth.y === view.y && thisMonth.m === mo.m }"
            @click="pickMonth(mo.m)"
          >{{ mo.label }}</button>
        </div>

        <div class="dp-foot">
          <button v-if="clearable && model" type="button" class="dp-link" @click="clear">{{ $t('common.clear') }}</button>
          <span v-else />
          <button type="button" class="dp-link" :disabled="isDisabled(todayIso)" @click="pick(todayIso)">{{ $t('common.today') }}</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.dp { position: relative; min-width: 0; }
.dp-field { display: flex; align-items: center; justify-content: space-between; gap: 8px; text-align: left; cursor: pointer; font-variant-numeric: tabular-nums; }
.dp-field svg { flex: none; color: var(--muted); transition: color .15s; }
.dp-field:hover svg, .dp-field.open svg { color: var(--text-2); }
.dp-field.empty .dp-text { color: var(--muted); }
.dp-field.open { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }

.dp-pop {
  position: fixed; z-index: 70; width: 280px; padding: 12px;
  background: var(--surface-2); border: 1px solid var(--border-strong); border-radius: var(--radius);
  box-shadow: 0 12px 32px rgba(0, 0, 0, .5);
  font: 13px var(--font); color: var(--text); user-select: none;
}
.dp-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.dp-nav, .dp-title {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px; height: 30px;
  border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-2); cursor: pointer; font: 600 13px var(--font);
}
.dp-nav { width: 30px; }
.dp-title { padding: 0 10px; color: var(--text); }
.dp-nav:hover, .dp-title:hover { background: var(--surface-3); color: var(--text); }
.chev { color: var(--muted); transition: transform .15s; }
.chev.up { transform: rotate(180deg); }

.dp-week, .dp-days { display: grid; grid-template-columns: repeat(7, 1fr); }
.dp-week { margin-bottom: 2px; }
.dp-week span { text-align: center; font-size: 11px; line-height: 24px; color: var(--muted); }
.dp-days { gap: 2px 0; }
.dp-day, .dp-month {
  height: 34px; border: 0; border-radius: var(--radius-sm); background: transparent;
  color: var(--text); font: 500 13px var(--font); font-variant-numeric: tabular-nums; cursor: pointer;
}
.dp-month { height: 44px; }
.dp-day.out { color: var(--muted); }
.dp-day.today, .dp-month.today { color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.dp-day:hover:not(:disabled), .dp-month:hover { background: var(--surface-3); }
.dp-day.cur { background: var(--surface-3); box-shadow: inset 0 0 0 1px var(--text-2); }
.dp-day.sel, .dp-month.sel { background: var(--accent); color: #fff; box-shadow: none; }
.dp-day.sel:hover:not(:disabled), .dp-month.sel:hover { background: var(--accent); }
.dp-day:disabled { opacity: .3; cursor: not-allowed; }
.dp-months { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; }

.dp-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
.dp-link { height: 26px; padding: 0 8px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--accent); font: 500 12px var(--font); cursor: pointer; }
.dp-link:hover:not(:disabled) { background: var(--accent-soft); }
.dp-link:disabled { color: var(--muted); cursor: not-allowed; }
</style>
