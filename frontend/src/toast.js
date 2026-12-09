import { reactive } from 'vue'

export const toasts = reactive([])
let seq = 0

const dismiss = (id) => {
  const i = toasts.findIndex((t) => t.id === id)
  if (i >= 0) toasts.splice(i, 1)
}

// action: {label, run} — a button in the toast (撤销 after a send); clicking it runs it and closes the toast
export function toast(message, type = 'ok', duration = 3200, action = null) {
  const id = ++seq
  toasts.push({ id, message, type, action: action && { label: action.label, run: () => { dismiss(id); action.run() } } })
  setTimeout(() => dismiss(id), duration)
  return id
}
