<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import CompanyLogo from '../components/CompanyLogo.vue'
import ComboInput from '../components/ComboInput.vue'
import DatePicker from '../components/DatePicker.vue'
import ImagesCard from '../components/ImagesCard.vue'
import MailCard from '../components/MailCard.vue'
import MessagesCard from '../components/MessagesCard.vue'
import MessageAnalysis from '../components/MessageAnalysis.vue'
import OfferQuestionsCard from '../components/OfferQuestionsCard.vue'
import OfferEsCard from '../components/OfferEsCard.vue'
import PasswordInput from '../components/PasswordInput.vue'
import { analyses, loadAnalysis } from '../analysis'
import AskAiCard from '../components/AskAiCard.vue'
import PostingsCard from '../components/PostingsCard.vue'
import ResearchCard from '../components/ResearchCard.vue'
import SchedulesCard from '../components/SchedulesCard.vue'
import SiteOfferActions from '../components/SiteOfferActions.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Stars from '../components/Stars.vue'
import SourceIcon from '../components/SourceIcon.vue'
import {
  ES_STATUS_MAP, EVENT_MAP, EVENT_TYPES, FINAL_STATUSES, INTERESTS, INTEREST_MAP, SCHEDULE_MAP, STATUS_FLOW, STATUS_MAP,
  SOURCES, WORK_STYLES, daysUntil, scheduleTime, eventTitle, nextStatus, swapStatus, formatDate, formatDateTime, formatSalary, localNow, workStyleLabel,
} from '../constants'

const props = defineProps({ id: { type: String, required: true }, tab: { type: String, default: '' } })
const router = useRouter()
const { t, te } = useI18n()

const offer = ref(null)
// 基本信息 is edited in place (pencil); the 进展记录 form saves the 下一步行动 (the backend logs it in the timeline)
const INFO_FIELDS = ['company', 'position', 'source', 'source_url', 'salary_min', 'salary_max', 'location', 'work_style', 'contact', 'received_at', 'deadline', 'tags']
const infoForm = ref(null)
const today = () => localNow().slice(0, 10)
const emptyNext = () => ({ next_action_type: '', next_action: '', next_action_at: today(), next_action_note: '' })
const nextForm = reactive(emptyNext())
// the record type is typed freely; suggest the built-in event types plus every type used before on this offer
const typeSuggestions = computed(() => [...new Set([
  ...EVENT_TYPES.filter((e) => !['status', 'next'].includes(e.key)).map((e) => e.label),
  t('offerDetail.typeEs'), t('offerDetail.typeAptitude'), t('offerDetail.typeBriefing'),
  ...offer.value.events.map((e) => e.title_params?.kind).filter(Boolean),
])])
const nextInput = ref(null)
const saving = ref(false)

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
watch(() => props.id, (id) => loadAnalysis(Number(id)), { immediate: true }) // the AI 分析 tab shows how much is still open
// AI 分析: to-dos not confirmed yet
const analysisPending = computed(() => analyses[Number(props.id)]?.actions.filter((x) => !x.confirmed_at).length ?? 0)

const tabs = computed(() => [
  { key: '', label: t('offerDetail.tabs.overview'), count: offer.value.events.length },
  { key: 'schedule', label: t('offerDetail.tabs.schedule'), count: upcomingCount.value },
  { key: 'research', label: t('offerDetail.tabs.research') },
  { key: 'es', label: t('offerDetail.tabs.es'), count: offer.value.entry_versions?.length ?? 0 },
  { key: 'analysis', label: t('offerDetail.tabs.analysis'), unread: analysisPending.value, unreadTip: t('offerDetail.analysisPendingTip') },
  { key: 'ask', label: t('offerDetail.tabs.ask') },
  { key: 'questions', label: t('offerDetail.tabs.questions'), count: offer.value.questions?.filter((q) => !q.asked).length ?? 0 },
  { key: 'messages', label: t('offerDetail.tabs.messages'), count: offer.value.messages?.length ?? 0,
    unread: offer.value.messages?.filter((m) => m.unread).length ?? 0, unreadTip: t('offerCards.messages.unreadTip') },
  { key: 'mail', label: t('offerDetail.tabs.mail'), count: offer.value.emails?.length ?? 0,
    unread: offer.value.emails?.filter((m) => m.unread).length ?? 0, unreadTip: t('mail.unreadTip') },
  { key: 'images', label: t('offerDetail.tabs.images'), count: offer.value.images?.length ?? 0 },
  { key: 'notes', label: t('offerDetail.tabs.notes'), dot: !!offer.value.notes },
])
// the tab counts schedules still ahead, so a finished one stops drawing attention
const upcomingSchedules = computed(() => {
  const today = localNow().slice(0, 10)
  return (offer.value.schedules ?? []).filter((s) => !s.done && s.start_at.slice(0, 10) >= today)
})
const upcomingCount = computed(() => upcomingSchedules.value.length)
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

