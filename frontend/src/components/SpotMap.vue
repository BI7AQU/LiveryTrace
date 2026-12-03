<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import type { Airport, MapPreset, Runway, Spot } from '../types'
import { tileUrl } from '../store'
import { wgs84ToGcj02 } from '../utils'

const props = withDefaults(
  defineProps<{
    airport: Airport | null
    runways: Runway[]
    customSpots?: Spot[]
    preset: MapPreset
    activeRunway?: string
    picking?: boolean
    height?: string
  }>(),
  { customSpots: () => [], activeRunway: '', picking: false, height: '560px' },
)
const emit = defineEmits<{ (e: 'pick', lat: number, lon: number): void }>()

const el = ref<HTMLDivElement | null>(null)
let map: L.Map | null = null
let tile: L.TileLayer | null = null
const runwayLayer = L.layerGroup()
const spotLayer = L.layerGroup()

function project(lat: number, lon: number): [number, number] {
  return props.preset?.crs === 'gcj02' ? wgs84ToGcj02(lat, lon) : [lat, lon]
}

function buildTiles() {
  if (!map) return
  if (tile) map.removeLayer(tile)
  tile = L.tileLayer(tileUrl(props.preset), {
    attribution: props.preset.attribution,
    maxZoom: props.preset.max_zoom || 19,
    subdomains: 'abc',
  }).addTo(map)
  tile.bringToBack()
}

function draw() {
  if (!map) return
  runwayLayer.clearLayers()
  spotLayer.clearLayers()

  for (const rwy of props.runways || []) {
    const latlngs = rwy.geometry.map(([lat, lon]) => project(lat, lon))
    L.polyline(latlngs, { color: '#1f2937', weight: 9, opacity: 0.28, lineCap: 'round' }).addTo(runwayLayer)
    L.polyline(latlngs, { color: '#ffffff', weight: 2, opacity: 0.9, dashArray: '8 8' }).addTo(runwayLayer)

    for (const end of rwy.ends) {
      const [lat, lon] = project(end.threshold[0], end.threshold[1])
      const active = end.name === props.activeRunway
      L.marker([lat, lon], {
        icon: L.divIcon({
          className: '',
          html: `<div class="rwy-label ${active ? 'on' : ''}">
                   <b>${end.name}</b><span>${Math.round(end.heading)}°</span>
                 </div>`,
          iconSize: [56, 34],
          iconAnchor: [28, 17],
        }),
        interactive: false,
        zIndexOffset: 400,
      }).addTo(runwayLayer)
    }
  }

  for (const spot of props.customSpots || []) {
    const [lat, lon] = project(spot.lat, spot.lon)
    const marker = L.circleMarker([lat, lon], {
      radius: 7, color: '#fff', weight: 2, fillColor: '#a32d2d', fillOpacity: 1,
    })
    marker.bindTooltip(
      `<b>${spot.name}</b><br/>${spot.notes || spot.side || ''}`,
      { direction: 'top', offset: [0, -6], opacity: 0.95 },
    )
    marker.addTo(spotLayer)
  }

  if (props.airport) {
    const [lat, lon] = project(props.airport.lat, props.airport.lon)
    L.circleMarker([lat, lon], {
      radius: 4, color: '#185fa5', weight: 2, fillColor: '#fff', fillOpacity: 1,
    }).bindTooltip(`${props.airport.iata} ${props.airport.name}`, { direction: 'top' })
      .addTo(spotLayer)
  }
  fit()
}

function fit() {
  if (!map) return
  const pts: number[][] = []
  for (const rwy of props.runways || []) {
    for (const [lat, lon] of rwy.geometry) {
      const [a, b] = project(lat, lon)
      pts.push([a, b])
    }
  }
  if (props.airport) {
    const [lat, lon] = project(props.airport.lat, props.airport.lon)
    pts.push([lat, lon])
  }
  if (!pts.length) return
  map.fitBounds(L.latLngBounds(pts as [number, number][]), { padding: [40, 40], maxZoom: 14 })
}

onMounted(() => {
  if (!el.value) return
  map = L.map(el.value, { zoomControl: true, attributionControl: true })
    .setView([31.14, 121.8], 12)
  map.zoomControl.setPosition('topright')
  L.control.scale({ position: 'bottomright', imperial: false }).addTo(map)
  runwayLayer.addTo(map)
  spotLayer.addTo(map)
  buildTiles()
  draw()
  map.on('click', (e: L.LeafletMouseEvent) => {
    if (!props.picking) return
    let lat = e.latlng.lat
    let lon = e.latlng.lng
    if (props.preset?.crs === 'gcj02') {
      // undo the GCJ-02 shift so stored coordinates stay WGS-84
      ;[lat, lon] = gcj02ToWgs84(lat, lon)
    }
    emit('pick', lat, lon)
  })
})

onBeforeUnmount(() => {
  map?.remove()
  map = null
})

watch(() => [props.runways, props.customSpots], draw, { deep: false })
watch(() => props.preset?.id, () => {
  buildTiles()
})

/** Inverse GCJ-02 (approximate, 1 m accuracy) for picking on shifted tiles. */
function gcj02ToWgs84(lat: number, lon: number): [number, number] {
  let wLat = lat
  let wLon = lon
  for (let i = 0; i < 2; i++) {
    const [gLat, gLon] = wgs84ToGcj02(wLat, wLon)
    wLat += lat - gLat
    wLon += lon - gLon
  }
  return [wLat, wLon]
}
</script>

<template>
  <div class="map-wrap spot-map" :style="{ height }" :class="{ picking }">
    <div ref="el" style="height: 100%; width: 100%"></div>
    <div class="map-hint">
      <span class="row" style="gap: 12px">
        <span class="row" style="gap: 4px"><i class="dot" style="background: #a32d2d"></i>我的机位</span>
        <span class="row" style="gap: 4px"><i class="dot" style="background: #185fa5"></i>机场</span>
        <span v-if="picking" style="color: var(--accent); font-weight: 500">点击地图选点</span>
      </span>
    </div>
  </div>
</template>
