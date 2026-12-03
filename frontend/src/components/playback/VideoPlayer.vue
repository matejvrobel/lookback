<script setup lang="ts">
import type Hls from 'hls.js'
import { computed, onBeforeUnmount, onMounted, ref, watch, type ComponentPublicInstance } from 'vue'
import { api, errorMessage } from '../../api/client'
import type { PlayableClip, PlaybackInfo, PlaybackRate, PlayRequest } from '../../api/types'
import { useFullscreen } from '../../composables/useFullscreen'
import { formatClock, formatDuration } from '../../utils/time'
import AppIcon from '../ui/AppIcon.vue'
import DownloadMenu from './DownloadMenu.vue'
import PlayerBar from './PlayerBar.vue'

const props = defineProps<{
  request: PlayRequest | null
  timeZone: string
  hour12: boolean
  resolveNext: (clip: PlayableClip, automatic: boolean) => Promise<PlayableClip | null>
  resolvePrevious: (clip: PlayableClip, automatic: boolean) => Promise<PlayableClip | null>
}>()
const emit = defineEmits<{ 'clip-change': [clip: PlayableClip]; time: [timestamp: number] }>()
const autoplay = defineModel<boolean>('autoplay', { required: true })
const autoplayDay = defineModel<boolean>('autoplayDay', { required: true })
const rate = defineModel<PlaybackRate>('rate', { required: true })

const PRELOAD_WALL_SECONDS = 20
const GAP_NOTICE_SECONDS = 5
const METADATA_TIMEOUT_MS = 60000
const DOUBLE_CLICK_MS = 250
const SEEK_BAR_MS = 1800

interface Slot {
  clip: PlayableClip | null
  hls: Hls | null
  method: PlaybackInfo['method'] | null
  ready: boolean
}

const videoEls: (HTMLVideoElement | null)[] = [null, null]
const slots: Slot[] = [
  { clip: null, hls: null, method: null, ready: false },
  { clip: null, hls: null, method: null, ready: false },
]
const active = ref(0)
const current = ref<PlayableClip | null>(null)
const method = ref<PlaybackInfo['method'] | null>(null)
const status = ref<'idle' | 'loading' | 'playing' | 'paused' | 'ended' | 'error'>('idle')
const message = ref<string | null>(null)
const clock = ref<number | null>(null)
const flash = ref<'play' | 'pause' | null>(null)
let flashTimer: number | undefined
const seekBar = ref(false)
let seekBarTimer: number | undefined
let clickTimer: number | undefined
let loadToken = 0
let preloadFor: number | null = null
let nextClip: PlayableClip | null = null
const card = ref<HTMLElement | null>(null)
const fullscreen = useFullscreen(card)

const progress = computed(() => {
  const clip = current.value
  if (!clip || clock.value === null) return 0
  return Math.min(1, Math.max(0, (clock.value - clip.start) / Math.max(1, clip.end - clip.start)))
})
const clockLabel = computed(() => (clock.value === null ? '--:--:--' : formatClock(clock.value, props.timeZone, props.hour12, true)))

function setVideo(index: number, element: Element | ComponentPublicInstance | null) {
  videoEls[index] = element as HTMLVideoElement | null
}

function videoEl(index: number): HTMLVideoElement {
  const element = videoEls[index]
  if (!element) throw new Error('Video element is not mounted')
  return element
}

function applyRate(video: HTMLVideoElement) {
  video.defaultPlaybackRate = rate.value
  video.playbackRate = rate.value
}

function release(index: number) {
  const slot = slots[index]
  slot.hls?.destroy()
  Object.assign(slot, { clip: null, hls: null, method: null, ready: false })
  const video = videoEls[index]
  if (video) {
    video.pause()
    video.removeAttribute('src')
    video.load()
  }
}

function waitForMetadata(video: HTMLVideoElement): Promise<void> {
  if (video.readyState >= HTMLMediaElement.HAVE_METADATA) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => finish(new Error('Timed out while loading the recording')), METADATA_TIMEOUT_MS)
    const onLoaded = () => finish()
    const onError = () => finish(new Error('The browser could not load this recording'))
    function finish(error?: Error) {
      window.clearTimeout(timer)
      video.removeEventListener('loadedmetadata', onLoaded)
      video.removeEventListener('error', onError)
      if (error) reject(error)
      else resolve()
    }
    video.addEventListener('loadedmetadata', onLoaded)
    video.addEventListener('error', onError)
  })
}

