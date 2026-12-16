// 询问 AI -> 要问的事: turns an AI answer (Markdown) into things to ask the company. Each top-level list item is one;
// what is indented under it (sub-items, continued lines) becomes its note, the heading above it its category.
// An answer without a list gives one per paragraph line.
const LIST = /^(\s*)(?:[-*+]|\d+[.)、])\s+(.*)$/
const HEADING = /^#{1,6}\s+(.*)$/

/** Markdown inline syntax off, citation marks ([1]) off. */
export function plain(text) {
  return text
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/\s*\[\d+\]/g, '')
    .replace(/\*\*(.+?)\*\*|__(.+?)__/g, '$1$2')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/^\[[ xX]\]\s+/, '') // a task list box
    .trim()
}

// "## 3. 需要确认的事：" -> "需要确认的事"
const categoryOf = (text) => plain(text).replace(/^\d+[.)、]\s*/, '').replace(/[:：]$/, '').slice(0, 50)

export function askItems(markdown) {
  const items = []
  const paras = []
  let category = ''
  let cur = null
  let inCode = false
  for (const raw of markdown.split('\n')) {
    if (/^\s*```/.test(raw)) {
      inCode = !inCode
      cur = null
      continue
    }
    const line = raw.replace(/^\s*>\s?/, '').trimEnd()
    if (inCode || !line.trim() || /^\s*(\||[-*_]{3,}\s*$)/.test(line)) continue // blank lines keep a loose list going
    const heading = HEADING.exec(line.trim())
    if (heading) {
      category = categoryOf(heading[1])
      cur = null
      continue
    }
    const li = LIST.exec(line)
    if (li && (!li[1].length || !cur)) {
      cur = { category, question: plain(li[2]), note: [] }
      items.push(cur)
    } else if (cur && /^\s/.test(line)) {
      cur.note.push(plain(li ? li[2] : line))
    } else {
      cur = null
      const text = plain(line)
      // a short line ending with a colon ("**要确认的事：**") names what follows
      if (/[:：]$/.test(text) && text.length <= 40) category = categoryOf(text)
      else paras.push({ category, question: text, note: [] })
    }
  }
  return (items.length ? items : paras)
    .map((x) => ({ category: x.category, question: x.question.slice(0, 1000), note: x.note.filter(Boolean).join('\n').slice(0, 5000) }))
    .filter((x) => x.question)
}
