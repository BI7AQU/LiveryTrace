<script setup lang="ts">
import { computed, ref } from 'vue'
import type { FlightRow, PhotoItem } from '../types'
import { fmtTime, modeLabel } from '../utils'
import PhotoThumb from './PhotoThumb.vue'
import TierBadge from './TierBadge.vue'
import Lightbox from './Lightbox.vue'

const props = defineProps<{ flight: FlightRow; timezone: string; date: string }>()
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
    :title="reasons.map((r) => r.text).join(' · ')"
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
        <span class="badge" :class="flight.mode">{{ modeLabel(flight.mode) }}</span>
        <span class="chip">{{ flight.type || '机型未知' }}</span>
        <span v-if="flight.reg" class="chip mono">{{ flight.reg }}</span>
        <span v-else-if="flight.predicted_reg" class="chip mono">预测 {{ flight.predicted_reg }}</span>
      </div>

      <div class="flight-sub">
        <span>{{ flight.airline || '航司未知' }}</span>
        <span>{{ flight.mode === 'arr' ? '来自' : '飞往' }} {{ flight.other_iata || '—' }}</span>
        <span v-if="flight.status">{{ flight.status }}</span>
      </div>

      <div v-if="liveryName" class="livery-line">彩绘 · {{ liveryName }}</div>
    </div>

    <div class="flight-actions">
      <button
        v-if="flight.reg || flight.predicted_reg"
        class="btn sm ghost"
        @click="emit('promote', flight)"
      >
        {{ flight.tier === 'watch' ? '标记彩绘' : '编辑涂装' }}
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
