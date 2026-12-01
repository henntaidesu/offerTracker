import { reactive } from 'vue'
import { api } from './api'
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

export async function analyzeOffer(offerId) {
  if (analyzing[offerId]) return
  analyzing[offerId] = true
  try {
    analyses[offerId] = await api.analyzeOffer(offerId)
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
