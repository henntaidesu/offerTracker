import { reactive } from 'vue'
import { api } from './api'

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
