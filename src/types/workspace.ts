import type { ProjectDocument } from './scene'
import type { CatalogAsset, CatalogStatus } from './catalog'
import type { AtmosphereMode } from './shading'
import type { McpTelemetry } from './mcp'

export interface SceneTabSummary {
  source: string
  id: string
  name: string
  revision: number
  nodeCount: number
  hasTerrain: boolean
  atmosphere: AtmosphereMode
}
export interface WorkspaceSummary {
  scenes: SceneTabSummary[]
  activeSceneId: string
  workspaceSeq: number
  revision: number
  source: string
}
export interface ProjectState {
  revision: number
  source: string
  project: ProjectDocument
}
export type WorkspacePayload = WorkspaceSummary & ProjectState
export interface BootPayload extends WorkspacePayload {
  tool: string
  displayName: string
  version: string
  catalog: CatalogAsset[]
  catalogStatus: CatalogStatus
  hasCharacterPreview: boolean
  provider: {
    baseUrl: string
    model: string
    hasKey: boolean
    jsonMode: boolean
    tokenParameter: 'max_tokens' | 'max_completion_tokens'
    maxTokens: number
  }
}
export interface SyncPayload extends WorkspaceSummary {
  projectName: string
  nodeCount: number
  mcp: McpTelemetry
  viewportPending: string | null
}
