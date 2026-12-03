<script setup lang="ts">
import type Hls from 'hls.js'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../../api/client'
import type { PlaybackInfo, PlaybackRate, TimelineClip, TimelineLane } from '../../api/types'
import { clipAt } from '../../utils/clips'
import AppIcon from '../ui/AppIcon.vue'

const props = defineProps<{
  lane: TimelineLane
  time: number | null
  playing: boolean
  rate: PlaybackRate
  focused: boolean
}>()
const emit = defineEmits<{ focus: []; toggle: [] }>()

const METADATA_TIMEOUT_MS = 30000
const DOUBLE_CLICK_MS = 250

let clickTimer: number | undefined

function onClick() {
  window.clearTimeout(clickTimer)
  clickTimer = window.setTimeout(() => emit('toggle'), DOUBLE_CLICK_MS)
}

function onDoubleClick() {
  window.clearTimeout(clickTimer)
  emit('focus')
}

const video = ref<HTMLVideoElement | null>(null)
const loadedId = ref<number | null>(null)
const loadingId = ref<number | null>(null)
const failed = ref(false)
let hls: Hls | null = null
let loadToken = 0

const activeClip = computed(() => (props.time === null ? null : clipAt(props.lane.clips, props.time)))
const state = computed(() => {
  if (!activeClip.value) return 'gap'
  if (failed.value) return 'error'
  return loadedId.value === activeClip.value.id ? 'ready' : 'loading'
})

function reset(element: HTMLVideoElement) {
  hls?.destroy()
  hls = null
  element.pause()
  element.removeAttribute('src')
  element.load()
}

function waitForMetadata(element: HTMLVideoElement): Promise<void> {
  if (element.readyState >= HTMLMediaElement.HAVE_METADATA) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => done(new Error('timeout')), METADATA_TIMEOUT_MS)
    const onLoaded = () => done()
    const onError = () => done(new Error('error'))
    function done(error?: Error) {
      window.clearTimeout(timer)
      element.removeEventListener('loadedmetadata', onLoaded)
      element.removeEventListener('error', onError)
      if (error) reject(error)
      else resolve()
    }
    element.addEventListener('loadedmetadata', onLoaded)
    element.addEventListener('error', onError)
  })
}

async function load(clip: TimelineClip) {
  const element = video.value
  if (!element) return
  const token = ++loadToken
  loadingId.value = clip.id
  failed.value = false
  reset(element)
  try {
    const info = await api<PlaybackInfo>(`/recordings/${clip.id}/playback`)
    if (token !== loadToken) return
    if (info.method === 'hls') {
      const { default: HlsPlayer } = await import('hls.js')
      if (token !== loadToken) return
      if (HlsPlayer.isSupported()) {
        hls = new HlsPlayer({ startPosition: 0, maxBufferLength: 20 })
        hls.loadSource(info.url)
        hls.attachMedia(element)
      } else {
        element.src = info.url
      }
    } else {
      element.src = info.url
    }
    await waitForMetadata(element)
    if (token !== loadToken) return
    loadedId.value = clip.id
    sync()
  } catch {
    if (token === loadToken) failed.value = true
  } finally {
    if (token === loadToken) loadingId.value = null
  }
}

function sync() {
  const element = video.value
  const clip = activeClip.value
  if (!element) return
  if (!clip) {
    if (!element.paused) element.pause()
    return
  }
  if (clip.id !== loadedId.value) {
    if (clip.id !== loadingId.value && !failed.value) load(clip)
    return
  }
  const expected = (props.time ?? clip.start) - clip.start
  const tolerance = 0.6 + 0.15 * props.rate
  if (Math.abs(element.currentTime - expected) > tolerance) element.currentTime = Math.max(0, expected)
  element.defaultPlaybackRate = props.rate
  element.playbackRate = props.rate
  if (props.playing && element.paused) element.play().catch(() => undefined)
  if (!props.playing && !element.paused) element.pause()
}

watch(activeClip, (clip, previous) => {
  if (clip?.id !== previous?.id) failed.value = false
})
watch(() => [props.time, props.playing, props.rate], sync)

onBeforeUnmount(() => {
  loadToken += 1
  if (video.value) reset(video.value)
})
</script>

<template>
  <div
    class="group relative min-h-0 overflow-hidden rounded-md bg-black"
    :class="focused ? 'ring-2 ring-accent' : ''"
    :title="`${lane.name} (click to play or pause, double-click to enlarge)`"
    @click="onClick"
    @dblclick="onDoubleClick"
  >
    <video
      ref="video"
      class="absolute inset-0 h-full w-full"
      :class="state === 'ready' ? 'visible' : 'invisible'"
      muted
      playsinline
      preload="auto"
    />
    <div v-if="state !== 'ready'" class="absolute inset-0 flex items-center justify-center text-xs text-zinc-400">
      <span v-if="state === 'loading'" class="h-6 w-6 animate-spin rounded-full border-2 border-white/20 border-t-white" />
      <span v-else-if="state === 'error'">Can't play this recording</span>
      <span v-else>No recording at this time</span>
    </div>
    <div class="pointer-events-none absolute top-2 left-2 flex items-center gap-1.5 rounded bg-black/60 px-2 py-0.5 text-xs text-white">
      <span class="h-2 w-2 rounded-full" :style="{ background: lane.color }" />
      {{ lane.name }}
    </div>
    <button
      class="absolute top-1.5 right-1.5 rounded bg-black/60 p-1 text-white opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100"
      :title="focused ? 'Show all cameras equally' : 'Enlarge this camera'"
      :aria-label="focused ? 'Show all cameras equally' : `Enlarge ${lane.name}`"
      @click.stop="emit('focus')"
      @dblclick.stop
    >
      <AppIcon :name="focused ? 'grid' : 'zoom-in'" :size="14" />
    </button>
  </div>
</template>
