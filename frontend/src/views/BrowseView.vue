<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, buildQuery, errorMessage, media } from '../api/client'
import type { BrowseFile, BrowseResult, BrowseSort, PlayableClip, PlaybackRate, PlayRequest } from '../api/types'
import VideoPlayer from '../components/playback/VideoPlayer.vue'
import AppIcon from '../components/ui/AppIcon.vue'
import PageToolbar from '../components/ui/PageToolbar.vue'
import { useCatalogStore } from '../stores/catalog'
import { useSettingsStore } from '../stores/settings'
import { formatBytes, formatDateTime, formatDuration } from '../utils/time'

const PAGE_SIZE = 100
const SORTS: { value: BrowseSort; label: string }[] = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'name', label: 'Name' },
  { value: 'size', label: 'Largest first' },
]

const route = useRoute()
const router = useRouter()
const settingsStore = useSettingsStore()
const catalog = useCatalogStore()

const result = ref<BrowseResult | null>(null)
const files = ref<BrowseFile[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const error = ref<string | null>(null)
const search = ref('')
const request = ref<PlayRequest | null>(null)
const currentClip = ref<PlayableClip | null>(null)
const autoplay = ref(true)
const autoplayDay = ref(true)
const rate = ref<PlaybackRate>(1)
let loadToken = 0
let searchTimer: number | undefined

const timeZone = computed(() => settingsStore.settings?.general.timezone ?? 'UTC')
const hour12 = computed(() => settingsStore.settings?.ui.time_format === '12h')
const root = computed(() => (typeof route.query.root === 'string' ? route.query.root : ''))
const path = computed(() => (typeof route.query.path === 'string' ? route.query.path : ''))
const sort = computed<BrowseSort>(() => {
  const value = route.query.sort
  return SORTS.some((option) => option.value === value) ? (value as BrowseSort) : 'newest'
})
const query = computed(() => (typeof route.query.q === 'string' ? route.query.q : ''))
const segments = computed(() => {
  const parts = (result.value?.path ?? '').split('/').filter(Boolean)
  return parts.map((name, index) => ({ name, path: parts.slice(0, index + 1).join('/') }))
})
const parentPath = computed(() => segments.value.slice(0, -1).map((segment) => segment.name).join('/'))
const hasMore = computed(() => !!result.value && files.value.length < result.value.total_files)
const chronological = computed(() => [...files.value].sort((a, b) => a.start_ts - b.start_ts || a.id - b.id))

function rootLabel(value: string): string {
  const parts = value.replace(/\\/g, '/').split('/').filter(Boolean)
  return parts[parts.length - 1] ?? value
}

function cameraName(file: BrowseFile): string {
  return file.camera_id === null ? 'Unassigned' : (catalog.cameraById.get(file.camera_id)?.name ?? 'Unknown')
}

function toPlayable(file: BrowseFile): PlayableClip {
  return { id: file.id, start: file.start_ts, end: file.end_ts, cameraId: file.camera_id, label: cameraName(file) }
}

function navigate(changes: Record<string, string | undefined>, push = false) {
  const next: Record<string, string> = {}
  const merged = { root: root.value, path: path.value, sort: sort.value, q: query.value, ...changes }
  for (const [key, value] of Object.entries(merged)) {
    if (value && !(key === 'sort' && value === 'newest')) next[key] = value
  }
  if (push) router.push({ query: next })
  else router.replace({ query: next })
}

function openFolder(folderPath: string) {
  search.value = ''
  navigate({ path: folderPath, q: undefined }, true)
}

async function load(append = false) {
  const token = ++loadToken
  if (append) loadingMore.value = true
  else loading.value = true
  error.value = null
  try {
    const data = await api<BrowseResult>(
      `/browse${buildQuery({
        root: root.value || undefined,
        path: path.value,
        q: query.value || undefined,
        sort: sort.value,
        offset: append ? files.value.length : 0,
        limit: PAGE_SIZE,
      })}`,
    )
    if (token !== loadToken) return
    result.value = data
    files.value = append ? [...files.value, ...data.files] : data.files
  } catch (exc) {
    if (token === loadToken) error.value = errorMessage(exc)
  } finally {
    if (token === loadToken) {
      loading.value = false
      loadingMore.value = false
    }
  }
}

function play(file: BrowseFile) {
  const clip = toPlayable(file)
  currentClip.value = clip
  request.value = { clip, offset: 0, token: (request.value?.token ?? 0) + 1 }
}

async function neighbour(clip: PlayableClip, direction: 1 | -1): Promise<PlayableClip | null> {
  const list = chronological.value
  const index = list.findIndex((file) => file.id === clip.id)
  const target = index >= 0 ? list[index + direction] : undefined
  return target ? toPlayable(target) : null
}

const resolveNext = (clip: PlayableClip) => neighbour(clip, 1)
const resolvePrevious = (clip: PlayableClip) => neighbour(clip, -1)

watch(search, (value) => {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => navigate({ q: value.trim() || undefined }), 300)
})

