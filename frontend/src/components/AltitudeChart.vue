<script setup lang="ts">
import { computed, ref } from 'vue'

const props = defineProps<{
  profile: number[][]
  activeIndex?: number | null
  height?: number
}>()

const H = computed(() => props.height || 96)
const W = 320
const pad = { l: 0, r: 0, t: 6, b: 12 }

const hover = ref<number | null>(null)

const data = computed(() => {
  const pts = props.profile || []
  if (!pts.length) return null
  const ts = pts.map((p) => p[0])
  const alts = pts.map((p) => p[1] || 0)
  const minT = ts[0]
  const maxT = ts[ts.length - 1]
  const maxA = Math.max(1000, ...alts)
  const x = (t: number) => ((t - minT) / Math.max(1, maxT - minT)) * (W - pad.l - pad.r) + pad.l
  const y = (a: number) => H.value - pad.b - (a / maxA) * (H.value - pad.t - pad.b)
  const line = pts.map((p) => `${x(p[0]).toFixed(1)},${y(p[1] || 0).toFixed(1)}`).join(' ')
  const area = `${pad.l},${H.value - pad.b} ${line} ${W - pad.r},${H.value - pad.b}`
  return { x, y, line, area, minT, maxT, maxA, count: pts.length }
})

const marker = computed(() => {
  if (!data.value || props.activeIndex === null || props.activeIndex === undefined) return null
  const p = props.profile[props.activeIndex]
  if (!p) return null
  return { x: data.value.x(p[0]), y: data.value.y(p[1] || 0) }
})

function onMove(e: MouseEvent) {
  const el = e.currentTarget as SVGElement
  const rect = el.getBoundingClientRect()
  const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  if (!data.value) return
  hover.value = Math.round(ratio * (data.value.count - 1))
}

function labelText(i: number | null): string {
  if (i === null || !props.profile[i]) return ''
  const alt = Math.round(props.profile[i][1] || 0)
  const t = props.profile[i][0]
  const d = new Date(t * 1000)
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}Z · ${alt.toLocaleString('zh-CN')} m`
}
</script>

<template>
  <div class="chart-box">
    <svg
      v-if="data"
      :viewBox="`0 0 ${W} ${H}`"
      preserveAspectRatio="none"
      role="img"
      aria-label="高度剖面"
      @mousemove="onMove"
      @mouseleave="hover = null"
    >
      <defs>
        <linearGradient id="altfade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#378ADD" stop-opacity="0.28" />
          <stop offset="100%" stop-color="#378ADD" stop-opacity="0.02" />
        </linearGradient>
      </defs>
      <polygon :points="data.area" fill="url(#altfade)" />
      <polyline :points="data.line" fill="none" stroke="#185fa5" stroke-width="1.6" stroke-linejoin="round" />
      <line
        v-for="g in [0.5]"
        :key="g"
        :x1="0"
        :x2="W"
        :y1="H * g"
        :y2="H * g"
        stroke="#e5e8ec"
        stroke-width="0.8"
        stroke-dasharray="3 3"
      />
      <line
        v-if="marker"
        :x1="marker.x"
        :x2="marker.x"
        :y1="pad.t"
        :y2="H - pad.b"
        stroke="#9a6b16"
        stroke-width="1"
        stroke-dasharray="2 2"
      />
      <circle v-if="marker" :cx="marker.x" :cy="marker.y" r="3" fill="#9a6b16" />
      <circle
        v-if="hover !== null && data"
        :cx="data.x(profile[hover][0])"
        :cy="data.y(profile[hover][1] || 0)"
        r="2.5"
        fill="#ffffff"
        stroke="#185fa5"
        stroke-width="1.4"
      />
    </svg>
    <div v-else class="tiny muted" style="padding: 16px 0; text-align: center">无高度数据</div>
    <div v-if="hover !== null" class="tiny muted chart-tip">{{ labelText(hover) }}</div>
  </div>
</template>

<style scoped>
.chart-box { position: relative; }
.chart-tip { position: absolute; right: 4px; top: 0; background: #fff; padding: 0 4px; }
</style>
