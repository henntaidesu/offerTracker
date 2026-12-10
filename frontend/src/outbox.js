import { reactive } from 'vue'
import { api } from './api'
import { t, te } from './i18n'
import { toast } from './toast'

// The replies of each offer that are waiting to go out, being sent or done (offerId -> items, newest first). The dialog that
// queues a reply and the panel that lists them are far apart in the page, so they meet here.
export const outbox = reactive({})

export async function refreshOutbox(offerId) {
  try {
    outbox[offerId] = await api.listOutbox(offerId)
  } catch {
    // the list on screen stays as it was
  }
}

// A failed send is told once, whoever noticed it (the 草稿与发送 panel of a company page, or followMail below)
const reported = new Set()
export function reportFailed(item) {
  if (reported.has(item.id)) return
  reported.add(item.id)
  const e = item.error
  const error = !e ? '' : te(`backend.${e.code}`) ? t(`backend.${e.code}`, e.params ?? {}) : e.code
  toast(item.kind === 'mail' && item.subject ? t('reply.failedMailToast', { subject: item.subject, error }) : t('reply.panel.failedToast', { error }), 'err', 8000)
}

// The mails queued from this page session are followed until they left the 定时 list (pending / sending): one that failed
// is told wherever the user is now (the mail page itself does not show the outcome of a send)
const followed = new Set()
let followTimer = null
let ticking = false // a look is under way: followMail meanwhile does not start a second chain
let hurry = false // a mail was followed during that look
const FOLLOW_SOON = 5000
const FOLLOW_LATER = 60000 // while every followed mail is due more than a minute from now
async function followTick() {
  followTimer = null
  ticking = true
  let delay = FOLLOW_SOON
  try {
    const scheduled = await api.listMailOutbox('scheduled')
    const waiting = new Set(scheduled.map((i) => i.id))
    const due = scheduled.filter((i) => followed.has(i.id)).map((i) => new Date(i.send_at).getTime() - Date.now())
    if (due.length && due.every((ms) => ms > FOLLOW_LATER)) delay = FOLLOW_LATER
    const gone = [...followed].filter((id) => !waiting.has(id))
    if (gone.length) {
      const drafts = await api.listMailOutbox('drafts')
      for (const id of gone) {
        followed.delete(id)
        const row = drafts.find((i) => i.id === id && i.status === 'failed')
        if (row) reportFailed(row)
      }
    }
  } catch {
    // tried again at the next tick
  }
  ticking = false
  if (followed.size) followTimer = setTimeout(followTick, hurry ? FOLLOW_SOON : delay)
  hurry = false
}
export function followMail(row) {
  if (!row) return
  reported.delete(row.id) // sent again (after a retry or an edit): a new failure is told again
  if (row.kind !== 'mail') return // a message is followed by the panel of its company page
  followed.add(row.id)
  if (ticking) return void (hurry = true) // the look under way schedules the next one, soon
  if (followTimer) clearTimeout(followTimer) // a mail just queued may be due soon
  followTimer = setTimeout(followTick, FOLLOW_SOON)
}

// After a mail / message was queued to go out now (row = what POST …/outbox returned): it is not sent yet. It waits
// undo_seconds first (撤销发送, as in Gmail): the toast offers to take it back meanwhile, which puts it back among the drafts
// (onUndone gets that draft).
export function announceQueued(row, onUndone) {
  followMail(row)
  if (!row.undo_seconds) return toast(t('reply.queuedNow'))
  toast(t('reply.queuedUndo', { n: row.undo_seconds }), 'ok', row.undo_seconds * 1000, {
    label: t('mail.compose.undo'),
    run: async () => {
      try {
        const draft = await api.unsendOutbox(row.id)
        toast(t('mail.compose.undone'))
        onUndone?.(draft)
      } catch (e) {
        toast(e.message, 'err')
      }
    },
  })
}
