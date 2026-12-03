<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import { notify, state } from '../store'
import type { ApiLogRow } from '../types'

const rows = ref<ApiLogRow[]>([])
const total = ref(0)
const stats = ref<any>(null)
const provider = ref('')
const onlyError = ref(false)
const q = ref('')
const loading = ref(false)
const auto = ref(true)
const expanded = ref<number | null>(null)
const PAGE = 100

let timer: number | undefined

const providers = computed(() => {
  const ids = new Set<string>()
  state.catalog.forEach((c) => ids.add(c.id))
  rows.value.forEach((r) => r.provider && ids.add(r.provider))
  return Array.from(ids).sort()
})

const failRate = computed(() => {
  const s = stats.value?.last_hour
  if (!s || !s.requests) return '0%'
  return `${Math.round((s.fails / s.requests) * 100)}%`
})

async function load(append = false) {
  if (loading.value) return
  loading.value = true
  try {
    const offset = append ? rows.value.length : 0
    const res = await api.logs({
      provider: provider.value,
      only_error: onlyError.value,
      q: q.value.trim(),
      limit: PAGE,
      offset,
    })
    rows.value = append ? [...rows.value, ...res.items] : res.items
    total.value = res.total
    stats.value = await api.logStats()
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    loading.value = false
  }
}

function changeFilters() {
  expanded.value = null
  load()
}

async function clearAll() {
  if (!window.confirm('清空全部 API 拉取日志？此操作不可恢复。')) return
  try {
    const res = await api.clearLogs()
    notify(`已清空 ${res.cleared} 条日志`)
    await load()
  } catch (err: any) {
    notify(err.message, 'error')
  }
}

function fmtTime(ts: number): string {
  return new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
}

function statusClass(row: ApiLogRow): string {
  if (row.ok) return 'ok'
  if (row.status === 0) return 'bad'
  if (row.status === 401 || row.status === 403 || row.status === 429) return 'warn'
  return 'bad'
}

function providerLabel(id: string): string {
  return state.catalog.find((c) => c.id === id)?.label || id
}

watch([provider, onlyError], changeFilters)
watch(auto, (on) => {
  window.clearInterval(timer)
  if (on) timer = window.setInterval(() => load(), 6000)
})

onMounted(() => {
  load()
  timer = window.setInterval(() => load(), 6000)
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <div class="page stack" style="gap: 18px">
    <div class="page-head">
      <div>
        <h1 class="page-title">API 拉取日志</h1>
        <p class="page-sub">
          每一次向上游数据源发起的请求都在这里：状态码、耗时、体积与失败原因。排查「为什么没数据」先看这里。
        </p>
      </div>
      <div class="row">
        <label class="switch">
          <input v-model="auto" type="checkbox" />
          <span class="track"></span>
          实时刷新
        </label>
        <button class="btn" :disabled="loading" @click="load()">
          <i v-if="loading" class="spinner dark"></i>{{ loading ? '刷新中' : '刷新' }}
        </button>
        <button class="btn danger" @click="clearAll">清空</button>
      </div>
    </div>

    <div class="stat-row">
      <div class="stat-card">
        <span>近 1 小时请求</span><b>{{ stats?.last_hour?.requests ?? '—' }}</b><i>次</i>
      </div>
      <div class="stat-card">
        <span>失败率</span><b>{{ failRate }}</b><i>近 1 小时</i>
      </div>
      <div class="stat-card">
        <span>平均耗时</span><b>{{ stats?.last_hour?.avg_ms ?? '—' }}</b><i>ms</i>
      </div>
      <div class="stat-card">
        <span>日志总数</span><b>{{ stats?.total ?? total }}</b><i>条</i>
      </div>
    </div>

    <section class="card">
      <div class="card-head">
        过滤器
        <span class="tiny muted" style="margin-left: auto">最多保留最近 3000 条</span>
      </div>
      <div class="card-body">
        <div class="row" style="gap: 10px; flex-wrap: wrap">
          <select v-model="provider" class="select" style="width: 220px">
            <option value="">全部数据源</option>
            <option v-for="p in providers" :key="p" :value="p">{{ p }}</option>
          </select>
          <input v-model="q" class="input" style="flex: 1 1 260px" placeholder="搜索 URL / 上下文 / 错误" @keyup.enter="changeFilters" />
          <button class="btn" @click="changeFilters">查询</button>
          <label class="switch" style="margin-left: auto">
            <input v-model="onlyError" type="checkbox" />
            <span class="track"></span>
            只看失败
          </label>
        </div>
      </div>
    </section>

    <section class="card log-card">
      <table class="data logs">
        <thead>
          <tr>
            <th style="width: 120px">时间</th>
            <th style="width: 96px">状态</th>
            <th style="width: 180px">数据源</th>
            <th style="width: 88px">耗时</th>
            <th>请求 / 上下文</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="row in rows" :key="row.id">
            <tr class="log-row" :class="{ failed: !row.ok }" @click="expanded = expanded === row.id ? null : row.id">
              <td class="tiny mono muted">{{ fmtTime(row.created_at) }}</td>
              <td>
                <span class="status-pill" :class="statusClass(row)">
                  {{ row.status || 'ERR' }}
                </span>
              </td>
              <td class="tiny">
                <div>{{ providerLabel(row.provider) }}</div>
                <div class="mono muted" style="font-size: 10.5px">{{ row.provider }}</div>
              </td>
              <td class="tiny mono" :class="{ slow: row.ms > 3000 }">{{ row.ms }} ms</td>
              <td class="tiny">
                <div class="log-url mono">{{ row.url }}</div>
                <div class="row tiny muted" style="gap: 8px; margin-top: 2px">
                  <span v-if="row.ctx">{{ row.ctx }}</span>
                  <span>{{ row.bytes > 0 ? (row.bytes / 1024).toFixed(1) + ' KB' : '' }}</span>
                  <span v-if="row.error" class="log-err">{{ row.error.slice(0, 80) }}</span>
                </div>
              </td>
            </tr>
            <tr v-if="expanded === row.id" class="log-detail">
              <td colspan="5">
                <dl class="kv">
                  <dt>方法</dt><dd class="mono">{{ row.method }}</dd>
                  <dt>URL</dt><dd class="mono break">{{ row.url }}</dd>
                  <dt>上下文</dt><dd>{{ row.ctx || '—' }}</dd>
                  <dt>响应</dt><dd>{{ row.status }} · {{ row.bytes }} 字节 · {{ row.ms }} ms</dd>
                  <dt>错误</dt><dd :style="{ color: row.error ? 'var(--danger)' : 'inherit' }">{{ row.error || '—' }}</dd>
                </dl>
              </td>
            </tr>
          </template>
          <tr v-if="!rows.length && !loading">
            <td colspan="5" class="empty">暂无日志。打开看板或航迹后，这里的每一次上游请求都会被记录。</td>
          </tr>
        </tbody>
      </table>
      <div v-if="rows.length < total" class="load-more">
        <button class="btn sm" :disabled="loading" @click="load(true)">
          加载更多（已显示 {{ rows.length }} / {{ total }}）
        </button>
      </div>
    </section>
  </div>
</template>
