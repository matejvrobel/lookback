<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, errorMessage } from '../../api/client'
import type { FolderInfo } from '../../api/types'
import { useCatalogStore } from '../../stores/catalog'
import AppIcon from '../ui/AppIcon.vue'

const props = defineProps<{ selected: string; cameraId?: number }>()
const emit = defineEmits<{ pick: [path: string] }>()
const catalog = useCatalogStore()

const folders = ref<FolderInfo[] | null>(null)
const error = ref<string | null>(null)
const filter = ref('')

function normalize(value: string): string {
  const cleaned = value.trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').toLowerCase()
  return cleaned === '' ? '.' : cleaned
}

const selectedKey = computed(() => (props.selected.trim() ? normalize(props.selected) : null))

const claimedBy = computed(() => {
  const owners = new Map<string, string[]>()
  for (const camera of catalog.cameras) {
    if (camera.match_type !== 'folder' || camera.id === props.cameraId) continue
    const key = normalize(camera.match_value)
    owners.set(key, [...(owners.get(key) ?? []), camera.name])
  }
  return owners
})

const visible = computed(() => {
  const query = filter.value.trim().toLowerCase()
  const list = folders.value ?? []
  return query ? list.filter((folder) => folder.path.toLowerCase().includes(query)) : list
})

function label(folder: FolderInfo): string {
  return folder.path === '.' ? 'Root folder (files directly in it)' : folder.path.split('/').pop() ?? folder.path
}

onMounted(async () => {
  try {
    folders.value = await api<FolderInfo[]>('/cameras/folders')
  } catch (exc) {
    error.value = errorMessage(exc)
  }
})
</script>

<template>
  <div class="mt-2 rounded border border-line bg-canvas text-sm">
    <div class="border-b border-line p-2">
      <input v-model="filter" class="input py-1 text-xs" placeholder="Filter folders…" />
    </div>
    <p v-if="error" class="p-3 text-xs text-danger">{{ error }}</p>
    <p v-else-if="!folders" class="p-3 text-xs text-muted">Loading folders…</p>
    <p v-else-if="!folders.length" class="p-3 text-xs text-muted">
      No indexed recordings yet. Run a scan in Settings → Scanner first.
    </p>
    <ul v-else class="max-h-64 overflow-y-auto py-1">
      <li v-for="folder in visible" :key="folder.path">
        <button
          type="button"
          class="flex w-full items-center gap-2 py-1.5 pr-3 text-left hover:bg-hover"
          :class="selectedKey === normalize(folder.path) ? 'bg-raised text-accent' : ''"
          :style="{ paddingLeft: `${0.75 + Math.max(0, folder.depth - 1) * 1.1}rem` }"
          :title="folder.path"
          @click="emit('pick', folder.path)"
        >
          <AppIcon name="folder" :size="15" class="text-muted" />
          <span class="min-w-0 flex-1 truncate" :class="{ italic: folder.path === '.' }">{{ label(folder) }}</span>
          <span
            v-for="owner in claimedBy.get(normalize(folder.path)) ?? []"
            :key="owner"
            class="badge bg-raised text-muted"
            :title="`Already used by camera ${owner}`"
          >
            {{ owner }}
          </span>
          <span class="text-xs text-muted tabular-nums">{{ folder.files.toLocaleString() }}</span>
        </button>
      </li>
      <li v-if="!visible.length" class="px-3 py-2 text-xs text-muted">No folder matches the filter.</li>
    </ul>
  </div>
</template>
