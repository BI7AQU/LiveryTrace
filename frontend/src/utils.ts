export function fmtTime(ts: number | null | undefined, tz: string, withDate = false): string {
  if (!ts) return '--:--'
  const opts: Intl.DateTimeFormatOptions = {
    timeZone: tz || 'UTC',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }
  if (withDate) {
    opts.month = '2-digit'
    opts.day = '2-digit'
  }
  return new Intl.DateTimeFormat('zh-CN', opts).format(new Date(ts * 1000))
}

export function fmtDateTime(ts: number | null | undefined, tz: string): string {
  if (!ts) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: tz || 'UTC',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(ts * 1000))
}

export function fmtDuration(sec: number | null | undefined): string {
  if (!sec || sec < 0) return '—'
  const h = Math.floor(sec / 3600)
  const m = Math.round((sec % 3600) / 60)
  return h ? `${h} 小时 ${m} 分` : `${m} 分`
}

export function fmtAlt(m: number | null | undefined): string {
  if (m === null || m === undefined) return '—'
  return `${Math.round(m).toLocaleString('zh-CN')} m · ${Math.round(m * 3.28084).toLocaleString('zh-CN')} ft`
}

export function todayIn(tz: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz || 'UTC',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
}

export function shiftDate(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d))
  dt.setUTCDate(dt.getUTCDate() + days)
  return dt.toISOString().slice(0, 10)
}

export const ALT_BANDS = [
  { max: 2500, color: '#639922', label: '低空' },
  { max: 6500, color: '#EF9F27', label: '爬升' },
  { max: 9800, color: '#378ADD', label: '巡航' },
  { max: Infinity, color: '#534AB7', label: '高空' },
]

export function bandColor(alt: number): string {
  for (const b of ALT_BANDS) if (alt <= b.max) return b.color
  return ALT_BANDS[ALT_BANDS.length - 1].color
}

const PI = Math.PI
const A = 6378245.0
const EE = 0.00669342162296594323

function outOfChina(lat: number, lon: number): boolean {
  return lon < 72.004 || lon > 137.8347 || lat < 0.8293 || lat > 55.8271
}

function transformLat(x: number, y: number): number {
  let ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x))
  ret += ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0) / 3.0
  ret += ((20.0 * Math.sin(y * PI) + 40.0 * Math.sin((y / 3.0) * PI)) * 2.0) / 3.0
  ret += ((160.0 * Math.sin((y / 12.0) * PI) + 320 * Math.sin((y * PI) / 30.0)) * 2.0) / 3.0
  return ret
}

function transformLon(x: number, y: number): number {
  let ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x))
  ret += ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0) / 3.0
  ret += ((20.0 * Math.sin(x * PI) + 40.0 * Math.sin((x / 3.0) * PI)) * 2.0) / 3.0
  ret += ((150.0 * Math.sin((x / 12.0) * PI) + 300.0 * Math.sin((x / 30.0) * PI)) * 2.0) / 3.0
  return ret
}

/** WGS-84 -> GCJ-02, needed when drawing on 高德/腾讯 tiles (≈500 m offset). */
export function wgs84ToGcj02(lat: number, lon: number): [number, number] {
  if (outOfChina(lat, lon)) return [lat, lon]
  let dLat = transformLat(lon - 105.0, lat - 35.0)
  let dLon = transformLon(lon - 105.0, lat - 35.0)
  const radLat = (lat / 180.0) * PI
  let magic = Math.sin(radLat)
  magic = 1 - EE * magic * magic
  const sqrtMagic = Math.sqrt(magic)
  dLat = (dLat * 180.0) / (((A * (1 - EE)) / (magic * sqrtMagic)) * PI)
  dLon = (dLon * 180.0) / ((A / sqrtMagic) * Math.cos(radLat) * PI)
  return [lat + dLat, lon + dLon]
}

export function tierLabel(tier: string): string {
  return ({ confirmed: '确认彩绘', likely: '预测彩绘', watch: '值得关注', normal: '常规' } as Record<string, string>)[
    tier
  ] || tier
}

export function modeLabel(mode: string): string {
  return mode === 'arr' ? '进港' : '出港'
}
