<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import type { Airport, BoardResponse, FlightRow, RunwayResponse } from '../types'
import { fmtTime, shiftDate, todayIn } from '../utils'
import { loadSettings, notify, state } from '../store'
import AirportPicker from '../components/AirportPicker.vue'
import FlightCard from '../components/FlightCard.vue'

const router = useRouter()

const airport = ref<Airport | null>(null)
const date = ref('')
const direction = ref<'both' | 'arr' | 'dep'>('both')
const sortMode = ref<'time' | 'score'>('time')
const onlySpecial = ref(true)
const data = ref<BoardResponse | null>(null)
const loading = ref(false)
const error = ref('')

const runway = ref<RunwayResponse | null>(null)
const runwayLoading = ref(false)
const runwayError = ref('')

const nearby = ref<any>(null)
const nearbyLoading = ref(false)

const watchSet = computed<Set<string>>(() => {
  const list = (state.config?.general as any)?.watch_airlines
  return new Set((Array.isArray(list) ? list : []).map((x: string) => String(x).toUpperCase()))
})
const watchOn = computed(() => !!(state.config?.general as any)?.watch_enabled)

function isWatched(f: FlightRow): boolean {
  if (!watchOn.value || !watchSet.value.size) return false
  // 只按航司代码精确匹配：IATA 两位或 ICAO 三位
  if (f.airline_iata && watchSet.value.has(f.airline_iata.toUpperCase())) return true
  if (f.airline_icao && watchSet.value.has(f.airline_icao.toUpperCase())) return true
  // 中文名要求完全相同，不再做子串匹配（"KE" 去 match 英文名会误伤）
  const name = (f.airline || '').trim()
  if (!name) return false
  return [...watchSet.value].some((c) => /[\u4e00-\u9fa5]/.test(c) && name === c)
}

const tz = computed(() => data.value?.timezone || airport.value?.timezone || 'Asia/Shanghai')

type Group = { key: string; label: string; rows: FlightRow[]; ts: number }

/** 当地时分（0–1439），一天内的排序以它为准，不受 UTC 跨日影响 */
function localMinutes(ts: number, zone: string): number {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone || 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(ts * 1000))
  const [h, m] = parts.split(':').map(Number)
  return h * 60 + m
}

const grouped = computed<Group[]>(() => {
  const rows = visibleRows.value
  if (sortMode.value !== 'time') return [{ key: 'flat', label: '', rows, ts: 0 }]
  const groups: Group[] = []
  for (const row of rows) {
    // 无时刻的航班单独成组并排在最后，避免被当成 00:00
    if (!row.time_utc) {
      let tail = groups.find((g) => g.key === 'na')
      if (!tail) {
        tail = { key: 'na', label: '时刻待定', rows: [], ts: Number.MAX_SAFE_INTEGER }
        groups.push(tail)
      }
      tail.rows.push(row)
      continue
    }
    const mins = localMinutes(row.time_utc, tz.value)
    const hour = String(Math.floor(mins / 60)).padStart(2, '0')
    const label = `${hour}:00 – ${String((Number(hour) + 1) % 24).padStart(2, '0')}:00`
    let g = groups.find((x) => x.key === label)
    if (!g) {
      g = { key: label, label, rows: [], ts: mins }
      groups.push(g)
    }
    g.ts = Math.min(g.ts, mins)
    g.rows.push(row)
  }
  // 按当地分钟数升序：05:00 一定在 20:00 之前
  groups.sort((a, b) => a.ts - b.ts)
  return groups
})

const visibleRows = computed(() => {
  const rows = [...(data.value?.flights || [])]
  if (sortMode.value === 'time') {
    rows.sort((a, b) => {
      if (!a.time_utc && !b.time_utc) return 0
      if (!a.time_utc) return 1
      if (!b.time_utc) return -1
      return localMinutes(a.time_utc, tz.value) - localMinutes(b.time_utc, tz.value)
    })
  } else {
    rows.sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
  }
  // 只在浏览器里过滤，命中即时、不打后端；tier=normal 为常规航班
  // 关注的航司始终保留：否则「只看彩绘」会把它的普通航班藏起来，看着像没生效
  if (onlySpecial.value) {
    return rows.filter((f) => (f.tier && f.tier !== 'normal') || isWatched(f))
  }
  return rows
})

const dateLabel = computed(() => {
  if (!date.value) return ''
  const d = new Date(`${date.value}T12:00:00`)
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'long', day: 'numeric', weekday: 'short',
  }).format(d)
})

const mySpots = computed(() => (runway.value?.custom_spots || []).slice(0, 3))

async function load() {
  if (!airport.value || !date.value) return
  loading.value = true
  error.value = ''
  try {
    data.value = (await api.board({
      airport: airport.value.iata || airport.value.icao,
      date: date.value,
      direction: direction.value,
    })) as BoardResponse
  } catch (err: any) {
    error.value = err?.message || '加载失败'
    data.value = null
  } finally {
    loading.value = false
  }
}

