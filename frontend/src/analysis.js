import { reactive } from 'vue'
import { api } from './api'
import { toast } from './toast'

// The AI 分析 of each company's messages (offerId -> the saved analysis, null when there is none), as the backend keeps it.
// `analyzing` says which companies have a run going: it outlives the tab, and its result lands here all the same.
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

export async function analyzeMessages(offerId) {
  if (analyzing[offerId]) return
  analyzing[offerId] = true
  try {
    analyses[offerId] = await api.analyzeMessages(offerId)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    delete analyzing[offerId]
  }
}

/** 已确认: true when it was saved. */
export async function confirmAnalysis(offerId) {
  try {
    analyses[offerId] = await api.confirmAnalysis(offerId)
    return true
  } catch (e) {
    toast(e.message, 'err')
    return false
  }
}