// 会社マイページ card: edited in place (pencil) like 基本信息
const MYPAGE_FIELDS = ['mypage_url', 'mypage_account', 'mypage_password']
const mypageForm = ref(null)
const showPassword = ref(false) // the saved password shows as dots until asked for
watch(() => props.id, () => (showPassword.value = false))
function editMypage() {
  mypageForm.value = Object.fromEntries(MYPAGE_FIELDS.map((k) => [k, offer.value[k] ?? '']))
}
async function saveMypage() {
  const f = Object.fromEntries(MYPAGE_FIELDS.map((k) => [k, mypageForm.value[k].trim()]))
  if (await patch(f)) {
    mypageForm.value = null
    toast(t('offerForm.saved'))
  }
}
const tags = computed(() => (offer.value?.tags || '').split(/[,，、]/).map((s) => s.trim()).filter(Boolean))
// read the clock on every render: a record saved after the page has been open a while is not "upcoming"
const isFuture = (e) => e.happened_at.slice(0, 16) > localNow().slice(0, 16)

const info = computed(() => {
  const o = offer.value
  return [
    [t('offerDetail.info.source'), o.source || '—'],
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
  return n < 0 ? t('offerDetail.due.past', { n: -n }, -n) : n === 0 ? t('offerDetail.due.today') : t('offerDetail.due.left', { n }, n)
}

const next = computed(() => nextStatus(offer.value.status))
const swap = computed(() => swapStatus(offer.value.status))
const open = computed(() => !FINAL_STATUSES.includes(offer.value.status))
// stepper shows the main flow; an accepted / declined / rejected / closed offer additionally shows where it ended
const steps = computed(() => {
  const cur = offer.value.status
  const flow = STATUS_FLOW.includes(cur) ? STATUS_FLOW : [...STATUS_FLOW, cur]
  const at = flow.indexOf(cur)
  return flow.map((k, i) => ({ ...STATUS_MAP[k], done: i < at, on: i === at }))
})

async function setStatus(status) {
  const label = STATUS_MAP[status].label
  // 选考中 <-> 暂挂 can be undone, so it needs no "cannot go back" confirmation
  if (swapStatus(offer.value.status) !== status && !(await confirmDialog(t('offerDetail.confirmAdvance', { status: label }), { title: t('offerDetail.advanceTitle'), okText: t('offerDetail.advance') }))) return
  try {
    offer.value = await api.updateOffer(offer.value.id, { status })
    toast(t('offerDetail.statusUpdated', { status: STATUS_MAP[status].label }))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function patch(changes) {
  saving.value = true
  try {
    offer.value = await api.updateOffer(offer.value.id, changes)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  } finally {
    saving.value = false
  }
}

function editInfo() {
  infoForm.value = Object.fromEntries(INFO_FIELDS.map((k) => [k, offer.value[k] ?? '']))
}

async function saveInfo() {
  const f = { ...infoForm.value }
  if (!f.company.trim()) return toast(t('offerForm.needCompany'), 'err')
  for (const k of ['salary_min', 'salary_max']) f[k] = f[k] === '' || f[k] == null ? null : Number(f[k])
  for (const k of ['received_at', 'deadline']) f[k] = f[k] || null
  if (await patch(f)) {
    infoForm.value = null
    toast(t('offerForm.saved'))
  }
}

/** ✎ / + on the 下一步行动 card: load the current one into the 进展记录 form. */
function editNext() {
  const o = offer.value
  Object.assign(nextForm, {
    next_action_type: o.next_action_type ?? '', next_action: o.next_action,
    next_action_at: o.next_action_at ?? today(), next_action_note: o.next_action_note ?? '',
  })
  nextInput.value?.focus()
}

async function saveNext() {
  const text = nextForm.next_action.trim()
  if (!text) return toast(t('offerDetail.nextRequired'), 'err')
  const changes = {
    next_action_type: nextForm.next_action_type.trim(), next_action: text,
    next_action_at: nextForm.next_action_at || null, next_action_note: nextForm.next_action_note.trim(),
  }
  if (await patch(changes)) {
    Object.assign(nextForm, emptyNext())
    toast(t('offerDetail.nextSaved'))
  }
}

async function finishNext() {
  if (await patch({ next_action: '', next_action_at: null, next_action_note: '', next_action_type: '' })) toast(t('offerDetail.nextDoneToast'))
}

async function setInterest(interest) {
  try {
    offer.value = await api.updateOffer(offer.value.id, { interest })
    toast(t('offerDetail.interestSaved'))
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

async function removeEvent(e) {
  if (!(await confirmDialog(t('offerDetail.deleteRecordConfirm'), { title: t('offerDetail.deleteRecordTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteEvent(e.id)
    offer.value.events = offer.value.events.filter((x) => x.id !== e.id)
  } catch (err) {
    toast(err.message, 'err')
  }
}

</script>

<template>
  <div v-if="offer" class="page">
    <RouterLink to="/offers" class="back">{{ $t('offerDetail.backToList') }}</RouterLink>

    <div class="page-head">
      <div class="head-main">
        <CompanyLogo :offer="offer" :size="56" />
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
      </div>
      <div class="actions">
        <RouterLink :to="`/questions?offer=${offer.id}`" class="btn">
          {{ $t('offerDetail.prepareQuestions') }}<span v-if="offer.question_count" class="num q-cnt">{{ offer.question_count }}</span>
        </RouterLink>
        <select
          class="select interest-select" :class="{ on: offer.interest }" :style="{ '--c': INTEREST_MAP[offer.interest]?.color }"
          :value="offer.interest" @change="setInterest($event.target.value)"
        >
          <option value="">{{ $t('offerDetail.interestUnset') }}</option>
          <option v-for="s in INTERESTS" :key="s.key" :value="s.key">{{ s.label }}</option>
        </select>
        <template v-if="open">
          <button class="btn" @click="setStatus('declined')">{{ $t('offerDetail.decline') }}</button>
          <button class="btn" @click="setStatus('rejected')">{{ $t('offerDetail.reject') }}</button>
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
      <div v-if="next || swap" class="step-actions">
        <button v-if="swap" class="btn" @click="setStatus(swap)">{{ $t('offerDetail.swapStep', { status: STATUS_MAP[swap].label }) }}</button>
        <button v-if="next" class="btn primary" @click="setStatus(next)">{{ $t('offerDetail.nextStep', { status: STATUS_MAP[next].label }) }}</button>
      </div>
    </div>

    <SiteOfferActions v-model:offer="offer" />

    <nav class="tabs">
      <RouterLink
        v-for="t in tabs" :key="t.key" :to="tabTo(t.key)" replace class="tab" :class="{ on: (tab || '') === t.key }"
      >
        {{ t.label }}
        <span v-if="t.count" class="num cnt">{{ t.count }}</span>
        <span v-else-if="t.dot" class="tdot" />
        <span v-if="t.unread" class="num cnt hot" :title="t.unreadTip">{{ t.unread }}</span>
      </RouterLink>
    </nav>

    <SchedulesCard v-if="tab === 'schedule'" :offer="offer" />

    <ResearchCard v-else-if="tab === 'research'" :offer="offer" />

    <OfferEsCard v-else-if="tab === 'es'" v-model:offer="offer" />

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

    <ImagesCard v-else-if="tab === 'images'" v-model:offer="offer" />

    <MailCard v-else-if="tab === 'mail'" v-model:offer="offer" />

    <MessageAnalysis v-else-if="tab === 'analysis'" tab="analysis" :offer="offer" @update:offer="(o) => (offer = o)" />

    <AskAiCard v-else-if="tab === 'ask'" v-model:offer="offer" />

    <OfferQuestionsCard v-else-if="tab === 'questions'" v-model:offer="offer" />

    <template v-else-if="tab === 'messages'">
      <MessagesCard v-if="offer.messages?.length" v-model:offer="offer" />
      <div v-else class="card"><div class="empty">{{ $t('offerDetail.noMessages') }}</div></div>
    </template>

    <div v-else class="layout">
      <div class="left">
        <div class="card">
          <div class="card-head">
            <h2>{{ $t('offerDetail.basics') }}</h2>
            <div class="head-tools">
              <Stars :model-value="offer.rating" editable @update:model-value="setRating" />
              <button v-if="!infoForm" class="btn ghost sm pen" :title="$t('offerDetail.editInfo')" @click="editInfo">✎</button>
            </div>
          </div>
          <form v-if="infoForm" class="card-body info-form" @submit.prevent="saveInfo">
            <label class="field span2"><span>{{ $t('offerForm.label.company') }}<em>*</em></span>
              <input v-model="infoForm.company" class="input" autofocus />
            </label>
            <label class="field span2"><span>{{ $t('offerForm.label.position') }}</span>
              <input v-model="infoForm.position" class="input" :placeholder="$t('offerForm.placeholder.position')" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.source') }}</span>
              <input v-model="infoForm.source" class="input" list="detail-source-list" />
              <datalist id="detail-source-list"><option v-for="s in SOURCES" :key="s" :value="s" /></datalist>
            </label>
            <label class="field"><span>{{ $t('offerForm.label.sourceUrl') }}</span>
              <input v-model="infoForm.source_url" class="input" placeholder="https://" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.salaryMin') }}</span>
              <input v-model="infoForm.salary_min" class="input" type="number" min="0" step="1000" :placeholder="$t('offerForm.placeholder.salary')" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.salaryMax') }}</span>
              <input v-model="infoForm.salary_max" class="input" type="number" min="0" step="1000" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.location') }}</span>
              <input v-model="infoForm.location" class="input" :placeholder="$t('offerForm.placeholder.location')" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.workStyle') }}</span>
              <select v-model="infoForm.work_style" class="select">
                <option value="">{{ $t('offerForm.undecided') }}</option>
                <option v-for="w in WORK_STYLES" :key="w" :value="w">{{ workStyleLabel(w) }}</option>
              </select>
            </label>
            <label class="field"><span>{{ $t('offerForm.label.received') }}</span>
              <DatePicker v-model="infoForm.received_at" />
            </label>
            <label class="field"><span>{{ $t('offerForm.label.deadline') }}</span>
              <DatePicker v-model="infoForm.deadline" />
            </label>
            <label class="field span2"><span>{{ $t('offerForm.label.contact') }}</span>
              <input v-model="infoForm.contact" class="input" :placeholder="$t('offerForm.placeholder.contact')" />
            </label>
            <label class="field span2"><span>{{ $t('offerForm.label.tags') }}</span>
              <input v-model="infoForm.tags" class="input" :placeholder="$t('offerForm.placeholder.tags')" />
            </label>
            <div class="form-actions span2">
              <button class="btn" type="button" @click="infoForm = null">{{ $t('common.cancel') }}</button>
              <button class="btn primary" :disabled="saving">{{ $t('common.save') }}</button>
            </div>
          </form>
          <template v-else>
            <dl class="card-body info">
              <div v-for="[k, v] in info" :key="k"><dt>{{ k }}</dt><dd class="num">{{ v }}</dd></div>
            </dl>
            <div v-if="tags.length" class="card-body tags">
              <span v-for="tg in tags" :key="tg" class="tag">{{ tg }}</span>
            </div>
          </template>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ $t('offerDetail.mypage.title') }}</h2>
            <button v-if="!mypageForm" class="btn ghost sm pen" :title="$t('offerDetail.editInfo')" @click="editMypage">✎</button>
          </div>
          <form v-if="mypageForm" class="card-body mypage-form" @submit.prevent="saveMypage">
            <label class="field span2"><span>{{ $t('offerDetail.mypage.url') }}</span>
              <input v-model="mypageForm.mypage_url" class="input" type="url" placeholder="https://" autofocus />
            </label>
            <label class="field"><span>{{ $t('offerDetail.mypage.account') }}</span>
              <input v-model="mypageForm.mypage_account" class="input" autocomplete="off" />
            </label>
            <label class="field"><span>{{ $t('offerDetail.mypage.password') }}</span>
              <PasswordInput v-model="mypageForm.mypage_password" class="pw-block" />
            </label>
            <div class="form-actions span2">
              <button class="btn" type="button" @click="mypageForm = null">{{ $t('common.cancel') }}</button>
              <button class="btn primary" :disabled="saving">{{ $t('common.save') }}</button>
            </div>
          </form>
          <dl v-else class="card-body info mypage">
            <div class="span2"><dt>{{ $t('offerDetail.mypage.url') }}</dt>
              <dd><a v-if="offer.mypage_url" :href="offer.mypage_url" target="_blank" rel="noopener" class="mp-link">{{ offer.mypage_url }} ↗</a><template v-else>—</template></dd>
            </div>
            <div><dt>{{ $t('offerDetail.mypage.account') }}</dt><dd class="num">{{ offer.mypage_account || '—' }}</dd></div>
            <div><dt>{{ $t('offerDetail.mypage.password') }}</dt>
              <dd class="num">
                <template v-if="offer.mypage_password">
                  {{ showPassword ? offer.mypage_password : '••••••••' }}
                  <button type="button" class="btn ghost sm pw-toggle" @click="showPassword = !showPassword">{{ showPassword ? $t('settings.hidePassword') : $t('settings.showPassword') }}</button>
                </template>
                <template v-else>—</template>
              </dd>
            </div>
          </dl>
        </div>

        <div class="card next" :class="{ unset: !offer.next_action }">
          <div class="card-body">
            <div class="next-head">
              <div class="label">{{ $t('offerDetail.nextAction') }}</div>
              <template v-if="offer.next_action">
                <button class="btn ghost sm" :title="$t('offerDetail.editInfo')" @click="editNext">✎</button>
                <button class="btn ghost sm" :disabled="saving" @click="finishNext">✓ {{ $t('offerDetail.nextDone') }}</button>
              </template>
            </div>
            <template v-if="offer.next_action">
              <div class="next-text">
                <span v-if="offer.next_action_type" class="tag">{{ offer.next_action_type }}</span>
                {{ offer.next_action }}
                <span v-if="offer.next_action_at" class="num muted">· {{ formatDate(offer.next_action_at) }}</span>
              </div>
              <div v-if="offer.next_action_note" class="next-note">{{ offer.next_action_note }}</div>
            </template>
            <div v-else class="next-empty">
              <span class="muted">{{ $t('offerDetail.nextUnset') }}</span>
              <button class="btn sm" @click="editNext">+ {{ $t('offerDetail.nextAdd') }}</button>
            </div>
          </div>
        </div>

        <RouterLink v-if="upcomingSchedules.length" :to="tabTo('schedule')" replace class="card sched">
          <div class="card-body">
            <div class="label">{{ $t('offerDetail.nextSchedule') }}</div>
            <div v-for="s in upcomingSchedules.slice(0, 3)" :key="s.id" class="sched-row" :style="{ '--c': SCHEDULE_MAP[s.type].color }">
              <span class="num">{{ formatDate(s.start_at) }} {{ scheduleTime(s) }}</span>
              <span class="badge">{{ SCHEDULE_MAP[s.type].label }}</span>
              <span class="sched-t">{{ s.title }}</span>
            </div>
          </div>
        </RouterLink>

        <PostingsCard v-if="offer.postings?.length" :postings="offer.postings" />

        <div v-if="offer.entry_versions?.length" class="card">
          <div class="card-head"><h2>{{ $t('offerDetail.entrySheets') }}</h2><span class="muted num">{{ offer.entry_versions.length }}</span></div>
          <ul class="card-body es-list">
            <li v-for="v in offer.entry_versions" :key="v.id">
              <RouterLink :to="tabTo('es')" replace class="es-link">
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
        <form class="card-body evform" @submit.prevent="saveNext">
          <div class="row">
            <label class="field"><span>{{ $t('offerDetail.nextType') }}</span>
              <ComboInput v-model="nextForm.next_action_type" :options="typeSuggestions" />
            </label>
            <label class="field"><span>{{ $t('offerDetail.nextTodo') }}</span>
              <input ref="nextInput" v-model="nextForm.next_action" class="input" />
            </label>
            <label class="field"><span>{{ $t('offerDetail.nextDate') }}</span>
              <DatePicker v-model="nextForm.next_action_at" />
            </label>
            <button class="btn primary" :disabled="saving">{{ $t('common.save') }}</button>
          </div>
          <label class="field"><span>{{ $t('offerDetail.nextNote') }}</span>
            <textarea v-model="nextForm.next_action_note" class="textarea" rows="2" />
          </label>
        </form>

        <ol class="timeline">
          <li v-for="e in offer.events" :key="e.id" :class="[e.type, { future: isFuture(e) }]">
            <span class="dot" />
            <div class="ehead">
              <span class="etype">{{ e.title_params?.kind || (EVENT_MAP[e.type]?.label ?? e.type) }}</span>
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
.head-main { display: flex; align-items: center; gap: 16px; min-width: 0; }
.t1 { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.title p { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: var(--text-2); font-size: 14px; }
.co-link { color: inherit; }
.co-link:hover { color: var(--accent); text-decoration: underline; }
.actions { display: flex; gap: 8px; }
.q-cnt { margin-left: 6px; font-size: 11px; padding: 0 6px; border-radius: 999px; background: var(--surface-3); color: var(--text-2); }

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
.mypage .span2, .mypage-form .span2 { grid-column: span 2; }
.mypage-form { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 14px; }
.mp-link { color: var(--accent); overflow-wrap: anywhere; }
.mp-link:hover { text-decoration: underline; }
.pw-toggle { height: 22px; padding: 0 6px; margin-left: 6px; font-size: 12px; }

/* .card.next, not .next: timeline entries of type "next" are <li class="next"> too */
.card.next { border-left: 3px solid var(--accent); }
.card.next.unset { border-left-color: var(--border-strong); }
.next .label { font-size: 12px; color: var(--muted); margin-right: auto; }
.next-head { display: flex; align-items: center; gap: 4px; min-height: 24px; margin-bottom: 4px; }
.next-form { display: grid; grid-template-columns: 1fr 150px auto auto; gap: 8px; }
.next-empty { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.head-tools { display: flex; align-items: center; gap: 8px; }
.pen { height: 26px; padding: 0 8px; }
.info-form { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 14px; }
.info-form .span2 { grid-column: span 2; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; }
.next-text { font-size: 15px; font-weight: 500; }
.sched { display: block; border-left: 3px solid var(--warn); }
.sched:hover { border-color: var(--border-strong); border-left-color: var(--warn); }
.sched .label { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.sched-row { display: flex; align-items: center; gap: 10px; padding: 2px 0; font-size: 13px; min-width: 0; }
.sched-t { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.small { font-size: 12px; }

.tabs { display: flex; gap: 2px; margin-bottom: 14px; border-bottom: 1px solid var(--border); overflow-x: auto; }
.tab {
  display: inline-flex; align-items: center; gap: 6px; height: 38px; padding: 0 16px; margin-bottom: -1px;
  color: var(--muted); font-size: 14px; font-weight: 500; white-space: nowrap; border-bottom: 2px solid transparent;
}
.tab:hover { color: var(--text); }
.tab.on { color: var(--text); border-bottom-color: var(--accent); }
.cnt { font-size: 11px; padding: 0 6px; border-radius: 999px; background: var(--surface-3); color: var(--text-2); }
.cnt.hot { background: var(--accent); color: #fff; }
.tdot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }

.notes-form { display: flex; flex-direction: column; gap: 10px; }
.notes-input { min-height: calc(100vh - 420px); font-size: 14px; line-height: 1.8; }
.notes-actions { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
.notes-actions .muted { margin-right: auto; }

.evform { display: flex; flex-direction: column; gap: 8px; border-bottom: 1px solid var(--border); }
.evform .row { display: grid; grid-template-columns: 120px 1fr 150px auto; gap: 8px; align-items: end; }
.next-note { margin-top: 4px; color: var(--text-2); font-size: 13px; white-space: pre-wrap; }
.evform .btn { align-self: flex-start; }
.hint { margin: 0; font-size: 12px; }

.timeline { list-style: none; margin: 0; padding: 16px 16px 8px 34px; position: relative; }
.timeline::before { content: ''; position: absolute; left: 21px; top: 22px; bottom: 22px; width: 1px; background: var(--border-strong); }
.timeline li { position: relative; padding-bottom: 18px; }
.dot { position: absolute; left: -18px; top: 6px; width: 9px; height: 9px; border-radius: 50%; background: var(--muted); box-shadow: 0 0 0 3px var(--surface); }
li.interview .dot, li.casual .dot, li.test .dot { background: var(--accent); }
li.offer .dot { background: var(--ok); }
li.next .dot { background: var(--accent); }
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
/* PasswordInput grows along a row (flex-basis 180px); in this column-direction .field that basis would become its height */
.pw-block { flex: none; }

@media (max-width: 980px) {
  .layout { grid-template-columns: 1fr; }
}
</style>
