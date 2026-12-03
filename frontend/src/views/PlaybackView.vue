<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQuery } from 'vue-router'
import { api, buildQuery, errorMessage, sourceParams } from '../api/client'
import type {
  AdjacentRecordings,
  CalendarBounds,
  CalendarDay,
  PlayableClip,
  PlaybackRate,
  PlayRequest,
  SourceFilter,
  TimelineClip,
  TimelineData,
  TimelineLane,
} from '../api/types'
import MultiPlayer from '../components/multiview/MultiPlayer.vue'
import DayTimeline from '../components/playback/DayTimeline.vue'
import MonthCalendar from '../components/playback/MonthCalendar.vue'
import SourceSelector from '../components/playback/SourceSelector.vue'
import VideoPlayer from '../components/playback/VideoPlayer.vue'
import ViewToggle from '../components/playback/ViewToggle.vue'
import AppIcon from '../components/ui/AppIcon.vue'
import PageToolbar from '../components/ui/PageToolbar.vue'
import { useCatalogStore } from '../stores/catalog'
import { useSettingsStore } from '../stores/settings'
import { clipAt, firstClipStart, lastClipStart } from '../utils/clips'
import { formatDateLong, formatDuration, isoDateIn, shiftDate, todayIn } from '../utils/time'

const MULTI_KEY = 'lookback.calendar-multiview'

const route = useRoute()
const router = useRouter()
const settingsStore = useSettingsStore()
const catalog = useCatalogStore()

const ready = ref(false)
const loadError = ref<string | null>(null)
const source = ref<SourceFilter>({ kind: 'all' })
const selectedDate = ref('')
const viewYear = ref(2000)
const viewMonth = ref(1)
const timeline = ref<TimelineData | null>(null)
const timelineLoading = ref(false)
const timelineError = ref<string | null>(null)
const calendarDays = ref<CalendarDay[]>([])
const calendarLoading = ref(false)
const request = ref<PlayRequest | null>(null)
const currentClip = ref<PlayableClip | null>(null)
const playhead = ref<number | null>(null)
const autoplay = ref(true)
const autoplayDay = ref(false)
const rate = ref<PlaybackRate>(1)
const multi = ref(readMulti())
const multiTime = ref<number | null>(null)
const playerRef = ref<InstanceType<typeof VideoPlayer> | null>(null)
const multiRef = ref<InstanceType<typeof MultiPlayer> | null>(null)
let timelineToken = 0
let calendarToken = 0
let startDayWhenLoaded = false
let sourceChanged = false
let multiStartWhenLoaded: 'first' | 'last' | null = null

const ui = computed(() => settingsStore.settings?.ui)
const timeZone = computed(() => timeline.value?.timezone ?? settingsStore.settings?.general.timezone ?? 'UTC')
const hour12 = computed(() => ui.value?.time_format === '12h')
const today = computed(() => todayIn(timeZone.value))
const sourceKey = computed(() => JSON.stringify(source.value))
const daySummary = computed(() => {
  const lanes = timeline.value?.lanes ?? []
  const unique = new Map(lanes.flatMap((lane) => lane.clips.map((clip) => [clip.id, clip.end - clip.start] as const)))
  const seconds = [...unique.values()].reduce((total, duration) => total + duration, 0)
  return { clips: unique.size, seconds, cameras: lanes.filter((lane) => lane.clips.length).length }
})
const multiLanes = computed(() => timeline.value?.lanes.filter((lane) => lane.camera_id !== null) ?? [])

function readMulti(): boolean {
  try {
    return localStorage.getItem(MULTI_KEY) === '1'
  } catch {
    return false
  }
}

function saveMulti(value: boolean) {
  try {
    localStorage.setItem(MULTI_KEY, value ? '1' : '0')
  } catch {
    return
  }
}

async function setMulti(value: boolean) {
  if (value === multi.value) return
  if (value) {
    const resumeAt = currentClip.value ? playhead.value : null
    multi.value = true
    saveMulti(true)
    currentClip.value = null
    await nextTick()
    multiRef.value?.start(resumeAt, resumeAt !== null)
    return
  }
  const found = multiRef.value?.clipAtTime() ?? null
  multi.value = false
  saveMulti(false)
  multiTime.value = null
  await nextTick()
  if (found) startPlayback(toPlayable(found.lane, found.clip), found.offset)
}

async function togglePlayOnDay() {
  const current = settingsStore.settings?.ui
  if (!current) return
  await settingsStore.saveSection('ui', { ...current, play_on_day_select: !current.play_on_day_select }).catch(() => undefined)
}

