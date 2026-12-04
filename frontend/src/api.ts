const BASE = '/api'

function onUnauthorized() {
  window.dispatchEvent(new CustomEvent('lt:unauthorized'))
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    ...init,
  })
  const text = await resp.text()
  let body: any = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = { detail: text.slice(0, 300) }
  }
  if (resp.status === 401 && !path.startsWith('/auth/')) onUnauthorized()
  if (!resp.ok) {
    throw new Error(body?.detail || `请求失败 (${resp.status})`)
  }
  return body as T
}

function qs(params: Record<string, unknown>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue
    p.set(k, String(v))
  }
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const api = {
  health: () => request<any>('/health'),
  searchAirports: (q: string) =>
    request<{ results: any[] }>(`/airports/search${qs({ q, limit: 12 })}`),
  airport: (code: string) => request<any>(`/airports/${encodeURIComponent(code)}`),
  board: (p: {
    airport: string
    date?: string
    direction?: string
    refresh?: boolean
  }) => request<any>(`/board${qs(p)}`),
  photo: (reg: string) => request<any>(`/photo${qs({ reg })}`),
  painted: (q = '') => request<any>(`/painted${qs({ q })}`),
  paintedRefresh: () => request<any>('/painted/refresh', { method: 'POST' }),
  paintedToLiveries: (dryRun = false) =>
    request<any>(`/painted/import-to-liveries${dryRun ? '?dry_run=true' : ''}`, { method: 'POST' }),
  adsbNearby: (p: { airport: string; radius_km?: number; refresh?: boolean }) =>
    request<any>(`/adsb/nearby${qs(p)}`),

  // ---- auth
  me: () => request<{ user: any; auth_required: boolean }>('/auth/me'),
  login: (username: string, password: string) =>
    request<any>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  logout: () => request<any>('/auth/logout', { method: 'POST' }),
  users: () => request<any>('/auth/users'),
  createUser: (body: { username: string; password: string; role: string }) =>
    request<any>('/auth/users', { method: 'POST', body: JSON.stringify(body) }),
  updateUser: (username: string, body: { role?: string; password?: string }) =>
    request<any>(`/auth/users/${encodeURIComponent(username)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  deleteUser: (username: string) =>
    request<any>(`/auth/users/${encodeURIComponent(username)}`, { method: 'DELETE' }),
  changeCredentials: (body: {
    current_password: string
    username: string
    new_password: string
  }) => request<any>('/auth/credentials', { method: 'POST', body: JSON.stringify(body) }),

  // ---- liveries
  liveries: (q = '') => request<any>(`/liveries${qs({ q })}`),
  saveLivery: (body: Record<string, unknown>) =>
    request<any>('/liveries', { method: 'POST', body: JSON.stringify(body) }),
  deleteLivery: (reg: string) => request<any>(`/liveries/${reg}`, { method: 'DELETE' }),
  importLiveries: (body: { items: unknown[]; mode?: 'merge' | 'replace'; dry_run?: boolean }) =>
    request<any>('/liveries/import', { method: 'POST', body: JSON.stringify(body) }),
  exportLiveries: async (): Promise<{ blob: Blob; filename: string }> => {
    const resp = await fetch(`${BASE}/liveries/export`, { credentials: 'same-origin' })
    if (resp.status === 401) onUnauthorized()
    if (!resp.ok) throw new Error(`导出失败 (${resp.status})`)
    const disposition = resp.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename="?([^";]+)"?/)
    return { blob: await resp.blob(), filename: match?.[1] || 'liverytrace-liveries.json' }
  },


  // ---- logs
  logs: (p: { provider?: string; only_error?: boolean; q?: string; limit?: number; offset?: number }) =>
    request<any>(`/logs${qs(p)}`),
  logStats: () => request<any>('/logs/stats'),
  clearLogs: () => request<any>('/logs', { method: 'DELETE' }),

  // ---- runways / spots
  runways: (code: string, p: { at?: string; refresh?: boolean } = {}) =>
    request<any>(`/airport/${code}/runways${qs(p)}`),
  addSpot: (body: Record<string, unknown>) =>
    request<any>('/spots', { method: 'POST', body: JSON.stringify(body) }),
  deleteSpot: (id: number) => request<any>(`/spots/${id}`, { method: 'DELETE' }),

  // ---- settings
  settings: () => request<any>('/settings'),
  saveSettings: (body: unknown) =>
    request<any>('/settings', { method: 'PUT', body: JSON.stringify(body) }),
  testProvider: (id: string) => request<any>(`/settings/test/${id}`, { method: 'POST' }),
  clearCache: () => request<any>('/settings/cache/clear', { method: 'POST' }),
}

