<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { currentPreset, notify, state } from '../store'
import type { Airport, MapPreset } from '../types'
import AirportPicker from '../components/AirportPicker.vue'
import AirspaceMap from '../components/AirspaceMap.vue'

const route = useRoute()
const router = useRouter()
const RADIUS_CHOICES = [50, 100, 150, 200]
const INTERVAL_CHOICES = [0, 30, 60, 120, 300]

const airport = ref<Airport | null>(null)
const radius = ref(100)
const interval = ref(60)
const presetId = ref('')
const loading = ref(false)
const error = ref('')
const data = ref<any>(null)
const selected = ref('')
const codeMode = ref<'iata' | 'icao'>(
  (localStorage.getItem('lt.flightCode') as 'iata' | 'icao') || 'iata',
)
watch(codeMode, (v) => localStorage.setItem('lt.flightCode', v))
let timer: number | undefined

const presets = computed<MapPreset[]>(() => state.presets)
const preset = computed<MapPreset>(() =>
  presets.value.find((p) => p.id === presetId.value) || currentPreset(),
)
const aircraft = computed<any[]>(() => data.value?.aircraft || [])
function codeOf(a: any): string {
  return (codeMode.value === 'iata' ? a.flight_iata : a.flight_icao)
    || a.flight_no || a.reg || a.hex || '—'
}
const aircraftView = computed<any[]>(() =>
  aircraft.value.map((a) => ({ ...a, display_no: codeOf(a) })),
)
const matched = computed<any[]>(() => data.value?.matched_aircraft || [])
const updated = computed(() => {
  const ts = data.value?.generated_at
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleTimeString('zh-CN', { hour12: false })
})
const radiusLabel = computed(() => `${Math.round(radius.value)} km`)

function pick(a: Airport | null) {
  airport.value = a
  selected.value = ''
}

async function load(refresh = false) {
  if (!airport.value || loading.value) return
  loading.value = true
  error.value = ''
  try {
    data.value = await api.adsbNearby({
      airport: airport.value.iata || airport.value.icao,
      radius_km: radius.value,
      refresh,
    })
  } catch (err: any) {
    const msg = err?.message
    error.value = typeof msg === 'string' ? msg : (msg?.detail || '实时空域查询失败')
  } finally {
    loading.value = false
  }
}

function manualRefresh() {
  load(true)
  notify('已请求最新位置')
}

function setInterval_(value: number) {
  interval.value = value
  restart()
}

function restart() {
  if (timer) window.clearInterval(timer)
  timer = undefined
  if (interval.value > 0) {
    timer = window.setInterval(() => load(false), interval.value * 1000)
  }
}

function focusOn(a: any) {
  const reg = (a.reg || a.match?.reg || '').trim()
  if (reg) {
    // 有注册号就跳到图鉴详情，没有就先在地图上选中
    router.push({ name: 'catalog', query: { reg } })
    return
  }
  selected.value = a.hex || a.flight_no || ''
}

onMounted(async () => {
  const g = state.config?.general || {}
  radius.value = Number(g.airspace_radius_km) || 100
  interval.value = Number(g.airspace_refresh_s ?? 60)
  presetId.value = state.config?.map?.preset || presets.value[0]?.id || ''
  const code = String(route.query.airport || g.default_airport || 'PVG')
  try {
    const res = await api.airport(code)
    airport.value = res?.airport || null
  } catch {
    airport.value = null
  }
  await load(false)
  restart()
})

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})

watch(radius, () => load(false))
watch(presetId, (id) => {
  if (state.config?.map) state.config.map.preset = id
})
</script>

