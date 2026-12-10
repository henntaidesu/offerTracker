import { reactive } from 'vue'
import { api } from './api'
import { savedLocale, setLocale } from './i18n'

// First run: the language and the degree are picked once on SetupDialog. That language is the AI output language
// (settings.locale in the backend, changed on the settings page). The interface language starts as it and can be switched in
// settings any time (browser-local); the backend ignores it for AI output.
export const setupState = reactive({ needed: false, aiLocale: null })

const RETRY_MS = 2000

/** Reads settings.locale (the AI language); keeps retrying while the backend is still starting up. */
export async function loadSetup() {
  for (;;) {
    try {
      const s = await api.getSettings()
      setupState.aiLocale = s.locale
      setupState.needed = !s.locale
      if (s.locale && !savedLocale()) setLocale(s.locale) // a browser that never picked one starts in the AI language
      return
    } catch (e) {
      // the backend answered with an error: nothing to wait for. No answer at all (fetch failed, or the dev server's
      // proxy could not reach it) means it is still starting up: ask again.
      if (e.status && !e.unreachable) return
      await new Promise((r) => setTimeout(r, RETRY_MS))
    }
  }
}
