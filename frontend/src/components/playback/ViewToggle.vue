<script setup lang="ts">
import AppIcon from '../ui/AppIcon.vue'

const multi = defineModel<boolean>({ required: true })

const OPTIONS = [
  { value: false, icon: 'square', label: 'Single', title: 'Single view: one camera at a time' },
  { value: true, icon: 'grid', label: 'Multi-view', title: 'Multi-view: all cameras of the selection side by side, in sync' },
] as const
</script>

<template>
  <div class="inline-flex shrink-0 overflow-hidden rounded border border-line" role="group" aria-label="View">
    <button
      v-for="option in OPTIONS"
      :key="option.label"
      class="inline-flex items-center gap-1.5 px-2 py-1 text-xs font-medium transition-colors"
      :class="multi === option.value ? 'bg-accent-fill text-white' : 'bg-canvas text-muted hover:text-fg'"
      :aria-pressed="multi === option.value"
      :title="option.title"
      @click="multi = option.value"
    >
      <AppIcon :name="option.icon" :size="16" />
      <span class="hidden 2xl:inline">{{ option.label }}</span>
    </button>
  </div>
</template>
