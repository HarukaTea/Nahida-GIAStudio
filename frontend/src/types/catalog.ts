import type { Vec3 } from './scene'

export interface RockMaterialSpec {
  stoneTint?: [number, number, number]
  medTex?: string
  medST?: [number, number, number, number]
  medTint?: [number, number, number]
  medDarken?: number
  grassTex?: string
  grassST?: [number, number, number, number]
  grassTint?: [number, number, number]
  projOffset?: number
  projSoft?: number
}
export interface CatalogAsset {
  id: string
  name: string
  desc?: string
  category: string
  internalName: string
  aliases: { id: string; name: string }[]
  templateId: number | null
  tags: string[]
  dimensions: Vec3
  triangles: number
  modelUrl: string | null
  thumbUrl?: string | null
  glb: string | null
  warnings: string[]
  primitive: string | null
  exportable: boolean
  userBinding?: boolean
  previewOffset?: Vec3
  previewMaterial?: string
  previewNote?: string
  rockMaterial?: RockMaterialSpec
}
export interface CatalogStatus {
  total: number
  ready: number
  libraryAvailable: boolean
  assetRoot: string
  bindingWarning?: string
}
