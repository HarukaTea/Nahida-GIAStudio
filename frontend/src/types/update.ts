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
  fallbackDownloadUrls?: string[]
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
  source?: string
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

export type LibraryHotUpdatePhase =
  | 'idle'
  | 'checking'
  | 'up-to-date'
  | 'available'
  | 'downloading'
  | 'verifying'
  | 'applying'
  | 'done'
  | 'error'

export interface LibraryHotUpdateState {
  phase: LibraryHotUpdatePhase
  done: number
  total: number
  error: string
  checkedAt: string | null
  hasUpdate: boolean
  catalogOnly: boolean
  requiresBaseUpgrade: boolean
  downloadBytes: number
  addedModels: number
  updatedModels: number
  catalogVersion: string
  localCatalogVersion: string
  pendingPatchCount: number
  notes: string
  currentItem: string
}

export interface LibraryPackStatus {
  phase: string
  directory: string
  packVersion?: string
  thumbsVersion?: string
  packState?: {
    baseVersion: string
    thumbsVersion: string
    catalogVersion: string
    appliedPatches: string[]
    updatedAt: string | null
  }
  hotUpdate?: LibraryHotUpdateState
}
