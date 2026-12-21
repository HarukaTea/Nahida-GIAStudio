import type { AtmosphereMode } from './shading'

export type Vec3 = [number, number, number]
export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue }
export type ToolMode = 'translate' | 'rotate' | 'scale' | 'select'
export type SpecialSelection = 'terrain' | 'lighting' | null
export type ColorBlendMode = 'override' | 'multiply'
export type FinishApplyMode = 'override' | 'add'

export interface NodeAppearance {
  color?: string | null
  tint?: string | null
  opacity?: number
  colorOverrideDecorations?: boolean
  colorMode?: ColorBlendMode
  customMaterialEnabled?: boolean
  materialOverrideDecorations?: boolean
  fillMaterial?: number | null
  customFinishEnabled?: boolean
  finishOverrideDecorations?: boolean
  finishMode?: FinishApplyMode
  metallic?: number
  smoothness?: number
}

export interface DecorationNode extends NodeAppearance {
  id: string
  assetId: string
  name: string
  position: Vec3
  rotation: Vec3
  scale: Vec3
  visible: boolean
  collision?: boolean
  climb?: boolean
}

export interface SceneNode extends NodeAppearance {
  id: string
  assetId: string
  name: string
  position: Vec3
  rotation: Vec3
  scale: Vec3
  visible: boolean
  locked: boolean
  layer: string
  collision?: boolean
  climb?: boolean
  modelVisible?: boolean
  decorations?: DecorationNode[]
}
export interface CustomDefinition {
  id?: string
  name: string
  origin?: string
  prompt?: string
  description?: string
  components: SceneNode[]
}
export interface TerrainCell {
  gx: number
  gz: number
  x: number
  z: number
  topY: number
  waterY: number
  layers: number
  biome: number
  surface: boolean
  water: boolean
  origin?: Vec3
}
export interface TerrainData {
  name: string
  visible: boolean
  cellSize: 5
  origin: Vec3
  cells: TerrainCell[]
  landCount: number
  waterCount: number
}
export interface GiaSourceInfo {
  filename: string
  gameVersion: string
  entityCount: number
  prefabCount: number
  decorationCount: number
  nodeCount: number
  terrainCellCount: number
}
export interface SceneSettings {
  snap: number
  rotateSnap: number
  moveStep?: number
  rotateSnapEnabled?: boolean
  groundHeight?: number
  atmosphere: AtmosphereMode
  grid?: boolean
  lampGlow?: boolean
}
export interface ProjectDocument {
  schema: 'nahidagia/1'
  name: string
  nodes: SceneNode[]
  definitions: Record<string, CustomDefinition>
  settings: SceneSettings
  design?: JsonValue
  terrain?: TerrainData
  giaSource?: GiaSourceInfo
}
