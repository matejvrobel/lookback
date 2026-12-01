<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch, type CSSProperties } from 'vue'
import type { PlaybackRate, TimelineClip, TimelineLane } from '../../api/types'
import { anyClipAt, clipAt, firstClipStart, nextClipStart } from '../../utils/clips'
import { formatClock } from '../../utils/time'
import AppIcon from '../ui/AppIcon.vue'
import SyncTile from './SyncTile.vue'

type Layout = 'auto' | 'row' | 'column' | 'focus'

const props = defineProps<{
  lanes: TimelineLane[]
  dayStart: number
  dayEnd: number
  timeZone: string
  hour12: boolean
}>()
const emit = defineEmits<{ time: [timestamp: number | null] }>()
const rate = defineModel<PlaybackRate>('rate', { required: true })

const STORAGE_KEY = 'lookback.multiview'
const TICK_MS = 200
const RATES: PlaybackRate[] = [1, 2, 4, 8]
const LAYOUTS: { value: Layout; label: string }[] = [
  { value: 'auto', label: 'Grid' },
  { value: 'row', label: 'Side by side' },
  { value: 'column', label: 'Stacked' },
  { value: 'focus', label: 'One large' },
]

const wideQuery = window.matchMedia('(min-width: 1280px)')
const wide = ref(wideQuery.matches)
const layout = ref<Layout>('auto')
const focusedId = ref<number | null>(null)
const time = ref<number | null>(null)
const playing = ref(false)
let timer: number | undefined
let lastTick = 0

const tiles = computed(() => {
  if (layout.value !== 'focus' || focusedId.value === null) return props.lanes
  const focused = props.lanes.find((lane) => lane.camera_id === focusedId.value)
  return focused ? [focused, ...props.lanes.filter((lane) => lane !== focused)] : props.lanes
})
const clockLabel = computed(() => (time.value === null ? '--:--:--' : formatClock(time.value, props.timeZone, props.hour12, true)))

