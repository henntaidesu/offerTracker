import { reactive } from 'vue'
import { api } from './api'
import { setLocale } from './i18n'

// First run: the language and the degree are picked once on SetupDialog. The language lives in the backend settings
// (settings.locale) and is fixed from then on, so it wins over whatever this browser has stored.
export const setupState = reactive({ needed: false })

const RETRY_MS = 2000

/** Reads settings.locale; keeps retrying while the backend is still starting up. */
export async function loadSetup() {
  for (;;) {
    try {
      const s = await api.getSettings()
      if (s.locale) setLocale(s.locale)
      setupState.needed = !s.locale
      return
    } catch (e) {
      if (e.status) return // the backend answered with an error: nothing to wait for
      await new Promise((r) => setTimeout(r, RETRY_MS))
    }
  }
}
