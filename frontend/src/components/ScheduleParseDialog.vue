<script setup>
import { computed, nextTick, ref } from 'vue'
import Modal from './Modal.vue'
import ScheduleFields from './ScheduleFields.vue'
import { api } from '../api'
import { answerParse, parseState } from '../parseSchedule'
import { scheduleError, scheduleFormOf, schedulePayload } from '../scheduleForm'
import { toast } from '../toast'

// The 日程 read out of a message, for the user to confirm: every one can be changed here, and only the ticked ones are saved.
// One that is on the list already starts unticked. Every answer shows the passage of the message it rests on, and what the
// AI left out is listed with why; the text that was read can be opened, with those passages marked, to check them.
// Without any 日程 it is only that explanation (empty).
const offer = parseState.offer
const { text, subject, reason, skipped } = parseState
const empty = parseState.items.length === 0
const items = ref(parseState.items.map((c, i) => ({
  include: !c.duplicate, duplicate: c.duplicate, form: scheduleFormOf(c), key: `h${i}`, quote: c.quote, pos: c.quote_pos,
})))
const created = [] // what has been saved so far (a failure part way leaves the rest here to be saved again)
const saving = ref(false)

const chosen = computed(() => items.value.filter((it) => it.include))
const errorOf = (it) => scheduleError(it.form)
const ready = computed(() => chosen.value.length > 0 && !chosen.value.some(errorOf) && !saving.value)

// the text, cut at the passages that were quoted. Positions are in code points (the backend counts those), hence Array.from.
// Passages that overlap become one mark that carries every key; hit = where a 日程 comes from, skip = a passage left out.
const chars = Array.from(text)
const segments = (() => {
  const ranges = [
    ...parseState.items.map((c, i) => ({ key: `h${i}`, cls: 'hit', pos: c.quote_pos })),
    ...skipped.map((k, i) => ({ key: `s${i}`, cls: 'skip', pos: k.pos })),
  ].filter((r) => r.pos).sort((a, b) => a.pos[0] - b.pos[0])
  const merged = []
  for (const r of ranges) {
    const last = merged.at(-1)
    if (last && r.pos[0] < last.end) {
      last.end = Math.max(last.end, r.pos[1])
      last.keys.push(r.key)
      if (last.cls !== r.cls) last.cls = 'both'
    } else {
      merged.push({ start: r.pos[0], end: r.pos[1], keys: [r.key], cls: r.cls })
    }
  }
  const out = []
  let at = 0
  for (const m of merged) {
    if (m.start > at) out.push({ text: chars.slice(at, m.start).join('') })
    out.push({ text: chars.slice(m.start, m.end).join(''), keys: m.keys, cls: m.cls })
    at = m.end
  }
  if (at < chars.length) out.push({ text: chars.slice(at).join('') })
  return out
})()

// 定位到原文: opens the text, scrolls the passage into view and lights it up for a moment
const sourceOpen = ref(false)
const textBox = ref(null)
const flash = ref('')

async function locate(key) {
  sourceOpen.value = true
  await nextTick()
  const box = textBox.value
  const mark = box?.querySelector(`mark[data-keys~="${key}"]`)
  if (!mark) return
  box.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  box.scrollTop = Math.max(0, mark.offsetTop - box.clientHeight / 3)
  flash.value = key
  setTimeout(() => { if (flash.value === key) flash.value = '' }, 1600)
}