function stopIfCameraHidden() {
  const clip = currentClip.value
  if (multi.value || !clip || !timeline.value) return
  if (timeline.value.lanes.some((lane) => lane.camera_id === clip.cameraId)) return
  playerRef.value?.stop()
  currentClip.value = null
  playhead.value = null
}

function onTimelineSeek(payload: { lane: TimelineLane; ts: number }) {
  if (multi.value) multiRef.value?.seek(payload.ts)
  else onSeek(payload)
}

function parseSource(query: LocationQuery): SourceFilter {
  const camera = Number(query.camera)
  if (Number.isInteger(camera) && camera > 0) return { kind: 'camera', id: camera }
  const group = Number(query.group)
  if (Number.isInteger(group) && group > 0) return { kind: 'group', id: group }
  return { kind: 'all' }
}

function selectDate(date: string) {
  selectedDate.value = date
  const [year, month] = date.split('-').map(Number)
  viewYear.value = year
  viewMonth.value = month
}

function pickDate(date: string) {
  if (!ui.value?.play_on_day_select) {
    selectDate(date)
    return
  }
  if (date === selectedDate.value && timeline.value?.date === date) {
    startDay(timeline.value)
    return
  }
  startDayWhenLoaded = true
  selectDate(date)
}

function startDay(data: TimelineData) {
  if (multi.value) {
    multiRef.value?.start(firstClipStart(multiLanes.value), true)
    return
  }
  const lane = data.lanes.find((candidate) => candidate.clips.length)
  if (!lane) return
  const first = lane.clips[0]
  startPlayback(toPlayable(lane, first), Math.max(0, data.day_start - first.start))
}

async function loadTimeline() {
  const token = ++timelineToken
  timelineLoading.value = true
  timelineError.value = null
  try {
    const data = await api<TimelineData>(`/timeline${buildQuery({ date: selectedDate.value, ...sourceParams(source.value) })}`)
    if (token === timelineToken) {
      timeline.value = data
      if (sourceChanged) {
        sourceChanged = false
        stopIfCameraHidden()
      }
      if (multiStartWhenLoaded && multi.value) {
        const edge = multiStartWhenLoaded
        multiStartWhenLoaded = null
        startDayWhenLoaded = false
        await nextTick()
        const lanes = multiLanes.value
        multiRef.value?.start(edge === 'first' ? firstClipStart(lanes) : lastClipStart(lanes), true)
      } else if (startDayWhenLoaded) {
        startDayWhenLoaded = false
        await nextTick()
        startDay(data)
      }
    }
  } catch (error) {
    if (token === timelineToken) timelineError.value = errorMessage(error)
  } finally {
    if (token === timelineToken) timelineLoading.value = false
  }
}

async function loadCalendar() {
  const token = ++calendarToken
  calendarLoading.value = true
  try {
    const days = await api<CalendarDay[]>(
      `/calendar${buildQuery({ year: viewYear.value, month: viewMonth.value, ...sourceParams(source.value) })}`,
    )
    if (token === calendarToken) calendarDays.value = days
  } catch {
    if (token === calendarToken) calendarDays.value = []
  } finally {
    if (token === calendarToken) calendarLoading.value = false
  }
}

function toPlayable(lane: TimelineLane, clip: TimelineClip): PlayableClip {
  return { id: clip.id, start: clip.start, end: clip.end, cameraId: lane.camera_id, label: lane.name }
}

function startPlayback(clip: PlayableClip, offset: number) {
  currentClip.value = clip
  request.value = { clip, offset, token: (request.value?.token ?? 0) + 1 }
}

function onSeek({ lane, ts }: { lane: TimelineLane; ts: number }) {
  const containing = lane.clips.find((clip) => clip.start <= ts && ts < clip.end)
  const target = containing ?? lane.clips.find((clip) => clip.start > ts)
  if (target) startPlayback(toPlayable(lane, target), containing ? ts - target.start : 0)
}

async function findNeighbour(clip: PlayableClip, direction: 1 | -1): Promise<PlayableClip | null> {
  const lane = timeline.value?.lanes.find((candidate) => candidate.camera_id === clip.cameraId)
  const index = lane ? lane.clips.findIndex((candidate) => candidate.id === clip.id) : -1
  if (lane && index >= 0 && lane.clips[index + direction]) return toPlayable(lane, lane.clips[index + direction])

  const query = clip.cameraId === null ? '' : buildQuery({ camera_id: clip.cameraId })
  const adjacent = await api<AdjacentRecordings>(`/recordings/${clip.id}/adjacent${query}`)
  const recording = direction > 0 ? adjacent.next : adjacent.previous
  if (!recording) return null
  return {
    id: recording.id,
    start: recording.start_ts,
    end: recording.end_ts,
    cameraId: clip.cameraId,
    label: clip.label,
  }
}

