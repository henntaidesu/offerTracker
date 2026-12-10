<script setup>
// 使用手册: the user guide of docs/ (getting-started.<lang>.md and its screenshots), shown in the interface language.
// The same files are what GitHub shows; Vite bundles them into the build.
// The guide's own table of contents is left out: the page lists the headings beside the text instead.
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
const SUFFIX_LANG = Object.fromEntries(Object.entries(FILES).map(([k, v]) => [v, k]))
// relative links of the guide (../README.md) are opened where they live on GitHub
const REPO_DOCS = 'https://github.com/henntaidesu/offerTracker/blob/main/docs/'
const TOC_TITLES = new Set(['目次', '目录', 'contents', 'table of contents'])

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()

const html = ref('')
const headings = ref([])
const failed = ref('')
const activeId = ref('')
const zoomed = ref(null) // { src, alt } of the screenshot shown full size
const body = ref(null)
const toc = ref(null)

// ?lang= (the language links at the top of the guide) wins over the interface language
const lang = computed(() => (FILES[route.query.lang] ? route.query.lang : locale.value))

function docPath(code) {
  return `../../../docs/getting-started.${FILES[code] ?? 'ja'}.md`
}

function imageUrl(src) {
  return IMAGES[`../../../docs/${src.replace(/^\.\//, '')}`] ?? ''
}

function linkTarget(href) {
  if (href.startsWith('#')) return { href, external: false }
  const other = /^(?:\.\/)?getting-started\.([\w-]+)\.md$/.exec(href)
  if (other && SUFFIX_LANG[other[1]]) return { href: `/guide?lang=${SUFFIX_LANG[other[1]]}`, external: false }
  if (/^[a-z]+:/i.test(href)) return { href, external: true }
  return { href: new URL(href, REPO_DOCS).href, external: true }
}

async function load() {
  failed.value = ''
  try {
    const loader = DOCS[docPath(lang.value)] ?? DOCS[docPath('ja')]
    const source = await loader()
    const out = renderGuide(source, {
      image: imageUrl,
      link: linkTarget,
      alert: (type) => t(`guide.alert.${type}`, {}, { locale: lang.value }), // in the guide's language, not the interface's
      skip: (title) => TOC_TITLES.has(title.trim().toLowerCase()),
    })
    html.value = out.html
    headings.value = out.headings
  } catch (e) {
    failed.value = e?.message || String(e)
    html.value = ''
    headings.value = []
    return
  }
  await nextTick()
  if (route.hash) scrollToHash(route.hash, 'auto')
  else window.scrollTo({ top: 0 })
  onScroll()
}

// The screenshots come in after the text, and each one above a heading pushes it down: after a jump the heading is
// kept at the top while the guide changes size, until the reader scrolls or a few seconds have passed.
let pinned = ''
let pinTimer = 0
const unpin = () => { pinned = '' }
const resizes = new ResizeObserver(() => {
  if (pinned) document.getElementById(pinned)?.scrollIntoView({ block: 'start' })
})

function scrollToHash(hash, behavior = 'smooth') {
  let id = hash.replace(/^#/, '')
  try {
    id = decodeURIComponent(id)
  } catch {
    // a malformed hash is used as it is
  }
  const el = document.getElementById(id)
  if (!el) {
    // #目录 / #目次 / #contents: the guide's own contents section is left out, the page's contents list stands in
    if (TOC_TITLES.has(id.replace(/-/g, ' ').trim().toLowerCase())) showContents(behavior)
    return
  }
  el.scrollIntoView({ behavior, block: 'start' })
  pinned = id
  clearTimeout(pinTimer)
  pinTimer = setTimeout(unpin, 8000)
}

// beside the text the list stays in view (sticky), so the page goes back to the top; above the text (narrow window)
// the page scrolls to the list
function showContents(behavior) {
  unpin()
  const list = toc.value
  if (list && getComputedStyle(list).position !== 'sticky') list.scrollIntoView({ behavior, block: 'start' })
  else window.scrollTo({ top: 0, behavior })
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
    if (route.hash === href) scrollToHash(href)
    else router.replace({ query: route.query, hash: href })
  } else if (href.startsWith('/')) {
    e.preventDefault()
    router.push(href)
  }
}

function goTo(id) {
  const hash = `#${id}`
  if (route.hash === hash) scrollToHash(hash)
  else router.replace({ query: route.query, hash })
}

