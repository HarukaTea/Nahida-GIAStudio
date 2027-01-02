import * as THREE from 'three'
import { t } from '../i18n'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { clone as cloneSkeleton } from 'three/addons/utils/SkeletonUtils.js'
import { unknownProxy } from './scene-effects'
import { getFillMaterialTextures } from './fillMaterials'
import { applyRockMaterial } from './rockMaterials'
import type { SceneNode, DecorationNode, NodeAppearance, CatalogAsset, CustomDefinition, Vec3 } from '../types'
export const MAX_GROUP_DEPTH = 8
type Definitions = Record<string, CustomDefinition>
type Appearance = NodeAppearance & { decorations?: DecorationNode[]; modelVisible?: boolean }
interface ModelEntry {
  key: string
  refs: number
  base?: THREE.Object3D
  promise: Promise<THREE.Object3D>
}
// An ID can outlive several versions of a GLB. Include the catalog settings
// applied to the loaded scene before cloning, but not labels or bindings.
export function modelVisualKey(a: CatalogAsset) {
  return JSON.stringify([a.primitive, a.modelUrl, a.previewOffset, a.previewMaterial, a.rockMaterial])
}
const deg = THREE.MathUtils.radToDeg,
  rad = THREE.MathUtils.degToRad
export function applyTransform(o: THREE.Object3D, n: Pick<SceneNode, 'position' | 'rotation' | 'scale' | 'visible' | 'name'>) {
  o.position.fromArray(n.position)
  o.rotation.set(rad(n.rotation[0]), rad(n.rotation[1]), rad(n.rotation[2]), 'ZYX')
  o.scale.fromArray(n.scale)
  o.visible = n.visible !== false
  o.name = n.name
  o.updateMatrixWorld(true)
}
export function readTransform(o: THREE.Object3D): Pick<SceneNode, 'position' | 'rotation' | 'scale'> {
  const e = new THREE.Euler().setFromQuaternion(o.quaternion, 'ZYX')
  return {
    position: o.position.toArray(),
    rotation: [deg(e.x), deg(e.y), deg(e.z)],
    scale: o.scale.toArray().map((x) => Math.max(0.001, x)) as Vec3,
  }
}

/** Convert between editor world space and an entity's local space without losing shear or scale. */
export function childTransform(parent: SceneNode, child: DecorationNode, space: 'local' | 'world') {
  const base = new THREE.Object3D(), part = new THREE.Object3D()
  applyTransform(base, parent)
  applyTransform(part, child)
  if (space === 'local') base.matrix.invert()
  const matrix = base.matrix.multiply(part.matrix)
  const [x, y, z] = [0, 1, 2].map((i) => new THREE.Vector3().setFromMatrixColumn(matrix, i).normalize())
  if (Math.max(Math.abs(x.dot(y)), Math.abs(x.dot(z)), Math.abs(y.dot(z))) > 1e-5)
    throw new Error(t('该操作会产生剪切变形，请先改为等比缩放', 'This operation would introduce shear. Switch to uniform scaling first.'))
  matrix.decompose(part.position, part.quaternion, part.scale)
  if (part.position.toArray().some((v) => !Number.isFinite(v) || Math.abs(v) > 1e6) ||
      part.scale.toArray().some((v) => !Number.isFinite(v) || v < 0.001 - 1e-12 || v > 1e4 + 1e-8))
    throw new Error(t('转换后的位置或缩放超出工程范围，请先调整物件变换', 'Resulting position or scale is out of project bounds. Adjust object transforms first.'))
  part.scale.clampScalar(0.001, 1e4)
  return readTransform(part)
}

