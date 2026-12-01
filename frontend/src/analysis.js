import { reactive } from 'vue'
import { api } from './api'
import { toast } from './toast'

// The AI 分析 of each company's messages and mails (offerId -> the saved analysis, null when there is none), as the backend
// keeps it: one store per tab. `analyzing` says which companies have a run going: it outlives the tab, and its result lands
// here all the same.
function createAnalysisStore({ get, analyze, confirmIt }) {
  const analyses = reactive({})
  const analyzing = reactive({})

  async function load(offerId) {
    try {
      const saved = await get(offerId)
      if (!analyzing[offerId]) analyses[offerId] = saved // a run that is going will bring a newer one
    } catch {
      // what is on screen stays
    }
  }

  async function run(offerId) {
    if (analyzing[offerId]) return
    analyzing[offerId] = true
    try {
      analyses[offerId] = await analyze(offerId)
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      delete analyzing[offerId]
    }
  }

  /** 已确认: true when it was saved. */
  async function confirm(offerId) {
    try {
      analyses[offerId] = await confirmIt(offerId)
      return true
    } catch (e) {
      toast(e.message, 'err')
      return false
    }
  }

  return { analyses, analyzing, load, run, confirm }
}

export const messageAnalysis = createAnalysisStore({ get: api.getAnalysis, analyze: api.analyzeMessages, confirmIt: api.confirmAnalysis })
export const mailAnalysis = createAnalysisStore({ get: api.getMailAnalysis, analyze: api.analyzeMail, confirmIt: api.confirmMailAnalysis })
