<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { PhotoItem } from '../types'

const props = defineProps<{
  photos: PhotoItem[]
  index: number
  reg?: string
}>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'update:index', value: number): void
}>()

const zoomed = ref(false)
const origin = ref('50% 50%')

const current = computed<PhotoItem | null>(() => props.photos[props.index] || null)
const src = computed(() => current.value?.large || current.value?.file || current.value?.url || '')
const subtitle = computed(() => {
  const p = current.value
  if (!p) return ''
  return [p.photographer, p.caption, p.shot_at].filter(Boolean).join(' · ')
})

function step(delta: number) {
  if (props.photos.length < 2) return
  const next = (props.index + delta + props.photos.length) % props.photos.length
  zoomed.value = false
  emit('update:index', next)
}

function toggleZoom(event: MouseEvent) {
  const target = event.currentTarget as HTMLElement
  const rect = target.getBoundingClientRect()
  const x = ((event.clientX - rect.left) / rect.width) * 100
  const y = ((event.clientY - rect.top) / rect.height) * 100
  origin.value = `${x}% ${y}%`
  zoomed.value = !zoomed.value
}

function onKey(event: KeyboardEvent) {
  if (event.key === 'Escape') emit('close')
  else if (event.key === 'ArrowLeft') step(-1)
  else if (event.key === 'ArrowRight') step(1)
  else if (event.key === ' ') {
    event.preventDefault()
    zoomed.value = !zoomed.value
    origin.value = '50% 50%'
  }
}

watch(() => props.index, () => (zoomed.value = false))

onMounted(() => {
  window.addEventListener('keydown', onKey)
  document.body.style.overflow = 'hidden'
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  document.body.style.overflow = ''
})
</script>

<template>
  <Teleport to="body">
    <div class="lb" @click.self="emit('close')">
      <button class="lb-close" title="关闭 (Esc)" @click="emit('close')">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M6 6l12 12M18 6L6 18" stroke-linecap="round" />
        </svg>
      </button>

      <button v-if="photos.length > 1" class="lb-nav prev" title="上一张 (←)" @click="step(-1)">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 5l-7 7 7 7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      <button v-if="photos.length > 1" class="lb-nav next" title="下一张 (→)" @click="step(1)">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M9 5l7 7-7 7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>

      <div class="lb-stage">
        <div class="lb-figure" :class="{ zoomed }" @click="toggleZoom">
          <img v-if="src" :src="src" :alt="reg || ''" :style="{ transformOrigin: origin }" />
          <div v-else class="lb-missing">图片不可用</div>
        </div>

        <div class="lb-bar">
          <div class="lb-meta">
            <b v-if="reg" class="mono">{{ reg }}</b>
            <span v-if="subtitle" class="lb-sub">{{ subtitle }}</span>
            <span v-if="photos.length > 1" class="lb-count">{{ index + 1 }} / {{ photos.length }}</span>
          </div>
          <div class="lb-actions">
            <a v-if="src" :href="src" :download="`${reg || 'photo'}-${index + 1}.jpg`" class="lb-btn" title="下载原图">
              下载
            </a>
            <router-link
              v-if="reg"
              :to="{ name: 'gallery', query: { reg } }"
              class="lb-btn"
              title="到本地图库补充该机照片"
            >图库</router-link>
            <span class="lb-hint">滚轮/点击放大 · ← → 切换 · Esc 关闭</span>
          </div>
        </div>

        <div v-if="photos.length > 1" class="lb-thumbs">
          <button
            v-for="(p, i) in photos"
            :key="i"
            class="lb-thumb"
            :class="{ on: i === index }"
            @click="emit('update:index', i)"
          >
            <img :src="p.file || p.large || p.url" alt="" loading="lazy" />
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
