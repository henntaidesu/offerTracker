<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import Modal from './Modal.vue'

// 加入要问的事: the items found in an AI answer (askItems.js), ticked and editable; the ticked ones become this company's
// 逆質問 (the 要问的事 card of the overview). One already in its list is shown but cannot be ticked.
const props = defineProps({
  offer: { type: Object, required: true },
  items: { type: Array, required: true },
  fromSelection: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'added'])
const { t } = useI18n()

const have = new Set((props.offer.questions ?? []).map((q) => q.question.trim()))
const rows = ref(props.items.map((x) => ({ ...x, exists: have.has(x.question), on: !have.has(x.question) })))
const picked = computed(() => rows.value.filter((r) => r.on && !r.exists && r.question.trim()))
const adding = ref(false)

function setAll(on) {
  for (const r of rows.value) if (!r.exists) r.on = on
}

async function add() {
  adding.value = true
  const created = []
  let failed = false
  try {
    for (const r of [...picked.value]) {
      created.push(await api.createQuestion({ category: r.category, question: r.question.trim(), note: r.note.trim(), offer_id: props.offer.id }))
      r.exists = true // a retry after a failure does not add it twice
    }
  } catch (e) {
    failed = true
    toast(e.message, 'err')
  }
  adding.value = false
  if (created.length) emit('added', created)
  if (!failed) {
    toast(t('offerDetail.ask.addedN', { n: created.length }, created.length))
    emit('close')
  }
}
</script>

<template>
  <Modal :title="$t('offerDetail.ask.addToAsk')" width="760px" @close="adding || emit('close')">
    <p class="muted small hint">
      {{ $t('offerDetail.ask.pickHint') }}<template v-if="fromSelection"> {{ $t('offerDetail.ask.pickFromSelection') }}</template>
    </p>
    <div class="all">
      <button class="link" type="button" @click="setAll(true)">{{ $t('offerDetail.ask.selectAll') }}</button>
      <button class="link" type="button" @click="setAll(false)">{{ $t('offerDetail.ask.selectNone') }}</button>
    </div>
    <ul class="rows">
      <li v-for="(r, i) in rows" :key="i" :class="{ off: !r.on || r.exists }">
        <input v-model="r.on" type="checkbox" :disabled="r.exists" />
        <div class="body">
          <div v-if="r.category || r.exists" class="tags">
            <span v-if="r.category" class="tag">{{ r.category }}</span>
            <span v-if="r.exists" class="tag">{{ $t('offerDetail.ask.exists') }}</span>
          </div>
          <textarea v-model="r.question" class="textarea" rows="2" :disabled="r.exists" @input="r.on = true" />
          <div v-if="r.note" class="note">{{ r.note }}</div>
        </div>
      </li>
    </ul>
    <template #footer>
      <button class="btn" :disabled="adding" @click="emit('close')">{{ $t('common.cancel') }}</button>
      <button class="btn primary" :disabled="!picked.length || adding" @click="add">
        {{ $t('offerDetail.ask.addPicked', { n: picked.length }) }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.small { font-size: 12px; }
.hint { margin: 0 0 8px; }
.all { display: flex; gap: 12px; margin-bottom: 10px; }
.link { border: 0; background: none; padding: 0; color: var(--accent); font: 12px var(--font); cursor: pointer; }
.link:hover { text-decoration: underline; }
.rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.rows li { display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.rows li.off { opacity: .55; }
.rows input[type='checkbox'] { margin-top: 8px; }
.body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.tags { display: flex; gap: 6px; flex-wrap: wrap; }
.body .textarea { min-height: 0; font-size: 14px; }
.note { font-size: 12.5px; color: var(--text-2); white-space: pre-wrap; }
</style>
