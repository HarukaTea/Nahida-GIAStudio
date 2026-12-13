import type { JsonValue, SceneSettings, Vec3 } from './scene'
import type { SceneTabSummary } from './workspace'
import type { AtmosphereMode, ShadingMode } from './shading'
import type { CatalogStatus } from './catalog'

type ScreenPoint = { x: number; y: number }
export type ViewportCommand = { expiresAt: number } & (
  | { tool: 'viewport_get' }
  | { tool: 'viewport_capture'; args: { atmosphere?: AtmosphereMode; maxEdge?: number } }
  | { tool: 'viewport_pick'; args: ScreenPoint }
  | {
      tool: 'viewport_set'
      args: {
        mode?: ShadingMode
        outline?: boolean
        shadows?: boolean
        selectIds?: string[]
        view?: 'top' | 'bottom' | 'left' | 'right' | 'front' | 'back' | 'iso'
        frame?: 'all' | 'selection'
        position?: Vec3
        target?: Vec3
      }
    }
  | {
      tool: 'character_preview'
      args: ({ action: 'place' } & ScreenPoint) | { action: 'turn'; degrees: number } | { action: 'focus' | 'hide' }
    }
)

export interface McpTelemetry {
  ready: boolean
  callCount: number
  lastSeenAt: string | null
  lastTool: string | null
  lastEventSeq: number
  events: { seq: number; time: string; tool: string; summary: string; revision: number }[]
}
export type ConfigFormat = 'codexCli' | 'codexToml' | 'claudeCodeCli' | 'mcpServersJson' | 'vscodeMcpJson'
export interface McpStatusPayload {
  connected: boolean
  url: string
  dataDir: string
  engineDir: string
  pythonExecutable: string
  mcpServerPath: string
  needsDataDirArg: boolean
  recommendedArgs: string[]
  catalogStatus: CatalogStatus
  projectSummary: {
    name: string
    revision: number
    source: string
    activeSceneId: string
    openScenes: number
    hasTerrain: boolean
    atmosphere: AtmosphereMode
    nodeCount: number
    definitionCount: number
    layers: Record<string, number>
    settings: SceneSettings
    unboundVisibleCount: number
    exportReady: boolean
  }
  activeSceneId: string
  workspaceSeq: number
  scenes: SceneTabSummary[]
  telemetry: McpTelemetry
  config: Record<ConfigFormat, string>
  tools: { name: string; description: string; inputSchema: Record<string, JsonValue> }[]
  resources: { uri: string; name: string; mimeType: string }[]
  prompts: { name: string; description: string; arguments: { name: string; required: boolean }[] }[]
}
export interface McpSelftestReport {
  protocolVersion: string | null
  toolCount: number
  resourceCount: number
  promptCount: number
  ok: boolean
  durationMs: number
  checks: { name: string; ok: boolean; durationMs: number; error?: string }[]
}
