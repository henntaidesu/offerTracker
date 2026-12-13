<script setup>
import { computed, ref } from 'vue'
import { api } from '../api'
import { toast } from '../toast'
import { useI18n } from 'vue-i18n'
import { docKind, editKind } from '../docTypes'
import Modal from './Modal.vue'
import OfficeEditor from './OfficeEditor.vue'
import DocPreview from './DocPreview.vue'

// a document of the 图片 / 视频 / 文件 tab: a PDF or a text is shown by the browser, a .docx / .xlsx by DocPreview (and
// edited on the page with OfficeEditor); the rest (PowerPoint, the old .doc / .xls) opens with this computer's own
// program or is downloaded
const props = defineProps({
  doc: { type: Object, required: true },
  groups: { type: Array, default: () => [] },
})
const emit = defineEmits(['close', 'move', 'delete', 'saved']) // saved: the offer after an edit was saved
const { t } = useI18n()

const kind = computed(() => docKind(props.doc.mime))
const inline = computed(() => kind.value === 'pdf' || kind.value === 'text')
const url = computed(() => api.imageUrl(props.doc.id))
const editable = computed(() => !!editKind(props.doc.mime))
const editing = ref(false)
const version = ref(0) // raised by a save: the preview reads the file again
const saveEdit = (blob) => api.saveImageContent(props.doc.id, blob)
function onSaved(offer) {
  version.value++
  emit('saved', offer)
}

const opening = ref(false)
async function openLocal() {
  opening.value = true
  try {
    await api.openImage(props.doc.id)
    toast(t('offerDetail.docs.opened'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    opening.value = false
  }
}
</script>

<template>
  <Modal :title="doc.name || '—'" width="1180px" @close="emit('close')">
    <div class="viewer">
      <iframe v-if="inline" class="frame" :class="kind" :src="url" :title="doc.name" />
      <div v-else-if="editable" class="frame doc">
        <!-- the editor takes the screen while it is open; the preview comes back with what was saved -->
        <DocPreview v-if="!editing" :file="doc" :url="url" :version="version" class="fill" />
      </div>
      <div v-else class="none">
        <span class="ext" :class="kind">{{ kind.toUpperCase() }}</span>
        <p class="muted">{{ $t('offerDetail.docs.noPreview') }}</p>
        <div class="none-actions">
          <button class="btn primary" :disabled="opening" @click="openLocal">{{ $t('offerDetail.docs.openLocal') }}</button>
          <a class="btn" :href="`${url}?download=1`">{{ $t('offerDetail.docs.download') }}</a>
        </div>
      </div>

      <div class="bar">
        <a v-if="inline" class="open" :href="url" target="_blank" rel="noopener">↗ {{ $t('offerDetail.docs.newTab') }}</a>
        <span v-else class="open" />
        <button v-if="editable" class="btn primary sm" @click="editing = true">✎ {{ $t('offerDetail.docs.edit') }}</button>
        <button v-if="inline || editable" class="btn ghost sm" :disabled="opening" @click="openLocal">{{ $t('offerDetail.docs.openLocal') }}</button>
        <a v-if="inline || editable" class="btn ghost sm" :href="`${url}?download=1`">{{ $t('offerDetail.docs.download') }}</a>
        <label v-if="groups.length" class="move">{{ $t('offerDetail.images.moveTo') }}
          <select class="select" :value="doc.group_id ?? ''" @change="emit('move', $event.target.value ? Number($event.target.value) : null)">
            <option value="">{{ $t('offerDetail.images.ungrouped') }}</option>
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
          </select>
        </label>
        <button class="btn danger sm" @click="emit('delete')">{{ $t('common.delete') }}</button>
      </div>
    </div>
    <OfficeEditor v-if="editing" :file="doc" :url="url" :save="saveEdit" @close="editing = false" @saved="onSaved" />
  </Modal>
</template>

<style scoped>
.viewer { display: flex; flex-direction: column; gap: 10px; }
.frame { width: 100%; height: 72vh; border: 1px solid var(--border); border-radius: var(--radius-sm); background: #fff; }
.frame.doc { border: 0; background: none; }
.fill { width: 100%; height: 100%; }
.none {
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
  min-height: 320px; padding: 24px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); text-align: center;
}
.none p { margin: 0; font-size: 13px; }
.none-actions { display: flex; gap: 8px; }
.ext { padding: 6px 12px; border-radius: 6px; font: 700 14px var(--font); color: #fff; background: var(--muted); }
.ext.word { background: #2b579a; }
.ext.excel { background: #217346; }
.ext.ppt { background: #c43e1c; }
.bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.open { flex: 1; color: var(--text-2); min-width: 0; }
a.open:hover { color: var(--text); text-decoration: underline; }
.move { display: flex; align-items: center; gap: 6px; color: var(--text-2); white-space: nowrap; }
.move .select { height: 28px; font-size: 13px; }
</style>