async function attach(index: number, clip: PlayableClip): Promise<boolean> {
  release(index)
  const slot = slots[index]
  const video = videoEl(index)
  slot.clip = clip

  const info = await api<PlaybackInfo>(`/recordings/${clip.id}/playback`)
  if (slot.clip !== clip) return false
  slot.method = info.method

  let fatal: Promise<never> | null = null
  const HlsPlayer = info.method === 'hls' ? (await import('hls.js')).default : null
  if (slot.clip !== clip) return false
  if (HlsPlayer && !HlsPlayer.isSupported() && !video.canPlayType('application/vnd.apple.mpegurl')) {
    throw new Error('HLS playback is not supported by this browser')
  }
  if (HlsPlayer?.isSupported()) {
    const hls = new HlsPlayer({ startPosition: 0, maxBufferLength: 30 })
    slot.hls = hls
    fatal = new Promise<never>((_, reject) => {
      hls.on(HlsPlayer.Events.ERROR, (_event, data) => {
        if (data.fatal) reject(new Error(`HLS error: ${data.details}`))
      })
    })
    fatal.catch(() => undefined)
    hls.loadSource(info.url)
    hls.attachMedia(video)
  } else {
    video.src = info.url
  }
  applyRate(video)

  await (fatal ? Promise.race([waitForMetadata(video), fatal]) : waitForMetadata(video))
  if (slot.clip !== clip) return false
  slot.ready = true
  return true
}

function swap() {
  const previous = active.value
  const outgoing = videoEl(previous)
  const incoming = videoEl(1 - previous)
  incoming.muted = outgoing.muted
  incoming.volume = outgoing.volume
  active.value = 1 - previous
  release(previous)
}

async function play(clip: PlayableClip, offset = 0, announce = false) {
  const token = ++loadToken
  message.value = null
  preloadFor = null
  nextClip = null
  const standby = 1 - active.value

  try {
    const activeSlot = slots[active.value]
    if (activeSlot.clip?.id === clip.id && activeSlot.ready) {
      release(standby)
    } else if (slots[standby].clip?.id === clip.id && slots[standby].ready) {
      swap()
    } else {
      status.value = 'loading'
      release(standby)
      if (!(await attach(active.value, clip)) || token !== loadToken) return
    }

    const video = videoEl(active.value)
    current.value = clip
    method.value = slots[active.value].method
    clock.value = clip.start + offset
    if (offset > 0) video.currentTime = Number.isFinite(video.duration) ? Math.min(offset, video.duration - 0.25) : offset
    applyRate(video)
    if (announce) emit('clip-change', clip)
    await video.play()
  } catch (error) {
    if (token !== loadToken) return
    if (error instanceof DOMException && error.name === 'NotAllowedError') {
      status.value = 'paused'
      message.value = 'Autoplay was blocked by the browser, press play to start.'
      return
    }
    status.value = 'error'
    message.value = errorMessage(error)
  }
}

async function preloadNext(clip: PlayableClip) {
  const token = loadToken
  try {
    const next = await props.resolveNext(clip, true)
    if (!next || token !== loadToken) return
    nextClip = next
    const standby = 1 - active.value
    if (await attach(standby, next)) videoEl(standby).currentTime = 0
  } catch {
    if (token === loadToken) release(1 - active.value)
  }
}

function onTimeUpdate(index: number) {
  if (index !== active.value || !current.value) return
  const video = videoEl(index)
  clock.value = current.value.start + video.currentTime
  emit('time', clock.value)

  if (!autoplay.value || preloadFor === current.value.id) return
  const remaining = (video.duration - video.currentTime) / (video.playbackRate || 1)
  if (Number.isFinite(remaining) && remaining < PRELOAD_WALL_SECONDS) {
    preloadFor = current.value.id
    preloadNext(current.value)
  }
}

