import { api } from './api'
import { formatDateTime } from './constants'
import { t } from './i18n'
import { refreshReminders } from './reminders'
import { toast } from './toast'

/**
 * The 解析日程 button of a message / mail: the backend reads the interview, 说明会, ... times out of the text and adds
 * them as 日程 of the offer. Tells the user what happened and returns the offer's schedules and events as they are now
 * (merge them into the offer), or null when nothing was added.
 */
export async function parseSchedules(offer, { text, subject = '', sentAt = null }) {
  if (!text?.trim()) {
    toast(t('schedule.parse.none'))
    return null
  }
  try {
    const { created, existing } = await api.parseSchedules(offer.id, { text, subject, sent_at: sentAt })
    if (!created.length) {
      toast(t(existing ? 'schedule.parse.existing' : 'schedule.parse.none'))
      return null
    }
    const fresh = await api.getOffer(offer.id) // the backend also put each 日程 on the 进展 timeline
    refreshReminders()
    toast(t('schedule.parse.added', { n: created.length, list: created.map((s) => `${formatDateTime(s.start_at)} ${s.title}`).join('；') }), 'ok', 6000)
    return { schedules: fresh.schedules, events: fresh.events }
  } catch (e) {
    toast(e.message, 'err')
    return null
  }
}
