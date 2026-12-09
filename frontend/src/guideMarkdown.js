// Markdown -> HTML for the 使用手册 page (views/Guide.vue), which shows docs/getting-started.*.md.
//
// Only what those files use: headings, paragraphs, ordered / bullet lists whose items hold further blocks (indented
// code, images), blockquotes and GitHub alerts (> [!NOTE]), fenced code, tables, horizontal rules, and inline
// **bold**, `code`, [links](…), <autolinks> and ![images](…). Not a general parser, and no dependency: the start scripts
// only run npm install when node_modules is missing, so a new package would break a checkout that was just pulled.
// Every piece of text is escaped; no HTML from the file gets through.

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }
const esc = (s) => s.replace(/[&<>"]/g, (c) => ESC[c])

const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/
const FENCE = /^```\s*([\w-]*)\s*$/
const HR = /^(?:-{3,}|\*{3,}|_{3,})\s*$/
const LIST_ITEM = /^( *)([-*+]|\d+[.)])( +)(.*)$/
const TABLE_SEP = /^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/
const ALERT = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$/i
// code span | image | link | autolink | bold
const INLINE = /`([^`]+)`|!\[([^\]]*)\]\(([^)\s]+)\)|\[([^\]]+)\]\(([^)\s]+)\)|<(https?:\/\/[^>\s]+)>|\*\*(.+?)\*\*/g

/** The anchor GitHub gives a heading: lower case, punctuation and symbols dropped, spaces -> "-". */
export function slugify(text) {
  return plainText(text).trim().toLowerCase().replace(/[^\p{L}\p{M}\p{N}\p{Pc}\- ]/gu, '').replace(/ /g, '-')
}

/** Heading text without its Markdown: [a](b) -> a, `a` -> a, **a** -> a. */
function plainText(text) {
  return text.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/`([^`]+)`/g, '$1').replace(/\*\*(.+?)\*\*/g, '$1')
}

/**
 * Renders a guide.
 * opts.link(href)   -> { href, external } for a link target written in the file
 * opts.image(src)   -> the URL an image is served at (falsy: the image is left out)
 * opts.alert(type)  -> the title shown on an alert (note / tip / important / warning / caution)
 * opts.skip(title)  -> true for a "## …" section to leave out (the guide's own table of contents)
 * Returns { html, headings: [{ level, text, id }] } (headings of level 2 and 3, for the page's table of contents).
 */
export function renderGuide(source, opts) {
  const ctx = { ...opts, headings: [], ids: new Map() }
  const lines = source.replace(/\r\n?/g, '\n').replace(/\t/g, '    ').split('\n')
  return { html: blocks(lines, ctx, true).map((b) => b.html).join('\n'), headings: ctx.headings }
}

function blocks(lines, ctx, top = false) {
  const out = []
  let skipping = false
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) { i++; continue }

    const h = top || !skipping ? HEADING.exec(line) : null
    if (h && top && h[1].length === 2) skipping = !!ctx.skip?.(plainText(h[2]))
    if (skipping) { i++; continue }

    if (h) {
      out.push({ type: 'h', html: heading(h[1].length, h[2], ctx) })
      i++
      continue
    }

    const fence = FENCE.exec(line)
    if (fence) {
      const code = []
      i++
      while (i < lines.length && !/^```\s*$/.test(lines[i])) code.push(lines[i++])
      i++ // the closing fence
      const lang = fence[1] ? ` class="lang-${esc(fence[1])}"` : ''
      out.push({ type: 'code', html: `<pre><code${lang}>${esc(code.join('\n'))}</code></pre>` })
      continue
    }

    if (HR.test(line)) {
      out.push({ type: 'hr', html: '<hr>' })
      i++
      continue
    }

    if (line.startsWith('>')) {
      const inner = []
      while (i < lines.length && lines[i].startsWith('>')) inner.push(lines[i++].replace(/^> ?/, ''))
      out.push({ type: 'quote', html: quote(inner, ctx) })
      continue
    }

    if (line.trimStart().startsWith('|') && TABLE_SEP.test(lines[i + 1] ?? '')) {
      const rows = [line]
      i += 2
      while (i < lines.length && lines[i].trimStart().startsWith('|')) rows.push(lines[i++])
      out.push({ type: 'table', html: table(rows, ctx) })
      continue
    }

    if (LIST_ITEM.test(line)) {
      const [html, next] = list(lines, i, ctx)
      out.push({ type: 'list', html })
      i = next
      continue
    }

    const para = []
    while (i < lines.length && lines[i].trim() && !startsBlock(lines, i)) para.push(lines[i++].trim())
    out.push({ type: 'p', html: `<p>${inline(para.join(' '), ctx)}</p>` })
  }
  return out
}