// the heading the reader is in: the last one whose top has passed the top of the window
function onScroll() {
  let current = headings.value[0]?.id ?? ''
  for (const h of headings.value) {
    const el = document.getElementById(h.id)
    if (el && el.getBoundingClientRect().top <= 96) current = h.id
    else if (el) break
  }
  activeId.value = current
}

function onKey(e) {
  if (e.key === 'Escape') zoomed.value = null
  else unpin() // arrow keys, Page Down, …: the reader scrolls
}

watch(lang, load)
watch(() => route.hash, (hash) => hash && nextTick(() => scrollToHash(hash)))
// keeps the current heading in view in the contents list; moves the list only (scrollIntoView would also stop a smooth
// scroll of the page that is under way)
watch(activeId, (id) => {
  const list = toc.value
  const a = list?.querySelector(`a[data-id="${CSS.escape(id)}"]`)
  if (!a) return
  if (a.offsetTop < list.scrollTop) list.scrollTop = a.offsetTop - 8
  else if (a.offsetTop + a.offsetHeight > list.scrollTop + list.clientHeight) {
    list.scrollTop = a.offsetTop + a.offsetHeight - list.clientHeight + 8
  }
})

const USER_SCROLL = ['wheel', 'touchstart', 'mousedown']

onMounted(() => {
  load()
  if (body.value) resizes.observe(body.value)
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKey)
  for (const ev of USER_SCROLL) window.addEventListener(ev, unpin, { passive: true })
})
onBeforeUnmount(() => {
  resizes.disconnect()
  clearTimeout(pinTimer)
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('keydown', onKey)
  for (const ev of USER_SCROLL) window.removeEventListener(ev, unpin)
})
</script>

<template>
  <div class="page guide-page">
    <div v-if="failed" class="card empty">{{ $t('guide.loadFailed', { message: failed }) }}</div>
    <div v-else class="layout">
      <!-- v-html: rendered by guideMarkdown.js, which escapes every piece of text of the file -->
      <article ref="body" class="doc" v-html="html" @click="onClick" />
      <aside v-if="headings.length" ref="toc" class="toc" :aria-label="$t('guide.toc')">
        <p class="toc-title">{{ $t('guide.toc') }}</p>
        <a
          v-for="h in headings"
          :key="h.id"
          :href="`#${h.id}`"
          :data-id="h.id"
          :class="['lv' + h.level, { on: h.id === activeId }]"
          @click.prevent="goTo(h.id)"
        >{{ h.text }}</a>
      </aside>
    </div>

    <div v-if="zoomed" class="zoom" role="dialog" :aria-label="zoomed.alt" @click="zoomed = null">
      <img :src="zoomed.src" :alt="zoomed.alt">
      <p v-if="zoomed.alt">{{ zoomed.alt }}</p>
      <button type="button" class="btn sm close" @click.stop="zoomed = null">{{ $t('guide.close') }}</button>
    </div>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: minmax(0, 860px) 230px; gap: 40px; justify-content: center; }
.toc {
  position: sticky; top: 24px; align-self: start;
  max-height: calc(100vh - 48px); overflow-y: auto;
  display: flex; flex-direction: column; gap: 1px;
  padding-left: 12px; border-left: 1px solid var(--border);
}
.toc-title { margin: 0 0 8px; color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .04em; }
.toc a {
  padding: 4px 8px; border-radius: var(--radius-sm);
  color: var(--text-2); font-size: 13px; line-height: 1.45;
}
.toc a.lv3 { padding-left: 20px; font-size: 12px; color: var(--muted); }
.toc a:hover { background: var(--surface-2); color: var(--text); }
.toc a.on { background: var(--accent-soft); color: var(--text); }

.zoom {
  position: fixed; inset: 0; z-index: 200;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
  padding: 32px; background: rgba(0, 0, 0, .82); cursor: zoom-out;
}
.zoom img { max-width: 100%; max-height: calc(100vh - 120px); border-radius: var(--radius); border: 1px solid var(--border-strong); }
.zoom p { margin: 0; color: var(--text-2); font-size: 13px; }
.zoom .close { position: absolute; top: 16px; right: 16px; }

/* no room beside the text: the contents list goes above it (the guide's own 目录 section is left out, see TOC_TITLES) */
@media (max-width: 1180px) {
  .layout { grid-template-columns: minmax(0, 860px); gap: 24px; }
  .toc {
    position: relative; order: -1; max-height: 40vh; /* relative: the links' offsetTop counts from the list */
    padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: 8px;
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
