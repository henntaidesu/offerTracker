// The Office components of the page: SuperDoc for a .docx, Univer for an .xlsx, mounted for editing (OfficeEditor.vue)
// or only for showing (DocPreview.vue). Each is imported when first used, so the rest of the app does not carry them.
import { currentLocale } from './i18n'

const UNIVER_LOCALES = {
  zh: ['zhCN', () => import('@univerjs/preset-sheets-core/locales/zh-CN')],
  ja: ['jaJP', () => import('@univerjs/preset-sheets-core/locales/ja-JP')],
  en: ['enUS', () => import('@univerjs/preset-sheets-core/locales/en-US')],
}

/**
 * SuperDoc showing the .docx in el -> the instance (destroy() when done). readonly: no toolbar, the page fitted to el's
 * width; else toolbar is the element its toolbar goes in. onReady / onUpdate (an edit) / onError(error).
 */
export async function mountWord(el, blob, file, { readonly = false, toolbar = null, onReady, onUpdate, onError } = {}) {
  const [{ SuperDoc }] = await Promise.all([import('superdoc'), import('superdoc/style.css')])
  return new SuperDoc({
    selector: el,
    document: new File([blob], file.name || 'document.docx', { type: file.mime }),
    documentMode: readonly ? 'viewing' : 'editing',
    ui: readonly ? false : { toolbar: { container: toolbar } },
    ...(readonly ? { zoom: { mode: 'fit-width', fitWidth: { padding: 32 } } } : {}),
    telemetry: { enabled: false }, // it would report each opened document to superdoc.dev
    onReady: () => onReady?.(),
    onEditorUpdate: () => onUpdate?.(),
    onContentError: ({ error }) => onError?.(error),
  })
}

/**
 * Univer showing the .xlsx in el -> {univer (dispose() when done), univerAPI, module: officeSheet.js, state: what its
 * readXlsx gave}. readonly: only the grid and the sheet tabs, nothing editable.
 */
export async function mountExcel(el, blob, file, { readonly = false } = {}) {
  const [code, loadMessages] = UNIVER_LOCALES[currentLocale()] ?? UNIVER_LOCALES.en
  const [presets, { UniverSheetsCorePreset }, messages, module] = await Promise.all([
    import('@univerjs/presets'),
    import('@univerjs/preset-sheets-core'),
    loadMessages(),
    import('./officeSheet'),
    import('@univerjs/preset-sheets-core/lib/index.css'),
  ])
  const state = await module.readXlsx(await blob.arrayBuffer(), file.name, code)
  const ui = readonly
    ? {
        header: false, toolbar: false, contextMenu: false, formulaBar: false,
        footer: { sheetBar: true, statisticBar: false, menus: false, zoomSlider: false, addSheetButtonConfig: { show: false } },
      }
    : {}
  const { univer, univerAPI } = presets.createUniver({
    locale: code,
    locales: { [code]: messages.default },
    darkMode: true,
    presets: [UniverSheetsCorePreset({ container: el, ...ui })],
  })
  const workbook = univerAPI.createWorkbook(state.data)
  if (readonly) {
    // setEditable alone still lets a cell be typed in: no cell editor opens, and nothing that changes the data
    // (a mutation) runs; selecting, scrolling and switching sheets are operations and still work
    workbook.setEditable(false)
    univerAPI.addEvent(univerAPI.Event.BeforeSheetEditStart, (e) => {
      e.cancel = true
    })
    univerAPI.addEvent(univerAPI.Event.BeforeCommandExecute, (e) => {
      if (e.type === 2) e.cancel = true // CommandType.MUTATION
    })
  }
  return { univer, univerAPI, module, state }
}
