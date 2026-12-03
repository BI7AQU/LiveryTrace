<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { canWrite, currentPreset, notify, state } from '../store'
import type { Airport, RunwayResponse, Spot } from '../types'
import AirportPicker from '../components/AirportPicker.vue'
import SpotMap from '../components/SpotMap.vue'

const route = useRoute()

const airport = ref<Airport | null>(null)
const data = ref<RunwayResponse | null>(null)
const loading = ref(false)
const error = ref('')
const picking = ref(false)
const picked = ref<{ lat: number; lon: number } | null>(null)
const showForm = ref(false)
const saving = ref(false)
const at = ref(toLocalInput(new Date()))

const form = ref({ name: '', side: '', runway: '', notes: '', best_time: '' })

function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const allSpots = computed<Spot[]>(() => data.value?.custom_spots || [])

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

function startPick() {
  picking.value = true
  picked.value = null
  notify('点击地图上的位置来放置机位')
}

function onPick(lat: number, lon: number) {
  if (!picking.value) return
  picked.value = { lat, lon }
  picking.value = false
  showForm.value = true
}

async function saveSpot() {
  if (!airport.value || !picked.value) return
  if (!form.value.name.trim()) {
    notify('请给机位起个名字', 'error')
    return
  }
  saving.value = true
  try {
    await api.addSpot({
      iata: airport.value.iata || airport.value.icao,
      name: form.value.name,
      lat: picked.value.lat,
      lon: picked.value.lon,
      runway: form.value.runway,
      side: form.value.side,
      notes: form.value.notes,
      best_time: form.value.best_time,
    })
    notify('机位已保存')
    showForm.value = false
    form.value = { name: '', side: '', runway: '', notes: '', best_time: '' }
    await load()
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    saving.value = false
  }
}

async function removeSpot(spot: Spot) {
  if (!window.confirm(`删除机位「${spot.name}」？`)) return
  try {
    await api.deleteSpot(Number(spot.id))
    notify('已删除')
    await load()
  } catch (err: any) {
    notify(err.message, 'error')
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
        <p class="page-sub">实时风向判断使用跑道；机位自己在地图上标。</p>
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
        <div class="stack" style="gap: 14px">
          <SpotMap
            :airport="data.airport"
            :runways="data.runways"
            :custom-spots="data.custom_spots"
            :preset="currentPreset()"
            :active-runway="data.active_runway"
            :picking="picking"
            height="520px"
            @pick="onPick"
          />

          <div v-if="picking" class="pick-bar">
            <span><i class="dot warn"></i> 在地图上点一下，放置你的机位</span>
            <button class="btn sm ghost" @click="picking = false">取消</button>
          </div>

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

          <section class="card">
            <div class="card-head">
              我的机位
              <button v-if="canWrite()" class="btn sm" style="margin-left: auto" @click="startPick">地图选点</button>
            </div>
            <div class="card-body stack" style="gap: 8px">
              <div v-for="spot in data.custom_spots" :key="spot.id" class="spot-row">
                <div class="spot-dot custom"></div>
                <div style="flex: 1; min-width: 0">
                  <div class="spread">
                    <b class="tiny">{{ spot.name }}</b>
                    <button v-if="canWrite()" class="btn sm ghost danger-text" @click="removeSpot(spot)">删除</button>
                  </div>
                  <div class="tiny muted">{{ spot.notes || spot.side || '' }}</div>
                  <div class="tiny mono muted">{{ spot.lat.toFixed(5) }}, {{ spot.lon.toFixed(5) }}</div>
                </div>
              </div>
              <div v-if="!data.custom_spots.length" class="tiny muted">还没有机位</div>
            </div>
          </section>

          <p class="tiny muted safety">遵守机场围界与安保规定，勿进入跑道、滑行道。</p>
        </aside>
      </div>
    </template>

    <div v-if="showForm" class="overlay" @click.self="showForm = false">
      <div class="sheet">
        <div class="spread" style="margin-bottom: 14px">
          <div>
            <b style="font-size: 15px">添加机位</b>
            <div class="tiny muted mono" v-if="picked">{{ picked.lat.toFixed(5) }}, {{ picked.lon.toFixed(5) }}</div>
          </div>
          <button class="btn sm ghost" @click="showForm = false">关闭</button>
        </div>
        <div class="stack">
          <div class="field">
            <label>名称 *</label>
            <input v-model="form.name" class="input" placeholder="东侧土坡 / T2 停车场" />
          </div>
          <div class="row" style="gap: 10px">
            <div class="field" style="flex: 1">
              <label>对应跑道</label>
              <input v-model="form.runway" class="input mono" placeholder="17L" />
            </div>
            <div class="field" style="flex: 1">
              <label>方位</label>
              <input v-model="form.side" class="input" placeholder="跑道东侧" />
            </div>
          </div>
          <div class="field">
            <label>最佳时段</label>
            <input v-model="form.best_time" class="input" placeholder="下午顺光" />
          </div>
          <div class="field">
            <label>备注</label>
            <textarea v-model="form.notes" class="textarea" rows="3" placeholder="怎么走、焦段建议、是否会被保安劝离" />
          </div>
          <button class="btn primary" :disabled="saving" @click="saveSpot">
            <i v-if="saving" class="spinner"></i>{{ saving ? '保存中' : '保存机位' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