async function loadRunways(refresh = false) {
  if (!airport.value) return
  runwayLoading.value = true
  runwayError.value = ''
  try {
    runway.value = await api.runways(airport.value.iata || airport.value.icao, { refresh })
  } catch (err: any) {
    runwayError.value = err?.message || '跑道数据获取失败'
    runway.value = null
  } finally {
    runwayLoading.value = false
  }
}

async function loadNearby(refresh = false) {
  if (!airport.value) return
  nearbyLoading.value = true
  try {
    nearby.value = await api.adsbNearby({
      airport: airport.value.iata || airport.value.icao,
      radius_km: 30,
      refresh,
    })
  } catch (err: any) {
    nearby.value = { error: err?.message || '实时空域查询失败' }
  } finally {
    nearbyLoading.value = false
  }
}

function refresh() {
  load()
  loadRunways(true)
  loadNearby(true)
  notify('已重新拉取时刻表、跑道与实时空域')
}

function promote(f: FlightRow) {
  router.push({
    name: 'liveries',
    query: {
      reg: f.reg || f.predicted_reg || '',
      airline: f.airline || '',
      aircraft: f.type || '',
    },
  })
}

function setDate(offset: number) {
  date.value = shiftDate(todayIn(tz.value), offset)
}

function goSpots() {
  if (!airport.value) return
  router.push({ name: 'spots', query: { airport: airport.value.iata || airport.value.icao } })
}

onMounted(async () => {
  await loadSettings()
  const code = state.config?.general?.default_airport || 'PVG'
  try {
    const res = await api.searchAirports(code)
    airport.value = (res.results?.[0] as Airport) || null
  } catch {
    airport.value = null
  }
  date.value = todayIn(state.config?.general?.timezone || 'Asia/Shanghai')
  await Promise.all([load(), loadRunways(), loadNearby()])
})

watch(direction, () => load())
watch(date, () => load())
watch(airport, (a) => {
  if (!a) return
  const target = todayIn(a.timezone)
  if (target === date.value) load()
  else date.value = target
  loadRunways()
  loadNearby()
})
</script>

