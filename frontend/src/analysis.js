import { reactive, ref } from 'vue'
import { api } from './api'
import { t } from './i18n'
import { toast } from './toast'

// The AI 分析 of each company's messages and mails (offerId -> the saved analysis, null when there is none), as the backend
// keeps it. The 消息 and 邮件 tabs show the same one. `analyzing` says which companies have a run going: it outlives the tab,
// and its result lands here all the same.
export const analyses = reactive({})
export const analyzing = reactive({})

export async function loadAnalysis(offerId) {
  try {
    const saved = await api.getAnalysis(offerId)
    if (!analyzing[offerId]) analyses[offerId] = saved // a run that is going will bring a newer one
  } catch {
    // what is on screen stays
  }
}

/** Reads what is new (full: everything again) and updates the saved analysis. */
export async function analyzeOffer(offerId, { full = false } = {}) {
  if (analyzing[offerId]) return
  analyzing[offerId] = true
  try {
    analyses[offerId] = await api.analyzeOffer(offerId, full)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    delete analyzing[offerId]
  }
}

/** 已确认 of one to-do (or, with undo, taking it back): true when it was saved. */
export async function confirmAction(offerId, actionId, undo = false) {
  try {
    analyses[offerId] = await (undo ? api.unconfirmAction : api.confirmAction)(offerId, actionId)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

/** A to-do with a date goes into the company's 日程 (a deadline, or the test / interview itself), as the user checked it
 * (body, see scheduleForm.js schedulePayload): true when it was saved. */
export async function scheduleAction(offerId, actionId, body) {
  try {
    analyses[offerId] = await api.scheduleAction(offerId, actionId, body)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

/** What to do with a 日程 the AI found: op 'add' (into the company's 日程, as the user checked it: body), 'ignore', or
 * 'restore' (takes ignoring back): true when it was saved. */
export async function decideSchedule(offerId, scheduleId, op, body) {
  const call = { add: api.addAnalysisSchedule, ignore: api.ignoreAnalysisSchedule, restore: api.restoreAnalysisSchedule }[op]
  try {
    analyses[offerId] = await call(offerId, scheduleId, body)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}

// ---- the global 分析: every company's new messages and mails, one after the other, run by the backend ----

// the run as the backend reports it (null until asked): {state, total, done, updated, failed, running, done_ids, pending, ...}
export const globalJob = ref(null)
const POLL_MS = 1500
let poller = null
let watching = false // true while this page started / joined a run, so its end is announced once
let runStart = null
const refreshed = new Set() // companies of the run whose analysis was reloaded already

// a company the run has finished is reloaded when its analysis is on screen (or was loaded before)
function refreshDone(ids = []) {
  for (const id of ids) {
    if (refreshed.has(id)) continue
    refreshed.add(id)
    if (id in analyses) loadAnalysis(id)
  }
}

/** One line on how a finished (or stopped) run went. */
export function jobResult(status) {
  if (!status.total) return t('analyze.all.nothing')
  const failed = status.failed.length
  return t(`analyze.all.${status.state === 'cancelled' ? 'stopped' : 'done'}${failed ? 'Failed' : ''}`, { n: status.updated, failed })
}

function announce(status) {
  toast(jobResult(status), status.failed.length ? 'err' : 'ok', 6000)
}

function follow(status) {
  if (status.started_at !== runStart) {
    runStart = status.started_at
    refreshed.clear()
  }
  globalJob.value = status
  clearTimeout(poller)
  poller = null
  if (status.state === 'running') {
    watching = true
    refreshDone(status.done_ids)
    poller = setTimeout(poll, POLL_MS)
  } else if (watching) {
    watching = false
    refreshDone(status.done_ids)
    announce(status)
  }
}

async function poll() {
  try {
    follow(await api.analyzeAllStatus())
  } catch {
    // the backend restarting or one slow answer must not leave the run shown as running forever: ask again a bit later
    clearTimeout(poller)
    poller = setTimeout(poll, POLL_MS * 4)
  }
}

/** Asks the backend for the run's state (and follows it while it is running). */
export async function loadGlobalJob() {
  try {
    follow(await api.analyzeAllStatus())
  } catch {
    // what is on screen stays
  }
}

export async function startAnalyzeAll() {
  try {
    watching = true // a run that ends at once (nothing new) is announced too
    const started = await api.analyzeAllStart()
    follow(started?.state ? started : await api.analyzeAllStatus())
  } catch (e) {
    watching = false
    // already running (another tab): follow that run instead of failing
    const status = await api.analyzeAllStatus().catch(() => null)
    if (status?.state === 'running') return follow(status)
    toast(e.message, 'err')
  }
}

export async function cancelAnalyzeAll() {
  try {
    follow(await api.analyzeAllCancel())
  } catch (e) {
    toast(e.message, 'err')
  }
}

// my own mail address: a mail from it is my reply, not something to answer (asked once)
let mine = null

export function myAddresses() {
  mine ??= api
    .getSettings()
    .then((s) => [s.logins?.gmail?.email?.toLowerCase()].filter(Boolean))
    .catch(() => {
      mine = null // try again next time
      return []
    })
  return mine
}
