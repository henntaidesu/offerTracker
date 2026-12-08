// Reads the plain-text body of a mail as a conversation. A reply carries the mails it answers inside it, either as
// ">" quoted lines under an attribution ("On Mon, Oct 12, 2026 at 3:04 PM Foo <foo@bar.com> wrote:", "2026年10月15日(木) 10:12
// Foo <foo@bar.com>:") or as a pasted header block ("差出人: … 送信日時: … 件名: …", "From: … Sent: …"). splitThread() cuts
// those apart; buildTimeline() lays the mails of a company out by day, each with the messages cut out of it underneath.

const QUOTE_RE = /^\s*>/
const EMAIL_RE = /[\w.+%-]+@[\w-]+(?:\.[\w-]+)+/
// "-----Original Message-----": what follows is the mail being answered or forwarded, quoted or not
const ORIGINAL_RE = /^[\s\-_=*~]*(original message|元のメッセージ|原始邮件|原邮件|forwarded message|転送(?:された)?メッセージ|begin forwarded message)[\s\-_=*~:：]*$/i
// a rule or an "Original Message" line: it only introduces what follows
const MARKER_RE = new RegExp(`^\\s*[-_=*~]{3,}\\s*$|${ORIGINAL_RE.source}`, 'i')
const ATTRIB_VERB = '(?:さん)?(?:は)?(?:wrote|写道|寫道|書きました|のメッセージ|schrieb|a écrit)'
const ATTRIB_END = new RegExp(`${ATTRIB_VERB}\\s*[:：]\\s*$`, 'i')
const ATTRIB_TAIL = new RegExp(`${ATTRIB_VERB}?\\s*[:：]?\\s*$`, 'i')

const HEADER_KEYS = {
  from: ['from', '差出人', '送信者', '送信元', '发件人', '發件人', '寄件者', '寄件人', 'von'],
  date: ['date', 'sent', '送信日時', '送信日', '日時', '日付', '发送时间', '發送時間', '发送日期', '日期', '时间', '時間'],
  to: ['to', 'cc', 'bcc', '宛先', '送信先', '収信者', '收件人', '收件者', '抄送', '副本'],
  subject: ['subject', '件名', '主题', '主題', '标题', '標題'],
}
const HEADER_KIND = new Map(Object.entries(HEADER_KEYS).flatMap(([kind, keys]) => keys.map((k) => [k, kind])))
const HEADER_LINE = /^\s*([^\s:：]{1,10})\s*[:：]\s*(.*)$/

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
const MONTH_RE = '(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\\.?'
const WEEKDAY_RE = '(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\\.?,?\\s+)?'
const DATE_RES = [
  { re: /(\d{4})\s*[年/.-]\s*(\d{1,2})\s*[月/.-]\s*(\d{1,2})\s*日?/, ymd: (m) => [m[1], m[2], m[3]] },
  { re: new RegExp(`${WEEKDAY_RE}${MONTH_RE}\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+(\\d{4})`, 'i'), ymd: (m) => [m[3], MONTHS.indexOf(m[1].toLowerCase()) + 1, m[2]] },
  { re: new RegExp(`${WEEKDAY_RE}(\\d{1,2})\\s+${MONTH_RE}\\s+(\\d{4})`, 'i'), ymd: (m) => [m[3], MONTHS.indexOf(m[2].toLowerCase()) + 1, m[1]] },
]
// what may stand between a date and its time: a weekday, "at", a 上午 / 午後
const TIME_RE = /^[^\d]{0,24}?(?:(上午|下午|午前|午後|AM|PM)\s*)?(\d{1,2}):(\d{2})(?::\d{2})?(?:\s*(AM|PM))?/i

const pad = (n) => String(n).padStart(2, '0')