export function createModelLibrary(assets: Map<string, CatalogAsset>, definitions: () => Definitions) {
  let disposed = false
  const loader = new GLTFLoader(),
    assetCache = new Map<string, ModelEntry>(),
    idleModels = new Map<string, ModelEntry>()
  const modelOwners = new WeakMap<THREE.Object3D, ModelEntry>(),
    ownedMaterials = new WeakMap<THREE.Object3D, THREE.Material[]>()
  function primitive(kind: string | null, color?: string | null) {
    let g
    const m = new THREE.MeshStandardMaterial({ color: color || '#a4ae8e', roughness: 0.8, metalness: 0 })
    if (kind === 'sphere') g = new THREE.SphereGeometry(0.5, 24, 16)
    else if (kind === 'plane') {
      g = new THREE.PlaneGeometry(1, 1)
      g.rotateX(-Math.PI / 2)
      m.side = THREE.DoubleSide
    } else if (kind === 'cylinder' || kind === 'wirecylinder') g = new THREE.CylinderGeometry(0.5, 0.5, 1, 32)
    else if (kind === 'cone') g = new THREE.ConeGeometry(0.5, 1, 32)
    else if (kind?.startsWith('prism')) g = new THREE.CylinderGeometry(0.5, 0.5, 1, Number(kind.slice(-1)))
    else if (kind?.startsWith('pyramid')) g = new THREE.ConeGeometry(0.5, 1, Number(kind.slice(-1)))
    else g = new THREE.BoxGeometry(1, 1, 1)
    if (kind?.startsWith('wire')) {
      const edges = new THREE.EdgesGeometry(g)
      g.dispose()
      m.dispose()
      return new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color: color || '#879a78' }))
    }
    return new THREE.Mesh(g, m)
  }
  function collectTextures(material: THREE.Material, textures: Set<THREE.Texture>) {
    for (const value of Object.values(material))
      if (value instanceof THREE.Texture && !value.userData?.sharedFillTexture) textures.add(value)
  }
  function disposeTree(root: THREE.Object3D) {
    const geometries = new Set<THREE.BufferGeometry>(),
      materials = new Set<THREE.Material>(),
      textures = new Set<THREE.Texture>()
    root.traverse((o) => {
      if (o instanceof THREE.SkinnedMesh) o.skeleton.dispose()
      if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) geometries.add(o.geometry)
      if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments || o instanceof THREE.Sprite) {
        for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
          materials.add(m)
          collectTextures(m, textures)
        }
      }
    })
    textures.forEach((t) => t.dispose())
    materials.forEach((m) => m.dispose())
    geometries.forEach((g) => g.dispose())
  }
  function prepareModelPreview(root: THREE.Object3D, a: CatalogAsset) {
    if (
      Array.isArray(a.previewOffset) &&
      a.previewOffset.length === 3 &&
      a.previewOffset.every(Number.isFinite)
    )
      root.position.sub(new THREE.Vector3(...a.previewOffset))
    if (a.previewMaterial === 'water') {
      const previous = new Set<THREE.Material>(),
        textures = new Set<THREE.Texture>(),
        water = new THREE.MeshStandardMaterial({
          color: '#4b9b9f',
          transparent: true,
          opacity: 0.66,
          roughness: 0.24,
          metalness: 0.02,
          depthWrite: false,
          side: THREE.DoubleSide,
        })
      water.userData.water = true
      root.traverse((x) => {
        if (!(x instanceof THREE.Mesh)) return
        for (const m of (Array.isArray(x.material) ? x.material : [x.material]).filter(Boolean))
          previous.add(m)
        x.material = water
      })
      for (const m of previous) {
        collectTextures(m, textures)
        m.dispose()
      }
      textures.forEach((t) => t.dispose())
    }
    if (a.rockMaterial) {
      const seen = new Set<THREE.Material>()
      root.traverse((x) => {
        if (!(x instanceof THREE.Mesh)) return
        for (const m of Array.isArray(x.material) ? x.material : [x.material]) {
          if (m instanceof THREE.MeshStandardMaterial && !seen.has(m)) {
            seen.add(m)
            applyRockMaterial(m, a.rockMaterial!)
          }
        }
      })
    }
    let skinned = false
    root.traverse((x) => {
      if (x instanceof THREE.SkinnedMesh) skinned = true
      if (x instanceof THREE.Mesh && !x.geometry.boundingBox) x.geometry.computeBoundingBox()
      if (x instanceof THREE.Mesh && !x.geometry.boundingSphere) x.geometry.computeBoundingSphere()
    })
    root.userData.skinned = skinned
    root.updateMatrixWorld(true)
    return root
  }
  function acquireModel(a: CatalogAsset) {
    const key = modelVisualKey(a)
    let entry = assetCache.get(key)
    if (!entry) {
      const pending: ModelEntry = {
        key,
        refs: 0,
        promise: loader
          .loadAsync(a.modelUrl!)
          .then((g) => (pending.base = prepareModelPreview(g.scene, a)))
          .catch((e) => {
            assetCache.delete(key)
            throw new Error(t(`无法载入 ${a.name}（${a.id}）：${e.message}`, `Failed to load ${a.name} (${a.id}): ${e.message}`))
          }),
      }
      entry = pending
      assetCache.set(key, entry)
    }
    idleModels.delete(key)
    entry.refs++
    trimModelCache()
    return entry
  }
  function trimModelCache() {
    while (assetCache.size > 48 && idleModels.size) {
      const [key, entry] = idleModels.entries().next().value!
      idleModels.delete(key)
      assetCache.delete(key)
      disposeTree(entry.base!)
    }
  }
  function releaseModelEntry(entry: ModelEntry) {
    if (--entry.refs === 0 && entry.base) {
      if (disposed) {
        disposeTree(entry.base)
        return
      }
      idleModels.set(entry.key, entry)
      trimModelCache()
    }
  }
  function resolveDecorationAppearance(parent: Appearance, dec: DecorationNode): Appearance {
    const out: Appearance = { ...dec }
    const parentHasColor = Boolean(parent.color || parent.tint || (parent.opacity ?? 100) !== 100)
    if (parent.colorOverrideDecorations && parentHasColor) {
      out.color = parent.color
      out.tint = parent.tint || parent.color
      out.opacity = parent.opacity
      out.colorMode = parent.colorMode
    }
    if (parent.materialOverrideDecorations && parent.customMaterialEnabled) {
      out.customMaterialEnabled = true
      out.fillMaterial = parent.fillMaterial ?? 6710
    }
    if (parent.finishOverrideDecorations && parent.customFinishEnabled) {
      out.customFinishEnabled = true
      out.metallic = parent.metallic
      out.smoothness = parent.smoothness
      out.finishMode = parent.finishMode
    }
    return out
  }
  async function attachDecorations(
    baseVisual: THREE.Object3D,
    appearance: Appearance,
    defs: Definitions,
    depth: number,
  ): Promise<THREE.Object3D> {
    const decs = appearance.decorations?.filter((d) => d.visible !== false)
    if (!decs?.length) return baseVisual
    const group = new THREE.Group()
    group.userData.customVisual = true
    group.add(baseVisual)
    const results = await Promise.allSettled(
      decs.map(async (d) => {
        const wrapper = new THREE.Group()
        applyTransform(wrapper, d)
        group.add(wrapper)
        const eff = resolveDecorationAppearance(appearance, d)
        if (eff.decorations?.length) throw new Error(t('装饰物不能嵌套挂接其他装饰物', 'Decorations cannot have nested child decorations'))
        // Decorations attach to an entity without adding another group level.
        wrapper.add(await visual(d.assetId, eff.color, defs, depth, eff))
      }),
    )
    const failed = results.find((r) => r.status === 'rejected')
    if (failed) {
      releaseVisual(group)
      throw failed.reason
    }
    return group
  }
  async function visual(
    assetId: string,
    color?: string | null,
    defs = definitions(),
    depth = 0,
    appearance: Appearance = {},
    target: 'preview' | 'glb' = 'preview',
  ): Promise<THREE.Object3D> {
    if (depth > MAX_GROUP_DEPTH) throw new Error(t('组合层级过深', 'Group nesting is too deep'))
    const d = defs[assetId]
    if (d) {
      const group = new THREE.Group()
      group.userData.customVisual = true
      const results = await Promise.allSettled(
        d.components.map(async (c) => {
          if (c.visible === false) return
          const wrapper = new THREE.Group()
          applyTransform(wrapper, c)
          group.add(wrapper)
          const child = await visual(c.assetId, c.color, defs, depth + 1, c, target)
          wrapper.add(child)
          if (target === 'glb') wrapper.visible = child.visible
        }),
      )
      const failed = results.find((r) => r.status === 'rejected')
      if (failed) {
        releaseVisual(group)
        throw failed.reason
      }
      if (target === 'glb') group.visible = group.children.some((child) => child.visible)
      return attachDecorations(group, appearance, defs, depth)
    }
    if (target === 'glb' && appearance.modelVisible === false) {
      // The translucent base is an editing aid. Its decorations keep the host's
      // transform and appearance overrides, even if the base mesh is unavailable.
      const hidden = new THREE.Group()
      hidden.visible = false
      return attachDecorations(hidden, appearance, defs, depth)
    }
    const a = assets.get(assetId)
    if (!a && assetId.startsWith('template:')) {
      const proxy = unknownProxy(assetId)
      customizeMaterials(proxy, appearance, false, false)
      return attachDecorations(proxy, appearance, defs, depth)
    }
    if (!a) throw new Error(t('未找到资产 ' + assetId, 'Asset not found: ' + assetId))
    if (a.primitive || !a.modelUrl) {
      const v = primitive(a.primitive, color || appearance.tint)
      v.userData.ownedGeometry = true
      customizeMaterials(v, appearance, false, true)
      return attachDecorations(v, appearance, defs, depth)
    }
    const entry = acquireModel(a)
    try {
      const base = await entry.promise
      const v = base.userData.skinned ? cloneSkeleton(base) : base.clone(true)
      customizeMaterials(v, appearance, true, false)
      modelOwners.set(v, entry)
      // The decoration group owns v now and releases it on an attachment failure.
      return attachDecorations(v, appearance, defs, depth)
    } catch (error) {
      releaseModelEntry(entry)
      throw error
    }
  }
  function hasMaterialCustomization(node: Appearance, isPrimitive: boolean) {
    return Boolean(
      (!isPrimitive && node.tint) ||
      (node.opacity ?? 100) < 100 ||
      node.modelVisible === false ||
      node.customMaterialEnabled ||
      node.customFinishEnabled,
    )
  }
  function customizeMaterials(root: THREE.Object3D, node: Appearance, shared: boolean, isPrimitive = false) {
    if (!hasMaterialCustomization(node, isPrimitive)) return
    const copies = new Map<THREE.Material, THREE.Material>()
    function apply(original: THREE.Material) {
      let m = original
      if (shared) {
        const copy = copies.get(m)
        if (copy) return copy
        m = original.clone()
        copies.set(original, m)
      }
      if (node.customMaterialEnabled && m instanceof THREE.MeshStandardMaterial) {
        delete m.userData.rockMaterial
        const fill = node.fillMaterial ?? 6710
        const preset = getFillMaterialTextures(fill)
        if (preset) {
          m.map = preset.map
          m.bumpMap = preset.bumpMap
          m.bumpScale = preset.bumpScale
          m.emissiveMap = preset.emissiveMap ?? null
          m.roughnessMap = preset.roughnessMap ?? null
          m.color.set(preset.color)
          m.emissive.set(preset.emissive)
          m.emissiveIntensity = preset.emissiveIntensity
          m.roughness = preset.roughness
          m.metalness = preset.metalness
          m.envMapIntensity = 1.25
        } else {
          m.map = null
          m.color.set('#b4b8c2')
        }
        m.needsUpdate = true
      }
      const activeColor = isPrimitive ? node.color : node.tint
      if (activeColor && 'color' in m && m.color instanceof THREE.Color) {
        if (!isPrimitive || node.customMaterialEnabled) {
          const mode = node.colorMode || 'override'
          if (mode === 'multiply') {
            m.color.multiply(new THREE.Color(activeColor))
          } else {
            if ('map' in m && m.map) {
              ;(m as THREE.MeshStandardMaterial).map = null
              m.needsUpdate = true
            }
            m.color.set(activeColor)
          }
        }
      }
      if (node.customFinishEnabled && m instanceof THREE.MeshStandardMaterial) {
        const metal = Math.min(1, Math.max(0, (node.metallic ?? 0) / 100))
        const smooth = Math.min(1, Math.max(0, (node.smoothness ?? 0) / 100))
        if (node.finishMode === 'add') {
          m.metalness = Math.min(1, Math.max(0, m.metalness + metal))
          const curSmooth = 1 - m.roughness
          m.roughness = Math.min(1, Math.max(0, 1 - Math.min(1, curSmooth + smooth)))
        } else {
          m.roughnessMap = null
          m.metalness = metal
          m.roughness = Math.min(1, Math.max(0, 1 - smooth))
        }
        m.envMapIntensity = 1.4
        m.userData.customFinish = true
        m.needsUpdate = true
      }
      if (node.opacity !== undefined && node.opacity < 100) {
        m.opacity *= node.opacity / 100
        m.transparent = true
        m.depthWrite = false
      }
      if (node.modelVisible === false) {
        m.opacity = Math.min(m.opacity, 0.25)
        m.transparent = true
        m.depthWrite = false
      }
      if (shared && !node.customMaterialEnabled && m instanceof THREE.MeshStandardMaterial && m.userData.rockMaterial) {
        applyRockMaterial(m, m.userData.rockMaterial)
      }
      return m
    }
    root.traverse((o) => {
      if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments)
        o.material = Array.isArray(o.material) ? o.material.map(apply) : apply(o.material)
    })
    if (shared) ownedMaterials.set(root, [...copies.values()])
  }
  function releaseVisual(o: THREE.Object3D) {
    ownedMaterials.get(o)?.forEach((m) => m.dispose())
    const entry = modelOwners.get(o)
    if (entry) {
      o.traverse((child) => {
        if (child instanceof THREE.SkinnedMesh) child.skeleton.dispose()
      })
      modelOwners.delete(o)
      releaseModelEntry(entry)
      return
    }
    if (o.userData.ownedGeometry) {
      disposeTree(o)
      return
    }
    for (const child of o.children) releaseVisual(child)
  }

  return {
    visual,
    releaseVisual,
    dispose() {
      disposed = true
      for (const entry of idleModels.values()) if (entry.base) disposeTree(entry.base)
      idleModels.clear()
      assetCache.clear()
    },
  }
}
