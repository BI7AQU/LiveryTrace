<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import type { PhotoItem } from '../types'

const props = withDefaults(
  defineProps<{ reg: string; width?: string; height?: string; interactive?: boolean }>(),
  { width: '108px', height: '70px', interactive: true },
)
const emit = defineEmits<{ (e: 'open', payload: { photos: PhotoItem[]; reg: string }): void }>()

// Shared across every card: 30 timetable rows used to mean 30 requests for the
// same handful of registrations.
const shared = new Map<string, PhotoItem[]>()
const inflight = new Map<string, Promise<PhotoItem[]>>()

const photos = ref<PhotoItem[]>([])
const loading = ref(false)
const normalised = computed(() => (props.reg || '').toUpperCase())

async function load(reg: string) {
  if (!reg) {
    photos.value = []
    return
  }
  if (shared.has(reg)) {
    photos.value = shared.get(reg)!
    return
  }
  loading.value = true
  try {
    let pending = inflight.get(reg)
    if (!pending) {
      pending = api
        .photo(reg)
        .then((res) => (res.photos || []) as PhotoItem[])
        .catch(() => [])
      inflight.set(reg, pending)
    }
    const list = await pending
    shared.set(reg, list)
    photos.value = list
  } finally {
    loading.value = false
    inflight.delete(reg)
  }
}

function open() {
  if (!props.interactive || !photos.value.length) return
  emit('open', { photos: photos.value, reg: normalised.value })
}

watch(normalised, (v) => load(v), { immediate: true })
</script>

<template>
  <div
    class="thumb"
    :class="{ clickable: interactive && !!photos.length }"
    :style="{ width, height }"
    @click="open"
  >
    <img v-if="photos.length" :src="photos[0].file || photos[0].large" :alt="reg" loading="lazy" />
    <div v-else class="ph">
      <template v-if="loading"><i class="spinner dark"></i></template>
      <template v-else-if="reg">{{ reg }}<br />暂无照片</template>
      <template v-else>无注册号</template>
    </div>
    <span v-if="interactive && photos.length" class="thumb-zoom" title="放大查看">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="11" cy="11" r="7" />
        <path d="M16 16l4.5 4.5M11 8v6M8 11h6" stroke-linecap="round" />
      </svg>
    </span>
    <span v-if="photos.length > 1" class="thumb-count">{{ photos.length }}</span>
  </div>
</template>
