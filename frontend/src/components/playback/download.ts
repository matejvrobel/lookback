/** What the download menu needs to render a Multi-view export. */
export interface MultiDownload {
  cameraIds: number[]
  layout: string
  layoutLabel: string
  /** Recordings under the playhead, from the earliest start to the latest end. */
  span: { start: number; end: number } | null
}
