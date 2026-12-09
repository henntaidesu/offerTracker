<script setup>
import { computed, reactive, ref } from 'vue'
import DatePicker from './DatePicker.vue'
import { isoDate, localNow } from '../constants'
import { intlLocale } from '../i18n'

// 定时发送, as Gmail's menu beside 发送: tomorrow morning, tomorrow afternoon, next Monday morning, or a picked time.
// pick gets the local time YYYY-MM-DDTHH:MM:00
defineProps({ disabled: { type: Boolean, default: false } })
const emit = defineEmits(['pick'])

const open = ref(false)
const custom = ref(false)
const day = (offset, hour) => {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return `${isoDate(d)}T${String(hour).padStart(2, '0')}:00:00`
}
const nextMonday = () => (8 - new Date().getDay()) % 7 || 7
const presets = computed(() => [
  { key: 'tomorrowMorning', at: day(1, 8) },
  { key: 'tomorrowAfternoon', at: day(1, 13) },
  { key: 'mondayMorning', at: day(nextMonday(), 8) },
])
const when = reactive({ date: isoDate(new Date(Date.now() + 86400000)), time: '09:00' })
const picked = computed(() => `${when.date}T${when.time}:00`)
const past = computed(() => !when.date || !when.time || picked.value.slice(0, 16) <= localNow())
const label = (at) => new Date(at).toLocaleString(intlLocale(), { month: 'short', day: 'numeric', weekday: 'short', hour: '2-digit', minute: '2-digit' })

function pick(at) {
  open.value = false
  custom.value = false
  emit('pick', at)
}
</script>

<template>
  <div class="later">
    <button type="button" class="btn primary caret" :disabled="disabled" :title="$t('mail.compose.later')" @click="open = !open">▾</button>
    <div v-if="open" class="menu" @keydown.esc.stop="open = false">
      <div class="head">{{ $t('mail.compose.later') }}</div>
      <template v-if="!custom">
        <button v-for="p in presets" :key="p.key" type="button" class="item" @click="pick(p.at)">
          <span>{{ $t(`mail.compose.presets.${p.key}`) }}</span><span class="muted num">{{ label(p.at) }}</span>
        </button>
        <button type="button" class="item" @click="custom = true">📅 {{ $t('mail.compose.pickTime') }}</button>
      </template>
      <div v-else class="custom">
        <DatePicker v-model="when.date" :clearable="false" :min="isoDate(new Date())" />
        <input v-model="when.time" type="time" class="input" />
        <p v-if="past" class="warn">{{ $t('reply.pastTime') }}</p>
        <div class="row">
          <button type="button" class="btn ghost sm" @click="custom = false">{{ $t('common.cancel') }}</button>
          <button type="button" class="btn primary sm" :disabled="past" @click="pick(picked)">{{ $t('mail.compose.schedule') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.later { position: relative; display: inline-flex; }
.caret { padding: 0 8px; margin-left: -6px; border-top-left-radius: 0; border-bottom-left-radius: 0; border-left: 1px solid rgba(255, 255, 255, .25); }
.menu {
  position: absolute; right: 0; bottom: calc(100% + 6px); z-index: 10; width: 290px; padding: 6px;
  background: var(--surface); border: 1px solid var(--border-strong); border-radius: var(--radius-sm); box-shadow: 0 12px 30px rgba(0, 0, 0, .4);
}
.head { padding: 6px 8px; font-size: 12px; color: var(--muted); }
.item {
  display: flex; justify-content: space-between; gap: 10px; width: 100%; padding: 8px; border: 0; border-radius: 4px;
  background: transparent; color: var(--text); font: 13px var(--font); text-align: left; cursor: pointer;
}
.item:hover { background: var(--surface-2); }
.custom { display: flex; flex-direction: column; gap: 8px; padding: 6px 8px 8px; }
.row { display: flex; justify-content: flex-end; gap: 6px; }
.warn { margin: 0; font-size: 12px; color: var(--warn); }
</style>
