<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { canWrite, notify, state } from '../store'
import type { PaintedItem, PaintedResponse } from '../types'

const route = useRoute()
const data = ref<PaintedResponse | null>(null)
const loading = ref(true)
const query = ref('')
const index = ref(0)
const detailOpen = ref(false)
const searchInput = ref<HTMLInputElement | null>(null)
const closeBtn = ref<HTMLButtonElement | null>(null)
const stageBtn = ref<HTMLButtonElement | null>(null)
const rail = ref<HTMLDivElement | null>(null)
const imgFailed = ref(false)
let lastFocus: HTMLElement | null = null
let touchStart: { x: number; y: number } | null = null

const items = computed(() => data.value?.items || [])

const filtered = computed(() => {
  const needle = query.value.trim().toUpperCase()
  if (!needle) return items.value
  return items.value.filter((item) =>
    [item.reg, item.name, item.paint_name, item.airline]
      .filter(Boolean)
      .some((value) => String(value).toUpperCase().includes(needle)),
  )
})

const current = computed<PaintedItem | null>(() => filtered.value[index.value] || null)

const topAirlines = computed(() => {
  const counts = new Map<string, number>()
  for (const item of items.value) {
    if (!item.airline) continue
    counts.set(item.airline, (counts.get(item.airline) || 0) + 1)
  }
  return Array.from(counts.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([name, n]) => ({ name, n }))
})

const snapshotLabel = computed(() => {
  const snap = data.value?.snapshot
  if (snap?.present && snap.fetched_at) return `补充快照 ${snap.fetched_at}`
  return '未含航班计划'
})

const coverageLine = computed(() => {
  const c = data.value?.coverage
  if (!c) return ''
  return `${data.value?.count ?? 0} 架 · ${c.with_image} 张实拍 · ${c.with_airline} 架已知航司`
})

const stageSrc = computed(() => (imgFailed.value ? '' : current.value?.image_url || ''))

const syncing = ref(false)
const syncNote = ref('')

const cacheLabel = computed(() => {
  const c = data.value?.cache
  if (!c?.fetched_at) return '名录为内置快照，尚未与官网同步'
  return `名录已同步 ${c.fetched_at.replace('T', ' ').slice(0, 16)} · 官网 ${c.items} 条`
})

async function pushToRegistry() {
  if (syncing.value) return
  syncing.value = true
  try {
    const result = await api.paintedToLiveries()
    syncNote.value = `已写入涂装库：新增 ${result.added} · 补空 ${result.filled} · 现有 ${result.total} 条`
    notify(syncNote.value)
  } catch (err: any) {
    notify(`写入失败：${err.message || err}`, 'error')
  } finally {
    syncing.value = false
  }
}

async function syncCatalog() {
  if (syncing.value) return
  syncing.value = true
  try {
    const result = await api.paintedRefresh()
    const d = result.diff || {}
    const parts: string[] = [`官网 ${result.count} 条`]
    if (d.added?.length) parts.push(`新增 ${d.added.length}`)
    if (d.renamed?.length) parts.push(`更名 ${d.renamed.length}`)
    if (d.reimaged?.length) parts.push(`换图 ${d.reimaged.length}`)
    if (!d.added?.length && !d.renamed?.length && !d.reimaged?.length) parts.push('与官网一致')
    syncNote.value = `同步完成：${parts.join(' · ')}`
    notify(syncNote.value)
    data.value = await api.painted()
    clampIndex()
  } catch (err: any) {
    syncNote.value = `同步失败：${err.message || err}`
    notify(`同步失败：${err.message || err}`, 'error')
  } finally {
    syncing.value = false
  }
}

function clampIndex() {
  if (!filtered.value.length) {
    index.value = 0
    return
  }
  index.value = Math.max(0, Math.min(index.value, filtered.value.length - 1))
}

function step(delta: number) {
  const n = filtered.value.length
  if (!n) return
  index.value = (index.value + delta + n) % n
  imgFailed.value = false
  scrollRail()
}

function select(i: number) {
  index.value = i
  imgFailed.value = false
  scrollRail()
}

