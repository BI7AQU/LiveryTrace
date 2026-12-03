<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../api'
import type { Airport } from '../types'

const props = defineProps<{ modelValue: Airport | null; placeholder?: string }>()
const emit = defineEmits<{ (e: 'update:modelValue', v: Airport | null): void }>()

const q = ref(props.modelValue ? `${props.modelValue.iata} · ${props.modelValue.city_zh || props.modelValue.city || props.modelValue.name}` : '')
const open = ref(false)
const loading = ref(false)
const results = ref<Airport[]>([])
let timer: number | undefined

watch(
  () => props.modelValue,
  (v) => {
    if (!open.value) q.value = v ? `${v.iata || v.icao} · ${v.city_zh || v.city || v.name}` : ''
  },
)

async function run(value: string) {
  if (!value.trim()) {
    results.value = []
    return
  }
  loading.value = true
  try {
    const res = await api.searchAirports(value.trim())
    results.value = res.results as Airport[]
  } catch {
    results.value = []
  } finally {
    loading.value = false
  }
}

function onInput(e: Event) {
  const value = (e.target as HTMLInputElement).value
  q.value = value
  open.value = true
  window.clearTimeout(timer)
  timer = window.setTimeout(() => run(value), 220)
}

function pick(a: Airport) {
  emit('update:modelValue', a)
  q.value = `${a.iata || a.icao} · ${a.city_zh || a.city || a.name}`
  open.value = false
}

function blur() {
  window.setTimeout(() => (open.value = false), 160)
}

onBeforeUnmount(() => window.clearTimeout(timer))
</script>

<template>
  <div class="picker">
    <div class="input-wrap">
      <svg class="search-ico" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="11" cy="11" r="7" /><path d="m20 20-3.2-3.2" />
      </svg>
      <input
        class="input with-ico"
        :value="q"
        :placeholder="placeholder || '搜索机场 / 城市 / 三字码'"
        @input="onInput"
        @focus="open = true; q && run(q)"
        @blur="blur"
      />
      <span v-if="loading" class="spin-wrap"><i class="spinner dark"></i></span>
    </div>
    <div v-if="open && (results.length || q)" class="dropdown">
      <button v-for="a in results" :key="a.iata || a.icao" class="opt" @mousedown.prevent="pick(a)">
        <span class="code">{{ a.iata || a.icao }}</span>
        <span class="name">{{ a.city_zh || a.city || a.name }}<em>{{ a.name_zh || a.name }}</em></span>
        <span class="ctry">{{ a.country }}</span>
      </button>
      <div v-if="!results.length && !loading" class="opt empty-opt">没有匹配的机场</div>
    </div>
  </div>
</template>

<style scoped>
.picker { position: relative; }
.input-wrap { position: relative; }
.search-ico { position: absolute; left: 10px; top: 50%; transform: translateY(-50%); color: var(--text-3); }
.with-ico { padding-left: 30px; padding-right: 28px; }
.spin-wrap { position: absolute; right: 10px; top: 50%; transform: translateY(-50%); }
.dropdown {
  position: absolute; z-index: 1200; top: calc(100% + 4px); left: 0; right: 0;
  background: #fff; border: 1px solid var(--line-strong); border-radius: 0;
  box-shadow: 0 10px 30px rgba(16, 24, 40, 0.12); overflow: hidden; max-height: 320px; overflow-y: auto;
}
.opt {
  display: grid; grid-template-columns: 42px minmax(0, 1fr) auto; gap: 8px;
  align-items: center; width: 100%; padding: 8px 10px; border: 0; background: #fff;
  text-align: left; cursor: pointer;
}
.opt:hover { background: #f4f7fb; }
.code { font-family: var(--mono); font-weight: 600; font-size: 12.5px; color: var(--accent); }
.name { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name em { display: block; font-style: normal; font-size: 11px; color: var(--text-3); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ctry { font-size: 11px; color: var(--text-3); }
/* 空状态只有一个文本节点，继承 .opt 的三列网格会被挤成竖排 */
.empty-opt { display: block; text-align: center; color: var(--text-3);
  font-size: 12.5px; padding: 14px 10px; cursor: default; white-space: nowrap; }
</style>
