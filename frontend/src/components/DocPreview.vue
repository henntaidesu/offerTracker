<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { editKind } from '../docTypes'
import { mountExcel, mountWord } from '../officeMount'

// A .docx / .xlsx shown in a viewer, read only: the page with SuperDoc, the sheets with Univer (officeMount.js), the same
// as the editor shows them. version: raise it after the file was saved, and it is read again.
const props = defineProps({
  file: { type: Object, required: true }, // {id, name, mime}
  url: { type: String, required: true },
  version: { type: Number, default: 0 },
})

const kind = editKind(props.file.mime) // 'word' | 'excel'
const host = ref(null)
const loading = ref(true)
const failed = ref('')
let dispose = null
let run = 0 // the load under way; an older one that finishes late is thrown away

function stop() {
  try {
    dispose?.()
  } catch {}
  dispose = null
}

async function load() {
  const mine = ++run
  stop()
  loading.value = true
  failed.value = ''
  await nextTick() // the host element of this version
  try {
    const res = await fetch(props.url, { cache: 'no-store' })
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
    const blob = await res.blob()
    if (mine !== run) return
    if (kind === 'word') {
      const doc = await mountWord(host.value, blob, props.file, {
        readonly: true,
        onReady: () => mine === run && (loading.value = false),
        onError: (e) => mine === run && fail(e),
      })
      dispose = () => doc.destroy()
    } else {
      const { univer } = await mountExcel(host.value, blob, props.file, { readonly: true })
      dispose = () => univer.dispose()
      loading.value = false
    }
    if (mine !== run) stop()
  } catch (e) {
    if (mine === run) fail(e)
  }
}

function fail(e) {
  failed.value = e?.message || String(e)
  loading.value = false
}

onMounted(load)
watch(() => [props.file.id, props.version], load)
onBeforeUnmount(() => {
  run++
  stop()
})
</script>

<template>
  <div class="preview" :class="kind">
    <div :key="`${file.id}:${version}`" ref="host" class="host" />
    <div v-if="loading || failed" class="state">
      <p v-if="failed" class="error">{{ $t('offerDetail.docs.loadFailed', { message: failed }) }}</p>
      <p v-else class="muted">{{ $t('offerDetail.docs.loadingPreview') }}</p>
    </div>
  </div>
</template>

<style scoped>
.preview { position: relative; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-sm); }
/* SuperDoc's page is light, like Word's */
.preview.word { overflow: auto; background: #e9ebee; color-scheme: light; }
.preview.word .host { min-height: 100%; padding: 16px 0; }
.preview.excel .host { position: absolute; inset: 0; }
.state { position: absolute; inset: 0; display: grid; place-items: center; background: var(--surface); }
.state p { margin: 0; font-size: 13px; }
.error { color: var(--danger); max-width: 520px; text-align: center; padding: 0 16px; }
</style>
