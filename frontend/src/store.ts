import { reactive } from 'vue'
import { api } from './api'
import type { AuthUser, MapPreset, ProviderInfo } from './types'

export const state = reactive({
  ready: false,
  health: null as any,
  config: {} as Record<string, any>,
  catalog: [] as ProviderInfo[],
  presets: [] as MapPreset[],
  dataDir: '',
  user: null as AuthUser | null,
  authRequired: true,
  authChecked: false,
  toast: '',
  toastKind: 'info' as 'info' | 'error',
})

let toastTimer: number | undefined

export function notify(message: string, kind: 'info' | 'error' = 'info') {
  state.toast = message
  state.toastKind = kind
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (state.toast = ''), 3600)
}

export async function loadAuth(force = false) {
  if (state.authChecked && !force) return state.user
  try {
    const data = await api.me()
    state.user = data.user || null
    state.authRequired = !!data.auth_required
  } catch {
    state.user = null
  }
  state.authChecked = true
  return state.user
}

/** Write access: admins, or anyone when auth is switched off. */
export function canWrite(): boolean {
  if (!state.authRequired) return true
  return state.user?.role === 'admin'
}

export function setUser(user: AuthUser | null) {
  state.user = user
  state.authChecked = true
}

export async function logout() {
  try {
    await api.logout()
  } catch {
    /* cookie may already be gone */
  }
  state.user = null
  state.ready = false
}

export async function loadSettings(force = false) {
  if (state.ready && !force) return
  const data = await api.settings()
  state.config = data.config
  state.catalog = data.catalog
  state.presets = data.map_presets
  state.dataDir = data.data_dir
  state.ready = true
}

export async function loadHealth() {
  try {
    state.health = await api.health()
  } catch {
    state.health = { ok: false }
  }
}

export function currentPreset(): MapPreset {
  const id = state.config?.map?.preset || 'osm'
  return state.presets.find((p) => p.id === id) || state.presets[0] || {
    id: 'osm',
    label: 'OpenStreetMap',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '© OpenStreetMap contributors',
    crs: 'wgs84',
    max_zoom: 19,
    needs_key: false,
  }
}

export function tileUrl(preset: MapPreset): string {
  const key = (state.config?.map?.[preset.key_field || ''] as string) || ''
  let url = preset.url
  if (url.includes('{s}')) url = url.replace('{s}', '1')
  if (url.includes('{key}')) url = url.replace('{key}', key)
  return url
}