async function submit() {
  saving.value = true
  try {
    for (const it of [...chosen.value]) {
      created.push(await api.createSchedule(offer.id, schedulePayload(it.form)))
      items.value = items.value.filter((x) => x !== it) // saved: it leaves the list, so a retry does not add it twice
    }
    answerParse(created)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

function cancel() {
  if (!saving.value) answerParse(created)
}
</script>

<template>
  <Modal :title="empty ? $t('schedule.parse.emptyTitle', { company: offer.company }) : $t('schedule.parse.confirmTitle', { company: offer.company })" width="680px" @close="cancel">
    <p v-if="!empty" class="intro">{{ $t('schedule.parse.intro', { n: items.length }) }}</p>
    <p v-else class="intro">{{ $t('schedule.parse.emptyIntro') }}</p>
    <p v-if="reason" class="reason"><span class="label">{{ $t('schedule.parse.reason') }}</span>{{ reason }}</p>

    <section v-for="(it, i) in items" :key="it.key" class="item" :class="{ off: !it.include }">
      <header>
        <label class="pick">
          <input v-model="it.include" type="checkbox" />
          <span>{{ $t('schedule.parse.include') }}</span>
        </label>
        <span v-if="it.duplicate" class="dup" :title="$t('schedule.parse.duplicateTip')">{{ $t('schedule.parse.duplicate') }}</span>
        <span class="no num muted">{{ i + 1 }} / {{ items.length }}</span>
      </header>
      <div class="body"><ScheduleFields :form="it.form" /></div>
      <p v-if="it.include && errorOf(it)" class="err">{{ errorOf(it) }}</p>
      <div class="evidence">
        <span class="label">{{ $t('schedule.parse.evidence') }}</span>
        <blockquote v-if="it.quote">{{ it.quote }}</blockquote>
        <span v-else class="muted small">{{ $t('schedule.parse.noQuote') }}</span>
        <button v-if="it.pos" type="button" class="link" @click="locate(it.key)">{{ $t('schedule.parse.locate') }}</button>
        <span v-else-if="it.quote" class="muted small">{{ $t('schedule.parse.notLocated') }}</span>
      </div>
    </section>

    <section v-if="skipped.length" class="skipped">
      <h3>{{ $t('schedule.parse.skippedTitle') }}</h3>
      <ul>
        <li v-for="(k, i) in skipped" :key="i" class="evidence skip">
          <blockquote v-if="k.quote">{{ k.quote }}</blockquote>
          <p v-if="k.reason" class="why">{{ k.reason }}</p>
          <button v-if="k.pos" type="button" class="link" @click="locate(`s${i}`)">{{ $t('schedule.parse.locate') }}</button>
          <span v-else-if="k.quote" class="muted small">{{ $t('schedule.parse.notLocated') }}</span>
        </li>
      </ul>
    </section>

    <details class="source" :open="sourceOpen" @toggle="sourceOpen = $event.target.open">
      <summary>{{ $t('schedule.parse.sourceTitle') }}<span class="muted num count">{{ chars.length }}</span></summary>
      <p class="legend">
        <mark class="hit">{{ $t('schedule.parse.legendHit') }}</mark>
        <mark class="skip">{{ $t('schedule.parse.legendSkip') }}</mark>
      </p>
      <p v-if="subject" class="subject"><span class="label">{{ $t('schedule.parse.subject') }}</span>{{ subject }}</p>
      <div ref="textBox" class="text"><template v-for="(s, i) in segments" :key="i"><mark v-if="s.keys" :class="[s.cls, { flash: s.keys.includes(flash) }]" :data-keys="s.keys.join(' ')">{{ s.text }}</mark><template v-else>{{ s.text }}</template></template></div>
    </details>

    <template #footer>
      <template v-if="empty">
        <button class="btn" type="button" @click="cancel">{{ $t('common.close') }}</button>
      </template>
      <template v-else>
        <button class="btn" type="button" :disabled="saving" @click="cancel">{{ $t('common.cancel') }}</button>
        <button class="btn primary" type="button" :disabled="!ready" @click="submit">
          {{ saving ? $t('schedule.saving') : $t('schedule.parse.submit', { n: chosen.length }) }}
        </button>
      </template>
    </template>
  </Modal>
</template>

<style scoped>
.intro { margin: 0 0 14px; font-size: 13px; color: var(--text-2); line-height: 1.6; }
.reason { margin: 0 0 14px; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.label { margin-right: 8px; font-size: 11px; font-weight: 600; color: var(--muted); }
.small { font-size: 12px; }
.item { padding: 14px; margin-bottom: 12px; border: 1px solid var(--border-strong); border-radius: 10px; background: var(--surface-2); }
.item header { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.pick { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 500; cursor: pointer; }
.pick input { accent-color: var(--accent); width: 15px; height: 15px; margin: 0; }
.dup { padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--warn); color: #000; }
.no { margin-left: auto; font-size: 12px; }
.body { transition: opacity .15s; }
.item.off .body { opacity: .5; }
.err { margin: 10px 0 0; font-size: 12px; color: var(--danger); }

/* the passage an answer comes from; the edge has the colour of its mark in the text */
.evidence { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-width: 0; }
.item .evidence { margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--border-strong); }
.evidence blockquote {
  flex: 1 1 100%; margin: 0; padding: 4px 10px; border-left: 3px solid var(--accent); font-size: 12.5px; line-height: 1.7;
  color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere;
}
.evidence.skip blockquote { border-left-color: var(--warn); }
.why { flex: 1 1 100%; margin: 0; font-size: 12.5px; line-height: 1.7; overflow-wrap: anywhere; }
.link { padding: 0; border: 0; background: none; color: var(--accent); font: 12px var(--font); cursor: pointer; }
.link:hover { text-decoration: underline; }

.skipped { margin: 16px 0 12px; }
.skipped h3 { margin: 0 0 8px; font-size: 13px; }
.skipped ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.skipped li { padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2); }

.source { margin-top: 16px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2); }
.source summary { padding: 9px 12px; font-size: 13px; font-weight: 500; cursor: pointer; }
.count { margin-left: 8px; font-size: 11px; font-weight: 400; }
.legend { display: flex; gap: 10px; margin: 0; padding: 0 12px 8px; font-size: 11px; }
.subject { margin: 0; padding: 0 12px 8px; font-size: 12px; color: var(--text-2); overflow-wrap: anywhere; }
.text {
  max-height: 320px; overflow-y: auto; padding: 10px 12px; border-top: 1px solid var(--border); position: relative;
  font-size: 12.5px; line-height: 1.75; white-space: pre-wrap; overflow-wrap: anywhere;
}
mark { padding: 0 2px; border-radius: 3px; color: inherit; }
mark.hit { background: color-mix(in srgb, var(--accent) 30%, transparent); }
mark.skip { background: color-mix(in srgb, var(--warn) 28%, transparent); }
mark.both { background: color-mix(in srgb, var(--accent) 30%, transparent); box-shadow: inset 0 -2px 0 var(--warn); }
mark.flash { animation: flash 1.6s ease-out; }
@keyframes flash {
  0%, 50% { outline: 2px solid var(--text); outline-offset: 1px; }
  100% { outline: 2px solid transparent; outline-offset: 1px; }
}
</style>
