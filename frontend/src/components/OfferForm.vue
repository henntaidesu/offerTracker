<script setup>
import { reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Modal from './Modal.vue'
import Stars from './Stars.vue'
import { api } from '../api'
import { toast } from '../toast'
import { SOURCES, WORK_STYLES, localNow, workStyleLabel } from '../constants'

const props = defineProps({ offer: { type: Object, default: null } })
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()

const DEFAULTS = {
  company: '', position: '', source: 'TechOffer', source_url: '',
  salary_min: '', salary_max: '', location: '', work_style: '', contact: '',
  received_at: localNow().slice(0, 10), deadline: '',
  next_action: '', next_action_at: '', rating: 0, favorite: false, tags: '', notes: '',
}
const form = reactive(
  Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, props.offer ? props.offer[k] ?? '' : DEFAULTS[k]])),
)
form.favorite = !!form.favorite
const saving = ref(false)

function payload() {
  const out = { ...form }
  for (const k of ['salary_min', 'salary_max']) out[k] = out[k] === '' || out[k] == null ? null : Number(out[k])
  for (const k of ['received_at', 'deadline', 'next_action_at']) out[k] = out[k] || null
  return out
}

async function submit() {
  if (!form.company.trim()) return toast(t('offerForm.needCompany'), 'err')
  saving.value = true
  try {
    const saved = props.offer
      ? await api.updateOffer(props.offer.id, payload())
      : await api.createOffer(payload())
    toast(props.offer ? t('offerForm.saved') : t('offerForm.added'))
    emit('saved', saved)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Modal :title="offer ? $t('offerForm.editTitle') : $t('offerForm.newTitle')" width="760px" @close="emit('close')">
    <form id="offer-form" class="grid" @submit.prevent="submit">
      <label class="field span2"><span>{{ $t('offerForm.label.company') }}<em>*</em></span>
        <input v-model="form.company" class="input" :placeholder="$t('offerForm.placeholder.company')" autofocus />
      </label>
      <label class="field span2"><span>{{ $t('offerForm.label.position') }}</span>
        <input v-model="form.position" class="input" :placeholder="$t('offerForm.placeholder.position')" />
      </label>

      <label class="field"><span>{{ $t('offerForm.label.source') }}</span>
        <input v-model="form.source" class="input" list="source-list" />
        <datalist id="source-list"><option v-for="s in SOURCES" :key="s" :value="s" /></datalist>
      </label>
      <div class="field"><span>{{ $t('offerForm.label.favorite') }}</span>
        <button type="button" class="btn fav" :class="{ on: form.favorite }" @click="form.favorite = !form.favorite">
          {{ form.favorite ? $t('offerForm.favorited') : $t('offerForm.favoriteBtn') }}
        </button>
      </div>
      <label class="field span2"><span>{{ $t('offerForm.label.sourceUrl') }}</span>
        <input v-model="form.source_url" class="input" placeholder="https://" />
      </label>

      <label class="field"><span>{{ $t('offerForm.label.salaryMin') }}</span>
        <input v-model="form.salary_min" class="input" type="number" min="0" step="1000" :placeholder="$t('offerForm.placeholder.salary')" />
      </label>
      <label class="field"><span>{{ $t('offerForm.label.salaryMax') }}</span>
        <input v-model="form.salary_max" class="input" type="number" min="0" step="1000" />
      </label>
      <label class="field"><span>{{ $t('offerForm.label.location') }}</span>
        <input v-model="form.location" class="input" :placeholder="$t('offerForm.placeholder.location')" />
      </label>
      <label class="field"><span>{{ $t('offerForm.label.workStyle') }}</span>
        <select v-model="form.work_style" class="select">
          <option value="">{{ $t('offerForm.undecided') }}</option>
          <option v-for="w in WORK_STYLES" :key="w" :value="w">{{ workStyleLabel(w) }}</option>
        </select>
      </label>

      <label class="field"><span>{{ $t('offerForm.label.received') }}</span>
        <input v-model="form.received_at" class="input" type="date" />
      </label>
      <label class="field"><span>{{ $t('offerForm.label.deadline') }}</span>
        <input v-model="form.deadline" class="input" type="date" />
      </label>
      <label class="field span2"><span>{{ $t('offerForm.label.contact') }}</span>
        <input v-model="form.contact" class="input" :placeholder="$t('offerForm.placeholder.contact')" />
      </label>

      <label class="field span3"><span>{{ $t('offerForm.label.nextAction') }}</span>
        <input v-model="form.next_action" class="input" :placeholder="$t('offerForm.placeholder.nextAction')" />
      </label>
      <label class="field"><span>{{ $t('offerForm.label.nextDate') }}</span>
        <input v-model="form.next_action_at" class="input" type="date" />
      </label>

      <label class="field span3"><span>{{ $t('offerForm.label.tags') }}</span>
        <input v-model="form.tags" class="input" :placeholder="$t('offerForm.placeholder.tags')" />
      </label>
      <div class="field"><span>{{ $t('offerForm.label.rating') }}</span>
        <Stars v-model="form.rating" editable />
      </div>

      <label class="field span4"><span>{{ $t('offerForm.label.notes') }}</span>
        <textarea v-model="form.notes" class="textarea" rows="4" :placeholder="$t('offerForm.placeholder.notes')" />
      </label>
    </form>
    <template #footer>
      <button class="btn" type="button" @click="emit('close')">{{ $t('common.cancel') }}</button>
      <button class="btn primary" type="submit" form="offer-form" :disabled="saving">
        {{ saving ? $t('offerForm.saving') : $t('common.save') }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.span2 { grid-column: span 2; }
.span3 { grid-column: span 3; }
.span4 { grid-column: span 4; }
@media (max-width: 640px) {
  .grid { grid-template-columns: 1fr 1fr; }
  .span2, .span3, .span4 { grid-column: span 2; }
}
</style>
