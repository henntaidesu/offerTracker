<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import MediaViewer from './MediaViewer.vue'
import { DOC_ACCEPT, docKind, docLabel, docMime, isDoc } from '../docTypes'

// 其他资料 of the entry sheet page: images, videos and documents kept for every company (成绩证明, 证件照, 简历 PDF, ...).
// The page keeps the list (its tab shows the count); every upload answers with the whole list
const files = defineModel('files', { type: Array, required: true })
const { t } = useI18n()

const ACCEPT = `image/png,image/jpeg,image/gif,image/webp,image/bmp,video/*,audio/*,.mkv,.m4a,${DOC_ACCEPT}`
// the server checks the exact type (es_files.upload_file)
const uploadable = (f) => /^(image|video|audio)\//.test(f.type) || !!docMime(f)
const isVideo = (f) => f.mime.startsWith('video/')
const isAudio = (f) => f.mime.startsWith('audio/')
// a document goes up with the type of its extension: browsers name some of them differently or not at all
const typed = (f) => (docMime(f) ? new File([f], f.name, { type: docMime(f) }) : f)

const fileInput = ref(null)
const uploading = ref(false)
const progress = ref(null) // {index, count, loaded, totalBytes, doneBytes}
const pct = computed(() => {
  const p = progress.value
  return p ? Math.min(100, Math.round(((p.doneBytes + p.loaded) / Math.max(1, p.totalBytes)) * 100)) : 0
})
const dragging = ref(false)
const viewing = ref(null) // the file open in the MediaViewer (its AI 分析 is there)
const analyzing = ref(false) // opened from the tile's AI 分析 button: the viewer starts the analysis itself

function fmtSize(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}

async function upload(list) {
  const picked = [...list].filter(uploadable)
  if (!picked.length) {
    if (list.length) toast(t('backend.errors.image_type'), 'err')
    return
  }
  if (uploading.value) return
  uploading.value = true
  const totalBytes = picked.reduce((n, f) => n + f.size, 0)
  let done = 0
  let doneBytes = 0
  try {
    for (const f of picked) {
      progress.value = { index: done + 1, count: picked.length, loaded: 0, totalBytes, doneBytes }
      files.value = await api.uploadEsFile(typed(f), (loaded) => {
        if (progress.value) progress.value.loaded = loaded
      })
      done++
      doneBytes += f.size
    }
    toast(t('offerDetail.images.uploaded', { n: done }, done))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    uploading.value = false
    progress.value = null
  }
}

function onPick(e) {
  upload(e.target.files)
  e.target.value = '' // picking the same file again still fires change
}

function onDrop(e) {
  dragging.value = false
  upload(e.dataTransfer.files)
}

// Ctrl + V on this tab pastes a screenshot, unless the focus is in a text box
function onPaste(e) {
  if (e.target.closest?.('input, textarea, [contenteditable]')) return
  const pasted = [...(e.clipboardData?.files ?? [])]
  if (pasted.some((f) => f.type.startsWith('image/'))) {
    e.preventDefault()
    upload(pasted)
  }
}
onMounted(() => document.addEventListener('paste', onPaste))
onBeforeUnmount(() => document.removeEventListener('paste', onPaste))

// the MediaViewer finished an AI 分析: the tile gets its 已分析 mark
function markAnalyzed(id) {
  files.value = files.value.map((f) => (f.id === id ? { ...f, analyzed: true } : f))
}

// the viewer was closed while its analysis still runs: keep checking that file, so its tile gets the mark when it ends
const running = ref(new Set())
const watching = new Map() // file id -> timer
let unmounted = false
function setRunning(id, on) {
  const next = new Set(running.value)
  on ? next.add(id) : next.delete(id)
  running.value = next
}
function watchAnalysis(id) {
  if (watching.has(id)) return
  const check = async () => {
    try {
      const a = await api.getEsFileAnalysis(id)
      if (unmounted) return
      if (a.job && files.value.some((f) => f.id === id)) {
        setRunning(id, true)
        return watching.set(id, setTimeout(check, 3000))
      }
      if (a.result) markAnalyzed(id)
    } catch {}
    watching.delete(id)
    setRunning(id, false)
  }
  watching.set(id, setTimeout(check, 0))
}
onBeforeUnmount(() => {
  unmounted = true
  watching.forEach((timer) => clearTimeout(timer))
})

function closeViewer() {
  const f = viewing.value
  viewing.value = null
  analyzing.value = false
  if (f && files.value.some((x) => x.id === f.id && !x.analyzed)) watchAnalysis(f.id)
}

