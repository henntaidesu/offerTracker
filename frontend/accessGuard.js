// 允许其他设备访问 (settings page, 系统管理): the page server listens on every network interface (0.0.0.0), so other
// devices of the network can reach it; while the setting is off, it answers only this computer. The backend itself only
// listens on 127.0.0.1, so everything another device could do goes through here.
//
// The setting lives in the backend (GET /api/system/access); it is asked again when it is a few seconds old. Until the
// backend has answered once (it may still be starting), other devices are turned away.

const LOCAL = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1'])
const FRESH_MS = 3000

const PAGE = `<!doctype html><meta charset="utf-8"><title>Offer Tracker</title>
<body style="font-family:system-ui,sans-serif;background:#0b0c0f;color:#e5e7eb;display:grid;place-items:center;height:100vh;margin:0">
<div style="max-width:520px;padding:24px;line-height:1.7">
<h1 style="font-size:20px">Offer Tracker</h1>
<p>此应用只允许在运行它的电脑上打开。要从这台设备访问，请在那台电脑的「设置」→「系统管理」中开启「允许其他设备访问」。</p>
<p>This app only opens on the computer it runs on. To use it from this device, turn on "Allow other devices" in Settings → System on that computer.</p>
<p>このアプリは実行しているパソコンでしか開けません。この端末から使うには、そのパソコンの「設定」→「システム管理」で「他の端末からのアクセスを許可」をオンにしてください。</p>
</div></body>`

export function accessGuard(apiPort) {
  let allow = false
  let askedAt = 0
  let asking = null

  async function refresh() {
    try {
      const res = await fetch(`http://127.0.0.1:${apiPort}/api/system/access`, { signal: AbortSignal.timeout(2000) })
      if (res.ok) allow = (await res.json()).allow_remote === true
    } catch {
      // the backend is starting or stopped: keep the last answer (turned away until there is one)
    }
    askedAt = Date.now()
  }

  async function allowed(req) {
    if (LOCAL.has(req.socket.remoteAddress)) return true
    if (Date.now() - askedAt > FRESH_MS) {
      asking ??= refresh().finally(() => { asking = null })
      await asking
    }
    return allow
  }

  function install(server) {
    server.middlewares.use(async (req, res, next) => {
      if (await allowed(req)) return next()
      res.statusCode = 403
      res.setHeader('Content-Type', 'text/html; charset=utf-8')
      res.setHeader('Cache-Control', 'no-store')
      res.end(PAGE)
    })
    // websockets (the page's live reload) are not middleware requests: close the ones of other devices right away,
    // on the answer at hand (it is at most a few seconds old while someone is using the page)
    server.httpServer?.prependListener('upgrade', (req, socket) => {
      if (LOCAL.has(req.socket.remoteAddress) || allow) return
      socket.destroy()
    })
    refresh()
    const timer = setInterval(refresh, FRESH_MS * 2)
    timer.unref?.()
  }

  return {
    name: 'offer-tracker-access-guard',
    configureServer: install,
    configurePreviewServer: install,
  }
}
