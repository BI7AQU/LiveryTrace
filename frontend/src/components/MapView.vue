<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import type { Airport, MapPreset } from '../types'
import { ALT_BANDS, bandColor, wgs84ToGcj02 } from '../utils'
import { tileUrl } from '../store'

const props = withDefaults(
  defineProps<{
    points: number[][]
    bounds?: number[][]
    dep?: Airport | null
    arr?: Airport | null
    preset: MapPreset
    activeIndex?: number | null
    showBands?: boolean
    height?: string
    fitOnLoad?: boolean
  }>(),
  { activeIndex: null, showBands: true, height: '520px', fitOnLoad: true },
)

const el = ref<HTMLDivElement | null>(null)
let map: L.Map | null = null
let tile: L.TileLayer | null = null
let lineLayer = L.layerGroup()
let markerLayer = L.layerGroup()
let plane: L.Marker | null = null

const projection = computed(() => props.preset?.crs || 'wgs84')

function project(lat: number, lon: number): [number, number] {
  return projection.value === 'gcj02' ? wgs84ToGcj02(lat, lon) : [lat, lon]
}

function boundsOf(points: number[][]): L.LatLngBounds | null {
  if (!points.length) return null
  const b = L.latLngBounds([])
  for (const p of points) {
    const [lat, lon] = project(p[1], p[0])
    b.extend([lat, lon])
  }
  return b.isValid() ? b : null
}

function buildTiles() {
  if (!map) return
  if (tile) map.removeLayer(tile)
  const url = tileUrl(props.preset)
  tile = L.tileLayer(url, {
    attribution: props.preset.attribution,
    maxZoom: props.preset.max_zoom || 19,
    subdomains: 'abc',
    detectRetina: false,
  }).addTo(map)
  tile.bringToBack()
}

