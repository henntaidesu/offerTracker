<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import MailCompose from '../components/MailCompose.vue'
import MailOutboxList from '../components/MailOutboxList.vue'
import MailRow from '../components/MailRow.vue'
import Modal from '../components/Modal.vue'

const route = useRoute()
const router = useRouter()
const { t, te } = useI18n()

const PAGE = 50
const VIEWS = ['unassigned', 'assigned', 'ignored', 'excluded', 'all', 'sent', 'drafts', 'scheduled']
const COMPANY_VIEWS = ['assigned', 'all', 'sent'] // the tabs that can be narrowed to one company
const OUTBOX_VIEWS = ['drafts', 'scheduled'] // the tabs that list mails being written / waiting to go out (the outbox)

// ?view= picks the tab, ?offer= narrows the assigned ones to one company
const view = computed(() => (VIEWS.includes(route.query.view) ? route.query.view : 'unassigned'))
const offerFilter = computed(() => (route.query.offer ? Number(route.query.offer) : null))
const setQuery = (patch) => router.replace({ query: { ...route.query, ...patch } })
const setView = (v) => setQuery({ view: v === 'unassigned' ? undefined : v, offer: COMPANY_VIEWS.includes(v) ? route.query.offer : undefined })
const setOffer = (id) => setQuery({ offer: id || undefined, ...(id && view.value !== 'sent' && { view: 'assigned' }) })

const items = ref(null) // null until the first load
const total = ref(0)
const counts = ref({ all: 0, unassigned: 0, assigned: 0, ignored: 0, excluded: 0, sent: 0, drafts: 0, scheduled: 0, unread: {} }) // unread: the same per tab
const outboxItems = ref([]) // the rows of 草稿 / 定时
const offers = ref([])
const search = ref('')
const configured = ref(true)
const myAddr = ref('') // the Gmail address mail is sent from
const signature = ref('') // 签名 (settings), put under the text of a new mail
const gmailSync = ref(true) // 与 Gmail 同步 on (and Gmail set up): 删除 moves the mail to the Gmail trash too

const params = () => ({ view: view.value, offer_id: offerFilter.value, q: search.value.trim() })

let seq = 0 // a slow answer must not overwrite a newer one
async function load(limit = PAGE) {
  const mine = ++seq
  try {
    if (OUTBOX_VIEWS.includes(view.value)) {
      // the counts come with any list of mails: one row is enough
      const [rows, res] = await Promise.all([api.listMailOutbox(view.value), api.listMail({ view: 'all', limit: 1 })])
      if (mine !== seq) return
      Object.assign(counts.value, res.counts)
      outboxItems.value = rows
      items.value = []
      total.value = rows.length
      return
    }
    const res = await api.listMail({ ...params(), limit })
    if (mine !== seq) return
    Object.assign(counts.value, res.counts)
    items.value = res.items
    total.value = res.total
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function loadMore() {
  const mine = ++seq
  try {
    const res = await api.listMail({ ...params(), limit: PAGE, offset: items.value.length })
    if (mine !== seq) return
    items.value = [...items.value, ...res.items]
    total.value = res.total
  } catch (e) {
    toast(e.message, 'err')
  }
}

// keeps as many rows as are on screen, so assigning a mail does not throw the page back to the first 50
const reload = () => load(Math.max(PAGE, items.value?.length ?? 0))

let searchTimer
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => load(), 300)
})
watch([view, offerFilter], () => load())

onMounted(async () => {
  load()
  try {
    const [os, settings, ex] = await Promise.all([api.listOffers(), api.getSettings(), api.listExcluded()])
    offers.value = os.sort((a, b) => a.company.localeCompare(b.company))
    excluded.value = ex
    const login = settings.logins?.gmail
    configured.value = !!(login?.email && login.has_password)
    myAddr.value = login?.email ?? ''
    gmailSync.value = !!settings.gmail_sync && configured.value
    signature.value = settings.mail_signature ?? ''
    followFetch(await api.mailFetchStatus())
  } catch (e) {
    toast(e.message, 'err')
  }
})
onUnmounted(() => {
  clearTimeout(searchTimer)
  clearTimeout(poller)
  clearTimeout(outboxTimer)
})

