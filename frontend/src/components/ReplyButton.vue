<script setup>
import { ref } from 'vue'
import ReplyDialog from './ReplyDialog.vue'

// The AI 回复 button of a mail / message: the dialog asks what to reply, the backend drafts it from that, and the draft is
// checked, edited and confirmed before anything is sent
defineProps({
  offerId: { type: Number, required: true },
  company: { type: String, default: '' },
  kind: { type: String, required: true }, // 'mail' | 'message'
  refId: { type: Number, required: true },
})

const open = ref(false)
</script>

<template>
  <button type="button" class="btn primary sm reply" :title="$t('reply.tip')" @click.stop="open = true">{{ $t('reply.button') }}</button>
  <ReplyDialog v-if="open" :offer-id="offerId" :company="company" :kind="kind" :ref-id="refId" @close="open = false" />
</template>

<style scoped>
.reply { flex: none; }
</style>
