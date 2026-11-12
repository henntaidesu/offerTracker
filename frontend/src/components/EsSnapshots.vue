<script setup>
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import { formatFullTime } from '../constants'

// The saved records of one version: each 保存全部修改 added a timestamped copy of all its answers.
const props = defineProps({
  sheetId: { type: Number, required: true },
  version: { type: Object, required: true },
  questions: { type: Array, required: true },
})
const emit = defineEmits(['restored', 'deleted'])
const { t, te } = useI18n()

// a snapshot note is either the user's text or a backend code (events.snapshot_before_restore)
function noteText(note) {
  const key = `backend.${note}`
  return te(key) ? t(key) : note
}

const list = ref(null)
const open = ref(null) // snapshot id whose content is shown
const contents = ref({}) // snapshot id -> { question id: text }

async function load() {
  try {
    list.value = await api.listEsSnapshots(props.sheetId, props.version.id)
  } catch (e) {
    toast(e.message, 'err')
    list.value = []
  }
}
watch(() => props.version.id, load, { immediate: true })

async function toggle(s) {
  open.value = open.value === s.id ? null : s.id
  if (open.value !== s.id || contents.value[s.id]) return
  try {
    contents.value[s.id] = (await api.getEsSnapshot(props.sheetId, props.version.id, s.id)).answers
  } catch (e) {
    toast(e.message, 'err')
  }
}

// the filled fields of a snapshot, in question order; answers of deleted questions are left out
const rows = (s) =>
  props.questions
    .filter((q) => contents.value[s.id]?.[q.id])
    .map((q) => ({ id: q.id, label: (q.group ? `${q.group} / ` : '') + q.question, text: contents.value[s.id][q.id] }))

async function restore(s) {
  const message = t('esSnapshots.restoreMessage', { name: props.version.name, time: formatFullTime(s.created_at) })
  if (!(await confirmDialog(message, { title: t('esSnapshots.restoreTitle'), okText: t('esSnapshots.restoreOk') }))) return
  try {
    emit('restored', await api.restoreEsSnapshot(props.sheetId, props.version.id, s.id))
    toast(t('esSnapshots.restored'))
    await load()
  } catch (e) {
    toast(e.message, 'err')
  }
}

async function remove(s) {
  if (!(await confirmDialog(t('esSnapshots.removeMessage', { time: formatFullTime(s.created_at) }), { title: t('esSnapshots.removeTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteEsSnapshot(props.sheetId, props.version.id, s.id)
    list.value = list.value.filter((x) => x.id !== s.id)
    emit('deleted')
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <section class="card">
    <div class="card-head"><h2>{{ $t('esSnapshots.title', { name: version.name }) }}</h2></div>
    <div class="card-body">
      <p class="muted small hint">
        {{ $t('esSnapshots.hint') }}
      </p>
      <div v-if="list === null" class="empty">{{ $t('common.loading') }}</div>
      <div v-else-if="!list.length" class="empty">{{ $t('esSnapshots.empty') }}</div>
      <ul v-else class="snaps">
        <li v-for="s in list" :key="s.id">
          <div class="row">
            <span class="num time">{{ formatFullTime(s.created_at) }}</span>
            <span v-if="s.note" class="tag">{{ noteText(s.note) }}</span>
            <span class="muted small">{{ $t('esSnapshots.filled', { count: s.filled }) }}</span>
            <span class="spacer" />
            <button class="btn ghost sm" type="button" @click="toggle(s)">{{ open === s.id ? $t('esSnapshots.collapse') : $t('esSnapshots.view') }}</button>
            <button class="btn sm" type="button" @click="restore(s)">{{ $t('esSnapshots.restoreOk') }}</button>
            <button class="btn ghost sm danger-text" type="button" @click="remove(s)">{{ $t('common.delete') }}</button>
          </div>
          <dl v-if="open === s.id" class="content">
            <template v-for="r in rows(s)" :key="r.id">
              <dt>{{ r.label }}</dt>
              <dd>{{ r.text }}</dd>
            </template>
          </dl>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.small { font-size: 12px; }
.hint { margin: 0 0 12px; }
.empty { color: var(--muted); text-align: center; padding: 24px 12px; font-size: 13px; }
.snaps { list-style: none; margin: 0; padding: 0; }
.snaps li { border-top: 1px solid var(--border); padding: 8px 0; }
.snaps li:first-child { border-top: 0; }
.row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.time { font-weight: 600; }
.spacer { flex: 1; }
.danger-text { color: var(--danger); }
.content { margin: 8px 0 4px; padding: 10px 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius-sm); max-height: 420px; overflow-y: auto; }
.content dt { font-size: 12px; color: var(--text-2); margin-top: 8px; }
.content dt:first-child { margin-top: 0; }
.content dd { margin: 2px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.6; }
</style>