async function neighbour(clip: PlayableClip, direction: 1 | -1, automatic: boolean): Promise<PlayableClip | null> {
  const visible = timeline.value?.lanes.some((lane) => lane.camera_id === clip.cameraId) ?? true
  if (automatic && !visible) return null
  const found = await findNeighbour(clip, direction)
  const changesDay = found !== null && isoDateIn(found.start, timeZone.value) !== isoDateIn(clip.start, timeZone.value)
  return automatic && changesDay && !autoplayDay.value ? null : found
}

const resolveNext = (clip: PlayableClip, automatic: boolean) => neighbour(clip, 1, automatic)
const resolvePrevious = (clip: PlayableClip, automatic: boolean) => neighbour(clip, -1, automatic)

function onClipChange(clip: PlayableClip) {
  currentClip.value = clip
  const day = timeline.value
  if (day && (clip.start >= day.day_end || clip.end <= day.day_start)) selectDate(isoDateIn(clip.start, timeZone.value))
}

async function onMultiChangeDay(direction: 1 | -1) {
  const cameraIds = multiLanes.value.map((lane) => lane.camera_id).filter((id): id is number => id !== null)
  if (!cameraIds.length || !selectedDate.value) return
  const range =
    direction > 0
      ? { start: shiftDate(selectedDate.value, 1), end: shiftDate(selectedDate.value, 366) }
      : { start: shiftDate(selectedDate.value, -366), end: shiftDate(selectedDate.value, -1) }
  try {
    const days = await api<string[]>(`/calendar/days${buildQuery({ ...range, camera_ids: cameraIds })}`)
    const target = direction > 0 ? days[0] : days[days.length - 1]
    if (!target) {
      multiRef.value?.notify(direction > 0 ? 'No later recordings.' : 'No earlier recordings.')
      return
    }
    multiStartWhenLoaded = direction > 0 ? 'first' : 'last'
    selectDate(target)
  } catch (error) {
    multiRef.value?.notify(errorMessage(error))
  }
}

function onNavigateMonth(year: number, month: number) {
  viewYear.value = year
  viewMonth.value = month
}

watch(sourceKey, () => {
  sourceChanged = true
})

watch([selectedDate, sourceKey], () => {
  if (!selectedDate.value) return
  loadTimeline()
  const query: Record<string, string> = { date: selectedDate.value }
  if (source.value.kind !== 'all') query[source.value.kind] = String(source.value.id)
  router.replace({ query })
})

watch([viewYear, viewMonth, sourceKey], () => {
  if (ready.value) loadCalendar()
})

onMounted(async () => {
  try {
    const settings = await settingsStore.load()
    await catalog.load()
    autoplay.value = settings.ui.autoplay_next
    autoplayDay.value = settings.ui.autoplay_next_day
    rate.value = settings.ui.default_playback_rate
    source.value = parseSource(route.query)

    const queryDate = typeof route.query.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(route.query.date) ? route.query.date : null
    let date = queryDate ?? todayIn(settings.general.timezone)
    if (!queryDate) {
      const bounds = await api<CalendarBounds>(`/calendar/bounds${buildQuery(sourceParams(source.value))}`).catch(() => null)
      if (bounds?.last_day && bounds.last_day < date) date = bounds.last_day
    }
    ready.value = true
    selectDate(date)
  } catch (error) {
    loadError.value = errorMessage(error)
  }
})
</script>