<template>
  <div class="page board">
    <aside class="side">
      <section class="card">
        <div class="card-head">查询条件</div>
        <div class="card-body stack">
          <div class="field">
            <label>机场</label>
            <AirportPicker v-model="airport" />
          </div>

          <div class="field">
            <label>日期</label>
            <input v-model="date" class="input" type="date" />
            <div class="row" style="gap: 6px; margin-top: 2px">
              <button class="btn sm" @click="setDate(-1)">昨天</button>
              <button class="btn sm" @click="setDate(0)">今天</button>
              <button class="btn sm" @click="setDate(1)">明天</button>
            </div>
          </div>

          <div class="field">
            <label>方向</label>
            <div class="segmented">
              <button :class="{ on: direction === 'both' }" @click="direction = 'both'">全部</button>
              <button :class="{ on: direction === 'arr' }" @click="direction = 'arr'">到达</button>
              <button :class="{ on: direction === 'dep' }" @click="direction = 'dep'">起飞</button>
            </div>
          </div>

          <label class="switch">
            <input v-model="onlySpecial" type="checkbox" />
            <span class="track"></span>
            只看彩绘 / 稀有
          </label>

          <button class="btn primary" :disabled="loading || !airport" @click="refresh">
            <i v-if="loading" class="spinner"></i>
            {{ loading ? '正在拉取' : '刷新数据' }}
          </button>
        </div>
      </section>

      <section class="card dash-extra">
        <div class="card-head">
          跑道与机位
          <button class="btn sm ghost" style="margin-left: auto" @click="goSpots">详情 →</button>
        </div>
        <div class="card-body">
          <div v-if="runwayLoading" class="stack" style="gap: 8px">
            <div class="skeleton" style="height: 16px; width: 70%"></div>
            <div class="skeleton" style="height: 16px; width: 45%"></div>

          </div>
          <div v-else-if="runway">
            <div class="mini-wind">
              <span class="wind-arrow" :style="{ transform: `rotate(${(runway.wind?.dir || 0) + 180}deg)` }">↑</span>
              <div>
                <div class="tiny muted">实时风况</div>
                <b v-if="runway.wind">{{ runway.wind.speed_kt }} kt · {{ runway.wind.dir }}°</b>
                <b v-else>不可用</b>
              </div>
              <div class="mini-rwy">
                预计 <b class="mono">{{ runway.active_runway || '—' }}</b>
              </div>
            </div>
            <div class="divider"></div>
            <div class="stack" style="gap: 7px">
              <div v-for="spot in mySpots" :key="spot.id" class="mini-spot">
                <span class="light-badge sm">我的</span>
                <span class="tiny">{{ spot.name }}</span>
              </div>

            </div>

          </div>
          <div v-else>
            <p class="tiny muted" style="margin: 0">{{ runwayError || '暂无跑道数据' }}</p>
            <button class="btn sm ghost" style="margin-top: 6px; padding-left: 0" @click="loadRunways(true)">重试</button>
          </div>
        </div>
      </section>

      <section class="card dash-extra">
        <div class="card-head">
          当前空域
          <button class="btn sm ghost" :disabled="nearbyLoading" @click="loadNearby(true)">刷新</button>
        </div>
        <div class="card-body">
          <div v-if="nearbyLoading && !nearby" class="stack" style="gap: 8px">
            <div class="skeleton" style="height: 15px; width: 60%"></div>
            <div class="skeleton" style="height: 15px; width: 40%"></div>
          </div>
          <template v-else-if="nearby">
            <div v-if="!nearby.configured" class="tiny muted">实时空域未启用</div>
            <div v-else-if="nearby.error" class="tiny">
              <span style="color: var(--danger)">{{ nearby.error }}</span>
              <div class="muted" style="margin-top: 3px">{{ nearby.note }}</div>
            </div>
            <template v-else>
              <div class="spread tiny" style="margin-bottom: 8px">
                <span class="row" style="gap: 6px">
                  <i class="dot ok"></i>{{ nearby.count }} 架在空
                </span>
                <span class="muted">{{ nearby.matched }} 架彩绘</span>
              </div>
              <div class="stack" style="gap: 7px">
                <div v-for="a in (nearby.matched_aircraft || []).slice(0, 5)" :key="a.reg + a.flight_no" class="nearby-row">
                  <div style="min-width: 0; flex: 1">
                    <div class="spread">
                      <b class="mono tiny">{{ a.reg || a.flight_no }}</b>
                      <span class="tiny muted">{{ a.alt_m != null ? Math.round(a.alt_m).toLocaleString('zh-CN') + ' m' : '' }}</span>
                    </div>
                    <div class="tiny">{{ a.match?.paint_name }}</div>
                    <div class="tiny muted">
                      {{ a.flight_no || '—' }} · {{ a.distance_km }} km
                      <span v-if="a.confidence === 'predicted'" style="color: var(--gold)"> · 推测</span>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </template>
        </div>
      </section>

    </aside>

    <main class="stack" style="gap: 14px">
      <header class="board-hero">
        <div class="hero-left">
          <div class="hero-code mono">{{ airport?.iata || airport?.icao || '—' }}</div>
          <div>
            <h1 class="hero-title">{{ airport ? (airport.name_zh || airport.name) : '选择机场' }}</h1>
            <div class="hero-meta">
              <span>{{ airport?.city_zh || airport?.city || '' }}</span>
              <span class="sep">·</span>
              <span>{{ dateLabel }}</span>
            </div>
          </div>
        </div>
        <div class="hero-stats">
          <div class="hero-stat">
            <b>{{ data?.stats.confirmed ?? '—' }}</b><span>确认彩绘</span>
          </div>
          <div class="hero-stat">
            <b>{{ data?.stats.likely ?? '—' }}</b><span>预测彩绘</span>
          </div>
          <div class="hero-stat">
            <b>{{ data?.stats.watch ?? '—' }}</b><span>值得关注</span>
          </div>
          <div class="hero-stat wide">
            <b>{{ data?.stats.total ?? '—' }}</b><span>当日航班</span>
          </div>
        </div>
      </header>

      <div class="toolbar">
        <div class="segmented" style="padding: 2px">
          <button :class="{ on: sortMode === 'time' }" @click="sortMode = 'time'">按时间</button>
          <button :class="{ on: sortMode === 'score' }" @click="sortMode = 'score'">按看点</button>
        </div>
        <span class="tiny muted">
          <template v-if="loading">拉取中…</template>
          <template v-else-if="data">
            更新于 {{ fmtTime(data.generated_at, tz) }}
          </template>
        </span>
      </div>

      <div v-if="error" class="alert">{{ error }}</div>

      <div v-if="loading && !data" class="stack" style="gap: 10px">
        <div v-for="i in 5" :key="i" class="skeleton-card">
          <div class="skeleton" style="width: 108px; height: 70px; border-radius: 0"></div>
          <div class="stack" style="gap: 8px; flex: 1">
            <div class="skeleton" style="height: 16px; width: 38%"></div>
            <div class="skeleton" style="height: 12px; width: 58%"></div>
          </div>
        </div>
      </div>

      <div v-else-if="data && !data.flights.length" class="empty">
        <h3>没有符合条件的航班</h3>
        <p class="tiny">试试关闭「只看彩绘 / 稀有」，或换一个日期。</p>
      </div>

      <template v-else-if="data">
        <section v-for="g in grouped" :key="g.key" class="stack" style="gap: 8px">
          <div v-if="g.label" class="group-label">{{ g.label }}</div>
          <FlightCard
            v-for="f in g.rows"
            :key="`${f.flight_no}-${f.mode}-${f.time_utc}`"
            :flight="f"
            :timezone="tz"
            :date="date"
            :watched="isWatched(f)"
            @promote="promote"
          />
        </section>
      </template>
    </main>
  </div>
</template>

<style scoped>
.group-label {
  font-size: 11.5px; color: var(--text-3); font-family: var(--mono);
  letter-spacing: 0.4px; padding: 2px 2px 0;
}
</style>
