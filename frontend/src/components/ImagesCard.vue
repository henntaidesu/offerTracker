<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'

const props = defineProps({ offer: { type: Object, required: true } })
// every change answers with the whole offer (delete image: nothing); the page keeps the offer
const emit = defineEmits(['update:offer'])
const { t } = useI18n()

const DRAG_TYPE = 'application/x-offer-image' // dataTransfer type of a thumbnail dragged to another group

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
const targetName = computed(() => sections.value.find((s) => s.id === target.value)?.name ?? t('offerDetail.images.ungrouped'))

const fileInput = ref(null)
const uploading = ref(false)
const dragOver = ref(undefined) // section id under a drag (null = 未分组), undefined = none
const viewing = ref(null) // image shown full size

async function upload(files, groupId) {
  const images = [...files].filter((f) => f.type.startsWith('image/'))
  if (!images.length || uploading.value) return
  uploading.value = true
  target.value = groupId
  let done = 0
  try {
    for (const f of images) {
      emit('update:offer', await api.uploadImage(props.offer.id, f, groupId))
      done++
    }
    toast(t('offerDetail.images.uploaded', { n: done }))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    uploading.value = false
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
    if (viewing.value?.id === img.id) viewing.value = null
    toast(t('offerDetail.images.deleted'))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// group name editing: newName is the 新建分组 box, editing / editName rename one group in place
const newName = ref(null)
const editing = ref(null)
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
  if (id == null) return // Enter / Esc already closed the box; its blur comes after
  const name = editName.value.trim()
  editing.value = null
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
        <button class="btn sm" :disabled="uploading" @click="pick(target)">
          {{ uploading ? $t('offerDetail.images.uploading') : '+ ' + $t('offerDetail.images.add') }}
        </button>
        <input ref="fileInput" type="file" accept="image/png,image/jpeg,image/gif,image/webp,image/bmp" multiple hidden @change="onPick" />
      </div>
    </div>
    <p class="card-body tips muted">{{ $t('offerDetail.images.tips', { group: targetName }) }}</p>

    <div class="card-body sections">
      <section
        v-for="s in sections" :key="s.id ?? 'none'" class="section" :class="{ on: target === s.id, drag: dragOver === s.id }"
        @click="target = s.id" @dragover.prevent.stop="dragOver = s.id" @dragleave.self="dragOver = undefined" @drop.prevent.stop="onDrop($event, s.id)"
      >
        <div class="sec-head">
          <input
            v-if="editing === s.id" :ref="focusInput" v-model="editName" class="input rename" maxlength="100"
            @keydown.enter="saveRename" @keydown.esc="editing = null" @blur="saveRename" @click.stop
          />
          <h3 v-else>{{ s.name }}</h3>
          <span class="muted num">{{ s.images.length }}</span>
          <div class="sec-tools">
            <button class="btn ghost sm" :disabled="uploading" @click.stop="pick(s.id)">+ {{ $t('offerDetail.images.add') }}</button>
            <template v-if="s.id != null">
              <button class="btn ghost sm" :title="$t('offerDetail.images.rename')" @click.stop="startRename(s)">✎</button>
              <button class="btn ghost sm" :title="$t('offerDetail.images.deleteGroup')" @click.stop="removeGroup(s)">✕</button>
            </template>
          </div>
        </div>
        <div v-if="s.images.length" class="grid">
          <div
            v-for="img in s.images" :key="img.id" class="thumb" :title="img.name" draggable="true"
            @dragstart="$event.dataTransfer.setData(DRAG_TYPE, img.id); $event.dataTransfer.effectAllowed = 'move'"
          >
            <img :src="api.imageUrl(img.id)" :alt="img.name" loading="lazy" draggable="false" @click="viewing = img" />
            <button class="del" :title="$t('common.delete')" @click.stop="remove(img)">✕</button>
          </div>
        </div>
        <button v-else class="drop" :disabled="uploading" @click.stop="pick(s.id)">{{ $t('offerDetail.images.hint') }}</button>
      </section>
    </div>

    <div v-if="viewing" class="viewer" @click="viewing = null">
      <img :src="api.imageUrl(viewing.id)" :alt="viewing.name" />
      <div class="viewer-bar" @click.stop>
        <a class="open" :href="api.imageUrl(viewing.id)" target="_blank" rel="noopener">{{ viewing.name || '↗' }} ↗</a>
        <label v-if="offer.image_groups.length" class="move">{{ $t('offerDetail.images.moveTo') }}
          <select class="select" :value="viewing.group_id ?? ''" @change="move(viewing.id, $event.target.value ? Number($event.target.value) : null)">
            <option value="">{{ $t('offerDetail.images.ungrouped') }}</option>
            <option v-for="g in offer.image_groups" :key="g.id" :value="g.id">{{ g.name }}</option>
          </select>
        </label>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cnt { font-size: 13px; font-weight: 400; margin-left: 4px; }
.tools { display: flex; align-items: center; gap: 8px; }
.new-group { display: flex; align-items: center; gap: 6px; }
.new-group .input { height: 28px; width: 200px; font-size: 13px; }
.tips { margin: 0; padding-bottom: 0; font-size: 12px; }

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
.thumb img { width: 100%; height: 100%; object-fit: cover; cursor: zoom-in; display: block; }
.del {
  position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; border: 0; border-radius: 50%;
  background: rgb(0 0 0 / 0.6); color: #fff; font-size: 11px; cursor: pointer; opacity: 0;
}
.thumb:hover .del { opacity: 1; }
.drop {
  width: 100%; padding: 36px 12px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm);
  background: none; color: var(--muted); font: 13px var(--font); cursor: pointer;
}
.drop:hover { color: var(--text); border-color: var(--accent); }

.viewer {
  position: fixed; inset: 0; z-index: 100; background: rgb(0 0 0 / 0.8); display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 12px; padding: 24px; cursor: zoom-out;
}
.viewer img { max-width: 100%; max-height: calc(100% - 56px); object-fit: contain; }
.viewer-bar { display: flex; align-items: center; gap: 16px; cursor: default; }
.open { color: #fff; font-size: 13px; }
.open:hover { text-decoration: underline; }
.move { display: flex; align-items: center; gap: 6px; color: #fff; font-size: 13px; }
.move .select { height: 28px; font-size: 13px; }
</style>