function scrollRail() {
  nextTick(() => {
    const node = rail.value?.querySelector<HTMLElement>(`[data-idx="${index.value}"]`)
    node?.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' })
  })
}

function clearSearch() {
  query.value = ''
  searchInput.value?.focus()
}

function openDetail() {
  if (!current.value) return
  lastFocus = document.activeElement as HTMLElement
  detailOpen.value = true
  nextTick(() => closeBtn.value?.focus())
}

function closeDetail() {
  detailOpen.value = false
  nextTick(() => (lastFocus || stageBtn.value)?.focus())
}

function onImageError() {
  imgFailed.value = true
}

function onKey(event: KeyboardEvent) {
  const tag = (event.target as HTMLElement)?.tagName
  const typing = tag === 'INPUT' || tag === 'TEXTAREA'
  if (event.key === 'Escape') {
    if (detailOpen.value) closeDetail()
    else if (typing) clearSearch()
    return
  }
  if (typing) return
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    step(-1)
  } else if (event.key === 'ArrowRight') {
    event.preventDefault()
    step(1)
  } else if (event.key === '/' || event.key === 'k') {
    event.preventDefault()
    searchInput.value?.focus()
  } else if (event.key === 'Enter' && document.activeElement === stageBtn.value) {
    openDetail()
  }
}

function onTouchStart(event: TouchEvent) {
  const t = event.changedTouches[0]
  touchStart = { x: t.clientX, y: t.clientY }
}

function onTouchEnd(event: TouchEvent) {
  if (!touchStart) return
  const t = event.changedTouches[0]
  const dx = t.clientX - touchStart.x
  const dy = t.clientY - touchStart.y
  touchStart = null
  if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.4) step(dx > 0 ? -1 : 1)
}

watch(filtered, () => {
  clampIndex()
  imgFailed.value = false
})

watch(index, () => {
  imgFailed.value = false
})