watch(
  () => [root.value, path.value, sort.value, query.value],
  () => load(),
)

onMounted(async () => {
  search.value = query.value
  const [settings] = await Promise.all([settingsStore.load(), catalog.load()]).catch(() => [null])
  if (settings) {
    autoplay.value = settings.ui.autoplay_next
    rate.value = settings.ui.default_playback_rate
  }
  load()
})
</script>

<template>
  <div class="flex min-h-full flex-col">
    <PageToolbar>
      <select
        v-if="(result?.roots.length ?? 0) > 1"
        class="input w-auto max-w-56"
        aria-label="Recording folder"
        :value="result?.root"
        @change="navigate({ root: ($event.target as HTMLSelectElement).value, path: undefined, q: undefined }, true)"
      >
        <option v-for="option in result?.roots" :key="option" :value="option">{{ rootLabel(option) }}</option>
      </select>
      <nav class="flex min-w-0 flex-wrap items-center gap-0.5 text-sm" aria-label="Folder path">
        <button class="btn btn-ghost px-2" :title="result?.root" @click="openFolder('')">
          <AppIcon name="home" :size="16" />
          {{ result ? rootLabel(result.root) : '…' }}
        </button>
        <template v-for="segment in segments" :key="segment.path">
          <AppIcon name="chevron-right" :size="14" class="text-muted" />
          <button class="btn btn-ghost px-2" @click="openFolder(segment.path)">{{ segment.name }}</button>
        </template>
      </nav>
      <template #right>
        <input v-model="search" type="search" class="input w-48" placeholder="Filter files" aria-label="Filter files" />
        <select
          class="input w-auto"
          aria-label="Sort files"
          :value="sort"
          @change="navigate({ sort: ($event.target as HTMLSelectElement).value })"
        >
          <option v-for="option in SORTS" :key="option.value" :value="option.value">{{ option.label }}</option>
        </select>
      </template>
    </PageToolbar>

    <div class="grid grid-cols-1 gap-4 p-4 sm:p-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <div class="@container xl:order-2">
        <div class="xl:sticky xl:top-16">
          <VideoPlayer
            v-if="currentClip"
            v-model:autoplay="autoplay"
            v-model:autoplay-day="autoplayDay"
            v-model:rate="rate"
            :request="request"
            :time-zone="timeZone"
            :hour12="hour12"
            :resolve-next="resolveNext"
            :resolve-previous="resolvePrevious"
            @clip-change="currentClip = $event"
          />
          <div v-else class="card hidden aspect-video flex-col items-center justify-center gap-2 text-center text-sm text-muted xl:flex">
            <AppIcon name="play" :size="36" />
            Pick a recording to play it here.
          </div>
        </div>
      </div>

      <div class="min-w-0 xl:order-1">
        <div v-if="error" class="card text-sm text-danger">{{ error }}</div>
        <div v-else class="overflow-hidden rounded-md bg-panel shadow-sm" :class="{ 'opacity-60': loading }">
          <div class="flex items-center justify-between border-b border-line px-4 py-2 text-xs text-muted">
            <span>
              {{ result?.folders.length ?? 0 }} folder(s) · {{ (result?.total_files ?? 0).toLocaleString() }} recording(s)
              <template v-if="query"> matching “{{ query }}”</template>
            </span>
            <span v-if="loading">Loading…</span>
          </div>
          <ul class="divide-y divide-line">
            <li v-if="segments.length">
              <button class="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-hover" @click="openFolder(parentPath)">
                <AppIcon name="arrow-up" class="text-muted" />
                <span class="text-muted">Up one level</span>
              </button>
            </li>
            <li v-for="folder in result?.folders ?? []" :key="folder.path">
              <button class="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-hover" @click="openFolder(folder.path)">
                <AppIcon name="folder" class="shrink-0 text-accent" />
                <span class="min-w-0 flex-1 truncate font-medium">{{ folder.name }}</span>
                <span class="hidden text-xs text-muted sm:inline">
                  {{ folder.latest ? formatDateTime(folder.latest, timeZone, hour12) : '' }}
                </span>
                <span class="w-36 text-right text-xs text-muted tabular-nums">
                  {{ folder.files.toLocaleString() }} · {{ formatBytes(folder.size) }}
                </span>
              </button>
            </li>
            <li
              v-for="file in files"
              :key="file.id"
              class="group flex items-center gap-3 px-4 py-2 text-sm hover:bg-hover"
              :class="{ 'bg-raised': currentClip?.id === file.id }"
            >
              <button class="flex min-w-0 flex-1 items-center gap-3 text-left" :title="`Play ${file.name}`" @click="play(file)">
                <span class="relative h-9 w-16 shrink-0 overflow-hidden rounded bg-black">
                  <img
                    v-if="file.thumb_status === 'done'"
                    :src="media.poster(file.id)"
                    alt=""
                    loading="lazy"
                    class="h-full w-full object-cover"
                  />
                  <span
                    v-if="currentClip?.id === file.id"
                    class="absolute inset-0 flex items-center justify-center bg-black/50 text-white"
                  >
                    <AppIcon name="play" :size="14" />
                  </span>
                </span>
                <span class="min-w-0 flex-1">
                  <span class="block truncate font-mono text-xs" :class="currentClip?.id === file.id ? 'text-accent' : ''">
                    {{ file.name }}
                  </span>
                  <span class="flex items-center gap-2 text-xs text-muted">
                    <span
                      class="h-2 w-2 shrink-0 rounded-full"
                      :style="{ background: catalog.cameraById.get(file.camera_id ?? -1)?.color ?? '#6b7280' }"
                    />
                    {{ cameraName(file) }} · {{ formatDateTime(file.start_ts, timeZone, hour12) }}
                  </span>
                </span>
                <span class="hidden w-28 text-right text-xs text-muted tabular-nums sm:block">
                  {{ formatDuration(file.duration) }} · {{ formatBytes(file.size) }}
                </span>
              </button>
              <a
                :href="media.download(file.id)"
                download
                class="btn btn-ghost px-2"
                :title="`Download ${file.name}`"
                :aria-label="`Download ${file.name}`"
              >
                <AppIcon name="download" :size="16" />
              </a>
            </li>
          </ul>
          <p
            v-if="result && !loading && !result.folders.length && !files.length"
            class="px-4 py-10 text-center text-sm text-muted"
          >
            {{ query ? 'No recordings match the filter.' : 'This folder has no indexed recordings.' }}
          </p>
          <div v-if="hasMore" class="border-t border-line p-3 text-center">
            <button class="btn btn-default" :disabled="loadingMore" @click="load(true)">
              {{ loadingMore ? 'Loading…' : `Load more (${(result!.total_files - files.length).toLocaleString()} left)` }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