async function onEnded(index: number) {
  if (index !== active.value || !current.value) return
  status.value = 'ended'
  if (!autoplay.value) return

  const finished = current.value
  const next = nextClip ?? (await props.resolveNext(finished, true).catch(() => null))
  if (!next) {
    message.value = autoplayDay.value
      ? 'End of recordings for this camera.'
      : "End of this day's recordings. Turn on the next-day toggle to keep going."
    return
  }
  const gap = next.start - finished.end
  await play(next, 0, true)
  if (gap > GAP_NOTICE_SECONDS) message.value = `Skipped ${formatDuration(gap)} without recordings.`
}

function onPlayState(index: number, state: 'playing' | 'paused') {
  if (index === active.value && current.value) status.value = state
}

function onVideoError(index: number) {
  if (index !== active.value || !current.value || status.value === 'loading') return
  status.value = 'error'
  message.value = 'Playback failed. Check the FFmpeg settings or try transcoding.'
}

async function step(direction: 1 | -1) {
  if (!current.value) return
  const resolver = direction > 0 ? props.resolveNext : props.resolvePrevious
  const target = await resolver(current.value, false).catch(() => null)
  if (target) await play(target, 0, true)
  else message.value = direction > 0 ? 'No later recording.' : 'No earlier recording.'
}

function togglePlay() {
  if (!current.value) return
  const video = videoEl(active.value)
  if (video.paused) video.play().catch((error) => (message.value = errorMessage(error)))
  else video.pause()
  flash.value = video.paused ? 'pause' : 'play'
  window.clearTimeout(flashTimer)
  flashTimer = window.setTimeout(() => (flash.value = null), 600)
}

function onSurfaceClick() {
  window.clearTimeout(clickTimer)
  clickTimer = window.setTimeout(togglePlay, DOUBLE_CLICK_MS)
}

function onSurfaceDoubleClick() {
  window.clearTimeout(clickTimer)
  fullscreen.toggle()
}

function showSeekBar() {
  seekBar.value = true
  window.clearTimeout(seekBarTimer)
  seekBarTimer = window.setTimeout(() => (seekBar.value = false), SEEK_BAR_MS)
}

/**
 * Seeks by a number of seconds. Past either end of the recording it continues into the neighbouring one
 * only with auto-play on (skipping gaps, as auto-play does), and into other days only with the next-day toggle.
 */
async function jump(seconds: number) {
  const clip = current.value
  if (!clip) return
  showSeekBar()
  const video = videoEl(active.value)
  const length = Number.isFinite(video.duration) ? video.duration : clip.end - clip.start
  const target = video.currentTime + seconds
  if (target >= 0 && target < length - 0.25) {
    video.currentTime = target
    return
  }
  const clamp = (text: string) => {
    video.currentTime = Math.min(Math.max(0, target), length - 0.25)
    message.value = text
  }
  if (!autoplay.value) {
    clamp(
      seconds > 0
        ? 'End of this recording. Turn on auto-play to seek into the next one.'
        : 'Start of this recording. Turn on auto-play to seek into the previous one.',
    )
    return
  }
  const resolver = seconds > 0 ? props.resolveNext : props.resolvePrevious
  const neighbour = await resolver(clip, true).catch(() => null)
  if (current.value !== clip) return
  if (!neighbour) {
    const edge = seconds > 0 ? 'No later recording' : 'No earlier recording'
    clamp(autoplayDay.value ? `${edge}.` : `${edge} today. Turn on the next-day toggle to seek into other days.`)
    return
  }
  const neighbourLength = neighbour.end - neighbour.start
  const offset = seconds > 0 ? target - length : neighbourLength + target
  await play(neighbour, Math.min(Math.max(0, offset), Math.max(0, neighbourLength - 1)), true)
  showSeekBar()
}

watch(rate, () => videoEls.forEach((video) => video && applyRate(video)))

watch([autoplay, autoplayDay], () => {
  nextClip = null
  preloadFor = null
  release(1 - active.value)
})

watch(
  () => props.request?.token,
  () => {
    if (props.request) play(props.request.clip, props.request.offset)
  },
)

