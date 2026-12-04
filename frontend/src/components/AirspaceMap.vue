<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import type { Airport, MapPreset } from '../types'
import { tileUrl } from '../store'
import { wgs84ToGcj02 } from '../utils'

const props = withDefaults(
  defineProps<{
    airport: Airport | null
    aircraft: any[]
    radiusKm: number
    preset: MapPreset
    height?: string
    selected?: string
  }>(),
  { height: '560px', selected: '' },
)

const emit = defineEmits<{ (e: 'select', key: string): void }>()

const el = ref<HTMLDivElement | null>(null)
let map: L.Map | null = null
let tile: L.TileLayer | null = null
const air = L.layerGroup()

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

function planeIcon(a: any, on: boolean): L.DivIcon {
  const heading = Number(a.heading || 0)
  const painted = !!a.match
  const label = a.display_no || a.flight_no || a.reg || a.hex || ''
  return L.divIcon({
    className: '',
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    html: `<div class="air-plane ${painted ? 'painted' : ''} ${on ? 'on' : ''}" title="${label}">
             <svg viewBox="0 0 24 24" style="transform: rotate(${heading}deg)">
               <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z"
                     fill="currentColor" />
             </svg>
             <span>${label}</span>
           </div>`,
  })
}

function draw() {
  if (!map) return
  air.clearLayers()
  if (!props.airport) return
  const [clat, clon] = project(props.airport.lat, props.airport.lon)

  const circle = L.circle([clat, clon], {
    radius: props.radiusKm * 1000,
    color: '#1468ad',
    weight: 1,
    opacity: 0.55,
    fillColor: '#1468ad',
    fillOpacity: 0.05,
  }).addTo(air)

  L.marker([clat, clon], {
    icon: L.divIcon({
      className: '',
      iconSize: [12, 12],
      html: '<div class="air-hub"></div>',
    }),
    interactive: false,
  }).addTo(air)

  for (const a of props.aircraft || []) {
    if (!Number.isFinite(a.lat) || !Number.isFinite(a.lon)) continue
    const [lat, lon] = project(a.lat, a.lon)
    const key = a.reg || a.hex || a.flight_no
    L.marker([lat, lon], { icon: planeIcon(a, key === props.selected) })
      .on('click', () => emit('select', key))
      .addTo(air)
  }

  const bounds = circle.getBounds()
  try {
    map.fitBounds(bounds, { padding: [16, 16] })
  } catch {
    /* container may still be 0×0 on the first paint */
  }
}

onMounted(() => {
  if (!el.value) return
  map = L.map(el.value, { zoomControl: true, attributionControl: true })
    .setView([31.14, 121.8], 9)
  buildTiles()
  air.addTo(map)
  draw()
  // Leaflet needs a nudge when the container was just laid out
  setTimeout(() => map?.invalidateSize(), 120)
})

onBeforeUnmount(() => {
  map?.remove()
  map = null
})

watch(() => [props.airport?.lat, props.airport?.lon], () => {
  if (!props.airport || !map) return
  const [lat, lon] = project(props.airport.lat, props.airport.lon)
  map.setView([lat, lon], 9)
  draw()
})
watch(() => props.preset, buildTiles)
watch(() => [props.aircraft, props.radiusKm, props.selected], draw, { deep: false })
</script>

<template>
  <div ref="el" class="air-map" :style="{ height }"></div>
</template>

<style scoped>
.air-map { width: 100%; border: 1px solid var(--line); background: #eef2f7; }
</style>
