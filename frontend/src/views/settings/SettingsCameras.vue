<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, errorMessage } from '../../api/client'
import type { Camera } from '../../api/types'
import CameraEditModal from '../../components/settings/CameraEditModal.vue'
import AppIcon from '../../components/ui/AppIcon.vue'
import PageToolbar from '../../components/ui/PageToolbar.vue'
import { useCatalogStore } from '../../stores/catalog'

const catalog = useCatalogStore()
const editing = ref<Camera | null>(null)
const modalOpen = ref(false)
const notice = ref<string | null>(null)

const MATCH_LABELS = { folder: 'Folder', prefix: 'Prefix', regex: 'Regex' } as const

const draggingId = ref<number | null>(null)
const draftOrder = ref<number[] | null>(null)
const rows = computed(() => {
  if (!draftOrder.value) return catalog.cameras
  const byId = catalog.cameraById
  return draftOrder.value.map((id) => byId.get(id)).filter((camera): camera is Camera => camera !== undefined)
})

const currentIds = () => catalog.cameras.map((camera) => camera.id)

async function saveOrder(ids: number[]) {
  if (ids.join() === currentIds().join()) return
  try {
    await catalog.reorderCameras(ids)
    notice.value = 'Camera order saved.'
  } catch (exc) {
    notice.value = errorMessage(exc)
    await catalog.load(true)
  }
}

function onDragStart(camera: Camera, event: DragEvent) {
  draggingId.value = camera.id
  draftOrder.value = currentIds()
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', String(camera.id))
  }
}

function onDragOver(target: Camera, event: DragEvent) {
  if (draggingId.value === null || !draftOrder.value) return
  event.preventDefault()
  if (target.id === draggingId.value) return
  const ids = [...draftOrder.value]
  ids.splice(ids.indexOf(draggingId.value), 1)
  ids.splice(ids.indexOf(target.id) + (draftOrder.value.indexOf(draggingId.value) < draftOrder.value.indexOf(target.id) ? 1 : 0), 0, draggingId.value)
  draftOrder.value = ids
}

async function onDragEnd() {
  const ids = draftOrder.value
  draggingId.value = null
  draftOrder.value = null
  if (ids) await saveOrder(ids)
}

function move(camera: Camera, delta: -1 | 1) {
  const ids = currentIds()
  const from = ids.indexOf(camera.id)
  const to = from + delta
  if (to < 0 || to >= ids.length) return
  ;[ids[from], ids[to]] = [ids[to], ids[from]]
  saveOrder(ids)
}

function openEditor(camera: Camera | null) {
  editing.value = camera
  modalOpen.value = true
}

async function closeEditor() {
  modalOpen.value = false
  window.setTimeout(() => catalog.load(true), 1500)
}

async function rematch() {
  try {
    const result = await api<{ changed: number }>('/system/rematch', { method: 'POST' })
    notice.value = `Rematch finished: ${result.changed} recording(s) reassigned.`
    await catalog.load(true)
  } catch (exc) {
    notice.value = errorMessage(exc)
  }
}

onMounted(() => catalog.load(true))
</script>

<template>
  <PageToolbar>
    <button class="btn btn-ghost" @click="openEditor(null)">
      <AppIcon name="plus" />
      Add Camera
    </button>
    <button class="btn btn-ghost" title="Re-run camera matching for all indexed files" @click="rematch">
      <AppIcon name="refresh" />
      Rematch Files
    </button>
    <template #right>
      <span v-if="notice" class="text-sm text-muted">{{ notice }}</span>
    </template>
  </PageToolbar>

  <div class="p-4 sm:p-6">
    <div v-if="catalog.loaded && !catalog.cameras.length" class="card text-center">
      <AppIcon name="camera" :size="40" class="mx-auto mb-3 text-muted" />
      <p class="mb-1 text-lg">No cameras defined yet</p>
      <p class="mb-4 text-sm text-muted">Recordings are still indexed and shown as "Unassigned" until a camera claims them.</p>
      <button class="btn btn-primary" @click="openEditor(null)">Add your first camera</button>
    </div>

    <p v-if="catalog.cameras.length > 1" class="mb-3 text-sm text-muted">
      Drag rows to change the order. Cameras appear in this order on the timeline, and the first one with recordings
      starts playing when you open a day (if enabled in General settings).
    </p>
    <div v-if="!(catalog.loaded && !catalog.cameras.length)" class="overflow-x-auto rounded-md bg-panel shadow-sm">
      <table class="w-full text-left text-sm">
        <thead class="border-b border-line text-xs tracking-wide text-muted uppercase">
          <tr>
            <th class="w-8 py-3 pl-3" />
            <th class="px-4 py-3">Name</th>
            <th class="px-4 py-3">Match</th>
            <th class="px-4 py-3">Expression</th>
            <th class="px-4 py-3 text-right">Priority</th>
            <th class="px-4 py-3 text-right">Recordings</th>
            <th class="px-4 py-3" />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(camera, index) in rows"
            :key="camera.id"
            draggable="true"
            class="cursor-pointer border-b border-line last:border-0 hover:bg-hover"
            :class="{ 'opacity-50': !camera.enabled && draggingId !== camera.id, 'bg-raised opacity-60': draggingId === camera.id }"
            @click="openEditor(camera)"
            @dragstart="onDragStart(camera, $event)"
            @dragover="onDragOver(camera, $event)"
            @drop.prevent
            @dragend="onDragEnd"
          >
            <td class="cursor-grab py-3 pl-3 text-muted active:cursor-grabbing" title="Drag to reorder">
              <AppIcon name="grip" :size="16" />
            </td>
            <td class="px-4 py-3">
              <span class="flex items-center gap-2.5">
                <span class="h-3 w-3 rounded-full" :style="{ background: camera.color }" />
                {{ camera.name }}
              </span>
            </td>
            <td class="px-4 py-3"><span class="badge bg-raised">{{ MATCH_LABELS[camera.match_type] }}</span></td>
            <td class="max-w-xs truncate px-4 py-3 font-mono text-xs text-muted">{{ camera.match_value }}</td>
            <td class="px-4 py-3 text-right tabular-nums">{{ camera.priority }}</td>
            <td class="px-4 py-3 text-right tabular-nums">{{ camera.recording_count.toLocaleString() }}</td>
            <td class="px-2 py-1.5 text-right whitespace-nowrap text-muted">
              <button
                class="btn btn-ghost px-1.5 py-1"
                title="Move up"
                :aria-label="`Move ${camera.name} up`"
                :disabled="index === 0"
                @click.stop="move(camera, -1)"
              >
                <AppIcon name="chevron-up" :size="16" />
              </button>
              <button
                class="btn btn-ghost px-1.5 py-1"
                title="Move down"
                :aria-label="`Move ${camera.name} down`"
                :disabled="index === rows.length - 1"
                @click.stop="move(camera, 1)"
              >
                <AppIcon name="chevron-down" :size="16" />
              </button>
              <AppIcon name="edit" :size="16" class="ml-1 inline" />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>

  <CameraEditModal v-if="modalOpen" :camera="editing" @close="closeEditor" />
</template>
