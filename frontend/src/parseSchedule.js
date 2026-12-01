import { reactive } from 'vue'
import { api } from './api'
import { formatDateTime } from './constants'
import { t } from './i18n'
import { refreshReminders } from './reminders'
import { toast } from './toast'

// the 日程 read out of a message, waiting for the user to confirm them (components/ScheduleParseDialog.vue, mounted in App.vue),
// with the text that was read and where in it each answer comes from: reason = the model's one line, skipped = passages it left out.
// Without any 日程 the dialog only explains why.
export const parseState = reactive({ open: false, offer: null, items: [], text: '', subject: '', reason: '', skipped: [] })
let resolver = null

function askConfirm(offer, info) {
  resolver?.([]) // a new question replaces one nobody answered
  Object.assign(parseState, { open: true, offer: { id: offer.id, company: offer.company }, ...info })
  return new Promise((resolve) => {
    resolver = resolve
  })
}

/** Closes the confirmation; created = the schedules that were saved from it (none when it was cancelled). */
export function answerParse(created) {
  parseState.open = false
  resolver?.(created)
  resolver = null
}

/**
 * The 解析日程 button of a message / mail: the backend reads the interview, 说明会, ... times out of the text, the user
 * confirms them (and may change them) in a dialog, and only those become 日程 of the offer. Tells the user what happened and
 * returns the offer's schedules and events as they are now (merge them into the offer), or null when nothing was added.
 */
export async function parseSchedules(offer, { text, subject = '', sentAt = null }) {
  if (!text?.trim()) {
    toast(t('schedule.parse.none'))
    return null
  }
  try {
    const { schedules, reason = '', skipped = [] } = await api.parseSchedules(offer.id, { text, subject, sent_at: sentAt })
    if (!schedules.length && !reason && !skipped.length) {
      toast(t('schedule.parse.none'))
      return null
    }
    const created = await askConfirm(offer, { items: schedules, text, subject, reason, skipped })
    if (!created.length) return null
    const fresh = await api.getOffer(offer.id) // the backend also put each 日程 on the 进展 timeline
    refreshReminders()
    toast(t('schedule.parse.added', { n: created.length, list: created.map((s) => `${formatDateTime(s.start_at)} ${s.title}`).join('；') }), 'ok', 6000)
    return { schedules: fresh.schedules, events: fresh.events }
  } catch (e) {
    toast(e.message, 'err')
    return null
  }
}
