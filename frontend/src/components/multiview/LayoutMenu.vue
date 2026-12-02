<script setup lang="ts">
import { computed, ref } from 'vue'
import { usePopover } from '../../composables/usePopover'
import AppIcon from '../ui/AppIcon.vue'
import { LAYOUTS, type Layout } from './layouts'

const layout = defineModel<Layout>({ required: true })

const root = ref<HTMLElement | null>(null)
const open = usePopover(root)
const current = computed(() => LAYOUTS.find((option) => option.value === layout.value) ?? LAYOUTS[0])

function pick(value: Layout) {
  layout.value = value
  open.value = false
}
</script>

<template>
  <div ref="root" class="relative">
    <button
      class="btn btn-ghost px-2"
      :title="`Layout: ${current.label}`"
      aria-haspopup="menu"
      :aria-expanded="open"
      @click="open = !open"
    >
      <AppIcon :name="current.icon" />
    </button>
    <div
      v-if="open"
      class="absolute right-0 bottom-full z-30 mb-2 w-48 rounded-md bg-panel p-1 text-sm shadow-xl ring-1 ring-line"
      role="menu"
    >
      <p class="px-3 pt-1.5 pb-1 text-xs text-muted">Layout</p>
      <button
        v-for="option in LAYOUTS"
        :key="option.value"
        type="button"
        role="menuitemradio"
        :aria-checked="layout === option.value"
        class="flex w-full items-center gap-3 rounded px-3 py-1.5 text-left hover:bg-hover"
        :class="layout === option.value ? 'text-accent' : ''"
        @click="pick(option.value)"
      >
        <AppIcon :name="option.icon" :size="16" />
        <span class="flex-1">{{ option.label }}</span>
        <AppIcon v-if="layout === option.value" name="check" :size="14" />
      </button>
      <p class="border-t border-line px-3 pt-2 pb-1.5 text-xs text-muted">Double-click a camera to enlarge it.</p>
    </div>
  </div>
</template>
