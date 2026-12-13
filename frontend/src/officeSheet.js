// Excel on the page (components/OfficeEditor.vue): an .xlsx is read with exceljs into a Univer workbook snapshot, edited in
// Univer, and written back into the same exceljs workbook. Only the cells, merges, row heights, column widths and frozen
// panes that changed are written, so what Univer does not know about (print setup, data validation, conditional formats,
// theme colors, rich text of untouched cells, ...) stays as it was in the file.
import ExcelJS from 'exceljs'

// index + 1 = Univer's BorderStyleTypes
const BORDERS = ['thin', 'hair', 'dotted', 'dashed', 'dashDot', 'dashDotDot', 'double', 'medium', 'mediumDashed', 'mediumDashDot', 'mediumDashDotDot', 'slantDashDot', 'thick']
const H_ALIGN = { left: 1, center: 2, right: 3, justify: 4, distributed: 6, centerContinuous: 2 }
const H_BACK = { 1: 'left', 2: 'center', 3: 'right', 4: 'justify', 5: 'justify', 6: 'distributed' }
const V_ALIGN = { top: 1, middle: 2, bottom: 3 }
const V_BACK = { 1: 'top', 2: 'middle', 3: 'bottom' }
const WRAP = 3 // WrapStrategy.WRAP
const EXCEL_EPOCH = Date.UTC(1899, 11, 30)
const DAY = 86400000
// Excel widths are in characters of the default font, heights in points
const colPx = (chars) => Math.round(chars * 7 + 5)
const colChars = (px) => Math.max(0, (px - 5) / 7)
const rowPx = (pt) => Math.round((pt * 4) / 3)
const rowPt = (px) => (px * 3) / 4

const hex = (c) => (c?.argb && /^[0-9A-F]{8}$/i.test(c.argb) ? `#${c.argb.slice(2).toUpperCase()}` : null)
function argb(color) {
  const s = color?.rgb ?? ''
  let m = /^#?([0-9a-f]{6})$/i.exec(s)
  if (m) return { argb: `FF${m[1].toUpperCase()}` }
  m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)/i.exec(s)
  return m ? { argb: 'FF' + m.slice(1, 4).map((x) => Number(x).toString(16).padStart(2, '0')).join('').toUpperCase() } : undefined
}

// the same object with undefined / null / empty parts left out and keys sorted, so two styles or values compare as JSON
function canon(x) {
  if (Array.isArray(x)) return x.map(canon)
  if (!x || typeof x !== 'object') return x
  const out = {}
  for (const k of Object.keys(x).sort()) {
    const v = canon(x[k])
    if (v == null || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length)) continue
    out[k] = v
  }
  return out
}
const same = (a, b) => JSON.stringify(canon(a)) === JSON.stringify(canon(b))
const compact = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined))

// ---------- exceljs -> Univer ----------

function toStyle(st) {
  const out = {}
  const f = st.font
  if (f) {
    if (f.name) out.ff = f.name
    if (f.size) out.fs = f.size
    if (f.bold) out.bl = 1
    if (f.italic) out.it = 1
    if (f.underline) out.ul = { s: 1 }
    if (f.strike) out.st = { s: 1 }
    if (hex(f.color)) out.cl = { rgb: hex(f.color) }
  }
  if (st.fill?.type === 'pattern' && st.fill.pattern === 'solid' && hex(st.fill.fgColor)) out.bg = { rgb: hex(st.fill.fgColor) }
  const a = st.alignment
  if (a) {
    if (H_ALIGN[a.horizontal]) out.ht = H_ALIGN[a.horizontal]
    if (V_ALIGN[a.vertical]) out.vt = V_ALIGN[a.vertical]
    if (a.wrapText) out.tb = WRAP
  }
  const bd = {}
  for (const [k, side] of [['t', 'top'], ['b', 'bottom'], ['l', 'left'], ['r', 'right']]) {
    const b = st.border?.[side]
    const s = BORDERS.indexOf(b?.style) + 1
    if (s) bd[k] = { s, cl: { rgb: hex(b.color) ?? '#000000' } }
  }
  if (Object.keys(bd).length) out.bd = bd
  if (st.numFmt && st.numFmt !== 'General') out.n = { pattern: st.numFmt }
  return out
}