onMounted(async () => {
  window.addEventListener('keydown', onKey)
  try {
    data.value = await api.painted()
    const presetQ = (route.query.q as string) || ''
    if (presetQ) query.value = presetQ
    const presetReg = ((route.query.reg as string) || '').toUpperCase().replace(/-/g, '')
    if (presetReg) {
      const match = filtered.value.findIndex((i) => i.reg.toUpperCase().replace(/-/g, '') === presetReg)
      if (match >= 0) {
        index.value = match
        await nextTick()
        openDetail()
      }
    }
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="catalog">
    <div class="cat-glow" aria-hidden="true"></div>

    <header class="cat-head">
      <div class="eyebrow">LIVERY CATALOG · 彩绘机图鉴</div>
      <h1>把机身<br /><em>当画布</em></h1>
      <p class="sub">{{ coverageLine }}</p>
      <p class="prov">
        图片与名称来自
        <a :href="data?.source || 'https://cmcp.variflight.com/cases/painted-aircraft/'" target="_blank" rel="noreferrer">飞常准彩绘机图库</a>
        · {{ snapshotLabel }}
      </p>
      <div v-if="canWrite()" class="cat-sync">
        <button class="cat-sync-btn" :disabled="syncing" @click="syncCatalog">
          <i v-if="syncing" class="spinner dark small"></i>
          <svg v-else width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          {{ syncing ? '正在抓取官网名录…' : '同步官网名录' }}
        </button>
        <button class="cat-sync-btn" :disabled="syncing" @click="pushToRegistry">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M12 4v11m0 0l-4-4m4 4l4-4M5 19h14" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          写入本地涂装库
        </button>
        <span class="cat-sync-note">{{ syncNote || cacheLabel }}</span>
      </div>
    </header>

    <div class="cat-console">
      <div class="cat-bar">
        <svg class="plane-ico" width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z" />
        </svg>
        <input
          ref="searchInput"
          v-model="query"
          class="cat-q"
          type="search"
          placeholder="彩绘名称 / 航司 / 注册号"
          aria-label="搜索彩绘名称、航司或注册号"
        />
        <button v-if="query" class="cat-clear" title="清空搜索 (Esc)" @click="clearSearch">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M6 6l12 12M18 6L6 18" stroke-linecap="round" />
          </svg>
        </button>
        <span class="cat-count">{{ filtered.length }}</span>
      </div>

      <div v-if="topAirlines.length" class="cat-chips">
        <button class="cat-chip" :class="{ on: !query }" @click="query = ''">全部</button>
        <button
          v-for="a in topAirlines"
          :key="a.name"
          class="cat-chip"
          :class="{ on: query === a.name }"
          @click="query = a.name"
        >
          {{ a.name }}<span>{{ a.n }}</span>
        </button>
      </div>
    </div>

    <div v-if="loading" class="cat-loading">
      <i class="spinner dark big"></i>
      <span>正在载入彩绘名录…</span>
    </div>

    <div v-else-if="!filtered.length" class="cat-empty">
      <div class="empty-mark">✈</div>
      <h3>没有匹配的彩绘机</h3>
      <p>试试注册号（B-2006）、航司（东方航空）或彩绘名（五粮液）。</p>
      <button class="cat-ghost-btn" @click="clearSearch">清空搜索</button>
    </div>

    <template v-else>
      <section
        class="cat-stage"
        aria-roledescription="轮播"
        aria-label="彩绘机图片"
        @touchstart.passive="onTouchStart"
        @touchend.passive="onTouchEnd"
      >
        <button class="cat-nav prev" title="上一架 (←)" aria-label="上一架" @click="step(-1)">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M15 5l-7 7 7 7" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>

        <button
          ref="stageBtn"
          class="cat-figure"
          aria-label="查看详情"
          @click="openDetail"
        >
          <img
            v-if="stageSrc && current"
            :key="current.reg"
            :src="stageSrc"
            :alt="`${current.reg} ${current.name}`"
            @error="onImageError"
          />
          <div v-else class="cat-missing">
            <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3">
              <rect x="3" y="5" width="18" height="14" rx="2" />
              <path d="M4 17l5-5 3.5 3.5L16 12l4 4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <b>暂无实拍图</b>
            <span>{{ current?.reg }} · 可在来源页或 airliners.net 核对</span>
          </div>

          <figcaption class="cat-caption">
            <div class="cap-left">
              <div class="cap-name">{{ current?.paint_name }}</div>
              <div class="cap-meta">
                <span class="cap-reg mono">{{ current?.reg }}</span>
                <span v-if="current?.airline">{{ current.airline }}</span>
                <span v-if="current?.aircraft_type">{{ current.aircraft_type }}</span>
                <span v-else class="dim">机型未提供</span>
              </div>
            </div>
            <span class="cap-open">详情 →</span>
          </figcaption>
        </button>

        <button class="cat-nav next" title="下一架 (→)" aria-label="下一架" @click="step(1)">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M9 5l7 7-7 7" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>

        <div class="cat-index mono">{{ index + 1 }} / {{ filtered.length }}</div>
      </section>

      <div ref="rail" class="cat-rail" aria-label="快速跳转">
        <button
          v-for="(item, i) in filtered"
          :key="item.reg"
          class="cat-thumb"
          :class="{ on: i === index }"
          :data-idx="i"
          :title="`${item.reg} ${item.name}`"
          @click="select(i)"
        >
          <img v-if="item.image_url" :src="item.image_url" :alt="item.reg" loading="lazy" />
          <span v-else class="thumb-ph mono">{{ item.reg.slice(-3) }}</span>
        </button>
      </div>
    </template>

    <footer class="cat-foot">
      <div class="foot-block">
        <b>来源</b>
        <p>
          <a :href="data?.source || 'https://cmcp.variflight.com/cases/painted-aircraft/'" target="_blank" rel="noreferrer">飞常准彩绘机图库</a>
          · 快照 {{ data?.generated_at || '—' }} ·
          <a href="https://www.airliners.net/" target="_blank" rel="noreferrer">airliners.net</a>
          可核对
        </p>
      </div>
      <div class="foot-block">
        <b>图片</b>
        <p>外链原图，版权归原摄影师 / 平台；不把概念图当实拍。</p>
      </div>
    </footer>

    <div v-if="detailOpen && current" class="cat-modal" @click.self="closeDetail">
      <div class="cat-sheet" role="dialog" aria-modal="true" :aria-label="`${current.reg} ${current.name} 详情`">
        <button ref="closeBtn" class="cat-close" aria-label="关闭详情" @click="closeDetail">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M6 6l12 12M18 6L6 18" stroke-linecap="round" />
          </svg>
        </button>

        <div class="sheet-photo">
          <img v-if="current.image_url" :src="current.image_url" :alt="current.name" />
          <div v-else class="cat-missing small">
            <b>暂无实拍图</b>
            <span>未把概念封面当作飞机实拍</span>
          </div>
          <span class="photo-src">{{ current.image_source || '图片来源未提供' }}</span>
        </div>

        <div class="sheet-body">
          <div class="sheet-eyebrow">{{ current.reg }} · {{ current.airline || '航司未提供' }}</div>
          <h2>{{ current.paint_name }}</h2>
          <p v-if="current.name !== current.paint_name" class="sheet-alias">名录原名：{{ current.name }}</p>

          <dl class="sheet-kv">
            <dt>注册号</dt><dd class="mono">{{ current.reg }}</dd>
            <dt>航司</dt>
            <dd :class="{ missing: !current.airline }">{{ current.airline || '数据源未提供' }}</dd>
            <dt>机型</dt>
            <dd :class="{ missing: !current.aircraft_type }">{{ current.aircraft_type || '数据源未提供' }}</dd>
            <dt>机龄</dt>
            <dd :class="{ missing: !current.age }">
              {{ current.age || '数据源未提供' }}
              <span v-if="current.age && current.age_source" class="src-tag">{{ current.age_source }}</span>
            </dd>
            <dt>涂装备注</dt>
            <dd :class="{ missing: !current.notes }">{{ current.notes || '—' }}</dd>
          </dl>

          <div class="sheet-flights">
            <div class="spread">
              <b>关联航班</b>
              <span v-if="current.snapshot_at" class="snap-badge">快照 {{ current.snapshot_at }}</span>
              <span v-else class="snap-badge off">无航班数据</span>
            </div>
            <div v-if="current.flights.length" class="flight-list">
              <div v-for="f in current.flights" :key="f.flight_no" class="flight-row">
                <div class="fr-top">
                  <b class="mono">{{ f.flight_no }}</b>
                  <span class="fr-status">{{ f.status }}</span>
                </div>
                <div class="fr-route">{{ f.route }}</div>
                <div class="fr-time">
                  <span>{{ f.scheduled }}</span>
                  <span v-if="f.actual" class="dim">实际 {{ f.actual }}</span>
                </div>
              </div>
            </div>
            <p v-else class="missing-note">数据源未提供航班计划，不做推测。</p>
          </div>

          <div class="sheet-links">
            <a v-if="current.source_url" :href="current.source_url" target="_blank" rel="noreferrer">来源页</a>
            <a :href="current.airliners_url" target="_blank" rel="noreferrer">airliners.net 检索 {{ current.reg }}</a>
          </div>

          <p v-if="current.missing.length" class="missing-note">
            缺失字段：{{ current.missing.join('、') }}
          </p>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.catalog {
  --cat-bg: #08090b;
  --cat-panel: #101114;
  --cat-line: #26282c;
  --cat-ink: #f5f5f2;
  --cat-dim: #94979d;
  --cat-cyan: #2fb6e8;
  position: relative;
  min-height: calc(100vh - 56px);
  padding: 34px 24px 60px;
  background: var(--cat-bg);
  color: var(--cat-ink);
  overflow: hidden;
}
.cat-glow {
  position: absolute; inset: -20% -10% auto;
  height: 620px;
  background:
    radial-gradient(620px 300px at 50% 0%, rgba(21, 72, 112, 0.55), transparent 70%),
    radial-gradient(500px 260px at 82% 30%, rgba(64, 36, 95, 0.35), transparent 70%);
  pointer-events: none;
}
.cat-head { position: relative; max-width: 1180px; margin: 0 auto; text-align: center; }
.eyebrow { font-size: 11px; letter-spacing: 0.42em; color: var(--cat-dim); text-transform: uppercase; }
.cat-head h1 {
  margin: 14px 0 0; font-size: clamp(30px, 5vw, 52px); line-height: 1.12;
  font-weight: 800; letter-spacing: 0.01em;
}
.cat-head h1 em { font-style: normal; color: var(--cat-cyan); }
.sub { margin: 12px 0 0; font-size: 13px; color: var(--cat-dim); letter-spacing: 0.08em; }
.prov { margin: 6px 0 0; font-size: 11.5px; color: #6f747c; }
.prov a, .cat-foot a { color: #8fc9e8; text-decoration: none; }
.prov a:hover, .cat-foot a:hover { text-decoration: underline; }

.cat-sync { display: flex; align-items: center; justify-content: center; gap: 12px; margin-top: 16px; flex-wrap: wrap; }
.cat-sync-btn {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 7px 15px; border-radius: 0; cursor: pointer;
  border: 1px solid #2b3339; background: #12151a; color: #cfe6f2;
  font: inherit; font-size: 12px; transition: border-color .18s, background .18s, color .18s;
}
.cat-sync-btn:hover:not(:disabled) { border-color: var(--cat-cyan); color: #eaf7ff; background: #16202a; }
.cat-sync-btn:disabled { opacity: .65; cursor: progress; }
.cat-sync-btn:focus-visible { outline: 2px solid var(--cat-cyan); outline-offset: 2px; }
.cat-sync-note { font-size: 11.5px; color: #6f747c; }

.cat-console { position: relative; max-width: 760px; margin: 26px auto 0; }
.cat-bar {
  display: flex; align-items: center; gap: 10px;
  padding: 6px 8px 6px 18px; border: 1px solid var(--cat-line); border-radius: 0;
  background: #121316; box-shadow: 0 20px 50px -30px #000;
}
.plane-ico { flex: none; color: var(--cat-dim); }
.cat-q {
  flex: 1; min-width: 0; height: 42px; border: 0; outline: 0; background: none;
  color: var(--cat-ink); font-size: 16px; letter-spacing: 0.02em;
}
.cat-q::placeholder { color: #6f747c; }
.cat-q::-webkit-search-cancel-button { display: none; }
.cat-clear {
  flex: none; width: 30px; height: 30px; display: grid; place-items: center;
  border: 0; border-radius: 0; background: #24262b; color: var(--cat-dim); cursor: pointer;
}
.cat-clear:hover { color: #fff; }
.cat-count {
  flex: none; min-width: 46px; padding: 5px 10px; border-radius: 0;
  background: rgba(47, 182, 232, 0.12); color: var(--cat-cyan);
  font-size: 12px; font-family: var(--mono); text-align: center;
}
.cat-chips { display: flex; gap: 6px; justify-content: center; flex-wrap: wrap; margin-top: 12px; }
.cat-chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 4px 11px;
  border: 1px solid var(--cat-line); border-radius: 0; background: transparent;
  color: var(--cat-dim); font-size: 12px; cursor: pointer; transition: all 0.16s ease;
}
.cat-chip span { font-size: 10px; opacity: 0.65; font-family: var(--mono); }
.cat-chip:hover { color: var(--cat-ink); border-color: #3c4046; }
.cat-chip.on { color: var(--cat-cyan); border-color: rgba(47, 182, 232, 0.5); background: rgba(47, 182, 232, 0.08); }

.cat-loading, .cat-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 10px; min-height: 320px; color: var(--cat-dim); text-align: center;
}
.cat-empty h3 { margin: 0; color: var(--cat-ink); font-size: 20px; font-weight: 600; }
.cat-empty p { margin: 0; font-size: 13px; }
.empty-mark { font-size: 30px; opacity: 0.5; }
.cat-ghost-btn {
  margin-top: 6px; padding: 7px 16px; border-radius: 0; cursor: pointer;
  border: 1px solid rgba(47, 182, 232, 0.45); background: transparent; color: var(--cat-cyan);
}
.cat-ghost-btn:hover { background: rgba(47, 182, 232, 0.1); }

.cat-stage {
  position: relative; max-width: 1080px; margin: 28px auto 0;
  display: flex; align-items: center; gap: 10px;
}
.cat-figure {
  position: relative; flex: 1; min-width: 0; padding: 0; border: 1px solid var(--cat-line);
  border-radius: 0; overflow: hidden; background:
    linear-gradient(180deg, #0e1013, #0a0b0d);
  cursor: pointer; color: inherit; text-align: left;
  min-height: 380px; height: min(52vh, 520px);
  display: grid; place-items: center;
}
.cat-figure:focus-visible { outline: 2px solid var(--cat-cyan); outline-offset: 3px; }
.cat-figure img {
  width: 100%; height: 100%; object-fit: contain; display: block;
  padding: 18px 18px 74px;
}
.cat-missing {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  color: #6f747c; font-size: 12px; padding: 20px;
}
.cat-missing b { color: #b9bcc2; font-size: 15px; }
.cat-missing.small { min-height: 180px; justify-content: center; }
.cat-caption {
  position: absolute; left: 0; right: 0; bottom: 0;
  display: flex; align-items: flex-end; justify-content: space-between; gap: 12px;
  padding: 16px 20px 16px;
  background: linear-gradient(180deg, transparent, rgba(6, 7, 9, 0.88) 45%);
}
.cap-name { font-size: 21px; font-weight: 700; letter-spacing: 0.01em; }
.cap-meta { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 4px; font-size: 12px; color: #b6b9bf; }
.cap-reg { color: var(--cat-cyan); }
.cap-meta .dim { color: #6f747c; }
.cap-open { font-size: 12px; color: var(--cat-dim); white-space: nowrap; }
.cat-figure:hover .cap-open { color: var(--cat-cyan); }

.cat-nav {
  flex: none; width: 44px; height: 44px; border-radius: 0;
  border: 1px solid var(--cat-line); background: #121316; color: #c9ccd2;
  display: grid; place-items: center; cursor: pointer; transition: all 0.15s ease;
}
.cat-nav:hover { border-color: rgba(47, 182, 232, 0.55); color: var(--cat-cyan); transform: scale(1.04); }
.cat-nav:focus-visible { outline: 2px solid var(--cat-cyan); outline-offset: 3px; }
.cat-index {
  position: absolute; right: 70px; top: 12px; font-size: 11px; color: var(--cat-dim);
  background: rgba(8, 9, 11, 0.72); padding: 3px 9px; border-radius: 0;
}

.cat-rail {
  max-width: 1080px; margin: 14px auto 0; display: flex; gap: 7px;
  overflow-x: auto; padding: 4px 2px 10px; scrollbar-width: thin;
  scrollbar-color: #2c2f34 transparent;
}
.cat-thumb {
  flex: none; width: 86px; height: 54px; padding: 0; border-radius: 0; overflow: hidden;
  border: 1px solid #1e2024; background: #101114; cursor: pointer; position: relative;
  opacity: 0.62; transition: opacity 0.15s, border-color 0.15s, transform 0.15s;
}
.cat-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
.cat-thumb:hover { opacity: 0.95; }
.cat-thumb.on { opacity: 1; border-color: var(--cat-cyan); transform: translateY(-2px); box-shadow: 0 6px 16px -8px rgba(47, 182, 232, 0.6); }
.thumb-ph { display: grid; place-items: center; height: 100%; font-size: 10px; color: #6f747c; }

.cat-foot {
  max-width: 1080px; margin: 26px auto 0; display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 18px;
  border-top: 1px solid #1c1e22; padding-top: 20px;
}
.foot-block b { display: block; font-size: 12px; letter-spacing: 0.08em; color: #cfd2d7; }
.foot-block p { margin: 6px 0 0; font-size: 11.5px; line-height: 1.7; color: #74787f; }

/* detail */
.cat-modal {
  position: fixed; inset: 0; z-index: 3000; background: rgba(3, 4, 6, 0.78);
  backdrop-filter: blur(4px); display: grid; place-items: center; padding: 22px;
  animation: fadein 0.16s ease;
}
@keyframes fadein { from { opacity: 0 } to { opacity: 1 } }
.cat-sheet {
  position: relative; width: min(720px, 100%); max-height: 90vh; overflow-y: auto;
  background: #0e0f12; border: 1px solid #2a2c31; border-radius: 0;
  box-shadow: 0 40px 90px -30px #000;
}
.cat-close {
  position: absolute; top: 12px; right: 12px; z-index: 3; width: 34px; height: 34px;
  display: grid; place-items: center; border-radius: 0; cursor: pointer;
  border: 1px solid #33363b; background: rgba(12, 13, 15, 0.8); color: #d7dade;
}
.cat-close:hover { color: #fff; border-color: #555a61; }
.cat-close:focus-visible { outline: 2px solid var(--cat-cyan); outline-offset: 2px; }
.sheet-photo { position: relative; height: 300px; background: #08090b; display: grid; place-items: center; }
.sheet-photo img { width: 100%; height: 100%; object-fit: contain; padding: 14px; }
.photo-src {
  position: absolute; left: 14px; bottom: 10px; font-size: 10.5px; color: #8a8e95;
  background: rgba(8, 9, 11, 0.75); padding: 2px 8px; border-radius: 0;
}
.sheet-body { padding: 20px 24px 24px; }
.sheet-eyebrow { font-size: 11.5px; color: var(--cat-cyan); letter-spacing: 0.1em; }
.sheet-body h2 { margin: 6px 0 0; font-size: 26px; font-weight: 700; }
.sheet-alias { margin: 4px 0 0; font-size: 12px; color: #74787f; }
.sheet-kv {
  display: grid; grid-template-columns: 74px minmax(0, 1fr); gap: 8px 12px;
  margin: 16px 0 0; font-size: 13px;
}
.sheet-kv dt { color: #74787f; }
.sheet-kv dd { margin: 0; color: #e6e8eb; }
.sheet-kv dd.missing { color: #6f747c; font-style: italic; }
.src-tag { margin-left: 6px; font-size: 10px; color: #74787f; border: 1px solid #2c2f34; border-radius: 0; padding: 1px 5px; }
.sheet-flights { margin-top: 18px; border-top: 1px solid #202227; padding-top: 14px; }
.sheet-flights > .spread { font-size: 13px; }
.snap-badge {
  font-size: 10.5px; color: var(--cat-cyan); border: 1px solid rgba(47, 182, 232, 0.4);
  border-radius: 0; padding: 2px 9px;
}
.snap-badge.off { color: #8a8e95; border-color: #2c2f34; }
.flight-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
.flight-row { border: 1px solid #22252a; border-radius: 0; padding: 9px 11px; background: #121316; }
.fr-top { display: flex; align-items: center; justify-content: space-between; }
.fr-top b { color: var(--cat-cyan); }
.fr-status { font-size: 11px; color: #b6b9bf; }
.fr-route { font-size: 12.5px; color: #d6d9de; margin-top: 3px; }
.fr-time { font-size: 11.5px; color: #8a8e95; margin-top: 3px; display: flex; gap: 10px; flex-wrap: wrap; }
.fr-time .dim { color: #6f747c; }
.missing-note { margin: 10px 0 0; font-size: 11.5px; line-height: 1.65; color: #7c8087; }
.sheet-links { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 16px; font-size: 12px; }
.sheet-links a { color: #8fc9e8; }

@media (max-width: 720px) {
  .catalog { padding: 22px 14px 40px; }
  .cat-stage { gap: 4px; }
  .cat-nav { width: 34px; height: 34px; }
  .cat-index { right: 44px; top: 8px; }
  .cat-figure { height: 46vh; min-height: 300px; }
  .cat-figure img { padding: 8px 8px 66px; }
  .cap-name { font-size: 18px; }
  .cat-caption { padding: 12px 14px; }
  .cat-rail { margin-top: 10px; }
  .cat-thumb { width: 72px; height: 46px; }
  .sheet-photo { height: 220px; }
  .sheet-body { padding: 16px 18px 20px; }
}
@media (prefers-reduced-motion: reduce) {
  .cat-thumb, .cat-nav, .cat-modal { transition: none; animation: none; }
}
</style>
