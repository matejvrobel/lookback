<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { PlaybackRate, TimelineClip, TimelineLane } from '../../api/types'
import { useFullscreen } from '../../composables/useFullscreen'
import { anyClipAt, clipAt, firstClipStart, nextClipStart, previousClipStart } from '../../utils/clips'
import { formatClock, formatDuration } from '../../utils/time'
import DownloadMenu from '../playback/DownloadMenu.vue'
import type { MultiDownload } from '../playback/download'
import PlayerBar from '../playback/PlayerBar.vue'
import AppIcon from '../ui/AppIcon.vue'
import LayoutMenu from './LayoutMenu.vue'
import { LAYOUTS, gridStyle, tileStyle, type Layout } from './layouts'
import SyncTile from './SyncTile.vue'

const props = defineProps<{
  lanes: TimelineLane[]
  dayStart: number
  dayEnd: number
  timeZone: string
  hour12: boolean
}>()
const emit = defineEmits<{
  time: [timestamp: number | null]
  /** Asks the page to open the next or previous day that has recordings and continue there. */
  'change-day': [direction: 1 | -1, automatic: boolean]
}>()
const rate = defineModel<PlaybackRate>('rate', { required: true })
const autoplay = defineModel<boolean>('autoplay', { required: true })
const autoplayDay = defineModel<boolean>('autoplayDay', { required: true })

const STORAGE_KEY = 'lookback.multiview'
const TICK_MS = 200
const GAP_NOTICE_SECONDS = 5
const MESSAGE_MS = 6000

const card = ref<HTMLElement | null>(null)
const fullscreen = useFullscreen(card)
const layout = ref<Layout>('auto')
const focusedId = ref<number | null>(null)
const time = ref<number | null>(null)
const playing = ref(false)
const message = ref<string | null>(null)
let timer: number | undefined
let messageTimer: number | undefined
let lastTick = 0

const tiles = computed(() => {
  if (layout.value !== 'focus' || focusedId.value === null) return props.lanes
  const focused = props.lanes.find((lane) => lane.camera_id === focusedId.value)
  return focused ? [focused, ...props.lanes.filter((lane) => lane !== focused)] : props.lanes
})
const clockLabel = computed(() => (time.value === null ? '--:--:--' : formatClock(time.value, props.timeZone, props.hour12, true)))
const layoutLabel = computed(() => LAYOUTS.find((option) => option.value === layout.value)?.label ?? 'Grid')
const cameraLabel = computed(() => (props.lanes.length === 1 ? '1 camera' : `${props.lanes.length} cameras`))
const download = computed<MultiDownload>(() => {
  const now = time.value
  const covering = now === null ? [] : props.lanes.map((lane) => clipAt(lane.clips, now)).filter((clip) => clip !== null)
  return {
    cameraIds: tiles.value.map((lane) => lane.camera_id).filter((id): id is number => id !== null),
    layout: tiles.value.length > 1 ? layout.value : 'auto',
    layoutLabel: layoutLabel.value,
    span: covering.length
      ? { start: Math.min(...covering.map((clip) => clip.start)), end: Math.max(...covering.map((clip) => clip.end)) }
      : null,
  }
})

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