const serial = (d) => (d.getTime() - EXCEL_EPOCH) / DAY

function plain(v) {
  if (v instanceof Date) return serial(v)
  if (v && typeof v === 'object') {
    if (v.richText) return v.richText.map((r) => r.text).join('')
    if ('text' in v) return typeof v.text === 'object' ? plain(v.text) : v.text // hyperlink
    if ('error' in v) return v.error
    return null
  }
  return v
}

function toCell(cell) {
  const v = cell.value
  const out = {}
  if (v && typeof v === 'object' && 'formula' in v) {
    out.f = `=${v.formula}`
    out.v = plain(v.result)
  } else {
    out.v = plain(v)
  }
  if (typeof out.v === 'number') out.t = 2
  else if (typeof out.v === 'boolean') out.t = 3
  else if (out.v != null) out.t = 1
  return out
}

/** -> {workbook: the exceljs workbook, ids, data: Univer snapshot, original: a copy of it to compare with when saving} */
export async function readXlsx(buffer, name, locale) {
  const wb = new ExcelJS.Workbook()
  await wb.xlsx.load(buffer)
  const styles = {}
  const styleIds = new Map()
  function styleId(st) {
    if (!Object.keys(st).length) return undefined
    const key = JSON.stringify(st)
    if (!styleIds.has(key)) {
      styleIds.set(key, `s${styleIds.size}`)
      styles[`s${styleIds.size - 1}`] = st
    }
    return styleIds.get(key)
  }
  const sheets = {}
  const sheetOrder = []
  const ids = {} // Univer sheet id -> exceljs worksheet id
  for (const ws of wb.worksheets) {
    const id = `sheet-${ws.id}`
    sheetOrder.push(id)
    ids[id] = ws.id
    const cellData = {}
    const rowData = {}
    const columnData = {}
    ws.eachRow({ includeEmpty: true }, (row, r) => {
      if (row.height || row.hidden) rowData[r - 1] = compact({ h: row.height ? rowPx(row.height) : undefined, hd: row.hidden ? 1 : undefined })
      row.eachCell({ includeEmpty: true }, (cell, c) => {
        // a shared formula becomes the formula of each cell: one cell of it may be changed on its own
        if (cell.value && typeof cell.value === 'object' && ('sharedFormula' in cell.value || cell.value.shareType === 'shared')) {
          cell.value = { formula: cell.formula, result: cell.value.result }
        }
        const data = cell.isMerged && cell.master !== cell ? {} : toCell(cell) // a merged-away cell repeats the first one's value
        const s = styleId(toStyle(cell.style ?? {}))
        if (s) data.s = s
        if (data.v == null && !data.f) delete data.v
        if (Object.keys(data).length) (cellData[r - 1] ??= {})[c - 1] = data
      })
    })
    for (let c = 1; c <= ws.columnCount; c++) {
      const col = ws.getColumn(c)
      if (col.width || col.hidden) columnData[c - 1] = compact({ w: col.width ? colPx(col.width) : undefined, hd: col.hidden ? 1 : undefined })
    }
    const mergeData = (ws.model.merges ?? []).map(range).filter(Boolean)
    const view = ws.views?.[0]
    const frozen = view?.state === 'frozen' ? { xSplit: view.xSplit || 0, ySplit: view.ySplit || 0 } : null
    sheets[id] = compact({
      id,
      name: ws.name,
      hidden: ws.state === 'visible' ? 0 : 1,
      rowCount: Math.max(ws.rowCount + 50, 100),
      columnCount: Math.max(ws.columnCount + 10, 26),
      defaultRowHeight: rowPx(ws.properties.defaultRowHeight || 15),
      defaultColumnWidth: colPx(ws.properties.defaultColWidth || 8.43),
      freeze: frozen ? { ...frozen, startRow: frozen.ySplit, startColumn: frozen.xSplit } : undefined,
      cellData,
      rowData,
      columnData,
      mergeData,
    })
  }
  const data = { id: 'workbook', name, appVersion: '', locale, styles, sheetOrder, sheets }
  // Univer keeps (and changes) the object it is given: the copy is what the file had
  return { workbook: wb, ids, data: structuredClone(data), original: structuredClone(data) }
}