// while mails wait to go out (撤销发送 wait, 定时), the counts and lists follow them: a sent one moves to 已发送
let outboxTimer
watch(counts, () => {
  clearTimeout(outboxTimer)
  if (counts.value.scheduled) outboxTimer = setTimeout(reload, 5000)
}, { deep: true })

// ---- read / unread / archive / delete: they reach Gmail too (gmail_sync.py) ----

async function markRead(mail) {
  if (!mail.unread) return
  mail.unread = false
  try {
    Object.assign(counts.value, (await api.updateMail(mail.id, { read: true })).counts)
  } catch (e) {
    mail.unread = true
    toast(e.message, 'err')
  }
}

async function setUnread(mail) {
  try {
    Object.assign(counts.value, (await api.updateMail(mail.id, { read: false })).counts)
    mail.unread = true
    toast(t('mail.row.markedUnread'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function archive(mail, flag) {
  try {
    Object.assign(counts.value, (await api.updateMail(mail.id, { archived: flag })).counts)
    toast(flag ? t('mail.row.archived') : t('mail.row.unarchived'))
  } catch (e) {
    toast(e.message, 'err')
  }
  reload()
}

// with 与 Gmail 同步 off, 删除 removes the mail only here: the dialog and the toast say which it is
async function remove(mail) {
  const local = !gmailSync.value
  const ok = await confirmDialog(t(local ? 'mail.row.deleteConfirmLocal' : 'mail.row.deleteConfirm'), { title: t('mail.row.deleteTitle'), okText: t('common.delete'), danger: true })
  if (!ok) return
  try {
    Object.assign(counts.value, (await api.deleteMail(mail.id)).counts)
    toast(t(local ? 'mail.row.deletedLocal' : 'mail.row.deleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
  reload()
}

// 全部标为已读: the unread mails of the tab as listed (company and search included), asked first
async function readAll() {
  const q = search.value.trim()
  const company = offerFilter.value ? offers.value.find((o) => o.id === offerFilter.value)?.company : ''
  const tab = company ? `${t(`mail.tabs.${view.value}`)} · ${company}` : t(`mail.tabs.${view.value}`)
  const message = q ? t('mail.readAllConfirmSearch', { q, tab }) : t('mail.readAllConfirm', { tab })
  if (!(await confirmDialog(message, { title: t('mail.readAll'), okText: t('mail.readAll') }))) return
  try {
    const res = await api.readMail({ view: view.value, offer_id: offerFilter.value, q })
    Object.assign(counts.value, res.counts)
    items.value?.forEach((m) => (m.unread = false)) // the list shown is the one marked (search included)
    toast(t('mail.readAllDone', { n: res.marked }, res.marked))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// ---- writing: a new mail, or a reply / reply to all / forward of an opened one ----

const composing = ref(null) // {mode, mail, saved} while the dialog is open; mail = null for a new one, saved = a draft

function compose(mode = 'new', mail = null, saved = null) {
  if (!configured.value) return toast(t('backend.errors.mail_not_configured'), 'err')
  composing.value = { mode, mail, saved }
}

// 撤销发送 puts the mail back among the drafts: it opens again, as Gmail does
const reopen = (draft) => {
  reload()
  compose('new', null, draft)
}

// ---- assigning ----

async function assign(mail, offerId) {
  try {
    const res = await api.updateMail(mail.id, { offer_id: offerId })
    if (offerId == null) toast(t('mail.unassigned'))
    else {
      const company = offers.value.find((o) => o.id === offerId)?.company ?? ''
      toast(res.matched ? t('mail.assignedMore', { company, n: res.matched }) : t('mail.assigned', { company }))
    }
  } catch (e) {
    toast(e.message, 'err')
  }
  reload() // also puts a <select> back to the saved company when the save failed
}

async function ignore(mail, flag) {
  try {
    await api.updateMail(mail.id, { ignored: flag })
    toast(flag ? t('mail.ignored') : t('mail.restored'))
  } catch (e) {
    toast(e.message, 'err')
  }
  reload()
}

// ---- excluding senders: their mails are deleted here (not those in a company) and no longer read ----

const excluded = ref({ items: [], generic_domains: [] }) // generic_domains: public providers, excluded by address only
const excludeTarget = ref(null) // the mail whose sender is being excluded (dialog open)
const excludeScope = ref('address')
const excluding = ref(false)
const showExcluded = ref(false) // the list dialog
const excludeInput = ref('')

const targetDomain = computed(() => excludeTarget.value?.sender_addr.split('@')[1] ?? '')
const canExcludeDomain = computed(() => !!targetDomain.value && !excluded.value.generic_domains.includes(targetDomain.value))

function openExclude(mail) {
  excludeTarget.value = mail
  excludeScope.value = 'address'
}

// returns true when the sender was added
async function addExcluded(pattern) {
  excluding.value = true
  try {
    const res = await api.addExcluded(pattern)
    excluded.value = { items: res.items, generic_domains: res.generic_domains }
    Object.assign(counts.value, res.counts)
    toast(res.moved ? t('mail.exclude.done', { pattern: res.pattern, n: res.moved }, res.moved) : t('mail.exclude.doneNone', { pattern: res.pattern }))
    await reload()
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  } finally {
    excluding.value = false
  }
}

async function confirmExclude() {
  const mail = excludeTarget.value
  if (await addExcluded(excludeScope.value === 'domain' ? `@${targetDomain.value}` : mail.sender_addr)) excludeTarget.value = null
}

async function submitExclude() {
  if (await addExcluded(excludeInput.value.trim())) excludeInput.value = ''
}

// takes a sender off the list: its mails come back out of 已剔除
async function removeExcluded(pattern) {
  try {
    const res = await api.removeExcluded(pattern)
    excluded.value = { items: res.items, generic_domains: res.generic_domains }
    Object.assign(counts.value, res.counts)
    toast(t('mail.excluded.removed', { pattern, n: res.restored }, res.restored))
    await reload()
  } catch (e) {
    toast(e.message, 'err')
  }
}

// the 取消剔除 button of a mail in 已剔除: every entry that covers its sender goes
async function unexclude(mail) {
  try {
    const res = await api.unexcludeMail(mail.id)
    excluded.value = { items: res.items, generic_domains: res.generic_domains }
    Object.assign(counts.value, res.counts)
    toast(t('mail.excluded.removed', { pattern: res.patterns.join(', ') || mail.sender_addr, n: res.restored }, res.restored))
  } catch (e) {
    toast(e.message, 'err')
  }
  reload()
}

// ---- fetching from Gmail (a background run on the server, polled like the site syncs) ----

const job = ref(null)
const running = computed(() => job.value?.state === 'running')
const jobText = computed(() => {
  const j = job.value
  if (!j?.code) return ''
  const key = `backend.${j.code}` // mail.* for progress, errors.* for a failed login
  return te(key) ? t(key, j.params ?? {}) : j.code
})
let poller
let watching = false // true while this page started / joined a run, so its end is announced once

function followFetch(status) {
  job.value = status
  clearTimeout(poller)
  if (status.state === 'running') {
    watching = true
    poller = setTimeout(async () => {
      try {
        followFetch(await api.mailFetchStatus())
      } catch (e) {
        watching = false
        toast(e.message, 'err')
      }
    }, 1000)
  } else if (watching) {
    watching = false
    toast(jobText.value, status.state === 'error' ? 'err' : undefined)
    load()
  }
}

// mode 'first' reads the whole inbox, 'new' only what arrived since the last fetch
async function startFetch(mode) {
  try {
    followFetch(await api.mailFetchStart(mode))
  } catch (e) {
    // already running (another tab): follow that run instead of failing
    const status = await api.mailFetchStatus().catch(() => null)
    if (status?.state === 'running') return followFetch(status)
    toast(e.message, 'err')
  }
}

async function cancelFetch() {
  try {
    followFetch(await api.mailFetchCancel())
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="page">
    <div v-if="!configured" class="card notice">
      <div class="card-body notice-body">
        <span>{{ $t('mail.notConfigured') }}</span>
        <RouterLink to="/settings" class="btn">{{ $t('mail.goSettings') }}</RouterLink>
      </div>
    </div>

    <div v-if="running" class="card job">
      <div class="card-body job-body"><span class="spinner" />{{ jobText }}</div>
    </div>

    <div class="toolbar">
      <button class="btn primary compose" :title="configured ? '' : $t('mail.notConfigured')" @click="compose()">✎ {{ $t('mail.compose.button') }}</button>
      <div class="seg">
        <button v-for="v in VIEWS" :key="v" :class="{ on: view === v }" @click="setView(v)">
          {{ $t('mail.tabs.' + v) }} <span class="num cnt">{{ counts[v] }}</span>
          <span v-if="counts.unread?.[v]" class="num new" :title="$t('mail.unreadTip')">{{ counts.unread[v] }}</span>
        </button>
      </div>
      <select v-if="COMPANY_VIEWS.includes(view)" class="select co" :value="offerFilter ?? ''" @change="setOffer($event.target.value)">
        <option value="">{{ $t('mail.allCompanies') }}</option>
        <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.company }}{{ o.position ? ` · ${o.position}` : '' }}</option>
      </select>
      <input v-if="!OUTBOX_VIEWS.includes(view)" v-model="search" class="input search" :placeholder="$t('mail.search')" />
      <button v-if="counts.unread?.[view]" class="btn ghost sm" @click="readAll">{{ $t('mail.readAll') }}</button>
      <button class="btn ghost sm" @click="showExcluded = true">{{ $t('mail.excluded.button', { n: excluded.items.length }) }}</button>
      <span class="muted small count">{{ $t('mail.count', { n: total }, total) }}</span>
      <div class="head-actions">
        <template v-if="job">
          <button v-if="running" class="btn danger" @click="cancelFetch">{{ $t('mail.stop') }}</button>
          <!-- before the first fetch there is only that button; after it, only new mail is fetched -->
          <button v-if="job.first_done" class="btn primary" :disabled="running || !configured" :title="$t('mail.fetchNewHint')" @click="startFetch('new')">
            {{ running ? $t('mail.fetching') : $t('mail.fetchNew') }}
          </button>
          <button v-else class="btn primary" :disabled="running || !configured" :title="$t('mail.fetchFirstHint')" @click="startFetch('first')">
            {{ running ? $t('mail.fetching') : $t('mail.fetchFirst') }}
          </button>
        </template>
      </div>
    </div>

    <MailCompose
      v-if="composing" :key="composing.saved?.id ?? composing.mail?.id ?? 'new'" :mode="composing.mode" :source="composing.mail"
      :saved="composing.saved" :from="myAddr" :offers="offers" :signature="signature"
      @sent="reload" @changed="reload" @reopen="reopen" @close="composing = null"
    />

    <Modal v-if="excludeTarget":title="$t('mail.exclude.title')" width="520px" @close="excludeTarget = null">
      <p class="muted small hint">{{ $t('mail.exclude.hint') }}</p>
      <div class="scopes">
        <label class="opt" :class="{ on: excludeScope === 'address' }">
          <input v-model="excludeScope" type="radio" value="address" />
          <span>{{ $t('mail.exclude.address', { addr: excludeTarget.sender_addr }) }}</span>
        </label>
        <label v-if="canExcludeDomain" class="opt" :class="{ on: excludeScope === 'domain' }">
          <input v-model="excludeScope" type="radio" value="domain" />
          <span>{{ $t('mail.exclude.domain', { pattern: `@${targetDomain}` }) }}</span>
        </label>
      </div>
      <template #footer>
        <button class="btn" @click="excludeTarget = null">{{ $t('common.cancel') }}</button>
        <button class="btn danger" :disabled="excluding" @click="confirmExclude">{{ $t('mail.exclude.confirm') }}</button>
      </template>
    </Modal>

    <Modal v-if="showExcluded" :title="$t('mail.excluded.title')" width="560px" @close="showExcluded = false">
      <p class="muted small hint">{{ $t('mail.excluded.hint') }}</p>
      <form class="add-row" @submit.prevent="submitExclude">
        <input v-model="excludeInput" class="input" autocomplete="off" :placeholder="$t('mail.excluded.placeholder')" />
        <button class="btn primary" :disabled="excluding || !excludeInput.trim()">{{ $t('mail.excluded.add') }}</button>
      </form>
      <ul v-if="excluded.items.length" class="ex-list">
        <li v-for="i in excluded.items" :key="i.pattern">
          <span class="pat">{{ i.pattern }}</span>
          <span class="tag">{{ i.pattern.startsWith('@') ? $t('mail.excluded.domain') : $t('mail.excluded.address') }}</span>
          <button class="btn ghost sm" @click="removeExcluded(i.pattern)">{{ $t('mail.excluded.remove') }}</button>
        </li>
      </ul>
      <div v-else class="empty">{{ $t('mail.excluded.empty') }}</div>
    </Modal>

    <div v-if="!items" class="empty">{{ $t('common.loading') }}</div>
    <div v-else-if="OUTBOX_VIEWS.includes(view)" class="card">
      <MailOutboxList v-if="outboxItems.length" :items="outboxItems" @edit="compose('new', null, $event)" @changed="reload" />
      <div v-else class="empty">{{ $t(`mail.outbox.empty.${view}`) }}</div>
    </div>
    <div v-else-if="!items.length" class="card">
      <div class="empty">
        {{ view === 'sent' && !search.trim() && !offerFilter ? $t('mail.emptySent')
          : counts.all + counts.excluded === 0 ? $t('mail.empty') : view === 'unassigned' && !search.trim() ? $t('mail.emptyUnassigned') : $t('mail.noMatch') }}
        <div v-if="view === 'sent' && !search.trim() && !offerFilter" class="empty-act">
          <button class="btn primary sm" @click="compose()">✎ {{ $t('mail.compose.button') }}</button>
        </div>
      </div>
    </div>
    <div v-else class="card">
      <ul class="card-body list">
        <MailRow
          v-for="m in items" :key="m.id" :mail="m" :offers="offers"
          @assign="assign(m, $event)" @ignore="ignore(m, $event)" @exclude="openExclude" @unexclude="unexclude(m)" @read="markRead(m)"
          @compose="compose($event.mode, $event.mail)" @unread="setUnread(m)" @archive="archive(m, $event)" @delete="remove(m)"
        />
      </ul>
      <div v-if="items.length < total" class="card-body more">
        <button class="btn ghost sm" @click="loadMore">{{ $t('mail.more', { n: total - items.length }) }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.head-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.notice { margin-bottom: 14px; border-left: 3px solid var(--warn); }
.notice-body { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.job { margin-bottom: 14px; border-left: 3px solid var(--accent); }
.job-body { display: flex; align-items: center; gap: 10px; }
.spinner {
  width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
  border: 2px solid var(--surface-3); border-top-color: var(--accent);
  animation: spin .8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.cnt { margin-left: 4px; font-size: 11px; color: var(--muted); }
.seg button.on .cnt { color: var(--text-2); }
.new { margin-left: 6px; padding: 0 6px; border-radius: 999px; font-size: 11px; background: var(--accent); color: #fff; }
.compose { flex: none; }
.empty-act { margin-top: 12px; }
/* the company list and the search give way before the toolbar wraps into two lines */
.co { flex: 0 1 240px; min-width: 140px; }
.search { flex: 0 1 260px; min-width: 140px; }
.count { margin-left: auto; }
.small { font-size: 12px; }
.list { list-style: none; margin: 0; padding-top: 8px; padding-bottom: 8px; }
.more { padding-top: 0; }
.more .btn { width: 100%; }

.hint { margin: 0 0 12px; line-height: 1.7; }
.scopes { display: flex; flex-direction: column; gap: 8px; }
.opt {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer; overflow-wrap: anywhere;
  border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-2);
}
.opt:hover { border-color: var(--border-strong); }
.opt.on { border-color: var(--accent); background: var(--accent-soft); }
.opt input { accent-color: var(--accent); margin: 0; }
.add-row { display: flex; gap: 8px; margin-bottom: 12px; }
.add-row .input { flex: 1; min-width: 0; }
.ex-list { list-style: none; margin: 0; padding: 0; }
.ex-list li { display: flex; align-items: center; gap: 10px; padding: 8px 4px; border-top: 1px solid var(--border); }
.ex-list li:first-child { border-top: 0; }
.ex-list .pat { flex: 1; min-width: 0; font-family: var(--mono); font-size: 13px; overflow-wrap: anywhere; }

@media (max-width: 760px) {
  .co, .search { flex: 1 1 100%; }
}
</style>
