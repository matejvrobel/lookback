import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

/** Tracks and toggles browser fullscreen for one element. */
export function useFullscreen(target: Ref<HTMLElement | null>) {
  const active = ref(false)

  function update() {
    active.value = document.fullscreenElement !== null && document.fullscreenElement === target.value
  }

  function toggle() {
    if (active.value) {
      document.exitFullscreen().catch(() => undefined)
    } else {
      target.value?.requestFullscreen().catch(() => undefined)
    }
  }

  onMounted(() => document.addEventListener('fullscreenchange', update))
  onBeforeUnmount(() => {
    document.removeEventListener('fullscreenchange', update)
    if (active.value) document.exitFullscreen().catch(() => undefined)
  })

  return { active, toggle }
}
