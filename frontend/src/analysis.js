import { reactive } from 'vue'
import { api } from './api'
import { toast } from './toast'

// The last AI 分析 of each company's messages (offerId -> result), kept while the app is open so a change of tab does not lose
// it. A run that is still going when the tab is left lands here all the same; `analyzing` says which ones are running.
export const analyses = reactive({})
export const analyzing = reactive({})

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
