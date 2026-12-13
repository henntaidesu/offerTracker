// Documents of the 图片 / 视频 / 文件 tab (PDF, Word, ...): kept next to the images and videos, opened but not analyzed.
// The type sent with the upload comes from the extension, the same list as main.DOC_TYPES on the server.
const DOCS = {
  pdf: 'application/pdf',
  doc: 'application/msword',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  xls: 'application/vnd.ms-excel',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  ppt: 'application/vnd.ms-powerpoint',
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  txt: 'text/plain',
  csv: 'text/csv',
  md: 'text/markdown',
}
const MIMES = new Set(Object.values(DOCS))

export const DOC_ACCEPT = Object.keys(DOCS).map((e) => `.${e}`).join(',')

const extOf = (name) => (name.match(/\.([^.]+)$/)?.[1] ?? '').toLowerCase()

// the type a document is uploaded as, '' for anything else
export const docMime = (file) => DOCS[extOf(file.name)] ?? ''

export const isDoc = (mime) => MIMES.has(mime)

// pdf / text: the browser shows them itself; word / excel / ppt: opened with this computer's program or downloaded
export function docKind(mime) {
  if (mime === 'application/pdf') return 'pdf'
  if (mime.startsWith('text/')) return 'text'
  if (/word/.test(mime)) return 'word'
  if (/excel|sheet/.test(mime)) return 'excel'
  return 'ppt'
}

// the documents the page edits itself (components/OfficeEditor.vue): Word and Excel in their current formats; '' = not editable
export function editKind(mime) {
  if (mime === DOCS.docx) return 'word'
  if (mime === DOCS.xlsx) return 'excel'
  return ''
}

// the short label on the tile: PDF, DOCX, ...
export const docLabel = (img) => (extOf(img.name || '') || docKind(img.mime)).toUpperCase()
