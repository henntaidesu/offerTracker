<script setup>
import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { currentLocale } from '../i18n'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'
import { editKind } from '../docTypes'

// A .docx or .xlsx edited on the page, full screen: Word with SuperDoc (edits the OOXML itself, no HTML in between),
// Excel with Univer (officeSheet.js reads the file into it and writes only what changed back). Both are loaded when
// first opened, so the rest of the app does not carry them. save(blob) stores the edited file; what it answers is
// passed on as 'saved'.
const props = defineProps({
  file: { type: Object, required: true }, // {id, name, mime}
  url: { type: String, required: true },
  save: { type: Function, required: true },
})
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()

const kind = editKind(props.file.mime) // 'word' | 'excel'
const host = ref(null)
const toolbar = ref(null)
const loading = ref(true)
const failed = ref('')
const saving = ref(false)
const dirty = ref(false) // Word: any edit since the last save (Excel asks officeSheet.hasChanges instead)

let superdoc = null
let univer = null
let univerAPI = null
const sheet = shallowRef(null) // {module: officeSheet.js, state: what readXlsx gave}

const UNIVER_LOCALES = {
  zh: ['zhCN', () => import('@univerjs/preset-sheets-core/locales/zh-CN')],
  ja: ['jaJP', () => import('@univerjs/preset-sheets-core/locales/ja-JP')],
  en: ['enUS', () => import('@univerjs/preset-sheets-core/locales/en-US')],
}

async function openWord(blob) {
  const [{ SuperDoc }] = await Promise.all([import('superdoc'), import('superdoc/style.css')])
  superdoc = new SuperDoc({
    selector: host.value,
    document: new File([blob], props.file.name || 'document.docx', { type: props.file.mime }),
    documentMode: 'editing',
    ui: { toolbar: { container: toolbar.value } },
    telemetry: { enabled: false }, // it would report each opened document to superdoc.dev
    onReady: () => (loading.value = false),
    onEditorUpdate: () => (dirty.value = true),
    onContentError: ({ error }) => fail(error),
  })
}

async function openExcel(blob) {
  const [code, loadMessages] = UNIVER_LOCALES[currentLocale()] ?? UNIVER_LOCALES.en
  const [presets, { UniverSheetsCorePreset }, messages, module] = await Promise.all([
    import('@univerjs/presets'),
    import('@univerjs/preset-sheets-core'),
    loadMessages(),
    import('../officeSheet'),
    import('@univerjs/preset-sheets-core/lib/index.css'),
  ])
  const state = await module.readXlsx(await blob.arrayBuffer(), props.file.name, code)
  ;({ univer, univerAPI } = presets.createUniver({
    locale: code,
    locales: { [code]: messages.default },
    darkMode: true,
    presets: [UniverSheetsCorePreset({ container: host.value })],
  }))
  univerAPI.createWorkbook(state.data)
  sheet.value = { module, state }
  loading.value = false
}

// the formula Univer shows for a cell of a shared formula (the snapshot names only the formula's id there)
function formulaAt(sheetId, row, column) {
  return univerAPI.getActiveWorkbook()?.getSheetBySheetId(sheetId)?.getRange(row, column).getFormula() ?? ''
}

function changed() {
  if (kind === 'word') return dirty.value
  const wb = univerAPI?.getActiveWorkbook()
  return !!(wb && sheet.value && sheet.value.module.hasChanges(sheet.value.state, wb.save(), formulaAt))
}

function fail(e) {
  failed.value = e?.message || String(e)
  loading.value = false
}

onMounted(async () => {
  stack.push(me)
  window.addEventListener('keydown', onKey, true)
  try {
    const res = await fetch(props.url, { cache: 'no-store' })
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
    const blob = await res.blob()
    await (kind === 'word' ? openWord(blob) : openExcel(blob))
  } catch (e) {
    fail(e)
  }
})

