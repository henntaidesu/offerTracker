<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import MediaViewer from './MediaViewer.vue'
import DocViewer from './DocViewer.vue'
import PersonaDialog from './PersonaDialog.vue'
import { DOC_ACCEPT, docKind, docLabel, docMime, isDoc } from '../docTypes'

const props = defineProps({ offer: { type: Object, required: true } })
// every change answers with the whole offer (delete image: nothing); the page keeps the offer
const emit = defineEmits(['update:offer'])
const { t } = useI18n()

const DRAG_TYPE = 'application/x-offer-image' // dataTransfer type of a thumbnail dragged to another group
// videos, audio recordings and documents (PDF, Word, ...) sit among the images; the server checks the exact type (main.upload_image)
const uploadable = (f) => /^(image|video|audio)\//.test(f.type) || !!docMime(f)
// a document goes up with the type of its extension: browsers name some of them differently or not at all
const typed = (f) => (docMime(f) ? new File([f], f.name, { type: docMime(f) }) : f)
const isMedia = (img) => /^(video|audio)\//.test(img.mime)

// 未分组 first (only when it has images, or there is no group yet), then the groups in creation order
const sections = computed(() => {
  const { images, image_groups: groups } = props.offer
  const loose = images.filter((i) => i.group_id == null)
  return [
    ...(loose.length || !groups.length ? [{ id: null, name: t('offerDetail.images.ungrouped'), images: loose }] : []),
    ...groups.map((g) => ({ ...g, images: images.filter((i) => i.group_id === g.id) })),
  ]
})

// the group that paste / the header 上传 button / a drop outside any group upload into; set by clicking a group
const target = ref(null)

const fileInput = ref(null)
const uploading = ref(false)
// the upload under way: which file of how many, and bytes sent of this file / of all of them
const progress = ref(null) // {group, index, count, name, loaded, size, doneBytes, totalBytes}
const pct = computed(() => {
  const p = progress.value
  return p ? Math.min(100, Math.round(((p.doneBytes + p.loaded) / Math.max(1, p.totalBytes)) * 100)) : 0
})
const filePct = computed(() => {
  const p = progress.value
  return p ? Math.min(100, Math.round((p.loaded / Math.max(1, p.size)) * 100)) : 0
})
function fmtSize(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}
const dragOver = ref(undefined) // section id under a drag (null = 未分组), undefined = none
const viewing = ref(null) // the file open in the MediaViewer (its AI 分析 and 删除 are there, not on the thumbnail)
const analyzing = ref(false) // opened from the thumbnail's AI 分析 button: the viewer starts the analysis itself