function col(letters) {
  return [...letters].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0)
}
function range(ref) {
  const m = /^([A-Z]+)(\d+):([A-Z]+)(\d+)$/.exec(ref)
  return m && { startRow: +m[2] - 1, startColumn: col(m[1]) - 1, endRow: +m[4] - 1, endColumn: col(m[3]) - 1 }
}

// ---------- Univer -> exceljs ----------

function fromStyle(s, base) {
  const font = { ...(base.font ?? {}) }
  if (s.ff) font.name = s.ff
  if (s.fs) font.size = s.fs
  font.bold = !!s.bl || undefined
  font.italic = !!s.it || undefined
  font.underline = s.ul?.s ? true : undefined
  font.strike = s.st?.s ? true : undefined
  // a theme color Univer never saw stays; one it showed follows what it has now
  font.color = s.cl ? argb(s.cl) : hex(base.font?.color) ? undefined : base.font?.color
  const out = { ...base, font: compact(font) }
  if (s.bg) out.fill = { type: 'pattern', pattern: 'solid', fgColor: argb(s.bg) }
  else if (base.fill?.type === 'pattern' && base.fill.pattern === 'solid' && hex(base.fill.fgColor)) delete out.fill
  out.alignment = compact({ ...(base.alignment ?? {}), horizontal: H_BACK[s.ht], vertical: V_BACK[s.vt], wrapText: s.tb === WRAP || undefined })
  const border = {}
  for (const [k, side] of [['t', 'top'], ['b', 'bottom'], ['l', 'left'], ['r', 'right']]) {
    const b = s.bd?.[k]
    if (b?.s) border[side] = { style: BORDERS[b.s - 1], color: argb(b.cl) ?? { argb: 'FF000000' } }
  }
  if (base.border?.diagonal) border.diagonal = base.border.diagonal
  out.border = border
  out.numFmt = s.n?.pattern || 'General'
  return out
}

// the text of a cell Univer stores as a rich text document
const docText = (p) => (p?.body?.dataStream ?? '').replace(/\r?\n$/, '').replace(/\r\n?/g, '\n')

function valueOf(c) {
  if (!c) return {}
  const v = c.v ?? (c.p ? docText(c.p) : null)
  return { f: c.f || null, v: v === '' ? null : v, t: c.t ?? null }
}

function fromValue({ f, v, t }) {
  if (f) return { formula: f.replace(/^=/, ''), result: typeof v === 'number' || typeof v === 'string' ? v : undefined }
  if (v == null) return null
  if (t === 3) return v === true || v === 1 || v === 'TRUE'
  if (t === 2 || typeof v === 'number') return Number(v)
  return String(v)
}

const styleOf = (c, styles) => (typeof c?.s === 'string' ? styles[c.s] : c?.s) ?? {}
const indices = (...objs) => [...new Set(objs.flatMap((o) => Object.keys(o ?? {})))].map(Number)

// what changed per sheet between the file (state.original) and Univer's snapshot; a formula cell counts as changed only
// when its formula did (its result is worked out again when the file is opened)
function diff({ original }, data, formulaAt) {
  const out = []
  data.sheetOrder.forEach((sheetId, order) => {
    const sheet = data.sheets[sheetId]
    const before = original.sheets[sheetId]
    const ch = { sheetId, sheet, order, added: !before, cells: [], rows: [], cols: [] }
    const was = before ?? {}
    ch.moved = original.sheetOrder.indexOf(sheetId) !== order
    ch.renamed = was.name !== sheet.name
    ch.hidden = !!sheet.hidden !== !!was.hidden
    ch.merges = !same(was.mergeData ?? [], sheet.mergeData ?? [])
    for (const r of indices(was.cellData, sheet.cellData)) {
      for (const c of indices(was.cellData?.[r], sheet.cellData?.[r])) {
        const a = was.cellData?.[r]?.[c]
        const b = sheet.cellData?.[r]?.[c]
        const va = valueOf(a)
        const vb = valueOf(b)
        if (b?.si && !b.f) vb.f = formulaAt(sheetId, r, c) || null
        const value = va.f || vb.f ? va.f !== vb.f : !same(va.v, vb.v) && String(va.v ?? '') !== String(vb.v ?? '')
        const sb = styleOf(b, data.styles)
        const style = !same(styleOf(a, original.styles), sb)
        if (value || style) ch.cells.push({ r, c, value: value ? vb : undefined, style: style ? sb : undefined })
      }
    }
    for (const r of indices(was.rowData, sheet.rowData)) {
      const a = was.rowData?.[r] ?? {}
      const b = sheet.rowData?.[r] ?? {}
      if ((a.h ?? null) !== (b.h ?? null) || !!a.hd !== !!b.hd) ch.rows.push({ r, h: b.h, hd: !!b.hd })
    }
    for (const c of indices(was.columnData, sheet.columnData)) {
      const a = was.columnData?.[c] ?? {}
      const b = sheet.columnData?.[c] ?? {}
      if ((a.w ?? null) !== (b.w ?? null) || !!a.hd !== !!b.hd) ch.cols.push({ c, w: b.w, hd: !!b.hd })
    }
    const fa = was.freeze ?? {}
    const fb = sheet.freeze ?? {}
    ch.freeze = (fa.xSplit || 0) !== (fb.xSplit || 0) || (fa.ySplit || 0) !== (fb.ySplit || 0)
    const any = ch.added || ch.moved || ch.renamed || ch.hidden || ch.merges || ch.freeze || ch.cells.length || ch.rows.length || ch.cols.length
    if (any) out.push(ch)
  })
  const removed = original.sheetOrder.filter((id) => !data.sheets[id])
  return { sheets: out, removed }
}