/** The first date (and time) in a text: { at: 'YYYY-MM-DDTHH:mm', start, end } or null. A date alone gives 00:00. */
function findWhen(s) {
  for (const { re, ymd } of DATE_RES) {
    const m = s.match(re)
    if (!m) continue
    const [y, mo, d] = ymd(m).map(Number)
    if (!(mo >= 1 && mo <= 12 && d >= 1 && d <= 31)) continue
    const end = m.index + m[0].length
    const tm = s.slice(end).match(TIME_RE)
    let h = 0
    let mi = 0
    let stop = end
    if (tm) {
      const meridiem = tm[1] || tm[4]
      h = Number(tm[2])
      mi = Number(tm[3])
      if (meridiem) h = /pm|下午|午後/i.test(meridiem) ? (h % 12) + 12 : h % 12
      stop = end + tm[0].length
    }
    if (h > 23 || mi > 59) continue
    return { at: `${y}-${pad(mo)}-${pad(d)}T${pad(h)}:${pad(mi)}`, start: m.index, end: stop }
  }
  return null
}

/** "Name <a@b.c>" / "a@b.c" / "Name" -> { name, addr }. */
function parseSender(s) {
  const m = s.match(EMAIL_RE)
  const name = s
    .replace(/<[^<>]*>/g, ' ')
    .replace(m?.[0] ?? '', ' ')
    .replace(/\s+/g, ' ')
    .replace(/^["'“”\s,、;:：-]+|["'“”\s,、;:：-]+$/g, '')
  return { name, addr: m ? m[0].toLowerCase() : '' }
}

const isAttribution = (s) => {
  s = s.trim()
  if (!s || s.length > 300) return false
  if (ATTRIB_END.test(s)) return true
  return /[>）)]\s*[:：]$/.test(s) && EMAIL_RE.test(s) && !!findWhen(s) // Gmail ja / zh: "<date> <name> <addr>:"
}

function attributionMeta(s) {
  const when = findWhen(s)
  const rest = (when ? `${s.slice(0, when.start)} ${s.slice(when.end)}` : s).replace(/^\s*On\b/i, '')
  return { ...parseSender(rest.replace(ATTRIB_TAIL, '')), at: when?.at ?? null, subject: '' }
}

/** Takes the attribution off the end of the text above a quote (it may wrap onto two lines); returns its meta or null. */
function takeAttribution(lines) {
  let k = lines.length - 1
  while (k >= 0 && !lines[k].trim()) k--
  if (k < 0) return null
  let from = -1
  if (isAttribution(lines[k])) {
    from = k
    if (k > 0 && lines[k - 1].trim() && !findWhen(lines[k]) && findWhen(lines[k - 1])) from = k - 1 // the date is on the line above
  } else if (k > 0 && lines[k - 1].trim() && isAttribution(`${lines[k - 1]} ${lines[k]}`)) from = k - 1
  if (from < 0) return null
  const meta = attributionMeta(lines.slice(from, k + 1).join(' '))
  lines.length = from
  return meta
}

function dropMarkers(lines) {
  for (;;) {
    let k = lines.length - 1
    while (k >= 0 && !lines[k].trim()) k--
    if (k < 0 || !MARKER_RE.test(lines[k])) return
    lines.length = k
  }
}

function headerLine(line) {
  const m = line.match(HEADER_LINE)
  const kind = m && HEADER_KIND.get(m[1].toLowerCase())
  return kind ? { kind, value: m[2].trim() } : null
}

/** A pasted header block starting at lines[i]: From plus at least one more of Date / To / Subject. */
function headerBlock(lines, i) {
  const first = headerLine(lines[i])
  if (first?.kind !== 'from') return null
  const got = [first]
  let j = i + 1
  while (j < lines.length && got.length < 8) {
    const h = headerLine(lines[j])
    if (h) got.push(h)
    else if (got.at(-1).kind === 'to' && lines[j].trim() && EMAIL_RE.test(lines[j])) { /* a recipient list that wrapped */ } else break
    j++
  }
  if (got.length < 2) return null
  const value = (kind) => got.find((h) => h.kind === kind)?.value ?? ''
  return { end: j, meta: { ...parseSender(first.value), at: findWhen(value('date'))?.at ?? null, subject: value('subject') } }
}

/** Some senders put ">" on the first line of a mail they paste in and on none of the rest: that line is not a quote. */
function unquoteLead(lines) {
  const first = lines.findIndex((l) => l.trim())
  if (first >= 0 && QUOTE_RE.test(lines[first]) && lines[first + 1]?.trim() && !QUOTE_RE.test(lines[first + 1])) {
    lines[first] = lines[first].replace(/^\s*>[ \t]?/, '')
  }
  return lines
}

function parse(lines) {
  const owner = { meta: null, lines: [] } // the text of this level's own author
  const out = [owner] // in document order, which is newest first
  let cur = owner
  for (let i = 0; i < lines.length;) {
    const hb = headerBlock(lines, i)
    if (hb) {
      dropMarkers(cur.lines)
      cur = { meta: hb.meta, lines: [] }
      out.push(cur)
      i = hb.end
      while (i < lines.length && !lines[i].trim()) i++
      continue
    }
    if (ORIGINAL_RE.test(lines[i])) {
      dropMarkers(cur.lines)
      out.push(...parse(unquoteLead(lines.slice(i + 1))))
      break
    }
    if (QUOTE_RE.test(lines[i])) {
      const block = []
      let j = i
      for (; j < lines.length; j++) {
        if (QUOTE_RE.test(lines[j])) block.push(lines[j].replace(/^\s*>[ \t]?/, ''))
        else if (!lines[j].trim() && QUOTE_RE.test(lines[j + 1] ?? '')) block.push('')
        else break
      }
      const meta = takeAttribution(cur.lines)
      dropMarkers(cur.lines)
      const inner = parse(block) // the quoted mail, and the ones quoted inside it
      inner[0].meta = meta
      out.push(...inner)
      i = j // what follows the quote (an answer below it) goes on in the segment above it
      continue
    }
    cur.lines.push(lines[i++])
  }
  return out
}

function tidy(lines) {
  const text = [...lines]
  dropMarkers(text)
  return text.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

/** [{ meta, text }]: the mail's own text first (meta null), then the mails it quotes, newest first. */
export function splitThread(body) {
  const segs = parse((body ?? '').replace(/\r\n?/g, '\n').split('\n')).map((s) => ({ meta: s.meta, text: tidy(s.lines) }))
  return segs.filter((s, i) => i === 0 || s.text)
}

// ---------- the timeline ----------

const signature = (text) => text.replace(/[\s>　]+/g, '').slice(0, 120)
const stripReply = (s) => (s ?? '').replace(/^\s*((re|fwd?|返信|转发|轉發)\s*[:：]\s*)+/i, '').trim()

/** The subject of a quoted mail worth showing: nothing when it only repeats the mail it was found in. */
export function ownSubject(node) {
  return node.derived && stripReply(node.subject) === stripReply(node.source.subject) ? '' : node.subject
}

/**
 * mails (newest first, with body) -> [{ date, nodes }] newest first, one node per stored mail. What was cut out of a mail
 * hangs under it as node.children, one level deeper each: the mail answers level 1, which answers level 2, and so on.
 * A cut-out message whose text is also a stored mail, or was already cut out of a newer mail, only points to that one
 * (child.ref), so a history quoted again and again is shown once.
 */
export function buildTimeline(mails, myAddrs = []) {
  const mine = new Set(myAddrs.filter(Boolean).map((a) => a.toLowerCase()))
  const threads = mails.map((m) => splitThread(m.body))
  const nodes = mails.map((m, mi) => {
    const addr = (m.sender_addr ?? '').toLowerCase()
    return {
      key: `m${m.id}`, derived: false, level: 0, mailId: m.id, mail: m, order: mi,
      at: m.sent_at, name: m.sender_name || m.sender_addr, addr, mine: mine.has(addr),
      subject: m.subject, text: threads[mi][0].text, raw: m.body, threadCount: threads[mi].length - 1, unread: !!m.unread,
      children: [],
    }
  })

  const seen = new Map(nodes.filter((n) => n.text).map((n) => [signature(n.text), n]))
  nodes.forEach((n, mi) => {
    threads[mi].slice(1).forEach((s, si) => {
      const addr = s.meta?.addr ?? ''
      const child = {
        key: `${n.key}-${si + 1}`, derived: true, level: si + 1, mailId: n.mailId,
        at: s.meta?.at ?? null, name: s.meta?.name || addr, addr, mine: mine.has(addr),
        subject: s.meta?.subject ?? '', text: s.text, source: { id: n.mailId, at: n.at, subject: n.subject }, ref: null,
      }
      const sig = signature(s.text)
      const twin = sig.length >= 10 ? seen.get(sig) : null
      if (twin && twin !== n) child.ref = { key: twin.key, at: twin.at ?? twin.source?.at ?? null }
      else if (sig.length >= 10) seen.set(sig, child)
      n.children.push(child)
    })
  })

  const byTime = (a, b) => (a.at === b.at ? 0 : (a.at ?? '') < (b.at ?? '') ? 1 : -1) // newest first; ISO strings sort as text
  const days = []
  for (const n of [...nodes].sort((a, b) => byTime(a, b) || a.order - b.order)) {
    const date = n.at?.slice(0, 10) ?? ''
    if (days.at(-1)?.date !== date) days.push({ date, nodes: [] })
    days.at(-1).nodes.push(n)
  }
  return days
}

// ---------- text ----------

const URL_RE = /(https?:\/\/[^\s<>"'()[\]（）「」『』、。，]+)/

/** Text -> parts, every odd one a web address (so the page can make it a link). */
export function linkParts(text) {
  return (text ?? '').split(URL_RE)
}

const ELLIPSIS = /…+|\.{3,}/

// s without white space, NFKC-folded (full-width １６：００ = 16:00), with where each folded character starts and ends in s
function fold(s) {
  let out = ''
  const starts = []
  const ends = []
  let i = 0
  for (const c of s) {
    for (const f of c.normalize('NFKC')) {
      if (/\s/.test(f)) continue
      out += f
      for (let k = 0; k < f.length; k++) {
        starts.push(i)
        ends.push(i + c.length)
      }
    }
    i += c.length
  }
  return { out, starts, ends }
}

/** Where a passage the AI quoted stands in text: [start, end), or null. White space and character width do not count (a
 * mail is hard-wrapped); a quote shortened with … spans from its first part to its last (as schedules.py locate). */
export function locateQuote(text, quote) {
  const hay = fold(text)
  let first = null
  let last = null
  for (const part of quote.split(ELLIPSIS)) {
    const needle = fold(part).out
    if (!needle) continue
    const at = hay.out.indexOf(needle, last ?? 0)
    if (at < 0) return null
    first ??= at
    last = at + needle.length
  }
  return first == null ? null : [hay.starts[first], hay.ends[last - 1]]
}

/** Text with the passages of marks ([{id, quote}]) marked: { parts: [{text, href (the web address it is part of), ids (the
 * marks it is in)}], found (the ids that were found) }. Passages that overlap are marked as one, with all their ids. */
export function markText(text, marks) {
  text ??= ''
  const ranges = marks.map((m) => ({ id: m.id, pos: m.quote ? locateQuote(text, m.quote) : null })).filter((r) => r.pos)
  ranges.sort((a, b) => a.pos[0] - b.pos[0])
  const merged = []
  for (const r of ranges) {
    const last = merged.at(-1)
    if (last && r.pos[0] < last.end) {
      last.end = Math.max(last.end, r.pos[1])
      last.ids.push(r.id)
    } else {
      merged.push({ start: r.pos[0], end: r.pos[1], ids: [r.id] })
    }
  }
  const links = []
  const cuts = new Set([0, text.length])
  let at = 0
  linkParts(text).forEach((p, i) => {
    if (i % 2) links.push([at, at + p.length])
    at += p.length
    cuts.add(at)
  })
  for (const m of merged) cuts.add(m.start).add(m.end)
  const points = [...cuts].sort((a, b) => a - b)
  const parts = []
  for (let k = 1; k < points.length; k++) {
    const [from, to] = [points[k - 1], points[k]]
    if (from >= to) continue
    const link = links.find(([s, e]) => s <= from && from < e)
    const mark = merged.find((m) => m.start <= from && from < m.end)
    parts.push({ text: text.slice(from, to), href: link ? text.slice(...link) : null, ids: mark?.ids ?? null })
  }
  return { parts, found: new Set(ranges.map((r) => r.id)) }
}
