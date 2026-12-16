<script setup>
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { toast } from '../toast'
import { confirmDialog } from '../confirm'

// 要问的事 tab of the offer detail page: this company's own 逆質問 (the same list as the 逆質問 page), written here, added from an
// answer of 询问 AI, or generated there from the research. Ticked = asked; the note keeps their answer. Asked ones fold away.
const props = defineProps({ offer: { type: Object, required: true } })
const emit = defineEmits(['update:offer'])
const { t } = useI18n()

const all = computed(() => props.offer.questions ?? [])
const open = computed(() => all.value.filter((q) => !q.asked))
const asked = computed(() => all.value.filter((q) => q.asked))
const showAsked = ref(false)

function update(questions) {
  emit('update:offer', { ...props.offer, questions, question_count: questions.length })
}
const replace = (q) => update(all.value.map((x) => (x.id === q.id ? q : x)))

const draft = ref('')
const adding = ref(false)
async function add() {
  const question = draft.value.trim()
  if (!question || adding.value) return
  adding.value = true
  try {
    update([...all.value, await api.createQuestion({ question, offer_id: props.offer.id })])
    draft.value = ''
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    adding.value = false
  }
}

async function toggle(q) {
  try {
    replace(await api.updateQuestion(q.id, { asked: !q.asked }))
  } catch (e) {
    toast(e.message, 'err')
  }
}

// editing one in place: its text and its note (their answer)
const editing = ref(null)
const form = reactive({ question: '', note: '' })
const saving = ref(false)
function edit(q) {
  Object.assign(form, { question: q.question, note: q.note })
  editing.value = q.id
}
async function save() {
  if (!form.question.trim()) return toast(t('questions.needQuestion'), 'err')
  saving.value = true
  try {
    replace(await api.updateQuestion(editing.value, { question: form.question, note: form.note }))
    editing.value = null
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

async function remove(q) {
  if (!(await confirmDialog(t('questions.deleteConfirm'), { title: t('questions.deleteTitle'), okText: t('common.delete'), danger: true }))) return
  try {
    await api.deleteQuestion(q.id)
    update(all.value.filter((x) => x.id !== q.id))
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <div class="card">
    <div class="card-head">
      <h2>{{ $t('offerDetail.toAsk.title') }} <span v-if="open.length" class="muted num cnt">{{ open.length }}</span></h2>
      <RouterLink :to="`/questions?offer=${offer.id}`" class="more">{{ $t('offerDetail.toAsk.manage') }} ↗</RouterLink>
    </div>
    <div class="card-body">
      <form class="add" @submit.prevent="add">
        <input v-model="draft" class="input" maxlength="1000" :placeholder="$t('offerDetail.toAsk.placeholder')" />
        <button class="btn" :disabled="adding || !draft.trim()">{{ $t('offerDetail.toAsk.add') }}</button>
      </form>

      <ul class="list">
        <template v-for="q in [...open, ...(showAsked ? asked : [])]" :key="q.id">
          <li v-if="editing === q.id" class="q editing">
            <form class="edit" @submit.prevent="save">
              <textarea v-model="form.question" class="textarea" rows="2" autofocus @keydown.ctrl.enter="save" />
              <textarea v-model="form.note" class="textarea" rows="2" :placeholder="$t('offerDetail.toAsk.notePlaceholder')" @keydown.ctrl.enter="save" />
              <div class="edit-actions">
                <button class="btn sm" type="button" @click="editing = null">{{ $t('common.cancel') }}</button>
                <button class="btn primary sm" :disabled="saving">{{ $t('common.save') }}</button>
              </div>
            </form>
          </li>
          <li v-else class="q" :class="{ done: q.asked }">
            <input
              type="checkbox" :checked="q.asked" :title="q.asked ? $t('offerDetail.toAsk.markOpen') : $t('offerDetail.toAsk.markAsked')"
              @change="toggle(q)"
            />
            <div class="q-main" @dblclick="edit(q)">
              <div class="q-text"><span v-if="q.starred" class="star">★</span>{{ q.question }}</div>
              <div v-if="q.note" class="q-note">{{ q.note }}</div>
            </div>
            <div class="q-tools">
              <button class="btn ghost sm" :title="$t('common.edit')" @click="edit(q)">✎</button>
              <button class="btn ghost sm" :title="$t('common.delete')" @click="remove(q)">✕</button>
            </div>
          </li>
        </template>
      </ul>
      <button v-if="asked.length" class="fold" type="button" @click="showAsked = !showAsked">
        {{ showAsked ? $t('offerDetail.toAsk.hideAsked') : $t('offerDetail.toAsk.showAsked', { n: asked.length }) }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.cnt { font-size: 13px; font-weight: 400; margin-left: 4px; }
.more { font-size: 12px; color: var(--muted); }
.more:hover { color: var(--text); }
.add { display: flex; gap: 8px; }
.add .input { flex: 1; min-width: 0; }
.list { list-style: none; margin: 6px 0 0; padding: 0; }
.q { display: flex; align-items: flex-start; gap: 10px; padding: 8px 2px; border-top: 1px solid var(--border); }
.q:first-child { border-top: 0; }
.q input[type='checkbox'] { flex: none; margin-top: 5px; cursor: pointer; }
.q-main { flex: 1; min-width: 0; }
.q-text { font-size: 14px; line-height: 22px; white-space: pre-wrap; overflow-wrap: anywhere; }
.star { color: var(--warn); margin-right: 4px; }
.q-note { margin-top: 2px; font-size: 12.5px; color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere; }
.q.done .q-text { color: var(--muted); text-decoration: line-through; }
.q-tools { display: flex; gap: 2px; flex: none; opacity: 0; }
.q:hover .q-tools, .q-tools:focus-within { opacity: 1; }
.q.editing { display: block; }
.edit { display: flex; flex-direction: column; gap: 8px; }
.edit-actions { display: flex; justify-content: flex-end; gap: 6px; }
.fold { margin-top: 6px; border: 0; background: none; padding: 0; color: var(--muted); font: 12px var(--font); cursor: pointer; }
.fold:hover { color: var(--text); }
@media (max-width: 760px) {
  .q-tools { opacity: 1; }
}
</style>