/** Whether Univer's snapshot differs from the file in anything writeXlsx would write. */
export function hasChanges(state, data, formulaAt) {
  const d = diff(state, data, formulaAt)
  return d.sheets.length > 0 || d.removed.length > 0
}

/**
 * Writes what changed in Univer (data: FWorkbook.save()) into the workbook readXlsx gave -> the .xlsx as a Blob; the state
 * then counts the snapshot as saved. formulaAt(sheetId, row, column): the formula Univer shows for a cell whose snapshot
 * only names a shared formula (si).
 */
export async function writeXlsx(state, data, formulaAt) {
  const { workbook: wb, ids } = state
  const { sheets, removed } = diff(state, data, formulaAt)
  for (const sheetId of removed) {
    wb.removeWorksheet(ids[sheetId])
    delete ids[sheetId]
  }
  for (const ch of sheets) {
    const { sheet } = ch
    let ws = ch.added ? null : wb.getWorksheet(ids[ch.sheetId])
    if (!ws) {
      ws = wb.addWorksheet(sheet.name)
      ids[ch.sheetId] = ws.id
    }
    if (ch.renamed) ws.name = sheet.name
    if (ch.hidden) ws.state = sheet.hidden ? 'hidden' : 'visible'

    // merges first: merging takes the cells' values
    if (ch.merges) {
      for (const m of state.original.sheets[ch.sheetId]?.mergeData ?? []) ws.unMergeCells(m.startRow + 1, m.startColumn + 1, m.endRow + 1, m.endColumn + 1)
      for (const m of sheet.mergeData ?? []) ws.mergeCells(m.startRow + 1, m.startColumn + 1, m.endRow + 1, m.endColumn + 1)
    }
    for (const { r, c, value, style } of ch.cells) {
      const cell = ws.getCell(r + 1, c + 1)
      if (value && !(cell.isMerged && cell.master !== cell)) cell.value = fromValue(value)
      if (style) cell.style = fromStyle(style, cell.style ?? {})
    }
    for (const { r, h, hd } of ch.rows) {
      const row = ws.getRow(r + 1)
      row.height = h ? rowPt(h) : undefined
      row.hidden = hd
    }
    for (const { c, w, hd } of ch.cols) {
      const column = ws.getColumn(c + 1)
      column.width = w ? colChars(w) : undefined
      column.hidden = hd
    }
    if (ch.freeze) {
      const f = sheet.freeze ?? {}
      ws.views = f.xSplit > 0 || f.ySplit > 0 ? [{ state: 'frozen', xSplit: f.xSplit || 0, ySplit: f.ySplit || 0 }] : [{ state: 'normal' }]
    }
  }
  data.sheetOrder.forEach((sheetId, i) => {
    const ws = wb.getWorksheet(ids[sheetId])
    if (ws) ws.orderNo = i
  })
  const buf = await wb.xlsx.writeBuffer()
  state.original = structuredClone(data) // the next save compares with what this one wrote
  return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
}
