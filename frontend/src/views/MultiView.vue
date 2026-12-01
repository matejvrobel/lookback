<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch, type CSSProperties } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, buildQuery, errorMessage } from '../api/client'
import type { PlaybackRate, TimelineData, TimelineLane } from '../api/types'
import SyncTile from '../components/multiview/SyncTile.vue'
import DayTimeline from '../components/playback/DayTimeline.vue'
import AppIcon from '../components/ui/AppIcon.vue'
import PageToolbar from '../components/ui/PageToolbar.vue'
import { useCatalogStore } from '../stores/catalog'
import { useSettingsStore } from '../stores/settings'
import { anyClipAt, firstClipStart, nextClipStart } from '../utils/clips'
import { formatClock, formatDateLong, shiftDate, todayIn } from '../utils/time'

type Layout = 'auto' | 'row' | 'column' | 'focus'

const STORAGE_KEY = 'lookback.multiview'
const TICK_MS = 200
const RATES: PlaybackRate[] = [1, 2, 4, 8]
const LAYOUTS: { value: Layout; label: string }[] = [
  { value: 'auto', label: 'Grid' },
  { value: 'row', label: 'Side by side' },
  { value: 'column', label: 'Stacked' },
  { value: 'focus', label: 'One large' },
]

const route = useRoute()
const router = useRouter()
const settingsStore = useSettingsStore()
const catalog = useCatalogStore()

const date = ref('')
const cameraIds = ref<number[]>([])
const layout = ref<Layout>('auto')
const focusedId = ref<number | null>(null)
const timeline = ref<TimelineData | null>(null)
const error = ref<string | null>(null)
const time = ref<number | null>(null)
const playing = ref(false)
const rate = ref<PlaybackRate>(1)
const pickerOpen = ref(false)
const picker = ref<HTMLElement | null>(null)
const wideQuery = window.matchMedia('(min-width: 1024px)')
const wide = ref(wideQuery.matches)
let timer: number | undefined
let lastTick = 0
let loadToken = 0

const timeZone = computed(() => timeline.value?.timezone ?? settingsStore.settings?.general.timezone ?? 'UTC')
const hour12 = computed(() => settingsStore.settings?.ui.time_format === '12h')
const lanes = computed<TimelineLane[]>(() => timeline.value?.lanes.filter((lane) => lane.camera_id !== null) ?? [])
const tiles = computed(() => {
  if (layout.value !== 'focus' || focusedId.value === null) return lanes.value
  const focused = lanes.value.find((lane) => lane.camera_id === focusedId.value)
  return focused ? [focused, ...lanes.value.filter((lane) => lane !== focused)] : lanes.value
})
const clockLabel = computed(() => (time.value === null ? '--:--:--' : formatClock(time.value, timeZone.value, hour12.value, true)))
const timelineData = computed(() => (timeline.value ? { ...timeline.value, lanes: lanes.value } : null))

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
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ cameraIds: cameraIds.value, layout: layout.value, focusedId: focusedId.value }))
  } catch {
    return
  }
}

function restore() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null')
    if (Array.isArray(saved?.cameraIds)) cameraIds.value = saved.cameraIds.filter((id: number) => catalog.cameraById.has(id))
    if (LAYOUTS.some((option) => option.value === saved?.layout)) layout.value = saved.layout
    if (typeof saved?.focusedId === 'number') focusedId.value = saved.focusedId
  } catch {
    return
  }
  if (!cameraIds.value.length) cameraIds.value = catalog.cameras.filter((camera) => camera.enabled).map((camera) => camera.id)
}

function toggleCamera(id: number) {
  cameraIds.value = cameraIds.value.includes(id) ? cameraIds.value.filter((value) => value !== id) : [...cameraIds.value, id]
}

function selectGroup(ids: number[]) {
  cameraIds.value = [...ids]
}

function toggleFocus(lane: TimelineLane) {
  if (layout.value === 'focus' && focusedId.value === lane.camera_id) {
    layout.value = 'auto'
    return
  }
  focusedId.value = lane.camera_id
  layout.value = 'focus'
}

async function loadTimeline(keepTime: boolean) {
  const token = ++loadToken
  error.value = null
  if (!cameraIds.value.length) {
    timeline.value = null
    time.value = null
    return
  }
  try {
    const data = await api<TimelineData>(`/timeline${buildQuery({ date: date.value, camera_ids: cameraIds.value })}`)
    if (token !== loadToken) return
    timeline.value = data
    const inDay = time.value !== null && time.value >= data.day_start && time.value < data.day_end
    if (!keepTime || !inDay) time.value = firstClipStart(lanes.value) ?? data.day_start
  } catch (exc) {
    if (token === loadToken) error.value = errorMessage(exc)
  }
}

function tick() {
  const now = performance.now()
  const elapsed = (now - lastTick) / 1000
  lastTick = now
  const data = timeline.value
  if (time.value === null || !data) return
  let next = time.value + elapsed * rate.value
  if (!anyClipAt(lanes.value, next)) {
    const upcoming = nextClipStart(lanes.value, next)
    if (upcoming === null) {
      playing.value = false
      return
    }
    next = upcoming
  }
  if (next >= data.day_end) {
    playing.value = false
    next = data.day_end - 0.001
  }
  time.value = next
}