async function remove(f) {
  if (!(await confirmDialog(t('entrySheet.files.deleteConfirm', { name: f.name }), { title: t('common.delete'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteEsFile(f.id)
    files.value = files.value.filter((x) => x.id !== f.id)
    if (viewing.value?.id === f.id) {
      viewing.value = null
      analyzing.value = false
    }
    toast(t('offerDetail.images.deleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <section
    class="card files" :class="{ drag: dragging }"
    @dragover.prevent="dragging = true" @dragleave.self="dragging = false" @drop.prevent="onDrop"
  >
    <div class="head">
      <p class="muted intro">{{ $t('entrySheet.files.intro') }}</p>
      <button class="btn sm" :disabled="uploading" @click="fileInput.click()">
        {{ uploading ? `${$t('offerDetail.images.uploading')} ${pct}%` : '+ ' + $t('offerDetail.images.add') }}
      </button>
      <input ref="fileInput" type="file" :accept="ACCEPT" multiple hidden @change="onPick" />
    </div>

    <div v-if="progress" class="progress">
      <span class="muted">{{ $t('offerDetail.images.progress', { i: progress.index, n: progress.count }) }}</span>
      <div class="bar"><span :style="{ width: pct + '%' }" /></div>
    </div>

    <div v-if="files.length" class="grid">
      <div v-for="f in files" :key="f.id" class="tile" :title="f.name">
        <button class="thumb" type="button" @click="viewing = f">
          <span v-if="isDoc(f.mime)" class="ext" :class="docKind(f.mime)">{{ docLabel(f) }}</span>
          <span v-else-if="isAudio(f)" class="note">♪</span>
          <template v-else-if="isVideo(f)">
            <video :src="api.esFileUrl(f.id) + '#t=0.5'" preload="metadata" muted draggable="false" />
            <span class="play" aria-hidden="true">▶</span>
          </template>
          <img v-else :src="api.esFileUrl(f.id)" :alt="f.name" loading="lazy" draggable="false" />
        </button>
        <span v-if="f.analyzed" class="done">✦ {{ $t('offerDetail.images.analyzed') }}</span>
        <span v-else-if="running.has(f.id)" class="done">{{ $t('offerDetail.images.analyzing') }}</span>
        <button v-else class="ai" type="button" @click="analyzing = true; viewing = f">✦ {{ $t('offerDetail.media.analyze') }}</button>
        <div class="meta">
          <span class="name">{{ f.name || '—' }}</span>
          <span class="muted num size">{{ fmtSize(f.size) }}</span>
          <button class="trash" type="button" :title="$t('common.delete')" :aria-label="$t('common.delete')" @click="remove(f)">✕</button>
        </div>
      </div>
    </div>
    <button v-else class="drop" type="button" :disabled="uploading" @click="fileInput.click()">{{ $t('entrySheet.files.hint') }}</button>

    <MediaViewer
      v-if="viewing" :media="viewing" es :autostart="analyzing"
      @close="closeViewer" @analyzed="markAnalyzed" @delete="remove(viewing)" @saved="files = $event"
    />
  </section>
</template>

<style scoped>
.files { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.files.drag { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.head { display: flex; align-items: center; gap: 12px; }
.intro { flex: 1; margin: 0; font-size: 13px; }

.progress { display: flex; align-items: center; gap: 10px; font-size: 12px; }
.bar { flex: 1; height: 6px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); overflow: hidden; }
.bar > span { display: block; height: 100%; background: var(--accent); border-radius: inherit; transition: width .2s ease; }

.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
.tile { position: relative; display: flex; flex-direction: column; min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-sm); overflow: hidden; background: var(--surface-2); }
.thumb { position: relative; aspect-ratio: 4 / 3; display: grid; place-items: center; padding: 0; border: 0; background: none; cursor: zoom-in; }
.thumb img, .thumb video { width: 100%; height: 100%; object-fit: cover; display: block; }
.thumb video { background: #000; }
.play {
  position: absolute; left: 50%; top: 50%; width: 40px; height: 40px; margin: -20px 0 0 -20px; border-radius: 50%;
  background: rgb(0 0 0 / 0.55); color: #fff; font-size: 15px; display: grid; place-items: center; padding-left: 3px; pointer-events: none;
}
.note { font-size: 34px; color: var(--accent); }
.ext { padding: 6px 12px; border-radius: 6px; font: 700 14px var(--font); color: #fff; background: var(--muted); }
.ext.pdf { background: #d93025; }
.ext.word { background: #2b579a; }
.ext.excel { background: #217346; }
.ext.ppt { background: #c43e1c; }
.meta { display: flex; align-items: center; gap: 6px; padding: 6px 4px 6px 10px; border-top: 1px solid var(--border); background: var(--surface); font-size: 12px; }
.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
.size { font-size: 11px; white-space: nowrap; }
.trash { display: grid; place-items: center; width: 24px; height: 24px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--muted); cursor: pointer; }
.trash:hover { background: var(--danger-soft); color: var(--danger); }

.drop {
  width: 100%; padding: 48px 12px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm);
  background: none; color: var(--muted); font: 13px var(--font); cursor: pointer;
}
.drop:hover { color: var(--text); border-color: var(--accent); }
.ai {
  position: absolute; left: 6px; top: 6px; padding: 3px 10px; border: 0; border-radius: 4px; font: 600 12px var(--font);
  background: var(--accent); color: #fff; cursor: pointer;
}
.ai:hover { filter: brightness(1.1); }
.done {
  position: absolute; left: 4px; top: 4px; padding: 1px 6px; border-radius: 4px; font-size: 11px;
  background: rgb(0 0 0 / 0.65); color: #fff; pointer-events: none;
}
</style>
