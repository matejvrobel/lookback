<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import type { PlaybackRate } from '../../api/types'
import AppIcon from '../ui/AppIcon.vue'

const props = defineProps<{
  disabled: boolean
  playing: boolean
  fullscreen: boolean
  label?: string | null
  badge?: string | null
}>()
const emit = defineEmits<{ prev: []; next: []; toggle: []; jump: [seconds: number]; fullscreen: [] }>()
const rate = defineModel<PlaybackRate>('rate', { required: true })
const autoplay = defineModel<boolean>('autoplay', { required: true })
const autoplayDay = defineModel<boolean>('autoplayDay', { required: true })

const RATES: PlaybackRate[] = [1, 2, 4, 8]
const JUMP_SECONDS = 10

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

/** Arrow keys seek like the 10 s buttons, also across recordings, instead of the browser's per-file seeking. */
function onKeydown(event: KeyboardEvent) {
  if (props.disabled || event.altKey || event.ctrlKey || event.metaKey || isTyping(event.target)) return
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  event.stopPropagation()
  emit('jump', event.key === 'ArrowRight' ? JUMP_SECONDS : -JUMP_SECONDS)
}

onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))
</script>

<template>
  <div class="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
    <div class="flex items-center gap-0.5">
      <button class="btn btn-ghost px-2" title="Previous clip" :disabled="disabled" @click="emit('prev')">
        <AppIcon name="skip-prev" />
      </button>
      <button class="btn btn-ghost px-1.5 text-xs tabular-nums" title="Back 10 seconds (Left arrow)" :disabled="disabled" @click="emit('jump', -10)">
        −10s
      </button>
      <button class="btn btn-ghost px-2" :title="playing ? 'Pause' : 'Play'" :disabled="disabled" @click="emit('toggle')">
        <AppIcon :name="playing ? 'pause' : 'play'" />
      </button>
      <button class="btn btn-ghost px-1.5 text-xs tabular-nums" title="Forward 10 seconds (Right arrow)" :disabled="disabled" @click="emit('jump', 10)">
        +10s
      </button>
      <button class="btn btn-ghost px-2" title="Next clip" :disabled="disabled" @click="emit('next')">
        <AppIcon name="skip-next" />
      </button>
    </div>

    <div class="inline-flex overflow-hidden rounded border border-line" role="group" aria-label="Playback speed">
      <button
        v-for="value in RATES"
        :key="value"
        class="px-2.5 py-1 text-sm tabular-nums transition-colors"
        :class="rate === value ? 'bg-accent-fill text-white' : 'bg-canvas text-muted hover:text-fg'"
        :aria-pressed="rate === value"
        @click="rate = value"
      >
        {{ value }}×
      </button>
    </div>

    <div class="inline-flex items-center gap-1" role="group" aria-label="Auto-play">
      <button
        class="btn px-2"
        :class="autoplay ? 'bg-accent-fill text-white hover:bg-accent-fill-hover' : 'btn-ghost'"
        :aria-pressed="autoplay"
        :title="autoplay ? 'Auto-play next clip: on' : 'Auto-play next clip: off'"
        @click="autoplay = !autoplay"
      >
        <AppIcon name="autoplay" />
      </button>
      <button
        class="btn px-2"
        :class="autoplay && autoplayDay ? 'bg-accent-fill text-white hover:bg-accent-fill-hover' : 'btn-ghost'"
        :aria-pressed="autoplayDay"
        :disabled="!autoplay"
        :title="autoplayDay ? 'Continue into the next day: on' : 'Continue into the next day: off'"
        @click="autoplayDay = !autoplayDay"
      >
        <AppIcon name="calendar-next" />
      </button>
    </div>

    <div class="ml-auto flex min-w-0 items-center gap-1 text-sm">
      <span v-if="label" class="mr-1 truncate text-muted">{{ label }}</span>
      <span v-if="badge" class="mr-1 badge bg-raised uppercase">{{ badge }}</span>
      <slot />
      <button
        class="btn btn-ghost px-2"
        :title="fullscreen ? 'Exit full screen' : 'Full screen'"
        :aria-pressed="fullscreen"
        @click="emit('fullscreen')"
      >
        <AppIcon :name="fullscreen ? 'minimize' : 'maximize'" />
      </button>
      <template v-if="$slots.view">
        <span class="mx-1 h-5 w-px bg-line" aria-hidden="true" />
        <slot name="view" />
      </template>
    </div>
  </div>
</template>