async function upload(files, groupId) {
  const images = [...files].filter(uploadable)
  if (!images.length || uploading.value) return
  uploading.value = true
  target.value = groupId
  let done = 0
  const totalBytes = images.reduce((n, f) => n + f.size, 0)
  let doneBytes = 0
  try {
    for (const f of images) {
      progress.value = { group: groupId, index: done + 1, count: images.length, name: f.name, loaded: 0, size: f.size, doneBytes, totalBytes }
      const offer = await api.uploadImage(props.offer.id, typed(f), groupId, (loaded) => {
        if (progress.value) progress.value.loaded = loaded
      })
      emit('update:offer', offer)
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

let pickGroup = null
function pick(groupId) {
  pickGroup = groupId
  fileInput.value.click()
}
function onPick(e) {
  upload(e.target.files, pickGroup)
  e.target.value = '' // picking the same file again still fires change
}

function onDrop(e, groupId) {
  dragOver.value = undefined
  const id = e.dataTransfer.getData(DRAG_TYPE)
  if (id) move(Number(id), groupId)
  else upload(e.dataTransfer.files, groupId)
}

// Ctrl + V anywhere on the 图片 tab pastes a screenshot into the target group, unless the focus is in a text box
function onPaste(e) {
  if (e.target.closest?.('input, textarea, [contenteditable]')) return
  const files = [...(e.clipboardData?.files ?? [])]
  if (files.some((f) => f.type.startsWith('image/'))) {
    e.preventDefault()
    upload(files, target.value)
  }
}
onMounted(() => document.addEventListener('paste', onPaste))
onBeforeUnmount(() => document.removeEventListener('paste', onPaste))

async function move(imageId, groupId) {
  const img = props.offer.images.find((i) => i.id === imageId)
  if (!img || img.group_id === groupId) return
  try {
    emit('update:offer', await api.moveImage(imageId, groupId))
    if (viewing.value?.id === imageId) viewing.value = { ...viewing.value, group_id: groupId }
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function remove(img) {
  if (!(await confirmDialog(t('offerDetail.images.deleteConfirm'), { title: t('offerDetail.images.deleteTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteImage(img.id)
    emit('update:offer', { ...props.offer, images: props.offer.images.filter((x) => x.id !== img.id) })
    if (viewing.value?.id === img.id) {
      viewing.value = null
      analyzing.value = false
    }
    toast(t('offerDetail.images.deleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// group name editing: newName is the 新建分组 box, editing / editName rename one group in place
const newName = ref(null)
const editing = ref(undefined) // id of the group being renamed; undefined = none (null is 未分组, which is never renamed)
const editName = ref('')
const newInput = ref(null)

async function openNew() {
  newName.value = ''
  await nextTick()
  newInput.value?.focus()
}

async function createGroup() {
  const name = newName.value.trim()
  if (!name) return
  try {
    const offer = await api.createImageGroup(props.offer.id, name)
    emit('update:offer', offer)
    target.value = offer.image_groups.at(-1).id
    newName.value = null
  } catch (e) {
    toast(e.message, 'err')
  }
}

function startRename(s) {
  editing.value = s.id
  editName.value = s.name
}

async function saveRename() {
  const id = editing.value
  if (id === undefined) return // Enter / Esc already closed the box; its blur comes after
  const name = editName.value.trim()
  editing.value = undefined
  if (!name || name === props.offer.image_groups.find((g) => g.id === id)?.name) return
  try {
    emit('update:offer', await api.renameImageGroup(id, name))
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function removeGroup(s) {
  if (!(await confirmDialog(t('offerDetail.images.deleteGroupConfirm', { name: s.name }), { title: t('offerDetail.images.deleteGroup'), okText: t('common.delete'), danger: true }))) return
  try {
    emit('update:offer', await api.deleteImageGroup(s.id))
    if (target.value === s.id) target.value = null
    toast(t('offerDetail.images.groupDeleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

const focusInput = (el) => el?.focus()

// the MediaViewer finished an AI 分析: the thumbnail gets its 已分析 mark
function markAnalyzed(id) {
  emit('update:offer', { ...props.offer, images: props.offer.images.map((i) => (i.id === id ? { ...i, analyzed: true } : i)) })
}

// the viewer was closed while its analysis still runs: keep checking that file, so its thumbnail gets the mark when it ends
const watching = new Map() // image id -> timer
let unmounted = false
function watchAnalysis(id) {
  if (watching.has(id)) return
  const check = async () => {
    try {
      const a = await api.getMediaAnalysis(id)
      if (unmounted) return
      if (a.job && props.offer.images.some((i) => i.id === id)) return watching.set(id, setTimeout(check, 3000))
      if (a.result) markAnalyzed(id)
    } catch {}
    watching.delete(id)
    setRunning(id, false)
  }
  watching.set(id, setTimeout(check, 0))
}

// 一键分析: every file without an analysis is started at once (the server transcribes one video at a time, the rest
// wait their turn); each thumbnail shows 分析中 until its run ends
const running = ref(new Set()) // image ids started from here and not ended yet
function setRunning(id, on) {
  const next = new Set(running.value)
  on ? next.add(id) : next.delete(id)
  running.value = next
}
const pending = computed(() => props.offer.images.filter((i) => !i.analyzed && !isDoc(i.mime) && !running.value.has(i.id)))
const startingAll = ref(false)
async function analyzeAll() {
  startingAll.value = true
  try {
    for (const img of [...pending.value]) {
      try {
        await api.analyzeMedia(img.id)
      } catch (e) {
        if (e.status !== 409) { // 409 = already running (e.g. started in the viewer): just wait for it, too
          toast(`${img.name || ''} ${e.message}`.trim(), 'err')
          continue
        }
      }
      setRunning(img.id, true)
      watchAnalysis(img.id)
    }
  } finally {
    startingAll.value = false
  }
}
onBeforeUnmount(() => {
  unmounted = true
  watching.forEach((timer) => clearTimeout(timer))
})

// 人物像: the 適性検査 screenshots of a group read together (PersonaDialog); its run may analyze pictures not analyzed yet
const persona = ref(null) // {id, name, autostart} of the group whose dialog is open
const hasPictures = (s) => s.images.some((i) => i.mime.startsWith('image/'))
function openPersona(groupId, autostart = false) {
  const s = sections.value.find((x) => x.id === groupId)
  persona.value = { id: groupId, name: s?.name ?? t('offerDetail.images.ungrouped'), autostart }
}
async function personaDone() {
  try {
    emit('update:offer', { ...props.offer, ...(await api.listImages(props.offer.id)) })
  } catch {}
}

function closeViewer() {
  const img = viewing.value
  viewing.value = null
  analyzing.value = false
  if (img && props.offer.images.some((i) => i.id === img.id && !i.analyzed)) watchAnalysis(img.id)
}
</script>

<template>
  <div class="card" @dragover.prevent @drop.prevent="onDrop($event, target)">
    <div class="card-head">
      <h2>{{ $t('offerDetail.images.title') }} <span v-if="offer.images.length" class="muted num cnt">{{ offer.images.length }}</span></h2>
      <div class="tools">
        <form v-if="newName !== null" class="new-group" @submit.prevent="createGroup">
          <input ref="newInput" v-model="newName" class="input" maxlength="100" :placeholder="$t('offerDetail.images.groupName')" @keydown.esc="newName = null" />
          <button class="btn primary sm" :disabled="!newName.trim()">{{ $t('common.confirm') }}</button>
          <button class="btn sm" type="button" @click="newName = null">{{ $t('common.cancel') }}</button>
        </form>
        <button v-else class="btn ghost sm" @click="openNew">+ {{ $t('offerDetail.images.newGroup') }}</button>
        <button
          v-if="pending.length || running.size" class="btn sm" :disabled="startingAll || !pending.length"
          :title="$t('offerDetail.images.analyzeAllTitle')" @click="analyzeAll"
        >
          ✦ {{ pending.length ? $t('offerDetail.images.analyzeAll', { n: pending.length }) : $t('offerDetail.images.analyzingAll', { n: running.size }) }}
        </button>
        <button class="btn sm" :disabled="uploading" @click="pick(target)">
          {{ uploading ? `${$t('offerDetail.images.uploading')} ${pct}%` : '+ ' + $t('offerDetail.images.add') }}
        </button>
        <input ref="fileInput" type="file" :accept="`image/png,image/jpeg,image/gif,image/webp,image/bmp,video/*,audio/*,.mkv,.m4a,${DOC_ACCEPT}`" multiple hidden @change="onPick" />
      </div>
    </div>
    <div class="card-body sections">
      <section
        v-for="s in sections" :key="s.id ?? 'none'" class="section" :class="{ on: target === s.id, drag: dragOver === s.id }"
        @click="target = s.id" @dragover.prevent.stop="dragOver = s.id" @dragleave.self="dragOver = undefined" @drop.prevent.stop="onDrop($event, s.id)"
      >
        <div class="sec-head">
          <input
            v-if="editing === s.id" :ref="focusInput" v-model="editName" class="input rename" maxlength="100"
            @keydown.enter="saveRename" @keydown.esc="editing = undefined" @blur="saveRename" @click.stop
          />
          <h3 v-else>{{ s.name }}</h3>
          <span class="muted num">{{ s.images.length }}</span>
          <div class="sec-tools">
            <button
              v-if="hasPictures(s)" class="btn ghost sm" :title="$t('offerDetail.persona.buttonTitle')" @click.stop="openPersona(s.id)"
            >✦ {{ $t('offerDetail.persona.button') }}</button>
            <button class="btn ghost sm" :disabled="uploading" @click.stop="pick(s.id)">+ {{ $t('offerDetail.images.add') }}</button>
            <template v-if="s.id != null">
              <button class="btn ghost sm" :title="$t('offerDetail.images.rename')" @click.stop="startRename(s)">✎</button>
              <button class="btn ghost sm" :title="$t('offerDetail.images.deleteGroup')" @click.stop="removeGroup(s)">✕</button>
            </template>
          </div>
        </div>
        <!-- the upload going into this group: overall bar, and the file being sent -->
        <div v-if="progress && progress.group === s.id" class="progress" @click.stop>
          <div class="p-row">
            <span>{{ $t('offerDetail.images.progress', { i: progress.index, n: progress.count }) }}</span>
            <span class="p-name" :title="progress.name">{{ progress.name }}</span>
            <span class="num muted">
              {{ progress.loaded >= progress.size ? $t('offerDetail.images.processing') : `${fmtSize(progress.loaded)} / ${fmtSize(progress.size)} · ${filePct}%` }}
            </span>
            <span class="num p-pct">{{ pct }}%</span>
          </div>
          <div class="bar" :class="{ busy: progress.loaded >= progress.size }"><span :style="{ width: pct + '%' }" /></div>
        </div>
        <div v-if="s.images.length" class="grid">
          <div
            v-for="img in s.images" :key="img.id" class="thumb" :title="img.name" draggable="true"
            @dragstart="$event.dataTransfer.setData(DRAG_TYPE, img.id); $event.dataTransfer.effectAllowed = 'move'"
          >
            <button v-if="isDoc(img.mime)" class="audio doc" draggable="false" @click="viewing = img">
              <span class="ext" :class="docKind(img.mime)">{{ docLabel(img) }}</span><span class="name">{{ img.name }}</span>
            </button>
            <button v-else-if="img.mime.startsWith('audio/')" class="audio" draggable="false" @click="viewing = img">
              <span class="note">♪</span><span class="name">{{ img.name || $t('offerDetail.images.audio') }}</span>
            </button>
            <template v-else-if="isMedia(img)">
              <video :src="api.imageUrl(img.id) + '#t=0.5'" preload="metadata" muted draggable="false" @click="viewing = img" />
              <span class="play" aria-hidden="true">▶</span>
            </template>
            <img v-else :src="api.imageUrl(img.id)" :alt="img.name" loading="lazy" draggable="false" @click="viewing = img" />
            <template v-if="isDoc(img.mime)" />
            <span v-else-if="img.analyzed" class="done">✦ {{ $t('offerDetail.images.analyzed') }}</span>
            <span v-else-if="running.has(img.id)" class="done">{{ $t('offerDetail.images.analyzing') }}</span>
            <button v-else class="ai" draggable="false" @click.stop="analyzing = true; viewing = img">
              ✦ {{ $t('offerDetail.media.analyze') }}
            </button>
          </div>
        </div>
        <button v-else class="drop" :disabled="uploading" @click.stop="pick(s.id)">{{ $t('offerDetail.images.hint') }}</button>
      </section>
    </div>

    <DocViewer
      v-if="viewing && isDoc(viewing.mime)" :doc="viewing" :groups="offer.image_groups"
      @close="viewing = null" @move="move(viewing.id, $event)" @delete="remove(viewing)" @saved="emit('update:offer', $event)"
    />
    <MediaViewer
      v-else-if="viewing" :media="viewing" :offer="offer" :groups="offer.image_groups" :autostart="analyzing"
      @close="closeViewer" @move="move(viewing.id, $event)" @analyzed="markAnalyzed" @delete="remove(viewing)"
      @persona="openPersona(viewing.group_id ?? null, true)"
    />
    <PersonaDialog
      v-if="persona" :offer="offer" :group="persona" :autostart="persona.autostart" @close="persona = null" @done="personaDone"
    />
  </div>
</template>

<style scoped>
.cnt { font-size: 13px; font-weight: 400; margin-left: 4px; }
.tools { display: flex; align-items: center; gap: 8px; }
.new-group { display: flex; align-items: center; gap: 6px; }
.new-group .input { height: 28px; width: 200px; font-size: 13px; }

.sections { display: flex; flex-direction: column; gap: 12px; }
.section { border: 1px solid var(--border); border-radius: var(--radius-sm); padding: 10px 12px 12px; }
.section.on { border-color: var(--border-strong); box-shadow: inset 3px 0 0 var(--accent); }
.section.drag { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.sec-head { display: flex; align-items: center; gap: 8px; min-height: 28px; margin-bottom: 8px; }
.sec-head h3 { margin: 0; font-size: 14px; font-weight: 600; }
.sec-head .num { font-size: 12px; }
.sec-tools { margin-left: auto; display: flex; gap: 2px; }
.rename { height: 28px; width: 220px; font-size: 13px; }

.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
.thumb { position: relative; aspect-ratio: 1; border-radius: var(--radius-sm); overflow: hidden; background: var(--surface-2); border: 1px solid var(--border); cursor: grab; }
.thumb img, .thumb video { width: 100%; height: 100%; object-fit: cover; cursor: zoom-in; display: block; }
.thumb video { background: #000; }
.play {
  position: absolute; left: 50%; top: 50%; width: 40px; height: 40px; margin: -20px 0 0 -20px; border-radius: 50%;
  background: rgb(0 0 0 / 0.55); color: #fff; font-size: 15px; display: grid; place-items: center; padding-left: 3px; pointer-events: none;
}
.audio {
  width: 100%; height: 100%; border: 0; background: var(--surface-2); color: var(--text-2); cursor: pointer;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 10px; font: 12px var(--font);
}
.audio .note { font-size: 34px; color: var(--accent); }
.doc .ext { padding: 6px 12px; border-radius: 6px; font: 700 14px var(--font); color: #fff; background: var(--muted); }
.doc .ext.pdf { background: #d93025; }
.doc .ext.word { background: #2b579a; }
.doc .ext.excel { background: #217346; }
.doc .ext.ppt { background: #c43e1c; }
.audio .name { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ai {
  position: absolute; left: 6px; bottom: 6px; padding: 3px 10px; border: 0; border-radius: 4px; font: 600 12px var(--font);
  background: var(--accent); color: #fff; cursor: pointer;
}
.ai:hover { filter: brightness(1.1); }
.done {
  position: absolute; left: 4px; bottom: 4px; padding: 1px 6px; border-radius: 4px; font-size: 11px;
  background: rgb(0 0 0 / 0.65); color: #fff; pointer-events: none;
}
.drop {
  width: 100%; padding: 36px 12px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm);
  background: none; color: var(--muted); font: 13px var(--font); cursor: pointer;
}
.drop:hover { color: var(--text); border-color: var(--accent); }

.progress { margin: 4px 0 10px; }
.p-row { display: flex; align-items: baseline; gap: 10px; font-size: 12px; color: var(--text-2); margin-bottom: 6px; }
.p-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
.p-pct { font-weight: 600; color: var(--accent); }
.bar { height: 6px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); overflow: hidden; }
.bar > span { display: block; height: 100%; background: var(--accent); border-radius: inherit; transition: width .2s ease; }
/* bytes all sent, the server still storing it: the bar breathes */
.bar.busy > span { animation: breathe 1.2s ease-in-out infinite; }
@keyframes breathe { 50% { opacity: .5; } }
</style>
