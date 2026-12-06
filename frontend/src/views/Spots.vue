<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { currentPreset, notify, state } from '../store'
import type { Airport, RunwayResponse } from '../types'
import AirportPicker from '../components/AirportPicker.vue'
import SpotMap from '../components/SpotMap.vue'

const route = useRoute()

const airport = ref<Airport | null>(null)
const data = ref<RunwayResponse | null>(null)
const loading = ref(false)
const error = ref('')
const at = ref(toLocalInput(new Date()))

function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const activeEnd = computed(() => {
  const name = data.value?.active_runway
  return (data.value?.ends || []).find((e) => e.end === name) || null
})

const lightText = computed(() => {
  const sun = data.value?.sun
  if (!sun) return ''
  if (!sun.is_day) return '夜间，注意机位照明与安全'
  return `太阳方位 ${sun.azimuth}° · 高度角 ${sun.elevation}°`
})

const windArrow = computed(() => (data.value?.wind?.dir ?? 0) + 180)

async function load(refresh = false) {
  if (!airport.value) return
  loading.value = true
  error.value = ''
  try {
    const iso = at.value ? new Date(at.value).toISOString() : ''
    data.value = await api.runways(airport.value.iata || airport.value.icao, { at: iso, refresh })
  } catch (err: any) {
    error.value = err?.message || '加载失败'
    data.value = null
  } finally {
    loading.value = false
  }
}


onMounted(async () => {
  const code = (route.query.airport as string) || state.config?.general?.default_airport || 'PVG'
  try {
    const res = await api.searchAirports(code)
    airport.value = (res.results?.[0] as Airport) || null
  } catch {
    airport.value = null
  }
  await load()
})

watch(airport, (a) => {
  if (a) load()
})
</script>

<template>
  <div class="page stack" style="gap: 18px">
    <div class="page-head">
      <div>
        <h1 class="page-title">跑道与机位</h1>
      </div>
      <div class="row">
        <div style="width: 260px"><AirportPicker v-model="airport" /></div>
        <button class="btn" :disabled="loading" @click="load(true)">
          <i v-if="loading" class="spinner dark"></i>{{ loading ? '读取中' : '刷新跑道' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div v-if="loading && !data" class="card">
      <div class="loading-state">
        <i class="spinner dark big"></i>
        <b>正在读取跑道几何</b>
        <p class="tiny muted">首次读取 OSM 跑道约 20–60 秒，之后缓存 30 天。</p>
      </div>
    </div>

    <template v-else-if="data">
      <div class="spots-layout">
        <div class="stack map-col" style="gap: 14px">
          <SpotMap
            :airport="data.airport"
            :runways="data.runways"
            :preset="currentPreset()"
            :active-runway="data.active_runway"
            height="100%"
          />

        </div>

        <aside class="stack" style="gap: 12px">
          <section class="card wind-card">
            <div class="card-head">
              实时风况
              <span class="tiny muted" style="margin-left: auto">{{ data.wind?.source || '不可用' }}</span>
            </div>
            <div class="card-body">
              <div v-if="data.wind" class="wind-body">
                <div class="compass">
                  <svg viewBox="0 0 120 120">
                    <circle cx="60" cy="60" r="52" fill="none" stroke="var(--line)" stroke-width="1" />
                    <circle cx="60" cy="60" r="38" fill="none" stroke="var(--line)" stroke-dasharray="2 4" />
                    <text x="60" y="14" text-anchor="middle" class="cp">N</text>
                    <text x="60" y="114" text-anchor="middle" class="cp">S</text>
                    <text x="8" y="64" text-anchor="middle" class="cp">W</text>
                    <text x="112" y="64" text-anchor="middle" class="cp">E</text>
                    <g :transform="`rotate(${windArrow} 60 60)`">
                      <path d="M60 28 L66 62 L60 57 L54 62 Z" fill="var(--accent)" />
                    </g>
                    <circle cx="60" cy="60" r="3" fill="var(--accent)" />
                  </svg>
                </div>
                <div class="wind-figures">
                  <div class="wind-num">{{ data.wind.speed_kt }}<small>kt</small></div>
                  <div class="tiny muted">
                    风向 {{ data.wind.dir }}° · {{ data.wind.speed_kmh }} km/h
                    <template v-if="data.wind.gust_kmh"> · 阵风 {{ data.wind.gust_kmh }}</template>
                  </div>
                  <div class="active-rwy">
                    预计使用 <b class="mono">{{ data.active_runway || '—' }}</b>
                    <template v-if="activeEnd">
                      <span class="tiny muted">（{{ activeEnd.runway }} · 逆风 {{ activeEnd.headwind_kmh }} km/h）</span>
                    </template>
                  </div>
                </div>
              </div>
              <div v-else class="tiny muted">没有取到实时风况，仍可按跑道几何参考。</div>

              <div class="divider"></div>
              <ul class="advice">
                <li v-for="(line, i) in data.advice" :key="i">{{ line }}</li>
              </ul>
            </div>
          </section>

          <section class="card">
            <div class="card-head">跑道</div>
            <div class="card-body stack" style="gap: 10px">
              <div v-for="rwy in data.runways" :key="rwy.ref" class="rwy-row">
                <div class="spread">
                  <b class="mono">{{ rwy.ref }}</b>
                  <span class="tiny muted">{{ rwy.length_m }} m · {{ rwy.surface || '—' }}</span>
                </div>
                <div class="rwy-ends">
                  <div
                    v-for="end in rwy.ends"
                    :key="end.name"
                    class="rwy-end"
                    :class="{ on: end.name === data.active_runway }"
                  >
                    <b class="mono">{{ end.name }}</b>
                    <span class="tiny">{{ Math.round(end.heading) }}°</span>
                    <span
                      v-if="data.ends.find((e) => e.end === end.name)?.headwind_kmh !== undefined"
                      class="tiny muted"
                    >
                      逆风 {{ data.ends.find((e) => e.end === end.name)?.headwind_kmh }} km/h
                    </span>
                  </div>
                </div>
              </div>
              <div v-if="!data.runways.length" class="tiny muted">没有读到跑道数据</div>
            </div>
          </section>

          <section class="card">
            <div class="card-head">光线</div>
            <div class="card-body stack" style="gap: 8px">
              <div class="spread tiny">
                <span class="muted">日出 / 日落</span>
                <b class="mono">{{ data.sun.sunrise || '—' }} / {{ data.sun.sunset || '—' }}</b>
              </div>
              <div class="spread tiny">
                <span class="muted">太阳</span>
                <b>{{ lightText }}</b>
              </div>
              <div class="field" style="margin-top: 4px">
                <label>按指定时间看光线</label>
                <input v-model="at" class="input" type="datetime-local" @change="load()" />
              </div>

            </div>
          </section>


        </aside>
      </div>
    </template>

  </div>
</template>
