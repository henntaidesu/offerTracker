<script setup>
// 使用手册: the user guide of docs/ (getting-started.<lang>.md and its screenshots), shown in the interface language.
// The same files are what GitHub shows; Vite bundles them into the build.
// The guide is shown one part at a time: a chapter's opening ("## …" up to its first "### …") with the list of its
// sections, or one section ("### …" up to the next heading of level 2 or 3). What comes before the first chapter (the
// title, the links to the other languages, the introduction) is for readers of the file on GitHub and is left out: the
// page shows the guide in the interface language.
// The contents list on the left shows the chapters; a chapter's sections are listed once it is opened.
// The guide's own table of contents is left out: the list on the left stands in for it.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { renderGuide } from '../guideMarkdown'

const DOCS = import.meta.glob('../../../docs/getting-started.*.md', { query: '?raw', import: 'default' })
const IMAGES = import.meta.glob('../../../docs/images/**/*.{png,jpg,jpeg,gif,webp,svg}', {
  eager: true, query: '?url', import: 'default',
})
// interface language -> the file's suffix; a language without its own guide falls back to Japanese
const FILES = { ja: 'ja', zh: 'zh-CN', en: 'en' }
// relative links of the guide (../README.md) are opened where they live on GitHub
const REPO_DOCS = 'https://github.com/henntaidesu/offerTracker/blob/main/docs/'
const TOC_TITLES = new Set(['目次', '目录', 'contents', 'table of contents'])

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()

const failed = ref('')
// the parts of the guide in reading order: { key, level (2 chapter, 3 section), chapter, html }
const parts = ref([])
// every id inside the guide -> the key of the part that holds it
const where = ref(new Map())
// chapters for the contents list: { id, text, sections: [{ id, text }] }
const chapters = ref([])
const expanded = ref(new Set())
const zoomed = ref(null) // { src, alt } of the screenshot shown full size
const body = ref(null)
const toc = ref(null)

const lang = computed(() => locale.value)

function docPath(code) {
  return `../../../docs/getting-started.${FILES[code] ?? 'ja'}.md`
}

function imageUrl(src) {
  return IMAGES[`../../../docs/${src.replace(/^\.\//, '')}`] ?? ''
}

function linkTarget(href) {
  if (href.startsWith('#')) return { href, external: false }
  if (/^[a-z]+:/i.test(href)) return { href, external: true }
  return { href: new URL(href, REPO_DOCS).href, external: true }
}