function togglePlay() {
  if (time.value === null) return
  playing.value = !playing.value
}

function jump(seconds: number) {
  const data = timeline.value
  if (time.value === null || !data) return
  time.value = Math.min(Math.max(time.value + seconds, data.day_start), data.day_end - 0.001)
}

function onSeek({ ts }: { lane: TimelineLane; ts: number }) {
  time.value = ts
}

function onPickerPointer(event: PointerEvent) {
  if (pickerOpen.value && picker.value && !picker.value.contains(event.target as Node)) pickerOpen.value = false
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

watch(date, (value) => {
  if (!value) return
  router.replace({ query: { ...route.query, date: value } })
  playing.value = false
  loadTimeline(false)
})

watch(cameraIds, () => {
  persist()
  if (date.value) loadTimeline(true)
})
watch([layout, focusedId], persist)

onMounted(async () => {
  document.addEventListener('pointerdown', onPickerPointer)
  wideQuery.addEventListener('change', onWideChange)
  try {
    const settings = await settingsStore.load()
    await catalog.load()
    rate.value = settings.ui.default_playback_rate
    restore()
    const queryDate = typeof route.query.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(route.query.date) ? route.query.date : null
    date.value = queryDate ?? todayIn(settings.general.timezone)
  } catch (exc) {
    error.value = errorMessage(exc)
  }
})

onBeforeUnmount(() => {
  window.clearInterval(timer)
  document.removeEventListener('pointerdown', onPickerPointer)
  wideQuery.removeEventListener('change', onWideChange)
})
</script>

<template>
  <div class="flex min-h-full flex-col lg:h-full">
    <PageToolbar>
      <div ref="picker" class="relative">
        <button class="btn btn-default" :aria-expanded="pickerOpen" @click="pickerOpen = !pickerOpen">
          <AppIcon name="camera" :size="16" />
          {{ cameraIds.length }} camera(s)
          <AppIcon name="chevron-down" :size="14" />
        </button>
        <div v-if="pickerOpen" class="absolute top-full left-0 z-30 mt-1 w-64 rounded-md bg-panel p-1 text-sm shadow-xl ring-1 ring-line">
          <div class="flex flex-wrap gap-1 border-b border-line px-2 pt-1 pb-2">
            <button class="badge cursor-pointer bg-raised hover:text-accent" @click="selectGroup(catalog.cameras.map((camera) => camera.id))">
              All
            </button>
            <button
              v-for="group in catalog.groups"
              :key="group.id"
              class="badge cursor-pointer bg-raised hover:text-accent"
              @click="selectGroup(group.camera_ids)"
            >
              {{ group.name }}
            </button>
            <button class="badge cursor-pointer bg-raised hover:text-accent" @click="selectGroup([])">None</button>
          </div>
          <label
            v-for="camera in catalog.cameras"
            :key="camera.id"
            class="flex cursor-pointer items-center gap-3 rounded px-2 py-1.5 hover:bg-hover"
          >
            <input type="checkbox" :checked="cameraIds.includes(camera.id)" class="accent-(--rv-accent)" @change="toggleCamera(camera.id)" />
            <span class="h-2.5 w-2.5 rounded-full" :style="{ background: camera.color }" />
            {{ camera.name }}
          </label>
        </div>
      </div>
      <div class="flex items-center gap-1">
        <button class="btn btn-ghost px-2" title="Previous day" @click="date = shiftDate(date, -1)">
          <AppIcon name="chevron-left" />
        </button>
        <input v-model="date" type="date" class="input w-40" aria-label="Day" />
        <button class="btn btn-ghost px-2" title="Next day" @click="date = shiftDate(date, 1)">
          <AppIcon name="chevron-right" />
        </button>
      </div>
      <template #right>
        <div class="hidden overflow-hidden rounded border border-line lg:inline-flex" role="group" aria-label="Layout">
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
      </template>
    </PageToolbar>

    <div v-if="error" class="m-6 card text-sm text-danger">{{ error }}</div>
    <div v-else-if="!cameraIds.length" class="m-6 card text-center text-sm text-muted">
      Pick one or more cameras above to watch them side by side.
    </div>

    <div v-else class="flex min-h-0 flex-1 flex-col gap-3 p-3 sm:p-4">
      <div
        class="grid min-h-0 gap-2 lg:flex-1"
        :class="wide ? '' : 'grid-cols-1 sm:grid-cols-2'"
        :style="gridStyle"
      >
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
          <button class="btn btn-ghost px-2" :title="playing ? 'Pause' : 'Play'" :disabled="time === null" @click="togglePlay">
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
        <span class="ml-auto text-xs text-muted">{{ date ? formatDateLong(date) : '' }} · gaps without recordings are skipped</span>
      </div>

      <div class="shrink-0">
        <DayTimeline
          v-if="timelineData"
          :data="timelineData"
          :current-clip-id="null"
          :playhead="time"
          :hour12="hour12"
          :show-thumbnails="settingsStore.settings?.ui.timeline_show_thumbnails ?? true"
          @seek="onSeek"
        />
      </div>
    </div>
  </div>
</template>
