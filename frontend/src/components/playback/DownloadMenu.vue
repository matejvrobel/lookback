<script setup lang="ts">
import { computed, ref } from 'vue'
import { media } from '../../api/client'
import type { PlayableClip, PlaybackRate } from '../../api/types'
import { usePopover } from '../../composables/usePopover'
import { formatClock, formatDuration, isoDateIn, localInputValue } from '../../utils/time'
import AppIcon from '../ui/AppIcon.vue'
import type { MultiDownload } from './download'

const props = defineProps<{
  timeZone: string
  hour12: boolean
  clock: number | null
  /** Moment used for "Whole day" and the custom range when nothing is playing. */
  anchor: number
  rate: PlaybackRate
  clip?: PlayableClip | null
  multi?: MultiDownload | null
}>()

const RATES: PlaybackRate[] = [1, 2, 4, 8]
const CUSTOM_DEFAULT_MINUTES = 15

const root = ref<HTMLElement | null>(null)
const open = usePopover(root)
const custom = ref(false)
const speed = ref<PlaybackRate>(1)
const from = ref('')
const to = ref('')
const error = ref<string | null>(null)

const moment = computed(() => props.clock ?? props.anchor)
const date = computed(() => isoDateIn(moment.value, props.timeZone))
const dayLabel = computed(() =>
  new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', day: 'numeric', month: 'numeric', year: 'numeric' }).format(
    new Date(`${date.value}T00:00:00Z`),
  ),
)
const speedParams = computed(() => (speed.value > 1 ? { speed: speed.value } : {}))
const subject = computed(() =>
  props.multi ? `${props.multi.cameraIds.length} cameras · ${props.multi.layoutLabel}` : (props.clip?.label ?? ''),
)
const reencoded = computed(() => Boolean(props.multi) || speed.value > 1)

function rangeUrl(range: Record<string, string>): string {
  if (props.multi) {
    return media.exportMulti({ camera_id: props.multi.cameraIds, layout: props.multi.layout, ...range, ...speedParams.value })
  }
  const clip = props.clip
  const camera = clip?.cameraId == null ? { unassigned: true } : { camera_id: clip.cameraId }
  return media.export({ ...range, ...camera, ...speedParams.value })
}

const iso = (timestamp: number) => new Date(timestamp * 1000).toISOString()
const clock = (timestamp: number) => formatClock(timestamp, props.timeZone, props.hour12)

const current = computed<{ url: string; title: string; detail: string } | null>(() => {
  if (props.multi) {
    const span = props.multi.span
    if (!span) return null
    const length = (span.end - span.start) / speed.value
    return {
      url: rangeUrl({ start: iso(span.start), end: iso(span.end) }),
      title: 'Current recordings',
      detail: `${clock(span.start)} – ${clock(span.end)} · ${formatDuration(length)}`,
    }
  }
  const clip = props.clip
  if (!clip) return null
  return {
    url: speed.value > 1 ? media.export({ recording_id: clip.id, ...speedParams.value }) : media.download(clip.id),
    title: 'This recording',
    detail:
      speed.value > 1
        ? `${speed.value}× · ${formatDuration((clip.end - clip.start) / speed.value)}`
        : `Original file · ${formatDuration(clip.end - clip.start)}`,
  }
})
const dayUrl = computed(() => rangeUrl({ date: date.value }))

const toLocalInput = (timestamp: number) => localInputValue(timestamp, props.timeZone)

function toggleMenu() {
  open.value = !open.value
  if (open.value) {
    speed.value = props.rate
    custom.value = false
    error.value = null
  }
}

function toggleCustom() {
  custom.value = !custom.value
  error.value = null
  if (!custom.value) return
  const start = Math.floor(moment.value / 60) * 60
  from.value = toLocalInput(start)
  to.value = toLocalInput(start + CUSTOM_DEFAULT_MINUTES * 60)
}

function startDownload(url: string) {
  const link = document.createElement('a')
  link.href = url
  link.download = ''
  document.body.appendChild(link)
  link.click()
  link.remove()
}

