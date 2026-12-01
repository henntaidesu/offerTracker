<script setup>
import { computed, ref } from 'vue'
import Modal from './Modal.vue'
import ScheduleFields from './ScheduleFields.vue'
import { api } from '../api'
import { answerParse, parseState } from '../parseSchedule'
import { scheduleError, scheduleFormOf, schedulePayload } from '../scheduleForm'
import { toast } from '../toast'

// The 日程 read out of a message, for the user to confirm: every one can be changed here, and only the ticked ones are saved.
// One that is on the list already starts unticked.
const offer = parseState.offer
const items = ref(parseState.items.map((c) => ({ include: !c.duplicate, duplicate: c.duplicate, form: scheduleFormOf(c) })))
const created = [] // what has been saved so far (a failure part way leaves the rest here to be saved again)
const saving = ref(false)

const chosen = computed(() => items.value.filter((it) => it.include))
const errorOf = (it) => scheduleError(it.form)
const ready = computed(() => chosen.value.length > 0 && !chosen.value.some(errorOf) && !saving.value)

async function submit() {
  saving.value = true
  try {
    for (const it of [...chosen.value]) {
      created.push(await api.createSchedule(offer.id, schedulePayload(it.form)))
      items.value = items.value.filter((x) => x !== it) // saved: it leaves the list, so a retry does not add it twice
    }
    answerParse(created)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}

function cancel() {
  if (!saving.value) answerParse(created)
}
</script>

<template>
  <Modal :title="$t('schedule.parse.confirmTitle', { company: offer.company })" width="680px" @close="cancel">
    <p class="intro">{{ $t('schedule.parse.intro', { n: items.length }) }}</p>

    <section v-for="(it, i) in items" :key="i" class="item" :class="{ off: !it.include }">
      <header>
        <label class="pick">
          <input v-model="it.include" type="checkbox" />
          <span>{{ $t('schedule.parse.include') }}</span>
        </label>
        <span v-if="it.duplicate" class="dup" :title="$t('schedule.parse.duplicateTip')">{{ $t('schedule.parse.duplicate') }}</span>
        <span class="no num muted">{{ i + 1 }} / {{ items.length }}</span>
      </header>
      <div class="body"><ScheduleFields :form="it.form" /></div>
      <p v-if="it.include && errorOf(it)" class="err">{{ errorOf(it) }}</p>
    </section>

    <template #footer>
      <button class="btn" type="button" :disabled="saving" @click="cancel">{{ $t('common.cancel') }}</button>
      <button class="btn primary" type="button" :disabled="!ready" @click="submit">
        {{ saving ? $t('schedule.saving') : $t('schedule.parse.submit', { n: chosen.length }) }}
      </button>
    </template>
  </Modal>
</template>

<style scoped>
.intro { margin: 0 0 14px; font-size: 13px; color: var(--text-2); line-height: 1.6; }
.item { padding: 14px; margin-bottom: 12px; border: 1px solid var(--border-strong); border-radius: 10px; background: var(--surface-2); }
.item:last-child { margin-bottom: 0; }
.item header { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.pick { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 500; cursor: pointer; }
.pick input { accent-color: var(--accent); width: 15px; height: 15px; margin: 0; }
.dup { padding: 0 8px; border-radius: 999px; font-size: 11px; line-height: 18px; background: var(--warn); color: #000; }
.no { margin-left: auto; font-size: 12px; }
.body { transition: opacity .15s; }
.item.off .body { opacity: .5; }
.err { margin: 10px 0 0; font-size: 12px; color: var(--danger); }
</style>