function startsBlock(lines, i) {
  const line = lines[i]
  return HEADING.test(line) || FENCE.test(line) || HR.test(line) || line.startsWith('>') || LIST_ITEM.test(line)
    || (line.trimStart().startsWith('|') && TABLE_SEP.test(lines[i + 1] ?? ''))
}

function heading(level, text, ctx) {
  let id = slugify(text)
  const seen = ctx.ids.get(id) ?? 0
  ctx.ids.set(id, seen + 1)
  if (seen) id = `${id}-${seen}`
  if (level === 2 || level === 3) ctx.headings.push({ level, text: plainText(text), id })
  return `<h${level} id="${esc(id)}">${inline(text, ctx)}</h${level}>`
}

function quote(lines, ctx) {
  const alert = ALERT.exec(lines[0] ?? '')
  if (!alert) return `<blockquote>${render(lines, ctx)}</blockquote>`
  const type = alert[1].toLowerCase()
  return `<div class="alert ${type}"><p class="alert-title">${esc(ctx.alert?.(type) ?? type)}</p>${render(lines.slice(1), ctx)}</div>`
}

function render(lines, ctx) {
  return blocks(lines, ctx).map((b) => b.html).join('\n')
}

function list(lines, start, ctx) {
  const first = LIST_ITEM.exec(lines[start])
  const indent = first[1].length
  const ordered = /\d/.test(first[2])
  const items = []
  let i = start
  while (i < lines.length) {
    const m = LIST_ITEM.exec(lines[i])
    if (!m || m[1].length !== indent || /\d/.test(m[2]) !== ordered) break
    const width = indent + m[2].length + m[3].length // where the item's own text starts
    const body = [m[4]]
    i++
    while (i < lines.length) {
      if (!lines[i].trim()) {
        // a blank line belongs to the item only when the item goes on after it
        let j = i
        while (j < lines.length && !lines[j].trim()) j++
        if (j < lines.length && indentOf(lines[j]) >= width) {
          for (; i < j; i++) body.push('')
          continue
        }
        break
      }
      if (indentOf(lines[i]) < width) break
      body.push(lines[i++].slice(width))
    }
    items.push(body)
    // blank lines between two items of the same list
    let j = i
    while (j < lines.length && !lines[j].trim()) j++
    const nextItem = LIST_ITEM.exec(lines[j] ?? '')
    if (nextItem && nextItem[1].length === indent && /\d/.test(nextItem[2]) === ordered) i = j
    else break
  }
  const lis = items.map((body) => {
    const parts = blocks(body, ctx)
    // a one-paragraph item is written without its <p>
    const html = parts.length === 1 && parts[0].type === 'p' ? parts[0].html.slice(3, -4) : parts.map((b) => b.html).join('\n')
    return `<li>${html}</li>`
  })
  const num = ordered ? parseInt(first[2], 10) : 1
  const tag = ordered ? 'ol' : 'ul'
  return [`<${tag}${ordered && num !== 1 ? ` start="${num}"` : ''}>${lis.join('')}</${tag}>`, i]
}

const indentOf = (line) => line.length - line.trimStart().length

function table(rows, ctx) {
  const cells = (row) => row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())
  const [head, ...body] = rows
  const th = cells(head).map((c) => `<th>${inline(c, ctx)}</th>`).join('')
  const trs = body.map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c, ctx)}</td>`).join('')}</tr>`).join('')
  return `<div class="table-wrap"><table><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table></div>`
}

function inline(text, ctx) {
  let out = ''
  let last = 0
  for (const m of text.matchAll(INLINE)) {
    out += esc(text.slice(last, m.index))
    last = m.index + m[0].length
    const [, code, alt, src, label, href, auto, bold] = m
    if (code !== undefined) out += `<code>${esc(code)}</code>`
    else if (src !== undefined) {
      const url = ctx.image?.(src)
      // not lazy: a screenshot that comes in late would push the heading a #link jumped to out of place
      if (url) out += `<img src="${esc(url)}" alt="${esc(alt)}">`
    } else if (href !== undefined) out += anchor(href, inline(label, ctx), ctx)
    else if (auto !== undefined) out += anchor(auto, esc(auto), ctx)
    else out += `<strong>${inline(bold, ctx)}</strong>`
  }
  return out + esc(text.slice(last))
}

function anchor(href, html, ctx) {
  const target = ctx.link?.(href) ?? { href, external: /^https?:/.test(href) }
  const ext = target.external ? ' target="_blank" rel="noopener noreferrer"' : ''
  return `<a href="${esc(target.href)}"${ext}>${html}</a>`
}
