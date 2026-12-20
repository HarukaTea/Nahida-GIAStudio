export type UpdatePhase =
  | 'idle'
  | 'checking'
  | 'available'
  | 'up-to-date'
  | 'downloading'
  | 'verifying'
  | 'ready-to-install'
  | 'applying'
  | 'error'

export interface UpdateRelease {
  version: string
  name: string
  isPrerelease: boolean
  publishedAt: string
  releaseNotes: string
  htmlUrl: string
  downloadUrl: string
  assetName: string
  assetSize: number
  sha256: string
}

export interface UpdateSettings {
  autoCheck: boolean
  enablePreview: boolean
  ignoreVersion: string
  lastCheckedAt: string | null
}

export interface UpdateState {
  currentVersion: string
  repo: string
  releasesUrl: string
  canSelfUpdate: boolean
  phase: UpdatePhase
  done: number
  total: number
  error: string
  ignored: boolean
  settings: UpdateSettings
  release: UpdateRelease | null
  downloadedFile: string | null
}
