import type { Vec3 } from './scene'

export interface ExportBlockedItem {
  id: string
  name: string
  assetId: string
  componentId?: string
  position?: Vec3
}
export interface GiaExportPayload {
  url: string
  filename: string
  giaFile?: string
  giaUrl: string
  report: {
    tool: string
    version: string
    sceneName: string
    createdAt: string
    sha256: string
    coordinates: { editor: string; gia: string; mapping: string }
    groups: {
      name: string
      parent_id: number
      position: Vec3
      rotation: Vec3
      scale: Vec3
      decoration_count: number
    }[]
    exportMode: 'static_entities' | 'decorations'
    antiZFight?: {
      before: number
      after: number
      exposedBefore: number
      exposedAfter: number
      adjusted: number
      grid?: { exposedBefore: number; exposedAfter: number }
    }
    visibleObjects: number
    staticEntities: number
    dynamicEntities: number
    decorationComponents: number
    expandedComponents: number
    checks: {
      fileStructure: 'passed'
      nativeIdDomains: 'passed'
      parentChildLinks: 'passed'
      worldTransforms: 'passed' | 'not_checked'
      expectedCoordinateSpace: string
      coordinateConversion: 'passed' | 'not_checked'
      maxTransformError: number
      parents: number
      components: number
      nativeEditorValidation: 'pending'
      entities?: number
      staticEntities?: number
      independentDecoder?: boolean
      nativeTemplateReferences?: 'passed'
      staticAndInitialCreation?: 'passed'
      collisionAndColor?: 'passed'
      rangeDefaults?: 'passed'
      decorationCount?: number
      decorations?: number
      measuredLoadReduction?: 'pending'
      records?: {
        index: number
        entityId: number
        templateId: number
        name: string
        static: boolean
        initialCreation: boolean
        collision: boolean
        climb: boolean
        customColor: boolean
        color: number | null
        opacity: number | null
        outOfRangeRun: boolean
        outOfRangeDisplay: number
        position: Vec3
        rotation: Vec3
        scale: Vec3
      }[]
    }
    userBindings: { assetId: string; name: string; templateId: number }[]
    notes: string[]
  }
}
