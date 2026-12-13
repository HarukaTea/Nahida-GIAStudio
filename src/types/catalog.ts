import type { Vec3 } from './scene'

export interface CatalogAsset {
  id: string
  name: string
  category: string
  internalName: string
  aliases: { id: string; name: string }[]
  templateId: number | null
  tags: string[]
  dimensions: Vec3
  triangles: number
  modelUrl: string | null
  glb: string | null
  warnings: string[]
  primitive: string | null
  exportable: boolean
  userBinding?: boolean
  previewOffset?: Vec3
  previewMaterial?: string
  previewNote?: string
}
export interface CatalogStatus {
  total: number
  ready: number
  libraryAvailable: boolean
  assetRoot: string
}
