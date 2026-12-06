<script setup lang="ts">
import { computed, ref } from 'vue'
import type { FlightRow, PhotoItem } from '../types'
import { fmtTime, modeLabel } from '../utils'
import PhotoThumb from './PhotoThumb.vue'
import TierBadge from './TierBadge.vue'
import Lightbox from './Lightbox.vue'

const props = withDefaults(
  defineProps<{ flight: FlightRow; timezone: string; date: string; watched?: boolean }>(),
  { watched: false },
)
const emit = defineEmits<{
  (e: 'promote', f: FlightRow): void
}>()

const liveryName = computed(() => props.flight.livery?.livery || '')
const utcTime = computed(() => fmtTime(props.flight.time_utc, 'UTC'))
const gallery = ref<{ photos: PhotoItem[]; reg: string } | null>(null)
const galleryIndex = ref(0)

function openPhotos(payload: { photos: PhotoItem[]; reg: string }) {
  gallery.value = payload
  galleryIndex.value = 0
}

const reasons = computed(() =>
  props.flight.reasons
    .filter((r) => !(liveryName.value && r.startsWith('涂装库命中')))
    .map((r) => ({
      text: r,
      plain: !(r.includes('涂装') || r.includes('预测')),
    })),
)
</script>

<template>
  <article
    class="flight"
    :class="{ special: flight.tier === 'confirmed' || flight.tier === 'likely' }"
  >
    <PhotoThumb :reg="flight.photo_reg" @open="openPhotos" />

    <div class="flight-time">
      <div class="t">{{ fmtTime(flight.time_utc, timezone) }}</div>
      <div class="s">{{ utcTime }}Z</div>
    </div>

    <div class="flight-main">
      <div class="flight-no">
        <b>{{ flight.flight_no }}</b>
        <TierBadge :tier="flight.tier" />
        <span class="chip">{{ flight.type || '机型未知' }}</span>
        <span v-if="flight.reg" class="chip mono">{{ flight.reg }}</span>
        <span v-else-if="flight.predicted_reg" class="chip mono">预测 {{ flight.predicted_reg }}</span>
      </div>

      <div class="flight-sub">
        <svg
          v-if="watched"
          class="watch-star"
          width="13" height="13" viewBox="0 0 24 24" fill="currentColor"
          aria-label="关注的航司"
        >
          <path d="M12 2.6l2.9 6.1 6.7.9-4.9 4.6 1.2 6.6-5.9-3.2-5.9 3.2 1.2-6.6L2.4 9.6l6.7-.9z" />
        </svg>
        <span>{{ flight.airline || '航司未知' }}</span>
        <span class="badge" :class="flight.mode">{{ modeLabel(flight.mode) }}</span>
        <b class="mono other-code">{{ flight.other_iata || '—' }}</b>
        <span v-if="flight.status">{{ flight.status }}</span>
      </div>

      <div v-if="liveryName" class="livery-line">彩绘 · {{ liveryName }}</div>
    </div>

    <div class="flight-actions">
      <button
        v-if="flight.reg || flight.predicted_reg"
        class="btn sm ghost icon-only"
        :aria-label="flight.tier === 'watch' ? '标记为彩绘' : '编辑涂装'"
        @click="emit('promote', flight)"
      >
        <svg v-if="flight.tier === 'watch'" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2">
          <path d="M5 21V4m0 0h11l-2 4 2 4H5" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none"
             stroke="currentColor" stroke-width="2">
          <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4z" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>
  </article>

  <Lightbox
    v-if="gallery"
    :photos="gallery.photos"
    :index="galleryIndex"
    :reg="gallery.reg"
    @update:index="galleryIndex = $event"
    @close="gallery = null"
  />
</template>