function hashId(hash) {
  const id = (hash || '').replace(/^#/, '')
  try {
    return decodeURIComponent(id)
  } catch {
    return id // a malformed hash is used as it is
  }
}

// cuts the rendered guide at its "##" and "###" headings
function split(html, headings) {
  const root = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html').body.firstElementChild
  const list = [{ key: '', level: 1, chapter: '', nodes: [] }]
  let chapter = ''
  for (const node of [...root.childNodes]) {
    const tag = node.nodeType === 1 ? node.tagName : ''
    if (tag === 'H2' || tag === 'H3') {
      if (tag === 'H2') chapter = node.id
      list.push({ key: node.id, level: tag === 'H2' ? 2 : 3, chapter, nodes: [] })
    }
    list.at(-1).nodes.push(node)
  }
  const ids = new Map()
  const out = list.slice(1).map(({ nodes, ...part }) => {
    while (nodes.length && (nodes.at(-1).nodeType !== 1 || nodes.at(-1).tagName === 'HR')) nodes.pop() // the rule between chapters
    for (const n of nodes) {
      if (n.nodeType !== 1) continue
      if (n.id) ids.set(n.id, part.key)
      for (const el of n.querySelectorAll('[id]')) ids.set(el.id, part.key)
    }
    return { ...part, html: nodes.map((n) => (n.nodeType === 1 ? n.outerHTML : n.textContent)).join('') }
  })
  const tree = []
  for (const h of headings) {
    if (h.level === 2) tree.push({ id: h.id, text: h.text, sections: [] })
    else tree.at(-1)?.sections.push({ id: h.id, text: h.text })
  }
  return { out, ids, tree }
}

async function load() {
  failed.value = ''
  try {
    const loader = DOCS[docPath(lang.value)] ?? DOCS[docPath('ja')]
    const source = await loader()
    const rendered = renderGuide(source, {
      image: imageUrl,
      link: linkTarget,
      alert: (type) => t(`guide.alert.${type}`, {}, { locale: lang.value }), // in the guide's language, not the interface's
      skip: (title) => TOC_TITLES.has(title.trim().toLowerCase()),
    })
    const { out, ids, tree } = split(rendered.html, rendered.headings)
    parts.value = out
    where.value = ids
    chapters.value = tree
  } catch (e) {
    failed.value = e?.message || String(e)
    parts.value = []
    chapters.value = []
    return
  }
  show(route.hash, 'auto')
}

// the part the address points at; #目录 / #contents and anything unknown show the first chapter
const current = computed(() => {
  const key = where.value.get(hashId(route.hash)) ?? ''
  return parts.value.find((p) => p.key === key) ?? parts.value[0] ?? null
})
const index = computed(() => parts.value.indexOf(current.value))
const prev = computed(() => (index.value > 0 ? parts.value[index.value - 1] : null))
const next = computed(() => (index.value >= 0 ? parts.value[index.value + 1] ?? null : null))
const chapterOf = (part) => chapters.value.find((c) => c.id === part?.chapter) ?? null
const currentChapter = computed(() => chapterOf(current.value))
// below a chapter's opening: its sections
const children = computed(() => (current.value?.level === 2 ? currentChapter.value?.sections ?? [] : []))

// the page's own words follow the guide's language, like the alert titles
const g = (key) => t(`guide.${key}`, {}, { locale: lang.value })

function titleOf(part) {
  if (!part) return ''
  const c = chapterOf(part)
  return part.level === 2 ? c?.text ?? '' : c?.sections.find((s) => s.id === part.key)?.text ?? ''
}

// The screenshots come in after the text, and each one above a heading pushes it down: after a jump to a heading
// inside the part, it is kept at the top while the part changes size, until the reader scrolls or a few seconds pass.
let pinned = ''
let shownChapter = null // the chapter of the part shown last (null: none shown yet)
let pinTimer = 0
const unpin = () => { pinned = '' }
const resizes = new ResizeObserver(() => {
  if (pinned) document.getElementById(pinned)?.scrollIntoView({ block: 'start' })
})

// shows the part of the hash: from its top, or at the heading the hash names inside it
async function show(hash, behavior = 'smooth') {
  const id = hashId(hash)
  // entering another chapter folds the others; within a chapter, what the reader unfolded stays as it is
  const chapter = currentChapter.value?.id ?? ''
  if (chapter !== shownChapter) {
    shownChapter = chapter
    expanded.value = new Set(chapter ? [chapter] : [])
  }
  await nextTick()
  unpin()
  const el = id && id !== current.value?.key ? document.getElementById(id) : null
  if (el && body.value?.contains(el)) {
    el.scrollIntoView({ behavior, block: 'start' })
    pinned = id
    clearTimeout(pinTimer)
    pinTimer = setTimeout(unpin, 8000)
  } else {
    window.scrollTo({ top: 0 })
  }
  const link = toc.value?.querySelector('a.on')
  if (link) {
    const list = toc.value
    if (link.offsetTop < list.scrollTop || link.offsetTop + link.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = link.offsetTop - list.clientHeight / 3
    }
  }
}

function goTo(id) {
  const hash = id ? `#${id}` : ''
  if (route.hash === hash) show(hash)
  else router.push({ hash })
}

function toggle(id) {
  const set = new Set(expanded.value)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  expanded.value = set
}

// a chapter's name opens the chapter (and lists its sections); on the open chapter it folds or unfolds the list
function openChapter(c) {
  if (current.value?.key === c.id) toggle(c.id)
  else goTo(c.id)
}

// links inside the guide: #anchors and the other languages stay on this page
function onClick(e) {
  const img = e.target.closest('img')
  if (img && body.value?.contains(img)) {
    zoomed.value = { src: img.getAttribute('src'), alt: img.getAttribute('alt') || '' }
    return
  }
  const a = e.target.closest('a')
  if (!a || a.target === '_blank') return
  const href = a.getAttribute('href') || ''
  if (href.startsWith('#')) {
    e.preventDefault()
    goTo(hashId(href))
  } else if (href.startsWith('/')) {
    e.preventDefault()
    router.push(href)
  }
}

function onKey(e) {
  if (e.key === 'Escape') zoomed.value = null
  else unpin() // arrow keys, Page Down, …: the reader scrolls
}

watch(lang, load)
watch(() => route.hash, (hash) => show(hash))

const USER_SCROLL = ['wheel', 'touchstart', 'mousedown']

onMounted(() => {
  load()
  if (body.value) resizes.observe(body.value)
  window.addEventListener('keydown', onKey)
  for (const ev of USER_SCROLL) window.addEventListener(ev, unpin, { passive: true })
})
onBeforeUnmount(() => {
  resizes.disconnect()
  clearTimeout(pinTimer)
  window.removeEventListener('keydown', onKey)
  for (const ev of USER_SCROLL) window.removeEventListener(ev, unpin)
})
</script>

<template>
  <div class="page guide-page">
    <div v-if="failed" class="card empty">{{ $t('guide.loadFailed', { message: failed }) }}</div>
    <div v-else class="layout">
      <nav v-if="chapters.length" ref="toc" class="toc" :aria-label="g('toc')">
        <p class="toc-title">{{ g('toc') }}</p>
        <div v-for="c in chapters" :key="c.id" class="chapter">
          <div :class="['ch-row', { open: currentChapter?.id === c.id }]">
            <button
              v-if="c.sections.length"
              type="button"
              class="caret"
              :aria-expanded="expanded.has(c.id)"
              :aria-label="g(expanded.has(c.id) ? 'collapse' : 'expand')"
              @click="toggle(c.id)"
            >{{ expanded.has(c.id) ? '▾' : '▸' }}</button>
            <span v-else class="caret" />
            <a
              :href="`#${c.id}`"
              :class="['lv2', { on: current?.key === c.id }]"
              @click.prevent="openChapter(c)"
            >{{ c.text }}</a>
          </div>
          <div v-if="expanded.has(c.id)" class="sections">
            <a
              v-for="s in c.sections"
              :key="s.id"
              :href="`#${s.id}`"
              :class="['lv3', { on: current?.key === s.id }]"
              @click.prevent="goTo(s.id)"
            >{{ s.text }}</a>
          </div>
        </div>
      </nav>

      <div class="guide-main">
        <p v-if="current?.level === 3 && currentChapter" class="crumb">
          <a :href="`#${currentChapter.id}`" @click.prevent="goTo(currentChapter.id)">{{ currentChapter.text }}</a>
        </p>
        <!-- v-html: rendered by guideMarkdown.js, which escapes every piece of text of the file -->
        <article ref="body" class="doc" v-html="current?.html ?? ''" @click="onClick" />

        <div v-if="children.length" class="children">
          <p class="children-title">{{ g('sections') }}</p>
          <a v-for="c in children" :key="c.id" :href="`#${c.id}`" @click.prevent="goTo(c.id)">{{ c.text }}</a>
        </div>

        <div v-if="prev || next" class="pager">
          <a v-if="prev" class="prev" :href="`#${prev.key}`" @click.prevent="goTo(prev.key)">
            <span>{{ g('prev') }}</span>{{ titleOf(prev) }}
          </a>
          <span v-else />
          <a v-if="next" class="next" :href="`#${next.key}`" @click.prevent="goTo(next.key)">
            <span>{{ g('next') }}</span>{{ titleOf(next) }}
          </a>
        </div>
      </div>
    </div>

    <div v-if="zoomed" class="zoom" role="dialog" :aria-label="zoomed.alt" @click="zoomed = null">
      <img :src="zoomed.src" :alt="zoomed.alt">
      <p v-if="zoomed.alt">{{ zoomed.alt }}</p>
      <button type="button" class="btn sm close" @click.stop="zoomed = null">{{ $t('guide.close') }}</button>
    </div>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: 260px minmax(0, 860px); gap: 40px; justify-content: center; }
