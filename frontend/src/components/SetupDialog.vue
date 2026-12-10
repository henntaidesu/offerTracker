<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../api'
import { confirmDialog } from '../confirm'
import { LOCALES, savedLocale, setLocale } from '../i18n'
import { loadSetup, setupState } from '../setup'
import { toast } from '../toast'

// First-run screen: no close button and no Esc, the app is only usable once both are picked.
// The language picked here is the AI output language (changeable in settings, with a confirm) and the starting
// interface language (switchable in settings).
// Clicking a language switches the screen to it at once, so the rest is read in the chosen language;
// it is saved only on confirm.
const { t } = useI18n()

const DEGREES = [
  { key: 'bachelor', msg: 'settings.degreeBachelor' },
  { key: 'master', msg: 'settings.degreeMaster' },
  { key: 'doctor', msg: 'settings.degreeDoctor' },
]

// The interface language this browser already saved is picked first; without one, Japanese (with 修士 below).
// The screen opens in it, but nothing is saved before confirm, so a saved interface language is not overwritten.
const DEFAULT_LANG = 'ja'
const lang = ref(savedLocale() || DEFAULT_LANG)
setLocale(lang.value, { save: false })
const degree = ref('master') // 修士 is picked by default: the same as the backend's default (database.DEFAULT_SETTINGS)
const saving = ref(false)
const ready = computed(() => lang.value && degree.value && !saving.value)

function pickLang(code) {
  lang.value = code
  setLocale(code, { save: false })
}

async function submit() {
  if (!ready.value) return
  const name = LOCALES.find((l) => l.code === lang.value).label
  const ok = await confirmDialog(t('setup.confirm', { name }), {
    title: t('setup.confirmTitle'),
    okText: t('setup.confirmOk'),
  })
  if (!ok) return
  saving.value = true
  try {
    await api.setup({ locale: lang.value, degree: degree.value })
    setLocale(lang.value) // the interface starts in the picked language (switchable in settings)
    setupState.aiLocale = lang.value
    setupState.needed = false
    toast(t('setup.done'))
  } catch (e) {
    if (e.status === 409) await loadSetup() // already set up (another tab): take the saved language
    else toast(e.message, 'err')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="overlay">
      <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="setup-title">
        <div class="brand"><span class="logo">◆</span> Offer Tracker</div>
        <h2 id="setup-title">{{ $t('setup.title') }}</h2>
        <p class="sub">{{ $t('setup.subtitle') }}</p>

        <section>
          <div class="label">{{ $t('setup.languageLabel') }}</div>
          <div class="choices">
            <button v-for="l in LOCALES" :key="l.code" type="button" class="choice" :class="{ on: lang === l.code }"
              :aria-pressed="lang === l.code" @click="pickLang(l.code)">{{ l.label }}</button>
          </div>
        </section>

        <section>
          <div class="label">{{ $t('setup.degreeLabel') }}</div>
          <div class="choices">
            <button v-for="d in DEGREES" :key="d.key" type="button" class="choice" :class="{ on: degree === d.key }"
              :aria-pressed="degree === d.key" @click="degree = d.key">{{ $t(d.msg) }}</button>
          </div>
        </section>

        <footer>
          <button class="btn primary" type="button" :disabled="!ready" @click="submit">
            {{ saving ? $t('setup.saving') : $t('setup.start') }}
          </button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.overlay {
  position: fixed; inset: 0; z-index: 40; /* under Modal (50), so the confirm dialog shows on top */
  background: var(--bg);
  display: flex; align-items: center; justify-content: center;
  padding: 24px 16px; overflow-y: auto;
}
.dialog {
  width: 100%; max-width: 520px;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  padding: 28px 28px 22px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, .5);
}
.brand { display: flex; align-items: center; gap: 8px; font-weight: 700; color: var(--text-2); margin-bottom: 18px; }
.logo { color: var(--accent); }
h2 { margin: 0 0 6px; font-size: 20px; }
.sub { margin: 0 0 22px; color: var(--text-2); line-height: 1.6; }
section { margin-bottom: 22px; }
.label { font-size: 12px; color: var(--text-2); margin-bottom: 8px; font-weight: 600; }
.choices { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.choice {
  height: 48px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--surface-2);
  color: var(--text); font: 600 15px var(--font); cursor: pointer;
}
.choice:hover { border-color: var(--border-strong); }
.choice.on { border-color: var(--accent); background: var(--accent-soft); }
footer { display: flex; align-items: center; justify-content: flex-end; gap: 12px; padding-top: 6px; }
</style>