async function save() {
  if (saving.value || loading.value || failed.value) return
  saving.value = true
  try {
    let blob
    if (kind === 'word') {
      blob = await superdoc.export({ triggerDownload: false })
      blob = new Blob([blob], { type: props.file.mime })
    } else {
      // a cell still being typed in is taken in first
      await univerAPI.getActiveWorkbook().endEditingAsync?.(true)
      blob = await sheet.value.module.writeXlsx(sheet.value.state, univerAPI.getActiveWorkbook().save(), formulaAt)
    }
    emit('saved', await props.save(blob))
    dirty.value = false
    toast(t('offerDetail.docs.saved'))
  } catch (e) {
    toast(t('offerDetail.docs.saveFailed', { message: e.message }), 'err')
  } finally {
    saving.value = false
  }
}

async function close() {
  if (!failed.value && !loading.value && changed()) {
    const ok = await confirmDialog(t('offerDetail.docs.closeConfirm'), { title: t('offerDetail.docs.closeTitle'), okText: t('offerDetail.docs.discard'), danger: true })
    if (!ok) return
  }
  emit('close')
}

// Ctrl/⌘ + S saves; Esc is the editors' own (it ends typing in a cell), so the dialogs underneath never get it
const stack = (window.__modalStack ??= [])
const me = {}
function onKey(e) {
  if (stack.at(-1) !== me) return
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault()
    e.stopPropagation()
    save()
  }
}

onBeforeUnmount(() => {
  stack.splice(stack.indexOf(me), 1)
  window.removeEventListener('keydown', onKey, true)
  try {
    superdoc?.destroy()
    univer?.dispose()
  } catch {}
})
</script>

<template>
  <Teleport to="body">
    <div class="office" role="dialog" aria-modal="true">
      <header>
        <span class="ext" :class="kind">{{ kind === 'word' ? 'W' : 'X' }}</span>
        <h2 :title="file.name">{{ file.name || '—' }}</h2>
        <span class="muted small hint">{{ $t('offerDetail.docs.saveHint') }}</span>
        <button class="btn primary sm" :disabled="saving || loading || !!failed" @click="save">
          {{ saving ? $t('offerDetail.docs.saving') : $t('offerDetail.docs.save') }}
        </button>
        <button class="btn ghost sm" :aria-label="$t('common.close')" @click="close">✕</button>
      </header>
      <div v-if="kind === 'word'" ref="toolbar" class="toolbar" />
      <div class="body" :class="kind">
        <div ref="host" class="host" />
        <div v-if="loading || failed" class="state">
          <p v-if="failed" class="error">{{ $t('offerDetail.docs.loadFailed', { message: failed }) }}</p>
          <p v-else class="muted">{{ $t('offerDetail.docs.loadingEditor') }}</p>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.office { position: fixed; inset: 0; z-index: 50; display: flex; flex-direction: column; background: var(--bg); }
header { display: flex; align-items: center; gap: 10px; padding: 8px 14px; border-bottom: 1px solid var(--border); background: var(--surface); }
header h2 { margin: 0; font-size: 15px; font-weight: 600; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hint { margin-left: auto; white-space: nowrap; }
.small { font-size: 12px; }
.ext { display: grid; place-items: center; width: 24px; height: 24px; border-radius: 5px; font: 700 13px var(--font); color: #fff; flex: none; }
.ext.word { background: #2b579a; }
.ext.excel { background: #217346; }
/* SuperDoc's toolbar and page are light, like Word's */
.toolbar { background: #fff; color: #222; border-bottom: 1px solid #ddd; color-scheme: light; }
.body { position: relative; flex: 1; min-height: 0; }
.body.word { overflow: auto; background: #e9ebee; color-scheme: light; }
.body.word .host { min-height: 100%; display: flex; justify-content: center; padding: 20px 0; }
.body.excel .host { position: absolute; inset: 0; }
.state { position: absolute; inset: 0; display: grid; place-items: center; background: var(--bg); }
.state p { margin: 0; font-size: 13px; }
.error { color: var(--danger); max-width: 640px; text-align: center; padding: 0 16px; }
</style>
