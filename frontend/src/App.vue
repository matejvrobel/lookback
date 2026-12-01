<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterView } from 'vue-router'
import { api } from './api/client'
import type { SystemStatus } from './api/types'
import AppHeader from './components/layout/AppHeader.vue'
import AppSidebar from './components/layout/AppSidebar.vue'
import { useSettingsStore } from './stores/settings'

const COLLAPSED_KEY = 'lookback.sidebar-collapsed'

const settingsStore = useSettingsStore()
const sidebarOpen = ref(false)
const sidebarCollapsed = ref(readCollapsed())
const scanning = ref(false)
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)')
const desktopQuery = window.matchMedia('(min-width: 1024px)')
let statusTimer: number | undefined

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

function toggleNavigation() {
  if (desktopQuery.matches) sidebarCollapsed.value = !sidebarCollapsed.value
  else sidebarOpen.value = !sidebarOpen.value
}

watch(sidebarCollapsed, (collapsed) => {
  try {
    localStorage.setItem(COLLAPSED_KEY, collapsed ? '1' : '0')
  } catch {
    return
  }
})

const theme = computed(() => settingsStore.settings?.ui.theme ?? 'dark')
const instanceName = computed(() => settingsStore.settings?.general.instance_name || 'Lookback')

function applyTheme() {
  const dark = theme.value === 'dark' || (theme.value === 'system' && darkQuery.matches)
  document.documentElement.classList.toggle('dark', dark)
}

async function pollStatus() {
  try {
    scanning.value = (await api<SystemStatus>('/system/status')).scanner.running
  } catch {
    scanning.value = false
  }
}

watch(theme, applyTheme, { immediate: true })

onMounted(() => {
  settingsStore.load().catch(() => undefined)
  darkQuery.addEventListener('change', applyTheme)
  pollStatus()
  statusTimer = window.setInterval(pollStatus, 15000)
})

onBeforeUnmount(() => {
  darkQuery.removeEventListener('change', applyTheme)
  window.clearInterval(statusTimer)
})
</script>

<template>
  <div class="flex h-full flex-col">
    <AppHeader :title="instanceName" :scanning="scanning" @toggle-sidebar="toggleNavigation" />
    <div class="flex min-h-0 flex-1">
      <AppSidebar :open="sidebarOpen" :collapsed="sidebarCollapsed" @close="sidebarOpen = false" />
      <main class="min-w-0 flex-1 overflow-y-auto">
        <RouterView />
      </main>
    </div>
  </div>
</template>