function drawTrack() {
  if (!map) return
  lineLayer.clearLayers()
  markerLayer.clearLayers()
  plane = null
  const pts = props.points || []
  if (!pts.length) return

  const latlngs: [number, number, number][] = pts.map((p) => {
    const [lat, lon] = project(p[1], p[0])
    return [lat, lon, p[2] || 0]
  })

  if (props.showBands) {
    let seg: [number, number][] = [[latlngs[0][0], latlngs[0][1]]]
    let band = bandColor(latlngs[0][2])
    for (let i = 1; i < latlngs.length; i++) {
      const c = bandColor(latlngs[i][2])
      seg.push([latlngs[i][0], latlngs[i][1]])
      if (c !== band) {
        L.polyline(seg, { color: band, weight: 3.5, opacity: 0.95, lineJoin: 'round' }).addTo(lineLayer)
        seg = [[latlngs[i][0], latlngs[i][1]]]
        band = c
      }
    }
    if (seg.length > 1) {
      L.polyline(seg, { color: band, weight: 3.5, opacity: 0.95, lineJoin: 'round' }).addTo(lineLayer)
    }
  } else {
    L.polyline(latlngs.map((p) => [p[0], p[1]]), {
      color: '#185fa5', weight: 3, opacity: 0.9,
    }).addTo(lineLayer)
  }

  if (props.dep) {
    const [lat, lon] = project(props.dep.lat, props.dep.lon)
    L.circleMarker([lat, lon], {
      radius: 5, color: '#155e2b', weight: 2, fillColor: '#fff', fillOpacity: 1,
    }).bindTooltip(`起飞 ${props.dep.iata || props.dep.icao} · ${props.dep.name}`, { direction: 'top' })
      .addTo(markerLayer)
  }
  if (props.arr) {
    const [lat, lon] = project(props.arr.lat, props.arr.lon)
    L.circleMarker([lat, lon], {
      radius: 5, color: '#9a4f16', weight: 2, fillColor: '#fff', fillOpacity: 1,
    }).bindTooltip(`降落 ${props.arr.iata || props.arr.icao} · ${props.arr.name}`, { direction: 'top' })
      .addTo(markerLayer)
  }

  const idx = clampIndex(props.activeIndex)
  const head = latlngs[idx]
  const next = latlngs[Math.min(idx + 1, latlngs.length - 1)]
  const bearing = course(head, next)
  plane = L.marker([head[0], head[1]], {
    icon: L.divIcon({
      className: 'plane-icon',
      html: `<svg width="26" height="26" viewBox="0 0 24 24" style="transform:rotate(${bearing}deg)">
               <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z"
                     fill="#185fa5" stroke="#ffffff" stroke-width="1.2"/></svg>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    }),
    zIndexOffset: 1000,
  }).addTo(map)
  plane.bindTooltip(
    `${Math.round(head[2] || 0).toLocaleString('zh-CN')} m`,
    { direction: 'top', offset: [0, -12] },
  )
}

function clampIndex(i: number | null | undefined): number {
  const n = (props.points || []).length
  if (!n) return 0
  if (i === null || i === undefined) return n - 1
  return Math.max(0, Math.min(n - 1, i))
}

function course(a: [number, number, number], b: [number, number, number]): number {
  const [lat1, lon1] = [a[0], a[1]]
  const [lat2, lon2] = [b[0], b[1]]
  const φ1 = (lat1 * Math.PI) / 180
  const φ2 = (lat2 * Math.PI) / 180
  const Δλ = ((lon2 - lon1) * Math.PI) / 180
  const y = Math.sin(Δλ) * Math.cos(φ2)
  const x = Math.cos(φ1) * Math.sin(φ2) - Math.sin(φ1) * Math.cos(φ2) * Math.cos(Δλ)
  return (Math.atan2(y, x) * 180) / Math.PI + 90
}

function movePlane(idx: number) {
  const p = props.points?.[idx]
  if (!p || !map) return
  const [lat, lon] = project(p[1], p[0])
  if (!plane) return
  plane.setLatLng([lat, lon])
  plane.setTooltipContent(`${Math.round(p[2] || 0).toLocaleString('zh-CN')} m`)
  const next = props.points[Math.min(idx + 1, props.points.length - 1)]
  const bearing = course([lat, lon, p[2]], [next[1], next[0], next[2]])
  const svg = plane.getElement()?.querySelector('svg') as SVGElement | null
  if (svg) svg.style.transform = `rotate(${bearing}deg)`
}

function fit() {
  if (!map) return
  const pts = props.points || []
  const b = boundsOf(pts)
  if (b) {
    map.fitBounds(b, { padding: [36, 36] })
    return
  }
  if (props.bounds?.length === 2 && props.dep) {
    const sw = props.bounds[0]
    const ne = props.bounds[1]
    map.fitBounds(L.latLngBounds([sw[0], sw[1]], [ne[0], ne[1]]), { padding: [40, 40] })
  }
}

onMounted(() => {
  if (!el.value) return
  map = L.map(el.value, { zoomControl: true, attributionControl: true, worldCopyJump: true })
    .setView([31.14, 121.8], 5)
  map.zoomControl.setPosition('topright')
  L.control.scale({ position: 'bottomright', imperial: false }).addTo(map)
  lineLayer.addTo(map)
  markerLayer.addTo(map)
  buildTiles()
  drawTrack()
  if (props.fitOnLoad) fit()
})

onBeforeUnmount(() => {
  map?.remove()
  map = null
})

watch(() => props.points, () => {
  drawTrack()
  if (props.fitOnLoad) fit()
}, { deep: false })

watch(() => props.preset?.id, () => {
  buildTiles()
  drawTrack()
})

watch(() => props.activeIndex, (i) => {
  if (i !== null && i !== undefined) movePlane(clampIndex(i))
})

defineExpose({ fit })
</script>

<template>
  <div class="map-wrap" :style="{ height }">
    <div ref="el" :style="{ height: '100%', width: '100%' }"></div>
    <div class="map-hint">
      <span class="row" style="gap: 10px">
        <span v-for="b in ALT_BANDS" :key="b.label" class="row" style="gap: 4px">
          <i class="dot" :style="{ background: b.color }"></i>{{ b.label }}
        </span>
        <span v-if="preset.crs === 'gcj02'" style="color: #9a4f16">已按 GCJ-02 纠偏</span>
      </span>
    </div>
  </div>
</template>
