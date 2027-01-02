import * as THREE from 'three'
import { t } from '../i18n'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { TransformControls } from 'three/addons/controls/TransformControls.js'
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js'
import { viewportShading, usesSceneLighting, lampGlow, terrainRenderer } from './scene-effects'
import { genshinPost, type GenshinPost } from './genshinPost'
import { genshinLooks } from './genshinSky'
import { createModelLibrary, applyTransform, readTransform } from './modelLibrary'
import {
  project,
  selected,
  selectedNodes,
  nodeIndex as nodeMap,
  ui,
  catalog,
  assets,
  shadingOptions,
  setShading,
  select,
  edit,
  remember,
  markDirty,
  notify,
  showInspector,
  placeAsset,
  invalidateProject,
} from '../editor/useEditorStore'
import { download, safeName, messageOf } from '../api/client'
import type { AtmosphereMode, CatalogAsset, SceneNode, ProjectDocument, Vec3, ViewportCommand } from '../types'
const rad = THREE.MathUtils.degToRad
export function createViewport(viewport: HTMLElement, viewSelector: SVGSVGElement) {
  const {
    visual,
    releaseVisual,
    dispose: disposeLibrary,
  } = createModelLibrary(assets, () => project.value.definitions)
  const objects = new Map<string, THREE.Group>(),
    loads = new Map<string, Promise<void>>(),
    changedAssets = new Set<string>(),
    modelErrors = new Map<string, string>()
  let worldGeneration = 0,
    terrainLoading = false,
    statusFrame = 0,
    frame = 0
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(43, 1, 0.05, 1800)
  camera.position.set(57, 49, 62)
  const renderer = new THREE.WebGLRenderer({ antialias: true })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.7))
  renderer.outputColorSpace = THREE.SRGBColorSpace
  viewport.append(renderer.domElement)
  const world = new THREE.Group()
  world.name = 'NahidaGIAStudio'
  scene.add(world)
  const terrainGroup = new THREE.Group(),
    lamps = new THREE.Group()
  terrainGroup.name = 'Terrain'
  lamps.name = 'Lamp glow'
  scene.add(terrainGroup, lamps)
  const shading = viewportShading(renderer, scene, lamps)
  let post: GenshinPost | undefined
  function shadeTerrain(mesh: THREE.Object3D) {
    shading.apply(mesh, shadingOptions.value, { layer: mesh.name }, mesh.name === 'Water')
    shading.invalidateShadow()
    requestRender()
  }
  const terrainView = terrainRenderer(
    terrainGroup,
    (id) => visual(id, null, {}),
    releaseVisual,
    shadeTerrain,
    shading.restore,
  )
  let terrainJob: Promise<void> | undefined,
    lampFrame = 0
  const grid = new THREE.GridHelper(240, 120, '#585860', '#404047')
  grid.visible = false
  grid.position.y = -0.12
  grid.material.transparent = true
  grid.material.opacity = 0.55
  scene.add(grid)
  const orbit = new OrbitControls(camera, renderer.domElement)
  orbit.target.set(0, 1, 0)
  orbit.enableDamping = true
  orbit.dampingFactor = 0.1
  orbit.maxDistance = 650
  orbit.minDistance = 1
  orbit.mouseButtons = { LEFT: null, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.ROTATE }
  orbit.screenSpacePanning = true
  const gizmo = new TransformControls(camera, renderer.domElement)
  gizmo.setSize(0.8)
  gizmo.setColors('#e86a5e', '#7ec868', '#5ca8ff', '#f6c86d')
  scene.add(gizmo.getHelper())
  const pivot = new THREE.Object3D()
  scene.add(pivot)
  const boxes = new THREE.Group()
  scene.add(boxes)
  const ray = new THREE.Raycaster(),
    pointer = new THREE.Vector2(),
    ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)

  let pointerDown: { x: number; y: number; button: number; axis: string | null; shift: boolean } | null = null
  let dragSnapshot: ProjectDocument | null = null,
    multiStart: { origin: THREE.Vector3; nodes: { id: string; p: Vec3 }[] } | null = null
  let dragging = false,
    lastStats = 0,
    dirtyFrame = true,
    lastRenderMs = 0,
    lastInteractMs = 0,
    lastTriangles = 0,
    emaFrameMs = 16,
    drsActive = false
  function requestRender(interactive = false) {
    dirtyFrame = true
    if (interactive) lastInteractMs = performance.now()
  }
  orbit.addEventListener('change', () => requestRender(true))
  gizmo.addEventListener('change', () => requestRender(true))
  const onVisibilityChange = () => {
    if (!document.hidden) requestRender()
  }
  document.addEventListener('visibilitychange', onVisibilityChange)
  const canvas = renderer.domElement
  let viewMove: {
    nodes: SceneNode[]
    origin: THREE.Vector3
    depth: number
    anchor: THREE.Vector3
    plane: THREE.Plane
    minDepth: number
    maxDepth: number
    pixels: THREE.Vector2
    delta: THREE.Vector3
  } | null = null
  let canvasPointer: { x: number; y: number; buttons: number } | null = null
  const resize = new ResizeObserver(() => {
    const r = viewport.getBoundingClientRect()
    if (!r.width || !r.height) return
    camera.aspect = r.width / r.height
    camera.updateProjectionMatrix()
    renderer.setSize(r.width, r.height)
    requestRender()
  })
  resize.observe(viewport)
  function renderFrame() {
    post?.begin()
    renderer.render(scene, camera)
    const triangles = renderer.info.render.triangles
    post?.finish()
    return triangles
  }
  function animate(now: number) {
    frame = requestAnimationFrame(animate)
    if (document.hidden) return
    if (changedAssets.size && !dragging && !viewMove) refreshCatalog()
    const orbitMoved = !viewMove && orbit.update()
    if (orbitMoved) {
      dirtyFrame = true
      lastInteractMs = now
    }
    const interacting =
      Boolean(orbitMoved) || dragging || Boolean(viewMove) || Boolean(pointerDown) || now - lastInteractMs < 180
    if (post) {
      const heavy = lastTriangles > 220000 || emaFrameMs > 22
      if (interacting && heavy) {
        if (!drsActive) {
          drsActive = true
          post.setDynamicScale(0.75, true)
        }
      } else if (!interacting && drsActive) {
        drsActive = false
        post.setDynamicScale(1.0, false)
        dirtyFrame = true
        shading.frame(camera, orbit.target, now / 1000, true)
      }
    } else if (drsActive) {
      drsActive = false
    }
    if (!interacting && !dirtyFrame) {
      // Non-toon modes have no continuous animations: render strictly on demand (0% idle GPU).
      if (!post) return
      // Toon mode animates wind/clouds/water: cap idle refresh to ~30fps to save GPU power.
      if (now - lastRenderMs < 33) return
    }
    const prevMs = lastRenderMs
    lastRenderMs = now
    dirtyFrame = false
    shading.frame(camera, orbit.target, now / 1000)
    const triangles = renderFrame()
    lastTriangles = triangles
    if (interacting && prevMs > 0) {
      const dt = Math.min(100, Math.max(4, now - prevMs))
      emaFrameMs = emaFrameMs * 0.8 + dt * 0.2
    }
    updateViewSelector()
    if (now - lastStats > 700) {
      lastStats = now
      ui.cameraStatus = camera.position
        .toArray()
        .map((v, i) => ['X', 'Y', 'Z'][i] + ' ' + v.toFixed(1))
        .join('  ')
      ui.renderStats = t(`${(triangles / 1000).toFixed(0)}k 三角面`, `${(triangles / 1000).toFixed(0)}k tris`)
    }
  }
  frame = requestAnimationFrame(animate)
  const placeholderGeo = new THREE.EdgesGeometry(
    (() => {
      const g = new THREE.BoxGeometry(1, 1, 1)
      g.translate(0, 0.5, 0)
      return g
    })(),
  )
  placeholderGeo.computeBoundingBox()
  placeholderGeo.computeBoundingSphere()
  const placeholderMat = new THREE.LineBasicMaterial({ color: 0x8a8a92 }),
    placeholderErrMat = new THREE.LineBasicMaterial({ color: 0xe08a6b })
  function placeholder(a: CatalogAsset | undefined, error = false) {
    const line = new THREE.LineSegments(placeholderGeo, error ? placeholderErrMat : placeholderMat)
    line.scale.fromArray(a?.dimensions || [1, 1, 1])
    return line
  }
  function loadStatus() {
    const pending = loads.size + Number(terrainLoading)
    ui.loadStatus = pending
      ? t(`载入模型 ${pending}...`, `Loading models (${pending})...`)
      : modelErrors.size
        ? t(`${modelErrors.size} 个模型预览失败`, `${modelErrors.size} model preview(s) failed`)
        : t('模型已就绪', 'Models ready')
    ui.loadErrors = modelErrors.size ? [...modelErrors.values()].join('\n') : ''
    requestRender()
  }
  function scheduleLoadStatus() {
    if (!loads.size && !terrainLoading) {
      if (statusFrame) {
        cancelAnimationFrame(statusFrame)
        statusFrame = 0
      }
      loadStatus()
      return
    }
    if (!statusFrame)
      statusFrame = requestAnimationFrame(() => {
        statusFrame = 0
        loadStatus()
      })
  }
  function refreshCatalog(changes?: Set<string>) {
    changes?.forEach((id) => changedAssets.add(id))
    // Keep the object attached to the gizmo until the user finishes moving it.
    if (dragging || viewMove) return
    const affected = (n: SceneNode) =>
      changedAssets.has(n.assetId) || n.decorations?.some((d) => changedAssets.has(d.assetId))
    const definitions = Object.entries(project.value.definitions)
    let previous: number
    do {
      previous = changedAssets.size
      for (const [id, def] of definitions)
        if (!changedAssets.has(id) && def.components.some(affected)) changedAssets.add(id)
    } while (changedAssets.size !== previous)
    for (const n of project.value.nodes) {
      const object = objects.get(n.id)
      if (object && affected(n)) delete object.userData.signature
    }
    changedAssets.clear()
    syncWorld()
    updateGizmo()
  }
  function syncWorld(force = false) {
    if (!project.value) return
    requestRender()
    if (force) {
      worldGeneration++
      gizmo.detach()
      for (const o of objects.values()) {
        o.traverse(shading.restore)
        releaseVisual(o)
        world.remove(o)
      }
      objects.clear()
      loads.clear()
      modelErrors.clear()
    }
    for (const [id, o] of objects)
      if (!nodeMap.has(id)) {
        o.traverse(shading.restore)
        releaseVisual(o)
        world.remove(o)
        objects.delete(id)
        loads.delete(id)
        modelErrors.delete(id)
      }
    for (const n of project.value.nodes) {
      let o = objects.get(n.id)
      const signature = JSON.stringify([
        n.assetId,
        n.layer,
        n.color,
        n.tint,
        n.opacity,
        n.modelVisible,
        n.colorOverrideDecorations,
        n.colorMode,
        n.customMaterialEnabled,
        n.materialOverrideDecorations,
        n.fillMaterial,
        n.customFinishEnabled,
        n.finishOverrideDecorations,
        n.finishMode,
        n.metallic,
        n.smoothness,
        n.decorations || null,
        project.value.definitions[n.assetId] || null,
      ])
      if (o && o.userData.signature !== signature) {
        o.traverse(shading.restore)
        releaseVisual(o)
        world.remove(o)
        objects.delete(n.id)
        modelErrors.delete(n.id)
        o = undefined
      }
      if (!o) {
        o = new THREE.Group()
        o.userData.nodeId = n.id
        o.userData.signature = signature
        objects.set(n.id, o)
        world.add(o)
        const tmp = placeholder(assets.get(n.assetId))
        o.add(tmp)
        const gen = worldGeneration
        const target = o,
          promise = visual(n.assetId, n.color, project.value.definitions, 0, n)
            .then((v) => {
              if (gen !== worldGeneration || objects.get(n.id) !== target) {
                releaseVisual(v)
                return
              }
              shading.restore(tmp)
              target.remove(tmp)
              target.add(v)
              v.traverse((mesh) => shading.apply(mesh, shadingOptions.value, n))
              target.updateMatrixWorld(true)
              shading.invalidateShadow()
              modelErrors.delete(n.id)
              if (selected.value.has(n.id)) updateSelectionBox(n.id)
              scheduleLamps()
            })
            .catch((e) => {
              if (objects.get(n.id) !== target) return
              shading.restore(tmp)
              tmp.material = placeholderErrMat
              modelErrors.set(n.id, e.message)
              notify(e.message, true)
            })
            .finally(() => {
              if (loads.get(n.id) === promise) {
                loads.delete(n.id)
                if (!loads.size && usesSceneLighting(shadingOptions.value.mode)) updateEnvironment()
                scheduleLoadStatus()
              }
            })
        loads.set(n.id, promise)
      }
      applyTransform(o, n)
    }
    updateEnvironment()
    loadStatus()
    selectionBoxes()
  }
  function worldBounds(all = true) {
    const bounds = new THREE.Box3()
    for (const n of project.value.nodes) {
      const o = objects.get(n.id)
      if (o && o.visible && (all || selected.value.has(n.id))) bounds.expandByObject(o)
    }
    if (all && project.value.terrain?.visible) {
      const p = new THREE.Vector3()
      for (const c of project.value.terrain.cells) {
        const oy = (c.origin || project.value.terrain.origin)[1]
        bounds.expandByPoint(p.set(c.x - 2.5, oy - 0.1, c.z - 2.5))
        bounds.expandByPoint(p.set(c.x + 2.5, c.water ? c.waterY : c.topY, c.z + 2.5))
      }
    }
    return bounds
  }
  function scheduleLamps() {
    if (lampFrame || (!lamps.visible && !lamps.children.length)) return
    lampFrame = requestAnimationFrame(() => {
      lampFrame = 0
      updateLamps(project.value.settings.atmosphere)
    })
  }
  function updateLamps(mode: AtmosphereMode) {
    const previous = [...lamps.children]
    lamps.clear()
    if (lamps.visible && project.value.settings.lampGlow !== false)
      for (const n of project.value.nodes) {
        if (!n.visible || !/灯|lamp|lantern/i.test(n.name + ' ' + (assets.get(n.assetId)?.internalName || '')))
          continue
        const o = objects.get(n.id)
        const glow = o && lampGlow(o, mode === 'night', lamps.children.length < 4, post ? 3 : 1)
        if (glow) lamps.add(glow)
      }
    for (const g of previous) g.userData.dispose()
    requestRender()
  }
  function refreshShading(changeMaterials: boolean) {
    if (changeMaterials) {
      for (const [id, o] of objects)
        o.traverse((mesh) => shading.apply(mesh, shadingOptions.value, nodeMap.get(id)))
      terrainGroup.children.forEach(shadeTerrain)
    }
    updateEnvironment()
  }
  function updateEnvironment(mode = project.value.settings.atmosphere || 'studio', immediate = false) {
    const bounds = worldBounds()
    shading.illuminate(shadingOptions.value, mode, bounds)
    if (shadingOptions.value.mode === 'toon') {
      post ??= genshinPost(renderer, camera, shading.sky)
      post.options.outline = shadingOptions.value.outline
      post.options.bloom = shadingOptions.value.bloom !== false
      post.setLook(genshinLooks[mode], bounds.isEmpty() ? project.value.settings.groundHeight || 0 : bounds.min.y)
    } else if (post) {
      post.dispose()
      post = undefined
    }
    const job = terrainView.update(project.value.terrain || null, catalog.value)
    if (job !== terrainJob) {
      terrainJob = job
      terrainLoading = !!project.value.terrain
      job
        .catch((e) => {
          if (job === terrainJob) notify(e.message, true)
        })
        .finally(() => {
          if (job === terrainJob) {
            terrainLoading = false
            loadStatus()
          }
        })
    }
    const rendered = usesSceneLighting(shadingOptions.value.mode)
    const water = terrainGroup.userData.waterMaterial
    if (water) {
      const map = rendered ? scene.environment : null
      if (water.envMap !== map) {
        water.envMap = map
        water.needsUpdate = true
      }
      water.envMapIntensity = rendered && mode === 'studio' ? 0 : rendered && mode === 'night' ? 0.28 : 1
    }
    grid.visible = project.value.settings.grid === true
    grid.material.depthWrite = !(post && shadingOptions.value.outline)
    grid.material.opacity = rendered && mode !== 'studio' ? 0.22 : 0.55

    const center = bounds.getCenter(new THREE.Vector3()),
      extent = bounds.getSize(new THREE.Vector3()).length()
    const baseHeight = project.value.settings.groundHeight || 0
    grid.position.y =
      (project.value.terrain?.visible ? Math.min(baseHeight, bounds.min.y) : baseHeight) - 0.12
    grid.position.x = Math.round(center.x / 10) * 10
    grid.position.z = Math.round(center.z / 10) * 10
    grid.scale.setScalar(Math.max(1, Math.ceil(extent / 240)))
    orbit.maxDistance = Math.max(650, extent * 6)
    camera.far = Math.max(1800, extent * 10)
    camera.updateProjectionMatrix()

    if (immediate) updateLamps(mode)
    else scheduleLamps()
    requestRender()
  }
  const selectionHelpers = new Map<string, THREE.Box3Helper>(),
    selectionBounds = new THREE.Box3()
  function selectionBoxes() {
    for (const [id, h] of selectionHelpers) {
      if (selected.value.has(id) && objects.get(id)?.visible) continue
      h.removeFromParent()
      h.dispose()
      selectionHelpers.delete(id)
    }
    for (const id of selected.value) updateSelectionBox(id)
    requestRender()
  }
  function updateSelectionBox(id: string) {
    const o = objects.get(id)
    if (!o?.visible) return
    let h = selectionHelpers.get(id)
    if (!h) {
      h = new THREE.Box3Helper(new THREE.Box3(), 0xf6c86d)
      const mat = h.material as THREE.LineBasicMaterial
      mat.depthTest = false
      mat.transparent = true
      mat.opacity = 0.8
      h.renderOrder = 99
      boxes.add(h)
      selectionHelpers.set(id, h)
    }
    o.updateMatrixWorld(true)
    h.box.makeEmpty()
    o.traverseVisible((child) => {
      if (!(child instanceof THREE.Mesh || child instanceof THREE.LineSegments)) return
      const source =
        child instanceof THREE.SkinnedMesh || child instanceof THREE.InstancedMesh ? child : child.geometry
      if (!source.boundingBox) source.computeBoundingBox()
      h.box.union(selectionBounds.copy(source.boundingBox!).applyMatrix4(child.matrixWorld))
    })
    h.visible = !h.box.isEmpty()
  }
  function updateGizmo() {
    gizmo.detach()
    requestRender()
    const nodes = movableSelection()
    if (!nodes.length || ui.tool === 'select') return
    if (nodes.length === 1) {
      gizmo.setMode(ui.tool)
      gizmo.attach(objects.get(nodes[0].id)!)
      return
    }
    const c = new THREE.Vector3()
    nodes.forEach((n) => c.add(new THREE.Vector3(...n.position)))
    c.multiplyScalar(1 / nodes.length)
    pivot.position.copy(c)
    pivot.rotation.set(0, 0, 0)
    pivot.scale.set(1, 1, 1)
    ui.tool = 'translate'
    gizmo.setMode('translate')
    gizmo.attach(pivot)
  }
  const movableSelection = () => selectedNodes.value.filter((n) => !n.locked && n.visible)
  gizmo.addEventListener('dragging-changed', (e) => {
    dragging = Boolean(e.value)
    orbit.enabled = !e.value
    if (e.value) {
      dragSnapshot = structuredClone(project.value)
      multiStart =
        gizmo.object === pivot
          ? {
              origin: pivot.position.clone(),
              nodes: movableSelection().map((n) => ({ id: n.id, p: [...n.position] as Vec3 })),
            }
          : null
    } else {
      if (dragSnapshot && JSON.stringify(dragSnapshot) !== JSON.stringify(project.value)) {
        remember(dragSnapshot)
        updateEnvironment()
        markDirty()
      }
      dragSnapshot = null
      multiStart = null
      invalidateProject()
      selectionBoxes()
    }
  })
  gizmo.addEventListener('objectChange', () => {
    shading.invalidateShadow()
    if (!project.value || !gizmo.object) return
    if (multiStart) {
      const delta = pivot.position.clone().sub(multiStart.origin)
      for (const original of multiStart.nodes) {
        const n = nodeMap.get(original.id)
        if (n) {
          n.position = original.p.map((x, i) => x + delta.getComponent(i)) as Vec3
          applyTransform(objects.get(n.id)!, n)
        }
      }
    } else {
      const id = gizmo.object.userData.nodeId,
        n = nodeMap.get(id)
      if (n) Object.assign(n, readTransform(gizmo.object))
    }
    selectionBoxes()
    if (!dragging) {
      invalidateProject()
      markDirty()
    }
  })

  function setSnap() {
    const s = project.value.settings
    gizmo.setTranslationSnap(s.snap || null)
    gizmo.setRotationSnap((s.rotateSnapEnabled ?? !!s.snap) ? rad(s.rotateSnap || 15) : null)
    gizmo.setScaleSnap(s.snap ? 0.1 : null)
    ground.constant = -(s.groundHeight || 0)
  }
  ray.params.Line.threshold = 0.1
  function setPointer(event: MouseEvent) {
    const r = renderer.domElement.getBoundingClientRect()
    pointer.set(((event.clientX - r.left) / r.width) * 2 - 1, (-(event.clientY - r.top) / r.height) * 2 + 1)
    ray.setFromCamera(pointer, camera)
  }

  function cameraState() {
    return { position: camera.position.toArray(), target: orbit.target.toArray() }
  }
  function pickSurface() {
    const surfaces = [...objects.values()].filter((o) => o.visible)
    if (terrainGroup.visible) surfaces.push(terrainGroup)
    const hit = ray.intersectObjects(surfaces, true).find(({ object }) => {
      if (!(object instanceof THREE.Mesh)) return false
      for (let o: THREE.Object3D | null = object; o; o = o.parent) if (!o.visible) return false
      return true
    })
    const point = hit?.point ?? ray.ray.intersectPlane(ground, new THREE.Vector3())
    if (!point) return null
    const normal = new THREE.Vector3(0, 1, 0)
    if (hit?.face) {
      const matrix = hit.object.matrixWorld.clone()
      if (hit.object instanceof THREE.InstancedMesh && hit.instanceId !== undefined) {
        const instance = new THREE.Matrix4()
        hit.object.getMatrixAt(hit.instanceId, instance)
        matrix.multiply(instance)
      }
      normal.copy(hit.face.normal).applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(matrix))
    }
    let root = hit?.object
    while (root?.parent && root.parent !== world && root !== terrainGroup) root = root.parent
    const node = root?.parent === world ? nodeMap.get(root.userData.nodeId) : undefined
    return {
      kind: node ? 'node' : hit ? 'terrain' : 'ground',
      node: node && { id: node.id, name: node.name, assetId: node.assetId, locked: node.locked },
      point: point.toArray(),
      normal: normal.toArray(),
      canStand: Math.abs(normal.y) >= 0.5,
    }
  }
  function startViewMove() {
    if (!project.value || dragging || canvasPointer?.buttons) return
    const nodes = movableSelection()
    if (!nodes.length) {
      notify(t('请先选择可见且未锁定的物件', 'Select visible, unlocked objects first'))
      return
    }

    camera.updateMatrixWorld()
    const origin = new THREE.Vector3()
    for (const node of nodes) origin.add(objects.get(node.id)!.position)
    origin.divideScalar(nodes.length)
    const forward = camera.getWorldDirection(new THREE.Vector3())
    const depth = new THREE.Vector3().subVectors(origin, camera.position).dot(forward)
    if (depth <= 0) {
      notify(t('物件原点在镜头后方，请先按 F 聚焦', 'Object pivot is behind the camera. Press F to focus first.'))
      return
    }

    viewMove = {
      nodes,
      origin,
      depth,
      anchor: new THREE.Vector3(),
      plane: new THREE.Plane(forward),
      minDepth: Math.min(depth, camera.near * 1.1),
      maxDepth: Math.max(depth, camera.far * 0.99),
      pixels: new THREE.Vector2(),
      delta: new THREE.Vector3(),
    }
    pointerDown = null
    gizmo.detach()
    gizmo.enabled = orbit.enabled = false
    canvas.style.cursor = 'grabbing'
    ui.moving = true
  }
  function previewViewMove() {
    if (!viewMove) return
    const { nodes, origin, depth, anchor, plane, pixels, delta } = viewMove
    const { width, height } = canvas.getBoundingClientRect()
    if (!width || !height) return
    anchor.copy(origin).project(camera)
    pointer.set(anchor.x + (2 * pixels.x) / width, anchor.y - (2 * pixels.y) / height)
    ray.setFromCamera(pointer, camera)
    // Vary the depth on the same screen ray so a wheel step keeps the anchor in place.
    plane.constant = -plane.normal.dot(camera.position) - depth
    if (!ray.ray.intersectPlane(plane, delta)) return
    delta.sub(origin)
    // The project document stays available to autosave and export at its last confirmed state.
    for (const node of nodes) objects.get(node.id)!.position.fromArray(node.position).add(delta)
    shading.invalidateShadow()
    selectionBoxes()
  }

  function finishViewMove(commit: boolean) {
    if (!viewMove) return
    const { nodes, delta } = viewMove
    viewMove = null
    gizmo.enabled = orbit.enabled = true
    canvas.style.cursor = ''
    ui.moving = false

    if (commit && delta.lengthSq() > 1e-12) {
      const positions = nodes.map((node) =>
        node.position.map((value, axis) => value + delta.getComponent(axis)),
      )
      if (positions.every((position) => position.every((value) => Math.abs(value) <= 1_000_000))) {
        edit(() =>
          nodes.forEach((node, i) => {
            node.position = positions[i] as Vec3
          }),
        )
        return
      }
      notify(t('位置超出允许范围', 'Position is out of bounds'), true)
    }

    for (const node of nodes) objects.get(node.id)!.position.fromArray(node.position)
    shading.invalidateShadow()
    updateGizmo()
    selectionBoxes()
  }

  canvas.addEventListener('pointermove', (event) => {
    if (viewMove && canvasPointer) {
      viewMove.pixels.x += event.clientX - canvasPointer.x
      viewMove.pixels.y += event.clientY - canvasPointer.y
      previewViewMove()
    }
    canvasPointer = { x: event.clientX, y: event.clientY, buttons: event.buttons }
  })
  canvas.addEventListener('pointerleave', () => {
    canvasPointer = null
  })
  canvas.addEventListener('pointerup', (event) => {
    if (canvasPointer) canvasPointer.buttons = event.buttons
  })
  canvas.addEventListener('pointercancel', () => {
    pointerDown = null
    if (dragging) {
      gizmo.reset()
      gizmo.pointerUp(null)
    }
    canvasPointer = null
    finishViewMove(false)
  })
  function onWindowPointer(event: PointerEvent) {
    if (!viewMove) return
    if (event.target !== canvas) {
      finishViewMove(false)
      return
    }
    event.preventDefault()
    event.stopPropagation()
    if (event.button === 0 || event.button === 2) finishViewMove(event.button === 0)
  }
  window.addEventListener('pointerdown', onWindowPointer, true)
  canvas.addEventListener(
    'wheel',
    (event) => {
      if (!viewMove) return
      event.preventDefault()
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? canvas.clientHeight : 1
      const step = THREE.MathUtils.clamp(event.deltaY * unit * 0.001, -0.7, 0.7)
      viewMove.depth = THREE.MathUtils.clamp(
        viewMove.depth * Math.exp(step),
        viewMove.minDepth,
        viewMove.maxDepth,
      )
      previewViewMove()
    },
    { passive: false },
  )
  function onBlur() {
    pointerDown = null
    if (dragging) gizmo.pointerUp(null)
    canvasPointer = null
    finishViewMove(false)
  }
  window.addEventListener('blur', onBlur)
  canvas.addEventListener('pointerdown', (e) => {
    canvasPointer = { x: e.clientX, y: e.clientY, buttons: e.buttons }
    pointerDown = { x: e.clientX, y: e.clientY, button: e.button, axis: gizmo.axis, shift: e.shiftKey }
  })
  canvas.addEventListener('pointerup', (e) => {
    const down = pointerDown
    pointerDown = null
    if (
      !project.value ||
      !down ||
      down.button !== 0 ||
      dragging ||
      down.axis ||
      gizmo.axis ||
      Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4
    )
      return
    setPointer(e)
    world.updateMatrixWorld(true)
    const candidates = project.value.nodes
      .filter((n) => n.visible !== false && !n.locked)
      .map((n) => objects.get(n.id)!)
    const hit = ray.intersectObjects(candidates, true).find(({ object }) => {
      if (object instanceof THREE.Sprite) return false
      for (let o: THREE.Object3D | null = object; o && o !== world; o = o.parent) if (!o.visible) return false
      return true
    })
    let root = hit?.object
    while (root?.parent && root.parent !== world) root = root.parent
    select(root ? [root.userData.nodeId] : [], e.shiftKey)
    if (root) showInspector()
  })
  renderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault())
  viewport.addEventListener('dragover', (e) => {
    if (e.dataTransfer?.types.includes('text/nahidagia-asset')) {
      e.preventDefault()
      e.dataTransfer.dropEffect = 'copy'
    }
  })
  viewport.addEventListener('drop', (e) => {
    e.preventDefault()
    const id = e.dataTransfer?.getData('text/nahidagia-asset')
    if (!id) return
    setPointer(e)
    const p = new THREE.Vector3()
    if (ray.ray.intersectPlane(ground, p)) placeAsset(id, p)
  })
  function overview() {
    camera.up.set(0, 1, 0)
    camera.position.set(57, 49, 62)
    orbit.target.set(0, 1, 0)
    camera.updateProjectionMatrix()
    orbit.update()
  }
  function fitSelection(all = false, top = false) {
    finishViewMove(false)
    const box = worldBounds(all)
    if (box.isEmpty()) {
      overview()
      return
    }
    const center = box.getCenter(new THREE.Vector3())
    const direction = top
      ? new THREE.Vector3(0, 1, 0.0001)
      : new THREE.Vector3(project.value.terrain ? -0.92 : 0.84, project.value.terrain ? 0.92 : 0.8, 1)
    direction.normalize()
    const right = new THREE.Vector3().crossVectors(camera.up, direction).normalize()
    const up = new THREE.Vector3().crossVectors(direction, right)
    const slope = Math.tan(rad(camera.fov / 2)),
      corner = new THREE.Vector3()
    let distance = 6
    for (const x of [box.min.x, box.max.x])
      for (const y of [box.min.y, box.max.y])
        for (const z of [box.min.z, box.max.z]) {
          corner.set(x, y, z).sub(center)
          const projected = Math.max(
            Math.abs(corner.dot(up)) / slope,
            Math.abs(corner.dot(right)) / (slope * camera.aspect),
          )
          distance = Math.max(distance, corner.dot(direction) + projected * 1.08)
        }
    orbit.maxDistance = Math.max(orbit.maxDistance, distance * 2)
    camera.far = Math.max(camera.far, distance * 3)
    camera.updateProjectionMatrix()
    orbit.target.copy(center)
    camera.up.set(0, 1, 0)
    camera.position.copy(direction).multiplyScalar(distance).add(center)
    orbit.update()
  }

  const viewDirections = {
    right: [1, 0, 0],
    left: [-1, 0, 0],
    top: [0, 1, 0],
    bottom: [0, -1, 0],
    front: [0, 0, 1],
    back: [0, 0, -1],
    iso: [1, 0.8, 1],
  }
  function snapView(view: keyof typeof viewDirections) {
    finishViewMove(false)
    // Consume pending damping before setting an exact direction around the current pivot.
    const damping = orbit.enableDamping
    orbit.enableDamping = false
    orbit.update()
    const distance = camera.position.distanceTo(orbit.target)
    camera.up.set(0, 1, 0)
    camera.position.fromArray(viewDirections[view]).normalize().multiplyScalar(distance).add(orbit.target)
    camera.lookAt(orbit.target)
    orbit.update()
    orbit.enableDamping = damping
    camera.updateMatrixWorld()
  }

  function captureViewport(maxEdge = 1280, atmosphere = project.value.settings.atmosphere) {
    const temporary = atmosphere !== project.value.settings.atmosphere
    if (temporary && !usesSceneLighting(shadingOptions.value.mode))
      throw new Error(t('试光需要先用 viewport_set 切到 rendered 或 toon', 'Switch to rendered or toon shading with viewport_set before previewing lighting'))
    const output = document.createElement('canvas')
    const scale = Math.min(1, maxEdge / Math.max(canvas.width, canvas.height))
    output.width = Math.max(1, Math.round(canvas.width * scale))
    output.height = Math.max(1, Math.round(canvas.height * scale))
    // Copy the completed WebGL frame synchronously at full native quality (bypassing DRS).
    try {
      post?.setDynamicScale(1.0, false)
      drsActive = false
      if (temporary) updateEnvironment(atmosphere, true)
      shading.frame(camera, orbit.target, performance.now() / 1000, true)
      renderFrame()
      output.getContext('2d')!.drawImage(canvas, 0, 0, output.width, output.height)
    } finally {
      if (temporary) {
        updateEnvironment(project.value.settings.atmosphere, true)
        shading.frame(camera, orbit.target, performance.now() / 1000, true)
        renderFrame()
      }
      requestRender()
    }
    return {
      capture: { width: output.width, height: output.height, atmosphere },
      jpeg: output.toDataURL('image/jpeg', 0.91).split(',')[1],
    }
  }
  function viewportCommand(command: ViewportCommand) {
    const shading = shadingOptions.value
    if (command.tool === 'viewport_set' || command.tool === 'viewport_capture') {
      const { mode, outline, shadows, view, frame, position, target, selectIds } = command.args
      const missing = selectIds?.find((id) => !nodeMap.has(id))
      if (missing) throw new Error(t('找不到节点 ' + missing, 'Node not found: ' + missing))
      if (frame === 'selection' && !(selectIds ?? [...selected.value]).some((id) => objects.get(id)?.visible))
        throw new Error(t('请先选中可见物件', 'Select a visible object first'))
      if (selectIds) select(selectIds)
      if (outline !== undefined) shading.outline = outline
      if (shadows !== undefined) shading.shadows = shadows
      if (mode && mode !== shading.mode) setShading(mode)
      else if (outline !== undefined || shadows !== undefined) refreshShading(false)
      if (position && target) restoreCamera({ position, target })
      if (frame) fitSelection(frame === 'all', view === 'top')
      if (view) snapView(view)
    }
    if (command.tool === 'viewport_pick') {
      const { x, y } = command.args
      scene.updateMatrixWorld(true)
      camera.updateMatrixWorld()
      ray.setFromCamera(new THREE.Vector2(x * 2 - 1, 1 - y * 2), camera)
      return { hit: pickSurface() }
    }
    return {
      camera: { ...cameraState(), fov: camera.fov },
      width: canvas.width, height: canvas.height,
      selectedIds: [...selected.value],
      shading: { ...shading },
      atmosphere: project.value.settings.atmosphere,
      ...(command.tool === 'viewport_capture' && captureViewport(command.args.maxEdge, command.args.atmosphere)),
    }
  }
  function svgElement<K extends keyof SVGElementTagNameMap>(
    name: K,
    attributes: Record<string, string | number>,
  ) {
    const item = document.createElementNS('http://www.w3.org/2000/svg', name)
    for (const [key, value] of Object.entries(attributes)) item.setAttribute(key, String(value))
    return item
  }
  const lineLayer = svgElement('g', {}),
    knobLayer = svgElement('g', {})
  viewSelector.append(lineLayer, knobLayer)
  const viewAxes = [
    ['right', t('右 X', 'Right X'), 'X', '#e86a5e'],
    ['left', t('左 -X', 'Left -X'), '-X', '#e86a5e'],
    ['top', t('顶 Y', 'Top Y'), 'Y', '#7ec868'],
    ['bottom', t('底 -Y', 'Bottom -Y'), '-Y', '#7ec868'],
    ['front', t('前 Z', 'Front Z'), 'Z', '#5ca8ff'],
    ['back', t('后 -Z', 'Back -Z'), '-Z', '#5ca8ff'],
  ].map(([view, name, label, color]) => {
    const line = svgElement('line', { x1: 39, y1: 39, stroke: color, 'stroke-width': 2 })
    const handle = svgElement('g', { role: 'button', tabindex: 0, 'aria-label': name })
    const title = svgElement('title', {})
    title.textContent = name
    const circle = svgElement('circle', { r: label.length === 1 ? 8 : 6.5, fill: color })
    const text = svgElement('text', { 'text-anchor': 'middle', dy: '0.33em' })
    text.textContent = label
    handle.append(title, circle, text)
    lineLayer.append(line)
    knobLayer.append(handle)
    handle.onclick = () => snapView(view as keyof typeof viewDirections)
    handle.onkeydown = (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault()
        snapView(view as keyof typeof viewDirections)
      }
    }
    return { view, line, handle, point: new THREE.Vector3() }
  })
  const viewRotation = new THREE.Quaternion(),
    lastViewRotation = new THREE.Quaternion(0, 0, 0, 0)
  function updateViewSelector() {
    if (lastViewRotation.equals(camera.quaternion)) return
    lastViewRotation.copy(camera.quaternion)
    viewRotation.copy(camera.quaternion).invert()
    for (const axis of viewAxes) {
      axis.point
        .fromArray(viewDirections[axis.view as keyof typeof viewDirections])
        .applyQuaternion(viewRotation)
      const offset = Math.max(0, (Math.abs(axis.point.z) - 0.98) / 0.02) * 9 * Math.sign(axis.point.z)
      const x = 39 + axis.point.x * 29 + offset,
        y = 39 - axis.point.y * 29
      axis.line.setAttribute('x2', String(x))
      axis.line.setAttribute('y2', String(y))
      axis.handle.setAttribute('transform', 'translate(' + x + ' ' + y + ')')
      axis.handle.setAttribute('opacity', axis.point.z < -0.01 ? '.7' : '1')
    }
    // Paint the nearest end last so edge-on handles stay selectable.
    viewAxes
      .sort((a, b) => a.point.z - b.point.z)
      .forEach((axis, index) => {
        if (knobLayer.children[index] !== axis.handle)
          knobLayer.insertBefore(axis.handle, knobLayer.children[index] || null)
      })
  }
  async function exportGLB() {
    const snapshot = structuredClone(project.value),
      output = new THREE.Group()
    const terrain = new THREE.Group()
    const terrainExport = terrainRenderer(terrain, (id) => visual(id, null, {}), releaseVisual)
    output.name = snapshot.name
    terrain.name = terrainGroup.name
    ui.exportingGlb = true
    notify(t('正在整理场景模型与贴图...', 'Preparing scene models and textures...'))
    try {
      // The exporter reads textures asynchronously. Its snapshot owns references until parsing finishes.
      const jobs = snapshot.nodes
        .filter((n) => n.visible !== false)
        .map(async (n) => {
          const wrapper = new THREE.Group()
          applyTransform(wrapper, n)
          wrapper.userData.nodeId = n.id
          output.add(wrapper)
          const v = await visual(n.assetId, n.color, snapshot.definitions, 0, n, 'glb')
          wrapper.visible = v.visible
          v.traverse((child) => {
            if (child instanceof THREE.Sprite) child.visible = false
          })
          wrapper.add(v)
        })
      if (snapshot.terrain?.visible) {
        jobs.push(terrainExport.update(snapshot.terrain, catalog.value))
        output.add(terrain)
      }
      const results = await Promise.allSettled(jobs),
        failed = results.find((r) => r.status === 'rejected')
      if (failed) throw failed.reason
      const count = output.children.filter((child) => child !== terrain && child.visible).length
      // Renderer-only material references do not belong in glTF extras.
      delete terrain.userData.waterMaterial
      const result = await new GLTFExporter().parseAsync(output, { binary: true, onlyVisible: true })
      if (!(result instanceof ArrayBuffer)) throw Error(t('GLB 编码失败', 'GLB encoding failed'))
      download(result, safeName(output.name) + '.glb', 'model/gltf-binary')
      notify(
        t(
          'GLB 已导出 | ' + count + ' 个可见物件 | ' + (result.byteLength / 1048576).toFixed(2) + ' MiB',
          `GLB exported | ${count} visible objects | ${(result.byteLength / 1048576).toFixed(2)} MiB`,
        ),
      )
    } catch (e) {
      notify(t('GLB 导出：', 'GLB export: ') + messageOf(e), true)
    } finally {
      terrain.removeFromParent()
      terrainExport.update(null, catalog.value)
      releaseVisual(output)
      ui.exportingGlb = false
    }
  }

  function restoreCamera(saved?: { position: Vec3; target: Vec3 }, initial = false) {
    const damping = orbit.enableDamping
    orbit.enableDamping = false
    orbit.update()
    if (saved) {
      camera.position.fromArray(saved.position)
      orbit.target.fromArray(saved.target)
      orbit.update()
    } else if (!initial || project.value.terrain || project.value.giaSource) {
      fitSelection(true)
      const generation = worldGeneration,
        pos = camera.position.clone(),
        target = orbit.target.clone()
      Promise.allSettled([...loads.values(), terrainJob]).then(() => {
        if (generation !== worldGeneration) return
        updateEnvironment()
        if (
          pos.distanceToSquared(camera.position) < 1e-10 &&
          target.distanceToSquared(orbit.target) < 1e-10 &&
          !dragging &&
          !viewMove
        )
          fitSelection(true)
      })
    }
    orbit.enableDamping = damping
    requestRender()
  }
  async function alignFoot(n: SceneNode) {
    const obj = objects.get(n.id),
      initialY = n.position[1]
    if (!obj || project.value.definitions[n.assetId]) return
    await loads.get(n.id)
    // A slow model load must not move an edited or locked object, or use a replacement's bounds.
    if (nodeMap.get(n.id) !== n || objects.get(n.id) !== obj || modelErrors.has(n.id) ||
        n.locked || n.position[1] !== initialY || (dragging && movableSelection().includes(n))) return
    const box = new THREE.Box3().setFromObject(obj),
      offset = box.min.y - obj.position.y,
      alignedY = initialY - offset
    if (!box.isEmpty() && Math.abs(offset) < 100 && offset !== 0 && Math.abs(alignedY) <= 1e6) {
      n.position[1] = alignedY
      if (viewMove?.nodes.includes(n)) previewViewMove()
      else {
        applyTransform(obj, n)
        shading.invalidateShadow()
        selectionBoxes()
      }
      markDirty()
    }
  }
  return {
    visual,
    releaseVisual,
    syncWorld,
    refreshCatalog,
    refreshShading,
    setSnap,
    selectionBoxes,
    updateGizmo,
    fitSelection,
    snapView,
    startViewMove,
    finishViewMove,
    exportGLB,
    restoreCamera,
    alignFoot,
    cameraState,
    viewportCommand,
    viewportReady: () => !loads.size && !terrainLoading && !lampFrame && !pointerDown,
    viewportBlocker: () =>
      loads.size
        ? t(`仍有 ${loads.size} 个模型正在加载，请稍后重试`, `${loads.size} model(s) still loading. Please retry shortly.`)
        : terrainLoading
          ? t('地形网格正在加载，请稍后重试', 'Terrain mesh is still loading. Please retry shortly.')
          : pointerDown
            ? t('用户正在操作视口，请稍后重试', 'Viewport is currently being manipulated. Please retry shortly.')
            : lampFrame
              ? t('正在刷新场景光源，请稍后重试', 'Refreshing scene lights. Please retry shortly.')
              : '',
    busy: () => !!viewMove || dragging,
    finishDrag() {
      if (dragging) gizmo.pointerUp(null)
    },
    cancelDrag() {
      if (dragging) {
        gizmo.reset()
        gizmo.pointerUp(null)
      }
    },
    dispose() {
      worldGeneration++
      cancelAnimationFrame(frame)
      cancelAnimationFrame(lampFrame)
      cancelAnimationFrame(statusFrame)
      resize.disconnect()
      document.removeEventListener('visibilitychange', onVisibilityChange)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('pointerdown', onWindowPointer, true)
      for (const o of objects.values()) {
        o.traverse(shading.restore)
        releaseVisual(o)
      }
      objects.clear()
      loads.clear()
      terrainJob = undefined
      terrainView.update(null, catalog.value)
      for (const g of lamps.children) g.userData.dispose()
      for (const h of selectionHelpers.values()) h.dispose()
      disposeLibrary()
      post?.dispose()
      shading.dispose()
      orbit.dispose()
      gizmo.dispose()
      grid.dispose()
      placeholderGeo.dispose()
      placeholderMat.dispose()
      placeholderErrMat.dispose()
      renderer.dispose()
      canvas.remove()
    },
  }
}
export type StudioViewportEngine = ReturnType<typeof createViewport>