onMounted(() => {
  if (props.request) play(props.request.clip, props.request.offset)
})

function stop() {
  loadToken += 1
  release(0)
  release(1)
  nextClip = null
  preloadFor = null
  current.value = null
  method.value = null
  clock.value = null
  message.value = null
  status.value = 'idle'
}

onBeforeUnmount(stop)

defineExpose({ stop })
</script>

<template>
  <div ref="card" class="player-card card flex flex-col p-0">
    <div class="player-frame relative aspect-video w-full overflow-hidden rounded-t-md bg-black xl:aspect-auto xl:h-[56.25cqw] xl:min-h-0 xl:shrink">
      <video
        v-for="index in [0, 1]"
        :key="index"
        :ref="(element) => setVideo(index, element)"
        class="absolute inset-0 h-full w-full"
        :class="index === active ? 'visible' : 'invisible'"
        :controls="index === active && current !== null"
        preload="auto"
        playsinline
        @timeupdate="onTimeUpdate(index)"
        @ended="onEnded(index)"
        @playing="onPlayState(index, 'playing')"
        @pause="onPlayState(index, 'paused')"
        @error="onVideoError(index)"
      />
      <div
        v-if="current"
        class="absolute inset-x-0 top-0 bottom-14 cursor-pointer"
        title="Click to play or pause, double-click for full screen"
        @click="onSurfaceClick"
        @dblclick="onSurfaceDoubleClick"
      />
      <div
        v-if="seekBar && current"
        class="pointer-events-none absolute inset-x-3 bottom-16 flex items-center gap-3 rounded bg-black/70 px-3 py-2 text-xs text-white tabular-nums"
      >
        <span class="font-mono">{{ clockLabel }}</span>
        <div class="relative h-1.5 flex-1 overflow-hidden rounded-full bg-white/25">
          <div class="absolute inset-y-0 left-0 rounded-full bg-accent" :style="{ width: `${progress * 100}%` }" />
        </div>
        <span class="text-zinc-300">{{ current.label }}</span>
      </div>
      <div v-if="flash" class="pointer-events-none absolute inset-0 flex items-center justify-center">
        <span class="flex h-16 w-16 animate-ping items-center justify-center rounded-full bg-black/50 text-white [animation-iteration-count:1]">
          <AppIcon :name="flash" :size="28" />
        </span>
      </div>

      <div
        v-if="!current && status !== 'loading'"
        class="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center text-sm text-zinc-400"
      >
        <AppIcon name="play" :size="40" />
        Pick a day, then click the timeline to start playback.
      </div>
      <div v-if="status === 'loading'" class="absolute inset-0 flex items-center justify-center bg-black/40">
        <span class="h-10 w-10 animate-spin rounded-full border-4 border-white/20 border-t-white" />
      </div>
      <div
        v-if="message"
        class="absolute top-3 left-1/2 max-w-[90%] -translate-x-1/2 rounded px-3 py-1.5 text-sm text-white shadow"
        :class="status === 'error' ? 'bg-danger/90' : 'bg-black/70'"
      >
        {{ message }}
      </div>
      <div
        v-if="current"
        class="pointer-events-none absolute top-3 left-3 rounded bg-black/60 px-2 py-1 font-mono text-sm text-white tabular-nums"
      >
        {{ clockLabel }}
      </div>
    </div>

    <PlayerBar
      v-model:rate="rate"
      v-model:autoplay="autoplay"
      v-model:autoplay-day="autoplayDay"
      :disabled="!current"
      :playing="status === 'playing'"
      :fullscreen="fullscreen.active.value"
      :label="current?.label"
      :badge="method"
      @prev="step(-1)"
      @next="step(1)"
      @toggle="togglePlay"
      @jump="jump"
      @fullscreen="fullscreen.toggle"
    >
      <DownloadMenu
        v-if="current"
        :clip="current"
        :time-zone="timeZone"
        :hour12="hour12"
        :clock="clock"
        :anchor="current.start"
        :rate="rate"
      />
      <template v-if="$slots.view" #view><slot name="view" /></template>
    </PlayerBar>
  </div>
</template>
