<script setup>
import ComboInput from './ComboInput.vue'

// add / edit one 逆質問; the page owns the form object and does the saving
defineProps({
  form: { type: Object, required: true },
  offers: { type: Array, default: () => [] },
  categories: { type: Array, default: () => [] },
  saving: { type: Boolean, default: false },
})
defineEmits(['save', 'cancel'])
</script>

<template>
  <form class="qform" @submit.prevent="$emit('save')">
    <label class="field"><span>{{ $t('questions.label.category') }}</span>
      <ComboInput v-model="form.category" :options="categories" />
    </label>
    <label class="field"><span>{{ $t('questions.label.company') }}</span>
      <select v-model="form.offer_id" class="select">
        <option :value="null">{{ $t('questions.general') }}</option>
        <option v-for="o in offers" :key="o.id" :value="o.id">{{ o.company }}</option>
      </select>
    </label>
    <label class="field span2"><span>{{ $t('questions.label.question') }}<em>*</em></span>
      <textarea
        v-model="form.question" class="textarea" rows="2" :placeholder="$t('questions.placeholder.question')" autofocus
        @keydown.ctrl.enter="$emit('save')"
      />
    </label>
    <label class="field span2"><span>{{ $t('questions.label.note') }}</span>
      <textarea v-model="form.note" class="textarea" rows="2" :placeholder="$t('questions.placeholder.note')" @keydown.ctrl.enter="$emit('save')" />
    </label>
    <div class="actions span2">
      <label class="check"><input v-model="form.starred" type="checkbox" /> ★ {{ $t('questions.label.starred') }}</label>
      <button class="btn" type="button" @click="$emit('cancel')">{{ $t('common.cancel') }}</button>
      <button class="btn primary" :disabled="saving">{{ $t('common.save') }}</button>
    </div>
  </form>
</template>

<style scoped>
.qform { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 14px; }
.span2 { grid-column: span 2; }
.actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
.check { display: flex; align-items: center; gap: 6px; margin-right: auto; font-size: 13px; color: var(--text-2); cursor: pointer; }
@media (max-width: 760px) {
  .qform { grid-template-columns: 1fr; }
  .span2 { grid-column: auto; }
}
</style>
