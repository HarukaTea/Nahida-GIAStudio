export type Vec2 = [number, number]
export type Vec3 = [number, number, number]
export type Vec4 = [number, number, number, number]

export interface VfxTag {
  id: number
  name: string
  group: string
}

export interface VfxStats {
  particleSystems: number
  meshRenderers: number
  trailRenderers: number
  lineRenderers: number
  materials: number
}

export interface VfxCatalogItem {
  id: number
  effectName: string
  name: string
  duration?: number | null
  isLoop: boolean
  scalable: boolean
  notRecommendedScale: boolean
  sourceGroup: string
  tagIds: number[]
  tags: string[]
  loadCost?: number | null
  memoryCost?: number | null
  iconName: string
  iconPath: string
  hasVfx: boolean
  vfxUrl: string | null
  thumbUrl: string | null
  vfxStats?: VfxStats
}

export interface VfxCatalogResponse {
  schema: string
  gameVersion: string
  generatedAt: string
  stats: {
    totalEffects: number
    readyEffects: number
    thumbsCount: number
    texturesCount: number
    meshesCount: number
  }
  tags: VfxTag[]
  effects: VfxCatalogItem[]
}

export interface VfxMinMaxCurve {
  state: number // 0=Constant, 1=Curve, 2=TwoCurves, 3=TwoConstants
  scalar: number
  minScalar?: number
  maxCurve?: number[][] // [t, v, inSlope, outSlope][]
  minCurve?: number[][]
}

export interface VfxGradient {
  mode: number
  colorKeys: number[][] // [t, r, g, b][]
  alphaKeys: number[][] // [t, a][]
}

export interface VfxMinMaxGradient {
  state: number // 0=Color, 1=Gradient, 2=TwoColors, 3=TwoGradients, 4=RandomColor
  minColor?: Vec4
  maxColor?: Vec4
  minGradient?: VfxGradient
  maxGradient?: VfxGradient
}

export interface VfxBurst {
  time: number
  count: VfxMinMaxCurve
  cycles: number
  interval: number
}

export interface VfxParticleSystem {
  duration: number
  simSpeed: number
  looping: boolean
  prewarm: boolean
  playOnAwake: boolean
  startDelay?: VfxMinMaxCurve
  worldSpace: boolean
  scalingMode: number
  maxParticles: number
  startLifetime?: VfxMinMaxCurve
  startSpeed?: VfxMinMaxCurve
  startColor?: VfxMinMaxGradient
  size3D: boolean
  startSize?: VfxMinMaxCurve
  startSizeY?: VfxMinMaxCurve
  startSizeZ?: VfxMinMaxCurve
  rotation3D: boolean
  startRotation?: VfxMinMaxCurve
  startRotationX?: VfxMinMaxCurve
  startRotationY?: VfxMinMaxCurve
  randomizeRotDir: number
  gravityModifier?: VfxMinMaxCurve
  shape?: {
    type: number
    angle: number
    length: number
    radius: number
    radiusThickness: number
    donutRadius: number
    arc: number
    box: Vec3
    pos: Vec3
    rot: Vec3
    scale: Vec3
    alignToDirection: boolean
    randomDir: number
    sphericalDir: number
    randomPos: number
    meshId?: string | null
  }
  emission?: {
    rateOverTime?: VfxMinMaxCurve
    rateOverDistance?: VfxMinMaxCurve
    bursts?: VfxBurst[]
  }
  sizeOverLifetime?: {
    separateAxes: boolean
    x?: VfxMinMaxCurve
    y?: VfxMinMaxCurve
    z?: VfxMinMaxCurve
  }
  rotationOverLifetime?: {
    separateAxes: boolean
    x?: VfxMinMaxCurve
    y?: VfxMinMaxCurve
    z?: VfxMinMaxCurve
  }
  colorOverLifetime?: VfxMinMaxGradient
  uv?: {
    mode: number
    tilesX: number
    tilesY: number
    animType: number
    rowIndex: number
    cycles: number
    flipU: number
    flipV: number
    frameOverTime?: VfxMinMaxCurve
    startFrame?: VfxMinMaxCurve
  }
  velocityOverLifetime?: {
    worldSpace: boolean
    x?: VfxMinMaxCurve
    y?: VfxMinMaxCurve
    z?: VfxMinMaxCurve
    orbitalX?: VfxMinMaxCurve
    orbitalY?: VfxMinMaxCurve
    orbitalZ?: VfxMinMaxCurve
    radial?: VfxMinMaxCurve
    speedModifier?: VfxMinMaxCurve
  }
  forceOverLifetime?: {
    worldSpace: boolean
    x?: VfxMinMaxCurve
    y?: VfxMinMaxCurve
    z?: VfxMinMaxCurve
  }
  limitVelocity?: {
    dampen: number
    mag?: VfxMinMaxCurve
  }
  noise?: {
    strength?: VfxMinMaxCurve
    frequency: number
    scrollSpeed?: VfxMinMaxCurve
  }
}

export interface VfxParticleRenderer {
  renderMode: number // 0=Billboard, 1=Stretched, 2=Horizontal, 3=Vertical, 4=Mesh, 5=None
  sortMode: number
  alignment: number
  lengthScale: number
  velocityScale: number
  cameraVelocityScale: number
  minSize: number
  maxSize: number
  normalDirection: number
  pivot: Vec3
  materialId?: string | null
  trailMaterialId?: string | null
  meshIds: string[]
}

export interface VfxMeshRenderer {
  meshId: string
  materialIds: string[]
}

export interface VfxTrailRenderer {
  time: number
  widthMultiplier: number
  widthCurve?: number[][]
  colorGradient?: VfxGradient
  materialId?: string | null
}

export interface VfxLineRenderer {
  positions: Vec3[]
  widthMultiplier: number
  widthCurve?: number[][]
  colorGradient?: VfxGradient
  worldSpace: boolean
  loop: boolean
  materialId?: string | null
}

export interface VfxNode {
  name: string
  active: boolean
  pos: Vec3
  rot: Vec4
  scale: Vec3
  particleSystem?: VfxParticleSystem
  particleRenderer?: VfxParticleRenderer
  meshRenderer?: VfxMeshRenderer
  trailRenderer?: VfxTrailRenderer
  lineRenderer?: VfxLineRenderer
  children?: VfxNode[]
}

export interface VfxTexSlot {
  texId: string
  scale: Vec2
  offset: Vec2
}

export interface VfxMaterialDef {
  name: string
  shader: string
  textures: Record<string, VfxTexSlot>
  floats: Record<string, number>
  colors: Record<string, Vec4>
}

export interface VfxPackage {
  schema: string
  effectName: string
  id: number
  name: string
  duration: number
  isLoop: boolean
  stats: VfxStats
  materials: Record<string, VfxMaterialDef>
  root: VfxNode
}

export interface VfxMeshData {
  name: string
  vc: number
  p: number[]
  n?: number[]
  uv?: number[]
  c?: number[]
  i: number[]
}

export type VfxEnvPreset = 'studio-dark' | 'studio-gray' | 'teyvat-day' | 'teyvat-night'

export interface VfxHierarchyItem {
  path: string
  name: string
  depth: number
  active: boolean
  visible: boolean
  hasParticleSystem: boolean
  hasMeshRenderer: boolean
  hasTrail: boolean
  hasLine: boolean
  renderMode?: number
  materialId?: string | null
  activeParticles: number
  maxParticles: number
}

export interface VfxPlaybackTelemetry {
  time: number
  duration: number
  playing: boolean
  speed: number
  loopOverride: boolean
  totalParticles: number
  emitterCount: number
  fps: number
}
