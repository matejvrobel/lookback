import type { CSSProperties } from 'vue'
import type { IconName } from '../ui/icons'

export type Layout = 'auto' | 'row' | 'column' | 'focus'

export const LAYOUTS: { value: Layout; label: string; icon: IconName }[] = [
  { value: 'auto', label: 'Grid', icon: 'grid' },
  { value: 'row', label: 'Side by side', icon: 'layout-row' },
  { value: 'column', label: 'Stacked', icon: 'layout-column' },
  { value: 'focus', label: 'One large', icon: 'layout-focus' },
]

/** CSS grid for the tiles; the server's Multi-view export mirrors these proportions. */
export function gridStyle(layout: Layout, count: number): CSSProperties {
  const tiles = Math.max(1, count)
  if (tiles === 1) return { gridTemplateColumns: 'minmax(0, 1fr)', gridTemplateRows: 'minmax(0, 1fr)' }
  if (layout === 'row') return { gridTemplateColumns: `repeat(${tiles}, minmax(0, 1fr))`, gridTemplateRows: 'minmax(0, 1fr)' }
  if (layout === 'column') return { gridTemplateColumns: 'minmax(0, 1fr)', gridTemplateRows: `repeat(${tiles}, minmax(0, 1fr))` }
  if (layout === 'focus') {
    return { gridTemplateColumns: 'minmax(0, 3fr) minmax(0, 1fr)', gridTemplateRows: `repeat(${tiles - 1}, minmax(0, 1fr))` }
  }
  const columns = Math.ceil(Math.sqrt(tiles))
  return {
    gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
    gridTemplateRows: `repeat(${Math.ceil(tiles / columns)}, minmax(0, 1fr))`,
  }
}

export function tileStyle(layout: Layout, index: number, count: number): CSSProperties {
  return layout === 'focus' && index === 0 && count > 1 ? { gridRow: `1 / span ${count - 1}` } : {}
}
