<script setup>
import Modal from './Modal.vue'
import { answerConfirm, confirmState } from '../confirm'
</script>

<template>
  <Modal :title="confirmState.title" width="440px" @close="answerConfirm(false)">
    <p class="msg">{{ confirmState.message }}</p>
    <template #footer>
      <button class="btn" type="button" @click="answerConfirm(false)">{{ $t('common.cancel') }}</button>
      <button
        class="btn" :class="confirmState.danger ? 'danger' : 'primary'" type="button" autofocus
        @click="answerConfirm(true)"
      >{{ confirmState.okText }}</button>
    </template>
  </Modal>
</template>

<style scoped>
.msg { margin: 0; white-space: pre-line; line-height: 1.7; }
</style>
