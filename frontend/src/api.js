import { currentLocale, t, te } from './i18n'
import { STATUS_MAP } from './constants'

// The backend sends codes, not prose: {code, params} for errors, and validator messages are codes too.
// Text comes from messages/backend/*.js, so errors show in the active locale.
function codeMessage(code, params = {}) {
  if (!te(`backend.${code}`)) return code
  // params that hold a status key (e.g. errors.status_backward) show the status label
  const shown = { ...params }
  for (const k of ['from', 'to', 'status']) if (STATUS_MAP[shown[k]]) shown[k] = STATUS_MAP[shown[k]].label
  return t(`backend.${code}`, shown)
}

function errorMessage(res, data) {
  const { detail } = data
  if (detail && typeof detail === 'object' && detail.code) return codeMessage(detail.code, detail.params)
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const code = d.msg.replace(/^Value error, /, '')
        // FastAPI's own messages (e.g. "String should have at least 1 character") have no code: name the field instead
        return te(`backend.${code}`) ? codeMessage(code) : t('backend.errors.invalid_field', { field: String(d.loc?.at(-1) ?? '') })
      })
      .join('；')
  }
  return `${res.status} ${res.statusText}`
}

async function request(method, url, body, { keepalive = false } = {}) {
  const headers = { 'Accept-Language': currentLocale() }
  if (body) headers['Content-Type'] = 'application/json'
  const res = await fetch('/api' + url, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    keepalive, // lets the last auto-save finish while the tab is closing
  })
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      msg = errorMessage(res, await res.json())
    } catch {}
    const err = new Error(msg)
    err.status = res.status
    throw err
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
  listSchedules: (start, end) => request('GET', '/schedules' + query({ start, end })),
  upcomingSchedules: (days) => request('GET', '/schedules/upcoming' + query({ days })),
  createSchedule: (offerId, data) => request('POST', `/offers/${offerId}/schedules`, data),
  updateSchedule: (id, data) => request('PATCH', `/schedules/${id}`, data),
  deleteSchedule: (id) => request('DELETE', `/schedules/${id}`),
  listEntrySheets: () => request('GET', '/entry-sheets'),
  getEntrySheet: (id) => request('GET', `/entry-sheets/${id}`),
  createEntrySheet: (data) => request('POST', '/entry-sheets', data),
  updateEntrySheet: (id, data) => request('PUT', `/entry-sheets/${id}`, data),
  deleteEntrySheet: (id) => request('DELETE', `/entry-sheets/${id}`),
  createEsVersion: (sheetId, data) => request('POST', `/entry-sheets/${sheetId}/versions`, data),
  updateEsVersion: (sheetId, id, data) => request('PATCH', `/entry-sheets/${sheetId}/versions/${id}`, data),
  deleteEsVersion: (sheetId, id) => request('DELETE', `/entry-sheets/${sheetId}/versions/${id}`),
  saveEsAnswer: (sheetId, versionId, questionId, text, keepalive = false) =>
    request('PUT', `/entry-sheets/${sheetId}/versions/${versionId}/answers/${questionId}`, { text }, { keepalive }),
  createEsSnapshot: (sheetId, versionId) => request('POST', `/entry-sheets/${sheetId}/versions/${versionId}/snapshots`, {}),
  listEsSnapshots: (sheetId, versionId) => request('GET', `/entry-sheets/${sheetId}/versions/${versionId}/snapshots`),
  getEsSnapshot: (sheetId, versionId, id) => request('GET', `/entry-sheets/${sheetId}/versions/${versionId}/snapshots/${id}`),
  restoreEsSnapshot: (sheetId, versionId, id) =>
    request('POST', `/entry-sheets/${sheetId}/versions/${versionId}/snapshots/${id}/restore`, {}),
  deleteEsSnapshot: (sheetId, versionId, id) => request('DELETE', `/entry-sheets/${sheetId}/versions/${versionId}/snapshots/${id}`),
  createEsCard: (sheetId, name, kind = 'education') => request('POST', `/entry-sheets/${sheetId}/cards`, { name, kind }),
  renameEsCard: (sheetId, id, name) => request('PATCH', `/entry-sheets/${sheetId}/cards/${id}`, { name }),
  deleteEsCard: (sheetId, id) => request('DELETE', `/entry-sheets/${sheetId}/cards/${id}`),
  orderEsCards: (sheetId, ids) => request('PUT', `/entry-sheets/${sheetId}/cards/order`, { ids }),
  researchMeta: () => request('GET', '/research/meta'),
  researchModels: () => request('GET', '/research/models'),
  getResearch: (id) => request('GET', `/offers/${id}/research`),
  runResearch: (id) => request('POST', `/offers/${id}/research`),
  researchStatus: (id, known = []) => request('GET', `/offers/${id}/research/status` + query({ known: known.join(',') })),
  researchLiveCall: (id, callId) => request('GET', `/offers/${id}/research/live/${callId}`),
  researchRuns: (id) => request('GET', `/offers/${id}/research/runs`),
  researchRun: (runId) => request('GET', `/research/runs/${runId}`),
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
