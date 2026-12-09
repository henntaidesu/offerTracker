import { reactive } from 'vue'
import { api } from './api'
import { t } from './i18n'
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

// After a mail was queued (row = what POST …/outbox returned). One sent "now" waits undo_seconds first (撤销发送, as in Gmail):
// the toast offers to take it back meanwhile, which puts it back among the drafts (onUndone gets that draft).
export function announceQueued(row, text, onUndone) {
  if (!row.undo_seconds) return toast(text)
  toast(text, 'ok', row.undo_seconds * 1000, {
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
