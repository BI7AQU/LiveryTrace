<script setup lang="ts">
import { computed } from 'vue'
import { tierLabel } from '../utils'

const props = defineProps<{ tier: string }>()
const label = computed(() => tierLabel(props.tier))
const glyph = computed(
  () => ({ confirmed: '★', likely: '◇', watch: '·' } as Record<string, string>)[props.tier] || '',
)
</script>

<template>
  <span class="badge" :class="tier">
    <span v-if="glyph">{{ glyph }}</span>{{ label }}
  </span>
</template>