<template>
  <div class="page stack air-page">
    <div class="spread">
      <div>
        <h1 class="page-title">当前空域</h1>
      </div>
      <div class="row air-controls">
        <AirportPicker :model-value="airport" @update:model-value="pick" />
        <select v-model.number="radius" class="input air-select" title="半径">
          <option v-for="r in RADIUS_CHOICES" :key="r" :value="r">{{ r }} km</option>
        </select>
        <select
          class="input air-select"
          :value="interval"
          title="自动刷新间隔"
          @change="setInterval_(Number(($event.target as HTMLSelectElement).value))"
        >
          <option :value="0">手动刷新</option>
          <option v-for="s in INTERVAL_CHOICES.filter((x) => x > 0)" :key="s" :value="s">
            每 {{ s }} 秒
          </option>
        </select>
        <select v-model="codeMode" class="input air-select" title="航班号显示方式">
          <option value="iata">IATA</option>
          <option value="icao">ICAO</option>
        </select>
        <select v-model="presetId" class="input air-select" title="地图图层">
          <option v-for="p in presets" :key="p.id" :value="p.id">{{ p.label }}</option>
        </select>
        <button class="btn primary" :disabled="loading || !airport" @click="manualRefresh">
          <i v-if="loading" class="spinner"></i>{{ loading ? '刷新中' : '刷新位置' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>
    <div v-else-if="data && !data.configured" class="alert">
      {{ data.note || '没有可用的实时空域数据源' }}
    </div>

    <div class="air-grid">
      <section class="card air-map-card">
        <AirspaceMap
          :airport="airport"
          :aircraft="aircraftView"
          :radius-km="radius"
          :preset="preset"
          :selected="selected"
          height="min(62vh, 640px)"
          @select="selected = $event"
        />
        <div class="air-legend">
          <span><i class="dot ok"></i> 彩绘 / 疑似彩绘</span>
          <span><i class="dot"></i> 其他在空飞机</span>
          <span class="mono">{{ aircraft.length }} 架 / {{ matched.length }} 架彩绘</span>
        </div>
      </section>

      <aside class="card air-side">
        <div class="card-head">
          在空彩绘机
          <span class="tiny muted" style="margin-left: auto">
            {{ updated ? `更新于 ${updated}` : '尚未取数' }}
          </span>
        </div>
        <div class="card-body air-side-body">
          <div v-if="!matched.length" class="tiny muted">
            {{ aircraft.length ? '范围内暂未匹配到彩绘机。' : '范围内暂未收到飞机。' }}
          </div>
          <ul v-else class="air-list">
            <li
              v-for="a in matched"
              :key="(a.reg || a.hex || a.flight_no) + a.lat"
              :class="{ on: selected === (a.reg || a.hex || a.flight_no) }"
              @click="focusOn(a)"
            >
              <div class="air-list-main">
                <b class="mono">{{ codeOf(a) }}</b>
                <span class="tiny muted">{{ a.reg || a.hex || '—' }}</span>
                <span v-if="a.confidence === 'predicted'" class="chip">推测</span>
              </div>
              <div class="air-list-sub">
                <span v-if="a.airline" class="muted">{{ a.airline }} · </span>
                {{ a.match?.paint_name || '彩绘机' }}
              </div>
              <div class="air-list-meta tiny muted mono">
                {{ Math.round(a.distance_km) }} km · FL{{ Math.round((a.alt_baro || a.alt || 0) / 100) }} ·
                {{ Math.round(a.heading || 0) }}°
              </div>
            </li>
          </ul>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.air-page { gap: 14px; }
.air-controls { flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.air-select { width: auto; min-width: 96px; }
.air-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 14px;
  align-items: start;
}
.air-map-card { padding: 0; overflow: hidden; }
.air-legend {
  display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
  padding: 8px 12px; border-top: 1px solid var(--line);
  font-size: 11.5px; color: var(--text-2);
}
.air-legend .mono { margin-left: auto; color: var(--text-3); }
.air-side-body { max-height: min(62vh, 640px); overflow-y: auto; }
.air-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 0; }
.air-list li {
  padding: 9px 10px; border-bottom: 1px solid var(--line);
  cursor: pointer; display: grid; gap: 2px;
}
.air-list li:last-child { border-bottom: 0; }
.air-list li:hover { background: #f5f8fc; }
.air-list li.on { background: var(--accent-soft); }
.air-list-main { display: flex; align-items: center; gap: 8px; }
.air-list-main b { font-size: 12.5px; color: var(--accent-2); }
.air-list-sub { font-size: 12.5px; }
.air-list-meta { font-size: 11px; }

@media (max-width: 1180px) {
  .air-grid { grid-template-columns: minmax(0, 1fr); }
  .air-side-body { max-height: 320px; }
}
@media (max-width: 900px) {
  .air-page > .spread { flex-direction: column; align-items: stretch; gap: 8px; }
  .air-page .page-title { white-space: nowrap; margin: 0; }
  .air-controls { justify-content: flex-start; gap: 6px; }
  .air-controls :deep(.picker) { flex: 1 1 100%; }
  .air-select { flex: 1 1 30%; min-width: 0; }
  .air-controls .btn { flex: 1 1 100%; justify-content: center; }
  .air-map-card :deep(.air-map) { height: 50vh !important; }
  .air-side-body { max-height: 46vh; }
}
</style>
