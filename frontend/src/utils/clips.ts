import type { TimelineClip, TimelineLane } from '../api/types'

export function clipAt(clips: TimelineClip[], time: number): TimelineClip | null {
  let low = 0
  let high = clips.length - 1
  let found = -1
  while (low <= high) {
    const mid = (low + high) >> 1
    if (clips[mid].start <= time) {
      found = mid
      low = mid + 1
    } else {
      high = mid - 1
    }
  }
  const clip = found >= 0 ? clips[found] : null
  return clip && time < clip.end ? clip : null
}

export function anyClipAt(lanes: TimelineLane[], time: number): boolean {
  return lanes.some((lane) => clipAt(lane.clips, time) !== null)
}

export function nextClipStart(lanes: TimelineLane[], time: number): number | null {
  let best: number | null = null
  for (const lane of lanes) {
    const upcoming = lane.clips.find((clip) => clip.start > time)
    if (upcoming && (best === null || upcoming.start < best)) best = upcoming.start
  }
  return best
}

export function firstClipStart(lanes: TimelineLane[]): number | null {
  const starts = lanes.filter((lane) => lane.clips.length).map((lane) => lane.clips[0].start)
  return starts.length ? Math.min(...starts) : null
}

export function previousClipStart(lanes: TimelineLane[], time: number): number | null {
  let best: number | null = null
  for (const lane of lanes) {
    for (let index = lane.clips.length - 1; index >= 0; index -= 1) {
      const start = lane.clips[index].start
      if (start < time) {
        if (best === null || start > best) best = start
        break
      }
    }
  }
  return best
}

export function lastClipStart(lanes: TimelineLane[]): number | null {
  const starts = lanes.filter((lane) => lane.clips.length).map((lane) => lane.clips[lane.clips.length - 1].start)
  return starts.length ? Math.max(...starts) : null
}
