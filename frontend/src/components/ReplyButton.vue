<script setup>
import { ref } from 'vue'
import ReplyDialog from './ReplyDialog.vue'
import { api } from '../api'
import { toast } from '../toast'

// The AI 回复 button of a mail / message: the backend drafts an answer, which pops up in a dialog to be checked, edited and
// confirmed before anything is sent
const props = defineProps({
  offerId: { type: Number, required: true },
  company: { type: String, default: '' },
  kind: { type: String, required: true }, // 'mail' | 'message'
  refId: { type: Number, required: true },
})

const drafting = ref(false)
const draft = ref(null)

async function start() {
  drafting.value = true
  try {
    draft.value = await api.replyDraft(props.offerId, { kind: props.kind, ref_id: props.refId })
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    drafting.value = false
  }
}
</script>

<template>
  <button type="button" class="btn primary sm reply" :disabled="drafting" :title="$t('reply.tip')" @click.stop="start">
    {{ drafting ? $t('reply.drafting') : $t('reply.button') }}
  </button>
  <ReplyDialog v-if="draft" :offer-id="offerId" :company="company" :kind="kind" :ref-id="refId" :draft="draft" @close="draft = null" />
</template>

<style scoped>
.reply { flex: none; }
</style>