<template>
  <div class="flex min-h-full flex-col xl:h-full">
    <PageToolbar>
      <SourceSelector v-model="source" />
      <div class="flex items-center gap-1">
        <button class="btn btn-ghost px-2" title="Previous day" :disabled="!ready" @click="pickDate(shiftDate(selectedDate, -1))">
          <AppIcon name="chevron-left" />
        </button>
        <span class="min-w-0 px-1 text-sm font-medium whitespace-nowrap">
          {{ selectedDate ? formatDateLong(selectedDate) : '…' }}
        </span>
        <button class="btn btn-ghost px-2" title="Next day" :disabled="!ready" @click="pickDate(shiftDate(selectedDate, 1))">
          <AppIcon name="chevron-right" />
        </button>
        <button class="btn btn-ghost text-sm" :disabled="!ready || selectedDate === today" @click="pickDate(today)">
          Today
        </button>
      </div>
      <button
        class="btn px-2.5"
        :class="ui?.play_on_day_select ? 'bg-accent-fill text-white hover:bg-accent-fill-hover' : 'btn-ghost'"
        :aria-pressed="!!ui?.play_on_day_select"
        :title="ui?.play_on_day_select ? 'Play the day when you pick it: on' : 'Play the day when you pick it: off'"
        :disabled="!ui"
        @click="togglePlayOnDay"
      >
        <AppIcon name="calendar-play" />
      </button>
      <template #right>
        <span v-if="timeline" class="text-sm text-muted">
          {{ daySummary.clips }} clips · {{ daySummary.cameras }} camera(s) · {{ formatDuration(daySummary.seconds) }}
        </span>
      </template>
    </PageToolbar>

    <div v-if="loadError" class="m-6 card text-danger">{{ loadError }}</div>

    <div
      v-else
      class="grid grid-cols-1 gap-4 p-4 sm:p-6 xl:min-h-0 xl:flex-1 xl:grid-cols-[20rem_minmax(0,1fr)] xl:grid-rows-[minmax(0,1fr)]"
    >
      <div class="grid content-start gap-4 md:grid-cols-[20rem_minmax(0,1fr)] xl:grid-cols-1 xl:overflow-y-auto">
        <MonthCalendar
          :year="viewYear"
          :month="viewMonth"
          :selected="selectedDate"
          :today="today"
          :days="calendarDays"
          :first-day-of-week="ui?.first_day_of_week ?? 1"
          :loading="calendarLoading"
          @select="pickDate"
          @navigate="onNavigateMonth"
        />
        <div v-if="multi && multiLanes.length" class="card p-4 text-sm">
          <p class="mb-2 text-xs text-muted uppercase">Multi-view</p>
          <ul class="space-y-1">
            <li
              v-for="lane in multiLanes"
              :key="lane.camera_id ?? 'unassigned'"
              class="flex items-center gap-2"
              :class="multiTime !== null && clipAt(lane.clips, multiTime) ? '' : 'text-muted'"
            >
              <span class="h-2 w-2 shrink-0 rounded-full" :style="{ background: lane.color }" />
              <span class="truncate">{{ lane.name }}</span>
            </li>
          </ul>
        </div>
        <div v-else-if="currentClip && !multi" class="card p-4 text-sm">
          <p class="mb-1 text-xs text-muted uppercase">Now playing</p>
          <p class="font-medium">{{ currentClip.label }}</p>
          <p class="text-muted">Clip #{{ currentClip.id }} · {{ formatDuration(currentClip.end - currentClip.start) }}</p>
        </div>
      </div>

      <div class="@container flex min-w-0 flex-col gap-4 xl:min-h-0">
        <template v-if="multi">
          <MultiPlayer
            v-if="timeline"
            ref="multiRef"
            v-model:rate="rate"
            v-model:autoplay="autoplay"
            v-model:autoplay-day="autoplayDay"
            class="xl:min-h-64"
            :lanes="multiLanes"
            :day-start="timeline.day_start"
            :day-end="timeline.day_end"
            :time-zone="timeZone"
            :hour12="hour12"
            @time="multiTime = $event"
            @change-day="onMultiChangeDay"
          >
            <template #view><ViewToggle :model-value="true" @update:model-value="setMulti" /></template>
          </MultiPlayer>
          <div v-else class="card p-0 xl:min-h-64">
            <div class="aspect-video w-full animate-pulse rounded-md bg-black xl:aspect-auto xl:h-[56.25cqw]" />
          </div>
        </template>
        <VideoPlayer
          v-else
          ref="playerRef"
          v-model:autoplay="autoplay"
          v-model:autoplay-day="autoplayDay"
          v-model:rate="rate"
          class="xl:min-h-64"
          :request="request"
          :time-zone="timeZone"
          :hour12="hour12"
          :resolve-next="resolveNext"
          :resolve-previous="resolvePrevious"
          @clip-change="onClipChange"
          @time="playhead = $event"
        >
          <template #view><ViewToggle :model-value="false" @update:model-value="setMulti" /></template>
        </VideoPlayer>

        <div class="shrink-0">
          <div v-if="timelineError" class="card text-sm text-danger">{{ timelineError }}</div>
          <div v-else-if="!timeline" class="card animate-pulse text-sm text-muted">Loading timeline…</div>
          <div v-else :class="{ 'opacity-60 transition-opacity': timelineLoading }">
            <DayTimeline
              :data="timeline"
              :current-clip-id="multi ? null : (currentClip?.id ?? null)"
              :playhead="multi ? multiTime : playhead"
              :hour12="hour12"
              :show-thumbnails="ui?.timeline_show_thumbnails ?? true"
              @seek="onTimelineSeek"
            />
            <p v-if="!daySummary.clips" class="mt-3 text-center text-sm text-muted">
              No recordings on this day for the selected cameras.
            </p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
