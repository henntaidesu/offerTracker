import { api } from './api'
import { t } from './i18n'

/** The ES: the oldest sheet, created (with its base version) on first use. -> the sheet's full detail. */
export async function loadBaseSheet() {
  const sheets = await api.listEntrySheets()
  let first = sheets.reduce((a, b) => (a && a.id < b.id ? a : b), null)
  if (!first) first = await api.createEntrySheet({ title: 'ES', questions: [] })
  let detail = await api.getEntrySheet(first.id)
  if (!detail.versions.length) {
    await api.createEsVersion(detail.id, { name: t('entrySheet.base') })
    detail = await api.getEntrySheet(detail.id)
  }
  return detail
}

/** A box AI can write for a company: the fields of the 自己PR・志望動機 cards (not 学歴, not choices). */
export const canGenerate = (q) => !!q.card_id && q.card_kind !== 'education' && (q.kind === 'text' || q.kind === 'textarea')
