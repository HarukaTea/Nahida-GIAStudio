import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { clone as cloneSkeleton } from 'three/addons/utils/SkeletonUtils.js'
import { unknownProxy } from './scene-effects'
import type { SceneNode, CatalogAsset, CustomDefinition, Vec3 } from '../types'
type Definitions = Record<string, CustomDefinition>
type Appearance = Pick<SceneNode, 'tint' | 'opacity'>
interface ModelEntry {
  id: string
  refs: number
  base?: THREE.Object3D
  promise: Promise<THREE.Object3D>
}
const deg = THREE.MathUtils.radToDeg,
  rad = THREE.MathUtils.degToRad
export function applyTransform(o: THREE.Object3D, n: SceneNode) {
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
    for (const value of Object.values(material)) if (value instanceof THREE.Texture) textures.add(value)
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
    let entry = assetCache.get(a.id)
    if (!entry) {
      const pending: ModelEntry = {
        id: a.id,
        refs: 0,
        promise: loader
          .loadAsync(a.modelUrl!)
          .then((g) => (pending.base = prepareModelPreview(g.scene, a)))
          .catch((e) => {
            assetCache.delete(a.id)
            throw new Error(`无法载入 ${a.name}（${a.id}）：${e.message}`)
          }),
      }
      entry = pending
      assetCache.set(a.id, entry)
    }
    idleModels.delete(a.id)
    entry.refs++
    trimModelCache()
    return entry
  }
  function trimModelCache() {
    while (assetCache.size > 48 && idleModels.size) {
      const [id, entry] = idleModels.entries().next().value!
      idleModels.delete(id)
      assetCache.delete(id)
      disposeTree(entry.base!)
    }
  }
  function releaseModelEntry(entry: ModelEntry) {
    if (--entry.refs === 0 && entry.base) {
      if (disposed) {
        disposeTree(entry.base)
        return
      }
      idleModels.set(entry.id, entry)
      trimModelCache()
    }
  }
  async function visual(
    assetId: string,
    color?: string | null,
    defs = definitions(),
    depth = 0,
    appearance: Appearance = {},
  ): Promise<THREE.Object3D> {
    if (depth > 8) throw new Error('组合层级过深')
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
          wrapper.add(await visual(c.assetId, c.color, defs, depth + 1, c))
        }),
      )
      const failed = results.find((r) => r.status === 'rejected')
      if (failed) {
        releaseVisual(group)
        throw failed.reason
      }
      return group
    }
    const a = assets.get(assetId)
    if (!a && assetId.startsWith('template:')) {
      const proxy = unknownProxy(assetId)
      customizeMaterials(proxy, appearance, false)
      return proxy
    }
    if (!a) throw new Error('未找到资产 ' + assetId)
    if (a.primitive || !a.modelUrl) {
      const v = primitive(a.primitive, color || appearance.tint)
      v.userData.ownedGeometry = true
      customizeMaterials(v, { opacity: appearance.opacity }, false)
      return v
    }
    const entry = acquireModel(a)
    try {
      const base = await entry.promise
      const v = base.userData.skinned ? cloneSkeleton(base) : base.clone(true)
      customizeMaterials(v, appearance, true)
      modelOwners.set(v, entry)
      return v
    } catch (error) {
      releaseModelEntry(entry)
      throw error
    }
  }
  function customizeMaterials(root: THREE.Object3D, node: Appearance, shared: boolean) {
    if (!node.tint && (node.opacity ?? 100) === 100) return
    const copies = new Map<THREE.Material, THREE.Material>()
    function apply(original: THREE.Material) {
      let m = original
      if (shared) {
        const copy = copies.get(m)
        if (copy) return copy
        m = original.clone()
        copies.set(original, m)
      }
      if (node.tint && 'color' in m && m.color instanceof THREE.Color)
        m.color.multiply(new THREE.Color(node.tint))
      if (node.opacity !== undefined && node.opacity < 100) {
        m.opacity *= node.opacity / 100
        m.transparent = true
        m.depthWrite = false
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
    async loadCharacter() {
      const { scene, asset } = await loader.loadAsync('/api/character-preview.glb')
      scene.userData.ownedGeometry = true
      return { model: scene, credit: asset.copyright || '' }
    },
    releaseVisual,
    dispose() {
      disposed = true
      for (const entry of idleModels.values()) if (entry.base) disposeTree(entry.base)
      idleModels.clear()
      assetCache.clear()
    },
  }
}