.toc {
  position: sticky; top: 24px; align-self: start;
  max-height: calc(100vh - 48px); overflow-y: auto;
  display: flex; flex-direction: column; gap: 1px;
  padding-right: 12px; border-right: 1px solid var(--border);
}
.toc-title { margin: 0 0 8px; color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .04em; }
.toc a {
  display: block; padding: 5px 8px; border-radius: var(--radius-sm);
  color: var(--text-2); font-size: 13px; line-height: 1.45;
}
.ch-row { display: flex; align-items: flex-start; gap: 2px; }
.ch-row a { flex: 1; min-width: 0; }
.ch-row.open a.lv2 { color: var(--text); font-weight: 600; }
.caret {
  flex: none; width: 20px; height: 28px; padding: 0;
  background: none; border: 0; color: var(--muted); font-size: 13px; cursor: pointer;
}
button.caret:hover { color: var(--text); }
.sections { display: flex; flex-direction: column; gap: 1px; margin: 1px 0 6px 22px; padding-left: 8px; border-left: 1px solid var(--border); }
.toc a.lv3 { font-size: 12px; color: var(--muted); }
.toc a:hover { background: var(--surface-2); color: var(--text); }
.toc a.on { background: var(--accent-soft); color: var(--text); }

.guide-main { min-width: 0; }
.crumb { margin: 0 0 6px; font-size: 12px; }
.crumb a { color: var(--muted); }
.crumb a:hover { color: var(--accent); }
.children { display: flex; flex-direction: column; gap: 2px; margin: 20px 0 0; padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius); }
.children-title { margin: 0 0 6px; color: var(--muted); font-size: 12px; font-weight: 600; }
.children a { padding: 5px 8px; border-radius: var(--radius-sm); color: var(--accent); font-size: 14px; }
.children a:hover { background: var(--surface-2); }
.pager { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 32px 0 8px; padding-top: 20px; border-top: 1px solid var(--border); }
.pager a {
  display: flex; flex-direction: column; gap: 2px; padding: 10px 14px;
  border: 1px solid var(--border); border-radius: var(--radius); color: var(--text); font-size: 14px;
}
.pager a span { color: var(--muted); font-size: 12px; }
.pager a:hover { border-color: var(--accent); }
.pager .next { text-align: right; }

