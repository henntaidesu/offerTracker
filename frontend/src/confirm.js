import { reactive } from 'vue'
import { t } from './i18n'

export const confirmState = reactive({ open: false, title: '', message: '', okText: '', danger: false })
let resolver = null

/** In-page replacement for window.confirm: resolves true when the user confirms, false on cancel / Esc / backdrop. */
export function confirmDialog(message, { title = t('common.confirmTitle'), okText = t('common.confirm'), danger = false } = {}) {
  resolver?.(false) // a new question replaces one nobody answered
  Object.assign(confirmState, { open: true, title, message, okText, danger })
  return new Promise((resolve) => {
    resolver = resolve
  })
}

export function answerConfirm(ok) {
  confirmState.open = false
  resolver?.(ok)
  resolver = null
}
