// 系统管理: the installed version, the latest update check and the update itself (backend/app/system.py).
// Shared by the settings page and the "new version" notice in App.vue. The backend checks by itself (自动检查更新),
// but nothing is installed until the user presses 更新系统 and confirms — unless 自动更新 is on: then the backend
// installs it by itself, and the page reloads once it sees the new version running.
import { computed, reactive } from 'vue'
import { api } from './api'
import { confirmDialog } from './confirm'
import { t } from './i18n'
import { toast } from './toast'

const WATCH_MS = 5 * 60 * 1000 // how often the page asks what the backend's automatic check found (no fetch)
const AUTO_WATCH_MS = 30 * 1000 // the same with 自动更新 on: the page follows an installed update soon
const DISMISS_KEY = 'update-dismissed' // the latest commit put off with 稍后: its notice stays hidden

export const updateState = reactive({
  system: null, // {supported, reason, supervised, boot, branch, current, last_check, auto_update}
  checking: false,
  updating: false,
  restarting: false,
  dismissed: readDismissed(),
})

export const lastCheck = computed(() => updateState.system?.last_check ?? null)
export const updateAvailable = computed(() => (lastCheck.value?.behind ?? 0) > 0)
export const updateBusy = computed(() => updateState.checking || updateState.updating || updateState.restarting)
// the sidebar notice: an update was found, and it was not put off with 稍后
export const updateNotice = computed(() => updateAvailable.value && lastCheck.value.latest?.hash !== updateState.dismissed)

function readDismissed() {
  try {
    return localStorage.getItem(DISMISS_KEY)
  } catch {
    return null
  }
}

export function dismissUpdate() {
  updateState.dismissed = lastCheck.value?.latest?.hash ?? null
  try {
    localStorage.setItem(DISMISS_KEY, updateState.dismissed ?? '')
  } catch {
    // without storage the notice only stays hidden until the page reloads
  }
}

export async function loadSystem({ quiet = false } = {}) {
  try {
    updateState.system = await api.systemVersion()
  } catch (e) {
    if (!quiet) toast(e.message, 'err')
  }
}

export function setAutoUpdate(on) {
  if (updateState.system) updateState.system = { ...updateState.system, auto_update: on }
}

// a new boot id or a new HEAD that this page did not install itself: 自动更新 put a new version in, so load it
function installedByBackend(before, now) {
  if (!before || !now || updateBusy.value) return false
  return before.boot !== now.boot || (before.current?.hash && before.current.hash !== now.current?.hash)
}

// asks the backend now (and every WATCH_MS) what its automatic check found
let watching = false
export function watchUpdates() {
  if (watching) return
  watching = true
  const tick = async () => {
    const before = updateState.system
    await loadSystem({ quiet: true })
    if (installedByBackend(before, updateState.system)) return reloadSoon()
    if (updateState.system && !updateState.system.supported) return // no git or no checkout: nothing to watch
    setTimeout(tick, updateState.system?.auto_update ? AUTO_WATCH_MS : WATCH_MS)
  }
  tick()
}

// quiet = a check nobody asked for: its failure (e.g. offline) is not worth a toast
export async function checkUpdate({ quiet = false } = {}) {
  updateState.checking = true
  try {
    const found = await api.checkUpdate()
    updateState.system = { ...updateState.system, last_check: found }
  } catch (e) {
    if (!quiet) toast(e.message, 'err')
    await loadSystem({ quiet: true }) // the failed check is the latest one now
  } finally {
    updateState.checking = false
  }
}

// only after the user's OK: git pull + changed deps, then the backend restarts and the page reloads
export async function runUpdate() {
  const ok = await confirmDialog(t('settings.systemUpdateConfirm'), {
    title: t('settings.systemUpdateConfirmTitle'),
    okText: t('settings.systemUpdateOk'),
  })
  if (!ok) return
  updateState.updating = true
  try {
    const r = await api.updateSystem()
    updateState.system = { ...updateState.system, current: r.current, last_check: { ...lastCheck.value, behind: 0, commits: [] } }
    if (!r.updated) return toast(t('settings.systemNoUpdate'))
    if (r.frontend_deps) toast(t('settings.systemFrontendDeps'))
    if (r.manual_restart) return toast(t('settings.systemManualRestart'), 'err')
    if (r.restart) {
      await api.restartSystem()
      return waitForRestart()
    }
    reloadSoon()
  } catch (e) {
    toast(e.message, 'err')
    await loadSystem({ quiet: true })
  } finally {
    updateState.updating = false
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// the backend is gone for a few seconds while backend/serve.py starts it again; a new boot id means the new one is up
async function waitForRestart() {
  updateState.restarting = true
  const before = updateState.system.boot
  const until = Date.now() + 120_000
  while (Date.now() < until) {
    await sleep(1500)
    try {
      if ((await api.systemVersion()).boot !== before) return reloadSoon()
    } catch {
      // still restarting
    }
  }
  updateState.restarting = false
  toast(t('settings.systemRestartTimeout'), 'err')
}

// the page loads again, so the updated frontend is what runs from now on
function reloadSoon() {
  toast(t('settings.systemDone'))
  setTimeout(() => location.reload(), 1200)
}