function notify(text: string | null) {
  window.clearTimeout(messageTimer)
  message.value = text
  if (text) messageTimer = window.setTimeout(() => (message.value = null), MESSAGE_MS)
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

function reachDayEnd() {
  playing.value = false
  if (autoplay.value && autoplayDay.value) {
    emit('change-day', 1, true)
    return
  }
  notify(
    autoplay.value
      ? "End of this day's recordings. Turn on the next-day toggle to keep going."
      : 'End of the recordings at this time.',
  )
}

function tick() {
  const now = performance.now()
  const elapsed = (now - lastTick) / 1000
  lastTick = now
  if (time.value === null) return
  const previous = time.value
  let next = previous + elapsed * rate.value
  if (!anyClipAt(props.lanes, next)) {
    // Without auto-play the cameras stop where their recordings end, like a single clip does.
    if (!autoplay.value && anyClipAt(props.lanes, previous)) {
      playing.value = false
      time.value = Math.min(next, props.dayEnd - 0.001)
      notify(nextClipStart(props.lanes, next) === null ? null : 'End of the recordings. Press play to skip to the next ones.')
      return
    }
    const upcoming = nextClipStart(props.lanes, next)
    if (upcoming === null || upcoming >= props.dayEnd) {
      reachDayEnd()
      return
    }
    if (upcoming - next > GAP_NOTICE_SECONDS) notify(`Skipped ${formatDuration(upcoming - next)} without recordings.`)
    next = upcoming
  }
  if (next >= props.dayEnd) {
    time.value = props.dayEnd - 0.001
    reachDayEnd()
    return
  }
  time.value = next
}

function seek(timestamp: number) {
  notify(null)
  time.value = clampToDay(timestamp)
}

function start(timestamp: number | null, play: boolean) {
  notify(null)
  time.value = timestamp === null ? (firstClipStart(props.lanes) ?? props.dayStart) : clampToDay(timestamp)
  playing.value = play
}

function togglePlay() {
  if (playing.value) {
    playing.value = false
    return
  }
  notify(null)
  if (time.value === null) {
    start(null, true)
    return
  }
  if (!anyClipAt(props.lanes, time.value)) {
    const upcoming = nextClipStart(props.lanes, time.value)
    if (upcoming === null) {
      start(null, true)
      return
    }
    time.value = upcoming
  }
  playing.value = true
}

function jump(seconds: number) {
  if (time.value !== null) seek(time.value + seconds)
}

function step(direction: 1 | -1) {
  const now = time.value ?? props.dayStart
  const target = direction > 0 ? nextClipStart(props.lanes, now + 0.5) : previousClipStart(props.lanes, now - 1.5)
  if (target === null) {
    emit('change-day', direction, false)
    return
  }
  start(target, true)
}

function clipAtTime(): { lane: TimelineLane; clip: TimelineClip; offset: number } | null {
  if (time.value === null) return null
  for (const lane of tiles.value) {
    const clip = clipAt(lane.clips, time.value)
    if (clip) return { lane, clip, offset: time.value - clip.start }
  }
  return null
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

onMounted(restore)

onBeforeUnmount(() => {
  window.clearInterval(timer)
  window.clearTimeout(messageTimer)
})

defineExpose({ seek, start, clipAtTime, notify, isPlaying: () => playing.value })
</script>

<template>
  <div ref="card" class="player-card card flex flex-col p-0">
    <div class="player-frame relative aspect-video w-full overflow-hidden rounded-t-md bg-black xl:aspect-auto xl:h-[56.25cqw] xl:min-h-0 xl:shrink">
      <div
        v-if="!lanes.length"
        class="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center text-sm text-zinc-400"
      >
        <AppIcon name="grid" :size="40" />
        No cameras match the current filter.
      </div>
      <div v-else class="absolute inset-0 grid gap-1" :style="gridStyle(layout, tiles.length)">
        <SyncTile
          v-for="(lane, index) in tiles"
          :key="lane.camera_id ?? 'unassigned'"
          :style="tileStyle(layout, index, tiles.length)"
          :lane="lane"
          :time="time"
          :playing="playing"
          :rate="rate"
          :focused="layout === 'focus' && focusedId === lane.camera_id"
          @focus="toggleFocus(lane)"
          @toggle="togglePlay"
        />
      </div>

      <div class="pointer-events-none absolute top-3 left-1/2 flex max-w-[90%] -translate-x-1/2 flex-col items-center gap-2">
        <span v-if="time !== null" class="rounded bg-black/60 px-2 py-1 font-mono text-sm text-white tabular-nums">
          {{ clockLabel }}
        </span>
        <span v-if="message" class="rounded bg-black/70 px-3 py-1.5 text-center text-sm text-white shadow">{{ message }}</span>
      </div>
    </div>

    <PlayerBar
      v-model:rate="rate"
      v-model:autoplay="autoplay"
      v-model:autoplay-day="autoplayDay"
      :disabled="!lanes.length"
      :playing="playing"
      :fullscreen="fullscreen.active.value"
      :label="lanes.length ? cameraLabel : null"
      @prev="step(-1)"
      @next="step(1)"
      @toggle="togglePlay"
      @jump="jump"
      @fullscreen="fullscreen.toggle"
    >
      <LayoutMenu v-if="lanes.length > 1" v-model="layout" />
      <DownloadMenu
        v-if="download.cameraIds.length"
        :multi="download"
        :time-zone="timeZone"
        :hour12="hour12"
        :clock="time"
        :anchor="firstClipStart(lanes) ?? dayStart"
        :rate="rate"
      />
      <template #view><slot name="view" /></template>
    </PlayerBar>
  </div>
</template>
