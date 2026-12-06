export interface Airport {
  iata: string
  icao: string
  name: string
  name_zh?: string
  city: string
  city_zh?: string
  country: string
  lat: number
  lon: number
  type: string
  timezone: string
}

export interface Livery {
  reg: string
  airline: string
  aircraft: string
  livery: string
  notes: string
  verified: number
  updated: string
}

export type Tier = 'confirmed' | 'likely' | 'watch' | 'normal'

export interface FlightRow {
  flight_no: string
  mode: 'arr' | 'dep'
  time_utc: number | null
  callsign: string
  airline: string
  type: string
  reg: string
  predicted_reg: string
  hex: string
  other_iata: string
  status: string
  source: string
  tier: Tier
  score: number
  reasons: string[]
  livery: Livery | null
  photo_reg: string
  airline_iata?: string
  airline_icao?: string
}

export interface SourceAttempt {
  provider: string
  ok: boolean
  ms: number
  count: number
  error: string
}

export interface BoardResponse {
  airport: Airport
  date: string
  direction: string
  only_special: boolean
  timezone: string
  sources: SourceAttempt[]
  stats: { total: number; returned: number; confirmed: number; likely: number; watch: number }
  flights: FlightRow[]
  generated_at: number
  cached: boolean
}

export interface ProviderInfo {
  id: string
  label: string
  capability: string
  requires_key: boolean
  hint: string
  fields: string[]
  config: Record<string, any>
  stats: { ok?: number; fail?: number; last_ms?: number; last_at?: number }
}

export interface SettingsPayload {
  config: Record<string, any>
  catalog: ProviderInfo[]
  map_presets: MapPreset[]
  data_dir: string
}

export interface MapPreset {
  id: string
  label: string
  url: string
  attribution: string
  crs: 'wgs84' | 'gcj02'
  max_zoom: number
  needs_key: boolean
  key_field?: string
}

export interface AuthUser {
  username: string
  role: 'admin' | 'viewer'
  default_password: boolean
  auth_disabled: boolean
}

export interface UserRow {
  username: string
  role: 'admin' | 'viewer'
  created_at: number
  last_login: number
  updated: number
  default_password?: boolean
}

export interface GalleryPhoto {
  id: number
  reg: string
  url: string
  large: string
  caption: string
  shot_at: string
  airport: string
  orig_name: string
  size: number
  created_at: number
}

export interface PhotoItem {
  file?: string
  large?: string
  url?: string
  source?: string
  photographer?: string
  caption?: string
  shot_at?: string
  link?: string
}

export interface ApiLogRow {
  id: number
  provider: string
  method: string
  url: string
  status: number
  ok: number
  ms: number
  bytes: number
  ctx: string
  error: string
  created_at: number
}

export interface RunwayEnd {
  name: string
  heading: number
  threshold: number[]
  index: number
}

export interface Runway {
  ref: string
  length_m: number
  width_m: number | null
  surface: string
  lit: boolean
  geometry: number[][]
  ends: RunwayEnd[]
}

export interface RunwayEndScore {
  runway: string
  end: string
  heading: number
  threshold: number[]
  headwind_kmh: number | null
  crosswind_kmh: number | null
}

export interface Spot {
  id: string | number
  name: string
  kind?: string
  kind_label?: string
  runway?: string
  end?: string
  lat: number
  lon: number
  distance_m?: number
  view_bearing?: number
  light?: string
  note?: string
  notes?: string
  best_time?: string
  side?: string
  auto: boolean
}

export interface Wind {
  dir: number
  speed_kmh: number
  speed_kt: number
  gust_kmh: number
  observed: string
  source: string
  cached?: boolean
}

export interface RunwayResponse {
  airport: Airport
  runways: Runway[]
  ends: RunwayEndScore[]
  active_runway: string
  wind: Wind | null
  custom_spots: Spot[]
  sun: { azimuth: number; elevation: number; sunrise: string; sunset: string; is_day: boolean }
  advice: string[]
  source: string
  cached: boolean
  generated_at: number
}

export interface PaintedFlight {
  flight_no: string
  route: string
  scheduled: string
  actual: string
  status: string
}

export interface PaintedItem {
  reg: string
  name: string
  paint_name: string
  airline: string
  aircraft_type: string
  age: string
  age_source: string
  image_url: string
  image_source: string
  source_url: string
  notes: string
  flights: PaintedFlight[]
  snapshot_at: string
  layers: string[]
  local_registry: boolean
  has_mcp: boolean
  airliners_url: string
  missing: string[]
}

export interface PaintedCacheInfo {
  present: boolean
  fetched_at: string
  source: string
  source_kind: string
  items: number
  checksum: string
  path: string
  diff?: {
    added?: string[]
    removed?: string[]
    renamed?: { reg: string; from: string; to: string }[]
    reimaged?: string[]
    unchanged?: number
    baseline?: string
  }
}

export interface PaintedResponse {
  items: PaintedItem[]
  count: number
  generated_at: string
  source: string
  coverage: {
    with_image: number
    with_airline: number
    with_type: number
    with_age: number
    with_flights: number
  }
  snapshot: { present: boolean; fetched_at: string; source: string; items: number; path: string }
  cache?: PaintedCacheInfo
  note: string
}

export interface PaintedRefreshResult {
  ok: boolean
  count: number
  fetched_at: string
  source: string
  source_kind: string
  diff: {
    added: string[]
    removed: string[]
    renamed: { reg: string; from: string; to: string }[]
    reimaged: string[]
    unchanged: number
  }
  note: string
  catalog: { count: number; coverage: PaintedResponse['coverage']; cache: PaintedCacheInfo }
}

export interface LiveryRow {
  reg: string
  airline: string
  aircraft: string
  livery: string
  notes: string
  verified: number
  updated: string
}

export interface LiveryImportResult {
  ok: boolean
  dry_run: boolean
  mode: 'merge' | 'replace'
  received: number
  imported: number
  added: number
  updated: number
  removed: number
  duplicates: number
  skipped: number
  errors: string[]
  total: number
}
