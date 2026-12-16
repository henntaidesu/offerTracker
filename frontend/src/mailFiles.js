import { computed, ref } from 'vue'
import { api } from './api'

// The files of a mail being written (MailCompose, ReplyDialog): picked or dropped now, or kept from a saved draft
export const ATTACH_LIMIT = 25 * 1024 * 1024 // Gmail's limit for the files of one mail (ATTACH_LIMIT on the server)

export const fileSize = (n) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`)

// saves a file attached to a stored mail (read from Gmail by the server); rejects with the reason it could not be read
export async function saveAttachment(mailId, index, name) {
  const blob = await api.mailAttachment(mailId, index)
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: name || `attachment-${index + 1}` })
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 60000)
}

// a file of the company's 图片 / 视频 / 文件 tab ({id, name, mime}) as a File, attached as if it had been picked from disk
export async function offerFile(img) {
  return new File([await api.imageBlob(img.id)], img.name || `file-${img.id}`, { type: img.mime })
}

export const base64 = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
  reader.onerror = () => reject(reader.error)
  reader.readAsDataURL(file)
})

// saved: the files a saved draft has ([{id, name, type, size}]); they stay unless removed
export function useMailFiles(saved = []) {
  const files = ref(saved.map((f) => ({ ...f, saved: true }))) // a new one: {name, type, size, file}
  const total = computed(() => files.value.reduce((n, f) => n + f.size, 0))
  const tooBig = computed(() => total.value > ATTACH_LIMIT)

  function add(list) {
    for (const file of list) {
      if (!files.value.some((f) => f.name === file.name && f.size === file.size)) {
        files.value.push({ name: file.name, type: file.type, size: file.size, file })
      }
    }
  }

  const remove = (i) => files.value.splice(i, 1)

  // what the API takes: the new files as base64, the ids of the saved ones that stay
  async function payload() {
    const attachments = await Promise.all(files.value.filter((f) => !f.saved)
      .map(async (f) => ({ name: f.name, type: f.type, data: await base64(f.file) })))
    return { attachments, keep_files: files.value.filter((f) => f.saved).map((f) => f.id) }
  }

  // files dragged onto the dialog (v-on="drop" on its body): the drop zone shows while they are over it
  const dragging = ref(false)
  const drop = {
    dragenter: (e) => { e.preventDefault(); dragging.value = true },
    dragover: (e) => e.preventDefault(),
    // dragleave fires on every child: leaving is when the pointer is outside the zone
    dragleave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) dragging.value = false },
    drop: (e) => {
      e.preventDefault()
      dragging.value = false
      if (e.dataTransfer?.files?.length) add(e.dataTransfer.files)
    },
  }

  return { files, total, tooBig, add, remove, payload, dragging, drop }
}
