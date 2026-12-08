import { reactive } from 'vue'
import { SCHEDULE_MAP } from './constants'
import { t } from './i18n'

// The editable fields of a 日程, shared by the form (components/ScheduleForm.vue) and the confirmation of parsed ones
// (components/ScheduleParseDialog.vue); components/ScheduleFields.vue edits them.

function defaultStart(date) {
  if (date) return `${date}T10:00`
  // next whole hour
  const d = new Date(Date.now() + 3600000)
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset())
  return d.toISOString().slice(0, 13) + ':00'
}

/** s = a stored or parsed schedule; without one a blank schedule on date (YYYY-MM-DD), offerId as its company. */
export function scheduleFormOf(s, { offerId = null, date = '' } = {}) {
  const start = s ? s.start_at.slice(0, 16) : defaultStart(date)
  // ones found by an analysis made before 截止日程 existed carry no due
  const due = s?.due ?? s?.type === 'deadline'
  return reactive({
    offer_id: s?.offer_id ?? (offerId ? Number(offerId) : ''),
    type: s?.type ?? 'interview',
    // timed (时间日程) / allday (全天日程) / due (截止日程)
    mode: due ? 'due' : s?.all_day ? 'allday' : 'timed',
    title: s?.title ?? '',
    start_date: start.slice(0, 10),
    // 全天 / 截止 have a date only
    start_time: s?.all_day ? '' : start.slice(11, 16),
    // the end may fall on another day; an empty end time = no end
    end_date: s?.end_at ? s.end_at.slice(0, 10) : start.slice(0, 10),
    end_time: s?.end_at && !s.all_day ? s.end_at.slice(11, 16) : '',
    location: s?.location ?? '',
    url: s?.url ?? '',
    note: s?.note ?? '',
    remind_minutes: s ? s.remind_minutes : 60,
  })
}

const allDayOf = (form) => form.mode !== 'timed'

function endAt(form) {
  if (form.mode === 'due') return null
  if (form.mode === 'allday') return form.end_date && form.end_date > form.start_date ? `${form.end_date}T00:00` : null
  return form.end_time ? `${form.end_date || form.start_date}T${form.end_time}` : null
}

/** The body of POST /offers/{id}/schedules for a form. */
export function schedulePayload(form) {
  return {
    type: form.type,
    title: form.title.trim() || SCHEDULE_MAP[form.type].label,
    start_at: `${form.start_date}T${(!allDayOf(form) && form.start_time) || '00:00'}`,
    end_at: endAt(form),
    all_day: allDayOf(form),
    due: form.mode === 'due',
    location: form.location.trim(),
    url: form.url.trim(),
    note: form.note,
    remind_minutes: form.remind_minutes,
  }
}

/** Why the form cannot be saved, '' when it can (the company is checked by whoever picks it). */
export function scheduleError(form) {
  if (!form.start_date) return t('schedule.needStart')
  if (form.mode === 'timed' && !form.start_time) return t('schedule.needTime')
  const end = endAt(form)
  if (end && end < schedulePayload(form).start_at) return t('schedule.endBeforeStart')
  return ''
}