const gridStyle = computed<CSSProperties>(() => {
  const count = Math.max(1, tiles.value.length)
  if (!wide.value) return {}
  if (layout.value === 'row') return { gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))`, gridTemplateRows: 'minmax(0, 1fr)' }
  if (layout.value === 'column') return { gridTemplateColumns: 'minmax(0, 1fr)', gridTemplateRows: `repeat(${count}, minmax(0, 1fr))` }
  if (layout.value === 'focus' && count > 1) {
    return { gridTemplateColumns: 'minmax(0, 3fr) minmax(0, 1fr)', gridTemplateRows: `repeat(${count - 1}, minmax(0, 1fr))` }
  }
  const columns = Math.ceil(Math.sqrt(count))
  return {
    gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
    gridTemplateRows: `repeat(${Math.ceil(count / columns)}, minmax(0, 1fr))`,
  }
})

function tileStyle(index: number): CSSProperties {
  if (wide.value && layout.value === 'focus' && index === 0 && tiles.value.length > 1) {
    return { gridRow: `1 / span ${tiles.value.length - 1}` }
  }
  return {}
}

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ layout: layout.value, focusedId: focusedId.value }))
  } catch {
    return
  }
}

function restore() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null')
    if (LAYOUTS.some((option) => option.value === saved?.layout)) layout.value = saved.layout
    if (typeof saved?.focusedId === 'number') focusedId.value = saved.focusedId
  } catch {
    return
  }
}

function toggleFocus(lane: TimelineLane) {
  if (layout.value === 'focus' && focusedId.value === lane.camera_id) {
    layout.value = 'auto'
    return
  }
  focusedId.value = lane.camera_id
  layout.value = 'focus'
}

function clampToDay(value: number): number {
  return Math.min(Math.max(value, props.dayStart), props.dayEnd - 0.001)
}

function tick() {
  const now = performance.now()
  const elapsed = (now - lastTick) / 1000
  lastTick = now
  if (time.value === null) return
  let next = time.value + elapsed * rate.value
  if (!anyClipAt(props.lanes, next)) {
    const upcoming = nextClipStart(props.lanes, next)
    if (upcoming === null) {
      playing.value = false
      return
    }
    next = upcoming
  }
  if (next >= props.dayEnd) {
    playing.value = false
    next = props.dayEnd - 0.001
  }
  time.value = next
}

function seek(timestamp: number) {
  time.value = clampToDay(timestamp)
}

function start(timestamp: number | null, play: boolean) {
  time.value = timestamp === null ? (firstClipStart(props.lanes) ?? props.dayStart) : clampToDay(timestamp)
  playing.value = play
}

function togglePlay() {
  if (time.value === null) start(null, false)
  playing.value = !playing.value
}

function jump(seconds: number) {
  if (time.value !== null) time.value = clampToDay(time.value + seconds)
}

function clipAtTime(): { lane: TimelineLane; clip: TimelineClip; offset: number } | null {
  if (time.value === null) return null
  for (const lane of tiles.value) {
    const clip = clipAt(lane.clips, time.value)
    if (clip) return { lane, clip, offset: time.value - clip.start }
  }
  return null
}

function onWideChange(event: MediaQueryListEvent) {
  wide.value = event.matches
}

watch(playing, (value) => {
  window.clearInterval(timer)
  if (!value) return
  lastTick = performance.now()
  timer = window.setInterval(tick, TICK_MS)
})
watch(time, (value) => emit('time', value))
watch(
  () => props.dayStart,
  () => {
    playing.value = false
    time.value = firstClipStart(props.lanes) ?? props.dayStart
  },
)
watch([layout, focusedId], persist)

onMounted(() => {
  restore()
  wideQuery.addEventListener('change', onWideChange)
})

onBeforeUnmount(() => {
  window.clearInterval(timer)
  wideQuery.removeEventListener('change', onWideChange)
})

defineExpose({ seek, start, clipAtTime, isPlaying: () => playing.value })
</script>

<template>
  <div class="flex min-w-0 flex-col gap-2">
    <div v-if="!lanes.length" class="card flex aspect-video items-center justify-center text-sm text-muted">
      No cameras match the current filter.
    </div>
    <div v-else class="grid gap-2 xl:min-h-0 xl:flex-1" :class="wide ? '' : 'grid-cols-1 sm:grid-cols-2'" :style="gridStyle">
      <SyncTile
        v-for="(lane, index) in tiles"
        :key="lane.camera_id ?? 'unassigned'"
        :class="wide ? '' : 'aspect-video'"
        :style="tileStyle(index)"
        :lane="lane"
        :time="time"
        :playing="playing"
        :rate="rate"
        :focused="layout === 'focus' && focusedId === lane.camera_id"
        @focus="toggleFocus(lane)"
      />
    </div>

    <div class="card flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
      <div class="flex items-center gap-1">
        <button class="btn btn-ghost px-2 text-xs" title="Back 1 minute" @click="jump(-60)">−1m</button>
        <button class="btn btn-ghost px-2 text-xs" title="Back 10 seconds" @click="jump(-10)">−10s</button>
        <button class="btn btn-ghost px-2" :title="playing ? 'Pause' : 'Play'" :disabled="!lanes.length" @click="togglePlay">
          <AppIcon :name="playing ? 'pause' : 'play'" />
        </button>
        <button class="btn btn-ghost px-2 text-xs" title="Forward 10 seconds" @click="jump(10)">+10s</button>
        <button class="btn btn-ghost px-2 text-xs" title="Forward 1 minute" @click="jump(60)">+1m</button>
      </div>
      <div class="inline-flex overflow-hidden rounded border border-line" role="group" aria-label="Playback speed">
        <button
          v-for="value in RATES"
          :key="value"
          class="px-2.5 py-1 text-sm tabular-nums"
          :class="rate === value ? 'bg-accent-fill text-white' : 'bg-canvas text-muted hover:text-fg'"
          :aria-pressed="rate === value"
          @click="rate = value"
        >
          {{ value }}×
        </button>
      </div>
      <span class="font-mono text-sm tabular-nums">{{ clockLabel }}</span>
      <div class="ml-auto hidden overflow-hidden rounded border border-line xl:inline-flex" role="group" aria-label="Layout">
        <button
          v-for="option in LAYOUTS"
          :key="option.value"
          class="px-2.5 py-1 text-xs"
          :class="layout === option.value ? 'bg-accent-fill text-white' : 'bg-canvas text-muted hover:text-fg'"
          :aria-pressed="layout === option.value"
          @click="layout = option.value"
        >
          {{ option.label }}
        </button>
      </div>
    </div>
  </div>
</template>
