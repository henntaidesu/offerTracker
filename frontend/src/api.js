async function request(method, url, body) {
  const res = await fetch('/api' + url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (Array.isArray(data.detail)) msg = data.detail.map((d) => d.msg.replace(/^Value error, /, '')).join('；')
    } catch {}
    throw new Error(msg)
  }
  return res.status === 204 ? null : res.json()
}

function query(params = {}) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v != null))
  const qs = new URLSearchParams(clean).toString()
  return qs ? `?${qs}` : ''
}

export const api = {
  listOffers: (params) => request('GET', '/offers' + query(params)),
  getOffer: (id) => request('GET', `/offers/${id}`),
  createOffer: (data) => request('POST', '/offers', data),
  updateOffer: (id, data) => request('PATCH', `/offers/${id}`, data),
  deleteOffer: (id) => request('DELETE', `/offers/${id}`),
  addEvent: (id, data) => request('POST', `/offers/${id}/events`, data),
  deleteEvent: (id) => request('DELETE', `/events/${id}`),
  stats: () => request('GET', '/stats'),
  researchMeta: () => request('GET', '/research/meta'),
  researchModels: () => request('GET', '/research/models'),
  getResearch: (id) => request('GET', `/offers/${id}/research`),
  runResearch: (id) => request('POST', `/offers/${id}/research`),
  researchStatus: (id) => request('GET', `/offers/${id}/research/status`),
  batchResearchStatus: () => request('GET', '/research/batch'),
  startBatchResearch: (refresh = false) => request('POST', '/research/batch' + query({ refresh: refresh || null })),
  cancelBatchResearch: () => request('DELETE', '/research/batch'),
  getSettings: () => request('GET', '/settings'),
  saveSettings: (data) => request('PUT', '/settings', data),
  syncSources: () => request('GET', '/sync'),
  syncStatus: (source) => request('GET', `/sync/${source}`),
  syncStart: (source) => request('POST', `/sync/${source}`),
  syncCancel: (source) => request('DELETE', `/sync/${source}`),
}
