<script setup>
import { fileSize } from '../mailFiles'

// The files attached to a mail being written, each removable, with their total and Gmail's limit; and the "drop here"
// cover over the dialog while files are dragged onto it
defineProps({
  files: { type: Array, required: true },
  total: { type: Number, default: 0 },
  tooBig: { type: Boolean, default: false },
  dragging: { type: Boolean, default: false },
})
const emit = defineEmits(['remove'])
</script>

<template>
  <ul v-if="files.length" class="files">
    <li v-for="(f, i) in files" :key="(f.id ?? '') + f.name + f.size" class="file">
      <span>📎</span>
      <span class="fname" :title="f.name">{{ f.name }}</span>
      <span class="muted num">{{ fileSize(f.size) }}</span>
      <button type="button" class="x" :aria-label="$t('common.delete')" @click="emit('remove', i)">✕</button>
    </li>
  </ul>
  <p v-if="files.length" class="sum muted" :class="{ over: tooBig }">
    {{ tooBig ? $t('mail.compose.tooBig', { size: fileSize(total) }) : $t('mail.compose.attachTotal', { n: files.length, size: fileSize(total) }, files.length) }}
  </p>
  <div v-if="dragging" class="drop">{{ $t('mail.compose.dropHint') }}</div>
</template>

<style scoped>
.files { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.file {
  display: flex; align-items: center; gap: 6px; max-width: 100%; padding: 4px 4px 4px 10px;
  border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--surface-2); font-size: 12.5px;
}
.fname { max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.x { width: 20px; height: 20px; border: 0; border-radius: 50%; background: transparent; color: var(--muted); font-size: 10px; cursor: pointer; padding: 0; }
.x:hover { background: var(--surface-3); color: var(--text); }
.sum { margin: 0; font-size: 12px; }
.over { color: var(--danger); }
.drop {
  position: absolute; inset: 0; z-index: 4; display: flex; align-items: center; justify-content: center; pointer-events: none;
  border: 2px dashed var(--accent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--accent) 12%, var(--surface));
  color: var(--accent); font-size: 14px; font-weight: 600;
}
</style>