function downloadCustom() {
  if (!from.value || !to.value) {
    error.value = 'Enter both the start and the end'
    return
  }
  if (to.value <= from.value) {
    error.value = 'The end must be after the start'
    return
  }
  error.value = null
  startDownload(rangeUrl({ start: from.value, end: to.value }))
  open.value = false
}
</script>

<template>
  <div ref="root" class="relative">
    <button
      class="btn btn-ghost px-2"
      :title="multi ? 'Download Multi-view' : 'Download'"
      aria-haspopup="menu"
      :aria-expanded="open"
      @click="toggleMenu"
    >
      <AppIcon name="download" />
    </button>
    <div
      v-if="open"
      class="absolute right-0 bottom-full z-30 mb-2 w-80 rounded-md bg-panel p-1 text-sm shadow-xl ring-1 ring-line"
      role="menu"
    >
      <div class="flex items-center justify-between gap-2 px-3 pt-2 pb-1.5">
        <span class="text-xs text-muted">Speed</span>
        <div class="inline-flex overflow-hidden rounded border border-line" role="group" aria-label="Download speed">
          <button
            v-for="value in RATES"
            :key="value"
            type="button"
            class="px-2 py-0.5 text-xs tabular-nums"
            :class="speed === value ? 'bg-accent-fill text-white' : 'bg-canvas text-muted hover:text-fg'"
            :aria-pressed="speed === value"
            @click="speed = value"
          >
            {{ value }}×
          </button>
        </div>
      </div>
      <p v-if="reencoded" class="px-3 pb-1.5 text-xs text-muted">
        {{
          multi
            ? 'The cameras are rendered into one video in the current layout, without sound. This takes longer to prepare.'
            : 'Sped-up downloads are re-encoded without sound, so they take longer to prepare.'
        }}
      </p>

      <a
        v-if="current"
        :href="current.url"
        download
        role="menuitem"
        class="flex items-start gap-3 rounded px-3 py-2 hover:bg-hover"
        @click="open = false"
      >
        <AppIcon name="film" class="mt-0.5 text-muted" />
        <span>
          <span class="block font-medium">{{ current.title }}</span>
          <span class="text-xs text-muted">{{ current.detail }}</span>
        </span>
      </a>
      <a :href="dayUrl" download role="menuitem" class="flex items-start gap-3 rounded px-3 py-2 hover:bg-hover" @click="open = false">
        <AppIcon name="calendar" class="mt-0.5 text-muted" />
        <span>
          <span class="block font-medium">Whole day</span>
          <span class="text-xs text-muted">{{ subject }} · {{ dayLabel }}</span>
        </span>
      </a>
      <button
        type="button"
        role="menuitem"
        class="flex w-full items-start gap-3 rounded px-3 py-2 text-left hover:bg-hover"
        :aria-expanded="custom"
        @click="toggleCustom"
      >
        <AppIcon name="clock" class="mt-0.5 text-muted" />
        <span>
          <span class="block font-medium">Custom range…</span>
          <span class="text-xs text-muted">Pick a start and end date and time</span>
        </span>
      </button>
      <form v-if="custom" class="space-y-2 px-3 pt-1 pb-2" @submit.prevent="downloadCustom">
        <label class="block text-xs text-muted">
          From
          <input v-model="from" type="datetime-local" class="input mt-1" required @input="error = null" />
        </label>
        <label class="block text-xs text-muted">
          To
          <input v-model="to" type="datetime-local" class="input mt-1" required @input="error = null" />
        </label>
        <p v-if="error" class="text-xs text-danger">{{ error }}</p>
        <button type="submit" class="btn btn-primary w-full">
          <AppIcon name="download" :size="16" />
          Download range
        </button>
      </form>
      <p class="border-t border-line px-3 pt-2 pb-1.5 text-xs text-muted">
        <template v-if="multi">
          One MP4 with all {{ multi.cameraIds.length }} cameras in the {{ multi.layoutLabel.toLowerCase() }} layout. Times without a
          recording stay black.
        </template>
        <template v-else>Ranges join {{ clip?.label }}'s clips into one MP4. Gaps without recordings are skipped.</template>
      </p>
    </div>
  </div>
</template>
