import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

/** Open state for a small menu that closes on Escape or a click outside `root`. */
export function usePopover(root: Ref<HTMLElement | null>) {
  const open = ref(false)

  function onPointerDown(event: PointerEvent) {
    if (open.value && root.value && !root.value.contains(event.target as Node)) open.value = false
  }

  function onKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') open.value = false
  }

  onMounted(() => {
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeydown)
  })
  onBeforeUnmount(() => {
    document.removeEventListener('pointerdown', onPointerDown)
    document.removeEventListener('keydown', onKeydown)
  })

  return open
}