.zoom {
  position: fixed; inset: 0; z-index: 200;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
  padding: 32px; background: rgba(0, 0, 0, .82); cursor: zoom-out;
}
.zoom img { max-width: 100%; max-height: calc(100vh - 120px); border-radius: var(--radius); border: 1px solid var(--border-strong); }
.zoom p { margin: 0; color: var(--text-2); font-size: 13px; }
.zoom .close { position: absolute; top: 16px; right: 16px; }

/* no room beside the text: the contents list goes above it */
@media (max-width: 1000px) {
  .layout { grid-template-columns: minmax(0, 860px); gap: 16px; }
  .toc {
    position: relative; top: auto; max-height: 45vh; /* relative: the links' offsetTop counts from the list */
    padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: 12px;
  }
}
</style>

<style>
/* the rendered guide (v-html: scoped styles do not reach it) */
.guide-page .doc { min-width: 0; color: var(--text-2); font-size: 14px; line-height: 1.75; }
.guide-page .doc > :first-child { margin-top: 0; }
.guide-page .doc h1, .guide-page .doc h2, .guide-page .doc h3, .guide-page .doc h4 { color: var(--text); scroll-margin-top: 20px; }
.guide-page .toc { scroll-margin-top: 20px; }
.guide-page .doc h1 { font-size: 24px; margin: 0 0 12px; }
.guide-page .doc h2 { font-size: 19px; margin: 40px 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }
.guide-page .doc h3 { font-size: 16px; margin: 28px 0 10px; }
.guide-page .doc h4 { font-size: 14px; margin: 22px 0 8px; }
.guide-page .doc p { margin: 0 0 12px; }
.guide-page .doc strong { color: var(--text); font-weight: 600; }
.guide-page .doc a { color: var(--accent); }
.guide-page .doc a:hover { text-decoration: underline; }
.guide-page .doc hr { border: 0; border-top: 1px solid var(--border); margin: 32px 0; }
.guide-page .doc ul, .guide-page .doc ol { margin: 0 0 14px; padding-left: 24px; }
.guide-page .doc li { margin: 4px 0; }
.guide-page .doc li > p { margin: 0 0 8px; }
.guide-page .doc li > pre, .guide-page .doc li > p > img { margin-bottom: 10px; }
.guide-page .doc code {
  padding: 1px 6px; border-radius: 4px; background: var(--surface-3); color: var(--text);
  font: 12.5px var(--mono);
}
.guide-page .doc pre {
  margin: 0 0 14px; padding: 12px 14px; overflow-x: auto;
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-sm);
}
.guide-page .doc pre code { padding: 0; background: none; font-size: 12.5px; line-height: 1.6; }
.guide-page .doc img {
  display: block; max-width: 100%; height: auto; margin: 6px 0;
  border: 1px solid var(--border); border-radius: var(--radius); cursor: zoom-in;
}
.guide-page .doc .table-wrap { margin: 0 0 16px; overflow-x: auto; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.guide-page .doc table { width: 100%; border-collapse: collapse; font-size: 13px; }
.guide-page .doc th, .guide-page .doc td { padding: 8px 12px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--border); }
.guide-page .doc th { background: var(--surface-2); color: var(--text); font-weight: 600; white-space: nowrap; }
.guide-page .doc tr:last-child td { border-bottom: 0; }
.guide-page .doc blockquote { margin: 0 0 14px; padding: 4px 14px; border-left: 3px solid var(--border-strong); color: var(--muted); }
.guide-page .doc .alert {
  --c: var(--accent);
  margin: 0 0 16px; padding: 10px 14px;
  border-left: 3px solid var(--c); border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  background: color-mix(in srgb, var(--c) 8%, transparent);
}
.guide-page .doc .alert > :last-child { margin-bottom: 0; }
.guide-page .doc .alert-title { margin: 0 0 4px; color: var(--c); font-weight: 600; font-size: 13px; }
.guide-page .doc .alert.tip { --c: var(--ok); }
.guide-page .doc .alert.important { --c: #a78bfa; }
.guide-page .doc .alert.warning { --c: var(--warn); }
.guide-page .doc .alert.caution { --c: var(--danger); }

@media (max-width: 760px) {
  /* below the two-row top bar of narrow windows (App.vue) */
  .guide-page .doc h1, .guide-page .doc h2, .guide-page .doc h3, .guide-page .doc h4,
  .guide-page .toc { scroll-margin-top: 120px; }
}
</style>
