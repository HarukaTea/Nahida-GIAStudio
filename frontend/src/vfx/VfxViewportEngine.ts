import * as THREE from 'three'
import { evalMinMaxCurve, evalMinMaxGradient } from './curves'
import { buildGenshinVfxMaterial, type ManagedVfxMaterial } from './genshinVfxMaterial'
import type {
  Vec3,
  Vec4,
  VfxEnvPreset,
  VfxHierarchyItem,
  VfxMeshData,
  VfxNode,
  VfxPackage,
  VfxParticleRenderer,
  VfxParticleSystem,
  VfxPlaybackTelemetry,
} from './types'

const DEG2RAD = Math.PI / 180
const MAX_PARTICLES_CAP = 1200
// Unity View/Facing camera-aligned meshes have their front facing -Z; Three.js camera looks along -Z (+Z faces camera).
const ROT_Y_180 = new THREE.Quaternion(0, 1, 0, 0)

function unityPos(v: Vec3): THREE.Vector3 {
  return new THREE.Vector3(-v[0], v[1], v[2])
}
function unityQuat(q: Vec4): THREE.Quaternion {
  return new THREE.Quaternion(q[0], -q[1], -q[2], q[3]).normalize()
}
function unityEulerDeg(e: Vec3): THREE.Euler {
  return new THREE.Euler(e[0] * DEG2RAD, -e[1] * DEG2RAD, -e[2] * DEG2RAD, 'ZXY')
}

interface LiveParticle {
  alive: boolean
  age: number
  lifetime: number
  px: number; py: number; pz: number
  vx: number; vy: number; vz: number
  stretchVelocity: THREE.Vector3 | null
  sx: number; sy: number; sz: number
  rx: number; ry: number; rz: number
  r0: number; g0: number; b0: number; a0: number
  seedSize: number
  seedRot: number
  seedColor: number
  seedVel: number
  seedUv: number
  rotSign: number
  trail: number[] // flat [x, y, z, ...] history for particle trails
}

const TRAIL_MAX_POINTS = 14

class ParticleEmitterInstance {
  readonly path: string
  readonly node: VfxNode
  readonly ps: VfxParticleSystem
  readonly psr: VfxParticleRenderer
  readonly hostGroup: THREE.Group
  readonly worldContainer: THREE.Group
  readonly mesh: THREE.InstancedMesh | null
  readonly managedMat: ManagedVfxMaterial | null
  readonly trailMesh: THREE.Mesh | null
  readonly trailMat: ManagedVfxMaterial | null
  readonly trailPosArr: Float32Array | null
  readonly trailColArr: Float32Array | null
  readonly trailUvArr: Float32Array | null
  readonly maxParticles: number
  readonly particles: LiveParticle[]
  readonly colorArr: Float32Array
  readonly uvRectArr: Float32Array
  readonly colorAttr: THREE.InstancedBufferAttribute | null
  readonly uvRectAttr: THREE.InstancedBufferAttribute | null
  activeCount = 0

  private elapsed = 0
  private delay = 0
  private emitCarry = 0
  private burstFired: number[] = []
  private shapeMeshPositions: Float32Array | null = null

  private readonly _dummyPos = new THREE.Vector3()
  private readonly _dummyQuat = new THREE.Quaternion()
  private readonly _dummyScale = new THREE.Vector3()
  private readonly _dummyMat = new THREE.Matrix4()
  private readonly _tmpVec = new THREE.Vector3()
  private readonly _tmpVec2 = new THREE.Vector3()
  private readonly _randomDir = new THREE.Vector3()
  private readonly _tmpQuat = new THREE.Quaternion()
  private readonly _tmpEuler = new THREE.Euler()
  private readonly _worldScale = new THREE.Vector3()
  private readonly _colTmp: Vec4 = [1, 1, 1, 1]

  constructor(
    path: string,
    node: VfxNode,
    ps: VfxParticleSystem,
    psr: VfxParticleRenderer,
    hostGroup: THREE.Group,
    worldContainer: THREE.Group,
    geom: THREE.BufferGeometry | null,
    managedMat: ManagedVfxMaterial | null,
    shapeGeom: THREE.BufferGeometry | null,
    trailMat: ManagedVfxMaterial | null = null,
  ) {
    this.path = path
    this.node = node
    this.ps = ps
    this.psr = psr
    this.hostGroup = hostGroup
    this.worldContainer = worldContainer
    this.managedMat = managedMat
    this.trailMat = trailMat
    this.maxParticles = Math.max(1, Math.min(MAX_PARTICLES_CAP, ps.maxParticles || 100))

    if (shapeGeom) {
      const pAttr = shapeGeom.getAttribute('position')
      if (pAttr && pAttr.array instanceof Float32Array) this.shapeMeshPositions = pAttr.array
    }

    this.particles = Array.from({ length: this.maxParticles }, () => ({
      alive: false, age: 0, lifetime: 1,
      px: 0, py: 0, pz: 0, vx: 0, vy: 0, vz: 0,
      stretchVelocity: psr.renderMode === 1 ? new THREE.Vector3() : null,
      sx: 1, sy: 1, sz: 1, rx: 0, ry: 0, rz: 0,
      r0: 1, g0: 1, b0: 1, a0: 1,
      seedSize: 0.5, seedRot: 0.5, seedColor: 0.5, seedVel: 0.5, seedUv: 0.5, rotSign: 1,
      trail: [],
    }))

    this.colorArr = new Float32Array(this.maxParticles * 4)
    this.uvRectArr = new Float32Array(this.maxParticles * 4)
    for (let i = 0; i < this.maxParticles; i++) {
      this.colorArr[i * 4 + 0] = 1
      this.colorArr[i * 4 + 1] = 1
      this.colorArr[i * 4 + 2] = 1
      this.colorArr[i * 4 + 3] = 1
      this.uvRectArr[i * 4 + 0] = 1
      this.uvRectArr[i * 4 + 1] = 1
      this.uvRectArr[i * 4 + 2] = 0
      this.uvRectArr[i * 4 + 3] = 0
    }

    if (geom && managedMat && psr.renderMode !== 5 && psr.materialId) {
      const cloned = geom.clone()
      this.colorAttr = new THREE.InstancedBufferAttribute(this.colorArr, 4)
      this.uvRectAttr = new THREE.InstancedBufferAttribute(this.uvRectArr, 4)
      this.colorAttr.setUsage(THREE.DynamicDrawUsage)
      this.uvRectAttr.setUsage(THREE.DynamicDrawUsage)
      cloned.setAttribute('aColor', this.colorAttr)
      cloned.setAttribute('aUvRect', this.uvRectAttr)
      this.mesh = new THREE.InstancedMesh(cloned, managedMat.material, this.maxParticles)
      this.mesh.count = 0
      this.mesh.frustumCulled = false
      this.mesh.renderOrder = managedMat.isAdditive ? 20 : 10
      if (ps.worldSpace) {
        this.worldContainer.add(this.mesh)
      } else {
        this.hostGroup.add(this.mesh)
      }
    } else {
      this.mesh = null
      this.colorAttr = null
      this.uvRectAttr = null
    }

    if (trailMat) {
      const maxRibbonTris = Math.min(this.maxParticles, 120) * (TRAIL_MAX_POINTS - 1) * 2
      const maxVerts = maxRibbonTris * 3
      this.trailPosArr = new Float32Array(maxVerts * 3)
      this.trailColArr = new Float32Array(maxVerts * 4)
      this.trailUvArr = new Float32Array(maxVerts * 2)
      const tGeom = new THREE.BufferGeometry()
      const pAttr = new THREE.BufferAttribute(this.trailPosArr, 3)
      const cAttr = new THREE.BufferAttribute(this.trailColArr, 4)
      const uAttr = new THREE.BufferAttribute(this.trailUvArr, 2)
      pAttr.setUsage(THREE.DynamicDrawUsage)
      cAttr.setUsage(THREE.DynamicDrawUsage)
      uAttr.setUsage(THREE.DynamicDrawUsage)
      tGeom.setAttribute('position', pAttr)
      tGeom.setAttribute('color', cAttr)
      tGeom.setAttribute('uv', uAttr)
      tGeom.setDrawRange(0, 0)
      this.trailMesh = new THREE.Mesh(tGeom, trailMat.material)
      this.trailMesh.frustumCulled = false
      this.trailMesh.renderOrder = trailMat.isAdditive ? 19 : 9
      if (ps.worldSpace) this.worldContainer.add(this.trailMesh)
      else this.hostGroup.add(this.trailMesh)
    } else {
      this.trailMesh = null
      this.trailPosArr = null
      this.trailColArr = null
      this.trailUvArr = null
    }

    this.reset()
  }

  reset() {
    this.elapsed = 0
    this.managedMat?.setTime(0)
    this.trailMat?.setTime(0)
    // Continuous looping emitters (especially maxParticles=1 overlays) should emit immediately on t=0 without a blank frame.
    const rate0 = evalMinMaxCurve(this.ps.emission?.rateOverTime, 0, 0.5, 0)
    this.emitCarry = rate0 > 0 && this.ps.looping ? 1.0 : 0
    this.delay = Math.max(0, evalMinMaxCurve(this.ps.startDelay, 0, Math.random(), 0))
    const burstCount = this.ps.emission?.bursts?.length ?? 0
    this.burstFired = new Array(burstCount).fill(0)
    this.activeCount = 0
    for (const p of this.particles) {
      p.alive = false
      p.trail.length = 0
    }
    if (this.mesh) this.mesh.count = 0
    if (this.trailMesh) this.trailMesh.geometry.setDrawRange(0, 0)
    this.syncVisibility()
  }

  syncVisibility() {
    // World-space meshes live outside the node tree, so Three.js cannot
    // inherit the visibility of the emitter's parents for them.
    let visible = this.hostGroup.visible
    if (this.ps.worldSpace) {
      for (let parent = this.hostGroup.parent; visible && parent; parent = parent.parent) {
        visible = parent.visible
      }
    }
    if (this.mesh) this.mesh.visible = visible && this.mesh.count > 0
    if (this.trailMesh) this.trailMesh.visible = visible && this.trailMesh.geometry.drawRange.count > 0
  }

  prewarm(camera: THREE.Camera) {
    if (!this.ps.prewarm || !this.ps.looping) return
    const dur = Math.max(0.2, Math.min(4.0, this.ps.duration || 1.0))
    const steps = 20
    const dt = dur / steps
    for (let i = 0; i < steps; i++) this.step(dt, camera, true, dur)
  }

  dispose() {
    if (this.mesh) {
      this.mesh.parent?.remove(this.mesh)
      this.mesh.dispose()
      this.mesh.geometry.dispose()
    }
    if (this.trailMesh) {
      this.trailMesh.parent?.remove(this.trailMesh)
      this.trailMesh.geometry.dispose()
    }
    this.managedMat?.material.dispose()
    this.trailMat?.material.dispose()
  }

  private sampleShape(posOut: THREE.Vector3, dirOut: THREE.Vector3) {
    const sh = this.ps.shape
    posOut.set(0, 0, 0)
    dirOut.set(0, 0, 1) // Unity +Z forward
    if (!sh) return

    const rThick = Math.max(0, Math.min(1, Number.isFinite(sh.radiusThickness) ? sh.radiusThickness : 1))
    const rad = Math.max(0, sh.radius || 0)
    const arcRad = ((sh.arc || 360) * DEG2RAD)

    const randOnSphere = () => {
      const u = Math.random() * 2 - 1
      const theta = Math.random() * Math.PI * 2
      const s = Math.sqrt(Math.max(0, 1 - u * u))
      return [s * Math.cos(theta), u, s * Math.sin(theta)]
    }

    switch (sh.type) {
      case 0: // Sphere
      case 1: { // SphereShell
        const [x, y, z] = randOnSphere()
        const shell = sh.type === 1 ? 1 : 1 - rThick + rThick * Math.cbrt(Math.random())
        posOut.set(x * rad * shell, y * rad * shell, z * rad * shell)
        dirOut.set(x, y, z)
        break
      }
      case 2: // Hemisphere
      case 3: { // HemisphereShell
        const [x, y, z] = randOnSphere()
        const hz = Math.abs(z)
        const shell = sh.type === 3 ? 1 : 1 - rThick + rThick * Math.cbrt(Math.random())
        posOut.set(x * rad * shell, y * rad * shell, hz * rad * shell)
        dirOut.set(x, y, hz).normalize()
        break
      }
      case 4: // Cone
      case 7: // ConeShell
      case 8: // ConeVolume
      case 9: { // ConeVolumeShell
        const theta = Math.random() * (arcRad > 0.001 ? arcRad : Math.PI * 2)
        const isShell = sh.type === 7 || sh.type === 9
        const isVol = sh.type === 8 || sh.type === 9
        const radialF = isShell ? 1 : Math.sqrt(1 - rThick + rThick * Math.random())
        const angleRad = Math.max(0, Math.min(89, sh.angle ?? 25)) * DEG2RAD
        const zOff = isVol ? Math.random() * Math.max(0, sh.length ?? 1) : 0
        const rAtZ = rad * radialF + zOff * Math.tan(angleRad)
        const cx = Math.cos(theta)
        const cy = Math.sin(theta)
        posOut.set(cx * rAtZ, cy * rAtZ, zOff)
        const spread = Math.tan(angleRad) * radialF
        dirOut.set(cx * spread, cy * spread, 1).normalize()
        break
      }
      case 5: // Box
      case 15: // BoxShell
      case 16: { // BoxEdge
        const bx = (sh.box?.[0] ?? 1) * 0.5
        const by = (sh.box?.[1] ?? 1) * 0.5
        const bz = (sh.box?.[2] ?? 1) * 0.5
        posOut.set((Math.random() * 2 - 1) * bx, (Math.random() * 2 - 1) * by, (Math.random() * 2 - 1) * bz)
        dirOut.set(0, 0, 1)
        break
      }
      case 10: // Circle
      case 11: { // CircleEdge
        const theta = Math.random() * (arcRad > 0.001 ? arcRad : Math.PI * 2)
        const radialF = sh.type === 11 ? 1 : Math.sqrt(1 - rThick + rThick * Math.random())
        const cx = Math.cos(theta)
        const cy = Math.sin(theta)
        posOut.set(cx * rad * radialF, cy * rad * radialF, 0)
        dirOut.set(cx, cy, 0).normalize()
        break
      }
      case 12: { // SingleSidedEdge
        const x = (Math.random() * 2 - 1) * rad
        posOut.set(x, 0, 0)
        dirOut.set(0, 1, 0)
        break
      }
      case 17: { // Donut
        const theta = Math.random() * (arcRad > 0.001 ? arcRad : Math.PI * 2)
        const phi = Math.random() * Math.PI * 2
        const dRad = (sh.donutRadius ?? 0.2) * Math.sqrt(1 - rThick + rThick * Math.random())
        const rr = rad + dRad * Math.cos(phi)
        posOut.set(rr * Math.cos(theta), rr * Math.sin(theta), dRad * Math.sin(phi))
        dirOut.set(Math.cos(phi) * Math.cos(theta), Math.cos(phi) * Math.sin(theta), Math.sin(phi)).normalize()
        break
      }
      case 6: // Mesh
      case 13: // MeshRenderer
      case 14: { // SkinnedMeshRenderer
        if (this.shapeMeshPositions && this.shapeMeshPositions.length >= 3) {
          const vc = Math.floor(this.shapeMeshPositions.length / 3)
          const idx = Math.floor(Math.random() * vc) * 3
          posOut.set(-this.shapeMeshPositions[idx], this.shapeMeshPositions[idx + 1], this.shapeMeshPositions[idx + 2])
          dirOut.copy(posOut).normalize()
          if (dirOut.lengthSq() < 1e-4) dirOut.set(0, 1, 0)
        }
        break
      }
      default: {
        const [x, y, z] = randOnSphere()
        posOut.set(x * rad, y * rad, z * rad)
        dirOut.set(x, y, z)
      }
    }

    // Mirror the sample before applying the already converted shape transform.
    posOut.x = -posOut.x
    dirOut.x = -dirOut.x
    if (sh.scale) posOut.multiply(new THREE.Vector3(sh.scale[0] ?? 1, sh.scale[1] ?? 1, sh.scale[2] ?? 1))
    if (sh.rot && (sh.rot[0] || sh.rot[1] || sh.rot[2])) {
      const q = new THREE.Quaternion().setFromEuler(unityEulerDeg(sh.rot))
      posOut.applyQuaternion(q)
      dirOut.applyQuaternion(q)
    }
    if (sh.pos) posOut.add(unityPos(sh.pos))

    if (sh.randomDir > 0.001) {
      const [rx, ry, rz] = randOnSphere()
      dirOut.lerp(this._randomDir.set(-rx, ry, rz), Math.min(1, sh.randomDir)).normalize()
    }
  }

  private spawnOne(normTime: number) {
    let slot: LiveParticle | null = null
    for (let i = 0; i < this.maxParticles; i++) {
      if (!this.particles[i].alive) { slot = this.particles[i]; break }
    }
    if (!slot) return

    const ps = this.ps
    const lt = Math.max(0.03, evalMinMaxCurve(ps.startLifetime, normTime, Math.random(), 1))
    const speed = evalMinMaxCurve(ps.startSpeed, normTime, Math.random(), 0)
    const sx = Math.max(0.001, evalMinMaxCurve(ps.startSize, normTime, Math.random(), 1))
    const sy = ps.size3D ? Math.max(0.001, evalMinMaxCurve(ps.startSizeY, normTime, Math.random(), sx)) : sx
    const sz = ps.size3D ? Math.max(0.001, evalMinMaxCurve(ps.startSizeZ, normTime, Math.random(), sx)) : sx

    const rz = evalMinMaxCurve(ps.startRotation, normTime, Math.random(), 0)
    const rx = ps.rotation3D ? evalMinMaxCurve(ps.startRotationX, normTime, Math.random(), 0) : 0
    const ry = ps.rotation3D ? evalMinMaxCurve(ps.startRotationY, normTime, Math.random(), 0) : 0

    evalMinMaxGradient(ps.startColor, normTime, Math.random(), this._colTmp)

    this.sampleShape(this._tmpVec, this._tmpVec2)
    this._tmpVec2.multiplyScalar(speed)

    if (ps.worldSpace) {
      this.hostGroup.updateWorldMatrix(true, false)
      // A rotated child of a non-uniformly scaled parent can have shear, lost by decompose().
      this._tmpVec.applyMatrix4(this.hostGroup.matrixWorld)
      this._worldScale.setFromMatrixScale(this.hostGroup.matrixWorld)
      // Only inherit rotation for velocity so the configured start speed is preserved.
      for (let node: THREE.Object3D | null = this.hostGroup; node; node = node.parent) {
        this._tmpVec2.applyQuaternion(node.quaternion)
      }
    }

    const scaleMultX = ps.worldSpace && ps.scalingMode !== 2 ? Math.abs(this._worldScale.x || 1) : 1
    const scaleMultY = ps.worldSpace && ps.scalingMode !== 2 ? Math.abs(this._worldScale.y || 1) : 1
    const scaleMultZ = ps.worldSpace && ps.scalingMode !== 2 ? Math.abs(this._worldScale.z || 1) : 1

    slot.alive = true
    slot.age = 0
    slot.lifetime = lt
    slot.px = this._tmpVec.x
    slot.py = this._tmpVec.y
    slot.pz = this._tmpVec.z
    slot.vx = this._tmpVec2.x
    slot.vy = this._tmpVec2.y
    slot.vz = this._tmpVec2.z
    slot.sx = sx * scaleMultX
    slot.sy = sy * scaleMultY
    slot.sz = sz * scaleMultZ
    slot.rx = rx
    slot.ry = ry
    slot.rz = rz
    slot.r0 = this._colTmp[0]
    slot.g0 = this._colTmp[1]
    slot.b0 = this._colTmp[2]
    slot.a0 = this._colTmp[3]
    slot.seedSize = Math.random()
    slot.seedRot = Math.random()
    slot.seedColor = Math.random()
    slot.seedVel = Math.random()
    slot.seedUv = Math.random()
    slot.rotSign = ps.randomizeRotDir > 0 && Math.random() < ps.randomizeRotDir ? -1 : 1
    slot.trail.length = 0
    if (this.trailMesh) {
      slot.trail.push(slot.px, slot.py, slot.pz)
    }
  }

  step(dt: number, camera: THREE.Camera, globalLoop: boolean, effectDuration: number) {
    const ps = this.ps
    const sDt = dt * (Number.isFinite(ps.simSpeed) && ps.simSpeed > 0 ? ps.simSpeed : 1)
    const prevTime = this.elapsed
    this.elapsed += sDt
    this.managedMat?.setTime(this.elapsed)
    this.trailMat?.setTime(this.elapsed)
    const dur = Math.max(0.05, ps.duration || 1.0)
    const activeTime = this.elapsed - this.delay
    const prevActive = prevTime - this.delay

    // Emission
    if (this.hostGroup.visible && ps.emission && activeTime >= 0) {
      const canLoop = ps.looping
      let cycleTime = activeTime
      let emitting = true
      if (canLoop) {
        const prevCycle = prevActive >= 0 ? Math.floor(prevActive / dur) : -1
        const curCycle = Math.floor(activeTime / dur)
        if (curCycle > prevCycle) {
          this.burstFired.fill(0)
        }
        cycleTime = activeTime % dur
      } else if (activeTime > dur) {
        emitting = false
        // If globalLoop is enabled for one-shot effects, engine will reset all emitters at cycle boundary
        void globalLoop
        void effectDuration
      }

      const normT = Math.max(0, Math.min(1, cycleTime / dur))

      if (emitting) {
        const rate = Math.max(0, evalMinMaxCurve(ps.emission.rateOverTime, normT, 0.5, 0))
        if (rate > 0) {
          this.emitCarry += rate * sDt
          const toSpawn = Math.min(32, Math.floor(this.emitCarry))
          this.emitCarry -= toSpawn
          for (let i = 0; i < toSpawn; i++) this.spawnOne(normT)
        }
      }

      const bursts = ps.emission.bursts
      if (bursts) {
        for (let bi = 0; bi < bursts.length; bi++) {
          const b = bursts[bi]
          const maxCycles = b.cycles <= 0 ? 9999 : b.cycles
          const interval = Math.max(0.01, b.interval || 0.01)
          while (this.burstFired[bi] < maxCycles) {
            const triggerT = b.time + this.burstFired[bi] * interval
            if (cycleTime >= triggerT && (canLoop || triggerT <= dur + 0.05)) {
              const cnt = Math.min(200, Math.max(0, Math.round(evalMinMaxCurve(b.count, normT, Math.random(), 0))))
              for (let k = 0; k < cnt; k++) this.spawnOne(normT)
              this.burstFired[bi]++
            } else {
              break
            }
          }
        }
      }
    }

    const gravity = evalMinMaxCurve(ps.gravityModifier, 0, 0.5, 0) * -9.81
    for (let i = 0; i < this.maxParticles; i++) {
      const p = this.particles[i]
      if (!p.alive) continue
      p.age += sDt
      if (p.age >= p.lifetime) {
        p.alive = false
        continue
      }

      const nt = Math.max(0, Math.min(1, p.age / p.lifetime))

      // Gravity
      if (gravity !== 0) p.vy += gravity * sDt

      // ForceOverLifetime
      if (ps.forceOverLifetime) {
        const fx = -evalMinMaxCurve(ps.forceOverLifetime.x, nt, p.seedVel, 0)
        const fy = evalMinMaxCurve(ps.forceOverLifetime.y, nt, p.seedVel, 0)
        const fz = evalMinMaxCurve(ps.forceOverLifetime.z, nt, p.seedVel, 0)
        p.vx += fx * sDt
        p.vy += fy * sDt
        p.vz += fz * sDt
      }

      // LimitVelocity dampen
      if (ps.limitVelocity) {
        const mag = evalMinMaxCurve(ps.limitVelocity.mag, nt, p.seedVel, 1e6)
        const spd = Math.hypot(p.vx, p.vy, p.vz)
        if (spd > mag && mag >= 0) {
          const damp = Math.max(0, Math.min(1, ps.limitVelocity.dampen || 0.2))
          const targetSpd = spd + (mag - spd) * Math.min(1, damp * sDt * 12)
          const ratio = targetSpd / Math.max(1e-5, spd)
          p.vx *= ratio; p.vy *= ratio; p.vz *= ratio
        }
      }

      // VelocityOverLifetime additive offset
      let evx = p.vx, evy = p.vy, evz = p.vz
      if (ps.velocityOverLifetime) {
        const v = ps.velocityOverLifetime
        evx += -evalMinMaxCurve(v.x, nt, p.seedVel, 0)
        evy += evalMinMaxCurve(v.y, nt, p.seedVel, 0)
        evz += evalMinMaxCurve(v.z, nt, p.seedVel, 0)
        const spdMod = evalMinMaxCurve(v.speedModifier, nt, p.seedVel, 1)
        if (Number.isFinite(spdMod) && Math.abs(spdMod - 1) > 1e-3) {
          evx *= spdMod; evy *= spdMod; evz *= spdMod
        }
        const oy = evalMinMaxCurve(v.orbitalY, nt, p.seedVel, 0)
        if (Math.abs(oy) > 1e-4) {
          const a = oy * sDt
          const ca = Math.cos(a), sa = Math.sin(a)
          const nx = p.px * ca - p.pz * sa
          const nz = p.px * sa + p.pz * ca
          p.px = nx; p.pz = nz
        }
        const radV = evalMinMaxCurve(v.radial, nt, p.seedVel, 0)
        if (Math.abs(radV) > 1e-4) {
          const rLen = Math.hypot(p.px, p.py, p.pz)
          if (rLen > 1e-4) {
            evx += (p.px / rLen) * radV
            evy += (p.py / rLen) * radV
            evz += (p.pz / rLen) * radV
          }
        }
      }

      // Noise turbulence
      if (ps.noise) {
        const str = evalMinMaxCurve(ps.noise.strength, nt, p.seedVel, 0)
        if (Math.abs(str) > 1e-4) {
          const freq = ps.noise.frequency || 0.5
          const scr = evalMinMaxCurve(ps.noise.scrollSpeed, nt, 0.5, 0) * this.elapsed
          evx += Math.sin(p.py * freq * 3.1 + scr + p.seedVel * 17) * str
          evy += Math.cos(p.pz * freq * 2.7 + scr + p.seedRot * 13) * str
          evz += Math.sin(p.px * freq * 3.5 + scr + p.seedSize * 19) * str
        }
      }

      // Stretched billboards need the last effective velocity, including noise and lifetime curves.
      p.stretchVelocity?.set(evx, evy, evz)
      p.px += evx * sDt
      p.py += evy * sDt
      p.pz += evz * sDt

      if (this.trailMesh) {
        const tl = p.trail.length
        const needPush =
          tl < 3 ||
          Math.hypot(p.px - p.trail[tl - 3], p.py - p.trail[tl - 2], p.pz - p.trail[tl - 1]) > 0.025
        if (needPush) {
          p.trail.push(p.px, p.py, p.pz)
          if (p.trail.length > TRAIL_MAX_POINTS * 3) p.trail.splice(0, 3)
        }
      }

      // RotationOverLifetime
      if (ps.rotationOverLifetime) {
        const rot = ps.rotationOverLifetime
        p.rz += evalMinMaxCurve(rot.z, nt, p.seedRot, 0) * sDt * p.rotSign
        if (rot.separateAxes) {
          p.rx += evalMinMaxCurve(rot.x, nt, p.seedRot, 0) * sDt * p.rotSign
          p.ry += evalMinMaxCurve(rot.y, nt, p.seedRot, 0) * sDt * p.rotSign
        }
      }
    }
    this.refreshGeometry(camera)
  }

  // Rebuild camera-facing meshes and ribbons without advancing time, emitting or sampling randomness.
  refreshGeometry(camera: THREE.Camera) {
    const ps = this.ps
    const psr = this.psr
    const camQuat = camera.quaternion
    const invHostQuat = new THREE.Quaternion()
    const localCamPos = camera.position.clone()
    if (!ps.worldSpace) {
      this.hostGroup.getWorldQuaternion(invHostQuat).invert()
      this.hostGroup.worldToLocal(localCamPos)
    }
    let count = 0
    for (let i = 0; this.mesh && this.hostGroup.visible && i < this.maxParticles; i++) {
      const p = this.particles[i]
      if (!p.alive) continue
      const nt = Math.max(0, Math.min(1, p.age / p.lifetime))

      // SizeOverLifetime
      let sx = p.sx, sy = p.sy, sz = p.sz
      if (ps.sizeOverLifetime) {
        const sol = ps.sizeOverLifetime
        const mx = Math.max(0, evalMinMaxCurve(sol.x, nt, p.seedSize, 1))
        if (sol.separateAxes) {
          sx *= mx
          sy *= Math.max(0, evalMinMaxCurve(sol.y, nt, p.seedSize, 1))
          sz *= Math.max(0, evalMinMaxCurve(sol.z, nt, p.seedSize, 1))
        } else {
          sx *= mx; sy *= mx; sz *= mx
        }
      }

      // ColorOverLifetime
      let cr = p.r0, cg = p.g0, cb = p.b0, ca = p.a0
      if (ps.colorOverLifetime) {
        evalMinMaxGradient(ps.colorOverLifetime, nt, p.seedColor, this._colTmp)
        cr *= this._colTmp[0]
        cg *= this._colTmp[1]
        cb *= this._colTmp[2]
        ca *= this._colTmp[3]
      }

      // Orientation by renderMode (properly compensating for hostGroup rotation when in local space!)
      this._dummyPos.set(p.px, p.py, p.pz)
      this._dummyScale.set(sx, sy, sz)

      if (psr.renderMode === 4) {
        // Mesh particle
        if (psr.alignment === 0 || psr.alignment === 3) {
          // View (0) / Facing (3) aligned mesh particle: Unity mesh front faces -Z, so rotate 180° around Y to face Three.js camera (+Z)
          this._dummyQuat.copy(camQuat).multiply(ROT_Y_180)
          if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
          this._tmpEuler.set(p.rx, -p.ry, -p.rz, 'ZXY')
          this._tmpQuat.setFromEuler(this._tmpEuler)
          this._dummyQuat.multiply(this._tmpQuat)
        } else if (psr.alignment === 1) {
          // World aligned mesh particle
          this._tmpEuler.set(p.rx, -p.ry, -p.rz, 'ZXY')
          this._dummyQuat.setFromEuler(this._tmpEuler)
          if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
        } else {
          // Local (2) or Velocity (4) aligned mesh particle
          this._tmpEuler.set(p.rx, -p.ry, -p.rz, 'ZXY')
          this._dummyQuat.setFromEuler(this._tmpEuler)
        }
      } else if (psr.renderMode === 2) {
        // Horizontal billboard (world XZ plane)
        this._tmpEuler.set(-Math.PI / 2, -p.rz, 0, 'YXZ')
        this._dummyQuat.setFromEuler(this._tmpEuler)
        if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
      } else if (psr.renderMode === 3) {
        // Vertical billboard (world Y-axis upright facing camera)
        const camDir = this._tmpVec.copy(camera.position)
        if (!ps.worldSpace) {
          const wp = this._tmpVec2.copy(this._dummyPos).applyMatrix4(this.hostGroup.matrixWorld)
          camDir.sub(wp)
        } else {
          camDir.sub(this._dummyPos)
        }
        camDir.y = 0
        const yaw = Math.atan2(camDir.x, camDir.z)
        this._tmpEuler.set(0, yaw, -p.rz, 'YXZ')
        this._dummyQuat.setFromEuler(this._tmpEuler)
        if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
      } else if (psr.renderMode === 1 && p.stretchVelocity) {
        // Stretched billboard: support lengthScale=0 and negative velocityScale!
        const { x: evx, y: evy, z: evz } = p.stretchVelocity
        const spd = Math.hypot(evx, evy, evz)
        const lenScale = Number.isFinite(psr.lengthScale) ? psr.lengthScale : 1
        const velScale = Number.isFinite(psr.velocityScale) ? psr.velocityScale : 0
        const rawStretch = lenScale + spd * velScale
        const stretchSign = rawStretch < 0 ? -1 : 1
        const stretch = Math.max(0.05, Math.abs(rawStretch))
        this._dummyScale.set(sx, sy * stretch, 1)
        if (spd > 1e-3) {
          this._tmpVec.set(evx * stretchSign, evy * stretchSign, evz * stretchSign).normalize()
          this._tmpVec2.copy(localCamPos).sub(this._dummyPos).normalize()
          const right = new THREE.Vector3().crossVectors(this._tmpVec2, this._tmpVec).normalize()
          if (right.lengthSq() > 1e-4) {
            const fwd = new THREE.Vector3().crossVectors(right, this._tmpVec).normalize()
            const rotM = new THREE.Matrix4().makeBasis(right, this._tmpVec, fwd)
            this._dummyQuat.setFromRotationMatrix(rotM)
          } else {
            this._dummyQuat.copy(camQuat)
            if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
          }
        } else {
          this._dummyQuat.copy(camQuat)
          if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
        }
      } else {
        // Billboard (renderMode === 0): respect alignment (0=View, 1=World, 2=Local, 3=Facing)!
        if (psr.alignment === 2) {
          // Local-aligned quad (ground magic circles, oriented rings, flat shockwaves)
          this._tmpEuler.set(p.rx, -p.ry, -p.rz, 'ZXY')
          this._dummyQuat.setFromEuler(this._tmpEuler)
        } else if (psr.alignment === 1) {
          // World-aligned quad
          this._tmpEuler.set(p.rx, -p.ry, -p.rz, 'ZXY')
          this._dummyQuat.setFromEuler(this._tmpEuler)
          if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
        } else {
          // View (0) / Facing (3) camera-facing billboard
          this._dummyQuat.copy(camQuat)
          if (Math.abs(p.rz) > 1e-4) {
            this._tmpQuat.setFromAxisAngle(this._tmpVec.set(0, 0, 1), -p.rz)
            this._dummyQuat.multiply(this._tmpQuat)
          }
          if (!ps.worldSpace) this._dummyQuat.premultiply(invHostQuat)
        }
      }

      // Apply Unity ParticleSystemRenderer.pivot offset
      // In camera-facing View/Facing space Three.js +X is screen-right (same as Unity +X),
      // whereas in local/world mirrored space X is negated.
      if (psr.pivot && (psr.pivot[0] || psr.pivot[1] || psr.pivot[2])) {
        const isCamAligned = (psr.renderMode === 0 || psr.renderMode === 4) && (psr.alignment === 0 || psr.alignment === 3)
        const pxSign = isCamAligned ? 1 : -1
        this._tmpVec.set(pxSign * psr.pivot[0] * this._dummyScale.x, psr.pivot[1] * this._dummyScale.y, psr.pivot[2] * this._dummyScale.z)
        this._tmpVec.applyQuaternion(this._dummyQuat)
        this._dummyPos.add(this._tmpVec)
      }

      this._dummyMat.compose(this._dummyPos, this._dummyQuat, this._dummyScale)
      this.mesh.setMatrixAt(count, this._dummyMat)

      const ci = count * 4
      this.colorArr[ci] = cr
      this.colorArr[ci + 1] = cg
      this.colorArr[ci + 2] = cb
      this.colorArr[ci + 3] = ca

      // TextureSheetAnimation UV rect (supports both WholeSheet animType=0 and SingleRow animType=1 + rowIndex!)
      if (ps.uv && ps.uv.tilesX > 0 && ps.uv.tilesY > 0) {
        const tx = Math.max(1, ps.uv.tilesX)
        const ty = Math.max(1, ps.uv.tilesY)
        const startF = evalMinMaxCurve(ps.uv.startFrame, nt, p.seedUv, 0)
        const cycles = ps.uv.cycles || 1
        const fCurve = evalMinMaxCurve(ps.uv.frameOverTime, nt, p.seedUv, 0)
        const rawT = Math.abs((startF + fCurve * cycles) % 1)
        let col = 0
        let row = 0
        if (ps.uv.animType === 1) {
          // SingleRow mode: animate across columns of rowIndex!
          col = Math.max(0, Math.min(tx - 1, Math.floor(rawT * tx)))
          row = Math.max(0, Math.min(ty - 1, ps.uv.rowIndex || 0))
        } else {
          // WholeSheet mode
          const total = tx * ty
          const frameIdx = Math.max(0, Math.min(total - 1, Math.floor(rawT * total)))
          col = frameIdx % tx
          row = Math.floor(frameIdx / tx)
        }
        this.uvRectArr[ci] = 1 / tx
        this.uvRectArr[ci + 1] = 1 / ty
        this.uvRectArr[ci + 2] = col / tx
        this.uvRectArr[ci + 3] = 1 - (row + 1) / ty
      } else {
        this.uvRectArr[ci] = 1
        this.uvRectArr[ci + 1] = 1
        this.uvRectArr[ci + 2] = 0
        this.uvRectArr[ci + 3] = 0
      }

      count++
    }

    this.activeCount = count
    if (this.mesh) {
      this.mesh.count = count
      if (count > 0) {
        this.mesh.instanceMatrix.needsUpdate = true
        if (this.colorAttr) this.colorAttr.needsUpdate = true
        if (this.uvRectAttr) this.uvRectAttr.needsUpdate = true
      }
    }

    // Build dynamic camera-facing ribbon geometry for ParticleSystem Trails (psr.trailMaterialId)
    if (this.trailMesh && this.trailPosArr && this.trailColArr && this.trailUvArr) {
      let vIdx = 0
      const maxVerts = this.trailPosArr.length / 3
      const camPos = ps.worldSpace ? camera.position : localCamPos
      const segDir = this._tmpVec
      const toCam = this._tmpVec2
      const side = new THREE.Vector3()
      let aliveTrails = 0

      if (this.hostGroup.visible) {
        for (let i = 0; i < this.maxParticles; i++) {
          const p = this.particles[i]
          if (!p.alive || p.trail.length < 6) continue
          aliveTrails++
          const pts = p.trail.length / 3
          const nt = Math.max(0, Math.min(1, p.age / p.lifetime))
          let cr = p.r0, cg = p.g0, cb = p.b0, ca = p.a0
          if (ps.colorOverLifetime) {
            evalMinMaxGradient(ps.colorOverLifetime, nt, p.seedColor, this._colTmp)
            cr *= this._colTmp[0]; cg *= this._colTmp[1]; cb *= this._colTmp[2]; ca *= this._colTmp[3]
          }
          const halfW = Math.max(0.02, p.sx * 0.45)

          for (let k = 0; k < pts - 1; k++) {
            if (vIdx + 6 > maxVerts) break
            const a0 = k * 3
            const b0 = (k + 1) * 3
            const ax = p.trail[a0], ay = p.trail[a0 + 1], az = p.trail[a0 + 2]
            const bx = p.trail[b0], by = p.trail[b0 + 1], bz = p.trail[b0 + 2]
            segDir.set(bx - ax, by - ay, bz - az)
            if (segDir.lengthSq() < 1e-6) continue
            segDir.normalize()
            toCam.set(camPos.x - ax, camPos.y - ay, camPos.z - az).normalize()
            side.crossVectors(segDir, toCam)
            if (side.lengthSq() < 1e-5) side.set(1, 0, 0)
            else side.normalize()

            const u0 = k / (pts - 1)
            const u1 = (k + 1) / (pts - 1)
            const w0 = halfW * (0.15 + 0.85 * u0)
            const w1 = halfW * (0.15 + 0.85 * u1)
            const al0 = ca * u0
            const al1 = ca * u1

            const sx0 = side.x * w0, sy0 = side.y * w0, sz0 = side.z * w0
            const sx1 = side.x * w1, sy1 = side.y * w1, sz1 = side.z * w1

            const put = (x: number, y: number, z: number, u: number, v: number, a: number) => {
              const pi = vIdx * 3
              this.trailPosArr![pi] = x; this.trailPosArr![pi + 1] = y; this.trailPosArr![pi + 2] = z
              const ci = vIdx * 4
              this.trailColArr![ci] = cr; this.trailColArr![ci + 1] = cg; this.trailColArr![ci + 2] = cb; this.trailColArr![ci + 3] = a
              const ui = vIdx * 2
              this.trailUvArr![ui] = u; this.trailUvArr![ui + 1] = v
              vIdx++
            }
            // Two triangles forming ribbon segment
            put(ax - sx0, ay - sy0, az - sz0, u0, 0, al0)
            put(ax + sx0, ay + sy0, az + sz0, u0, 1, al0)
            put(bx + sx1, by + sy1, bz + sz1, u1, 1, al1)
            put(ax - sx0, ay - sy0, az - sz0, u0, 0, al0)
            put(bx + sx1, by + sy1, bz + sz1, u1, 1, al1)
            put(bx - sx1, by - sy1, bz - sz1, u1, 0, al1)
          }
        }
      }
      if (!this.mesh) this.activeCount = aliveTrails
      this.trailMesh.geometry.setDrawRange(0, vIdx)
      if (vIdx > 0) {
        ;(this.trailMesh.geometry.getAttribute('position') as THREE.BufferAttribute).needsUpdate = true
        ;(this.trailMesh.geometry.getAttribute('color') as THREE.BufferAttribute).needsUpdate = true
        ;(this.trailMesh.geometry.getAttribute('uv') as THREE.BufferAttribute).needsUpdate = true
      }
    }
    this.syncVisibility()
  }
}

export class VfxViewportEngine {
  private readonly container: HTMLElement
  private readonly renderer: THREE.WebGLRenderer
  private readonly scene = new THREE.Scene()
  private readonly camera: THREE.PerspectiveCamera
  private readonly vfxRoot = new THREE.Group()
  private readonly worldParticlesGroup = new THREE.Group()
  private readonly helpersGroup = new THREE.Group()
  private readonly charRefGroup = new THREE.Group()

  // Bloom post-processing
  private readonly postScene = new THREE.Scene()
  private readonly postCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  private readonly postQuad: THREE.Mesh
  private readonly hdrTarget: THREE.WebGLRenderTarget
  private readonly bloomTargets: THREE.WebGLRenderTarget[] = []
  private readonly prefilterMat: THREE.ShaderMaterial
  private readonly downMat: THREE.ShaderMaterial
  private readonly upMat: THREE.ShaderMaterial
  private readonly compositeMat: THREE.ShaderMaterial

  private readonly textureCache = new Map<string, THREE.Texture>()
  private libraryQuery = ''
  private readonly lineGeometries: THREE.BufferGeometry[] = []
  private readonly meshGeomCache = new Map<string, Promise<THREE.BufferGeometry | null>>()
  private readonly textureLoader = new THREE.TextureLoader()

  private currentPkg: VfxPackage | null = null
  private compositeCount = 0
  private compositeRoots = new Map<string, THREE.Group>()
  private previewScale = 1.0
  private pendingLoad: symbol | null = null
  private emitters: ParticleEmitterInstance[] = []
  private staticMats: ManagedVfxMaterial[] = []
  private nodeGroups = new Map<string, THREE.Group>()
  private hierarchyMeta: VfxHierarchyItem[] = []
  private onCycleCb?: () => void

  // Playback state
  private playing = false
  private speed = 1.0
  private loopOverride = true
  private simTime = 0
  private effectDuration = 0
  private bloomEnabled = true
  private bloomStrength = 0.65
  private envPreset: VfxEnvPreset = 'studio-dark'

  // Camera orbit state
  private target = new THREE.Vector3(0, 0.4, 0)
  private cameraChanged = false
  private spherical = new THREE.Spherical(4.2, Math.PI * 0.44, Math.PI * 0.22)
  private dragMode: 'none' | 'orbit' | 'pan' = 'none'
  private lastX = 0
  private lastY = 0

  private rafId = 0
  private lastFrameMs = 0
  private fpsSmooth = 60
  private telemetryCb?: (t: VfxPlaybackTelemetry) => void
  private lastTelemetryMs = 0
  private resizeObs: ResizeObserver

  constructor(container: HTMLElement, onTelemetry?: (t: VfxPlaybackTelemetry) => void) {
    this.container = container
    this.telemetryCb = onTelemetry

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance',
    })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    this.renderer.outputColorSpace = THREE.SRGBColorSpace
    this.renderer.toneMapping = THREE.NoToneMapping
    container.appendChild(this.renderer.domElement)

    this.camera = new THREE.PerspectiveCamera(45, 1, 0.05, 500)
    this.scene.add(this.helpersGroup)
    this.scene.add(this.charRefGroup)
    this.scene.add(this.vfxRoot)
    this.scene.add(this.worldParticlesGroup)

    // Lighting for opaque mesh renderers
    const amb = new THREE.AmbientLight(0xdce6f5, 0.9)
    const dir = new THREE.DirectionalLight(0xfff4e0, 1.4)
    dir.position.set(6, 10, 8)
    this.scene.add(amb, dir)

    this.buildHelpers()
    this.buildCharRef()
    this.charRefGroup.visible = false

    // Setup HDR + Dual Kawase Bloom pipeline
    this.hdrTarget = new THREE.WebGLRenderTarget(1, 1, {
      type: THREE.HalfFloatType,
      colorSpace: THREE.LinearSRGBColorSpace,
      samples: 2,
    })
    for (let i = 0; i < 4; i++) {
      this.bloomTargets.push(new THREE.WebGLRenderTarget(1, 1, {
        type: THREE.HalfFloatType,
        colorSpace: THREE.LinearSRGBColorSpace,
        depthBuffer: false,
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
      }))
    }
    const fsVert = `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`
    this.prefilterMat = new THREE.ShaderMaterial({
      uniforms: { tInput: { value: null }, uThreshold: { value: 0.88 } },
      vertexShader: fsVert,
      fragmentShader: `
        varying vec2 vUv; uniform sampler2D tInput; uniform float uThreshold;
        void main() {
          vec3 c = min(texture2D(tInput, vUv).rgb, vec3(24.0));
          float l = max(max(c.r, c.g), c.b);
          float knee = uThreshold * 0.45;
          float soft = clamp(l - uThreshold + knee, 0.0, 2.0 * knee);
          soft = (soft * soft) / max(4.0 * knee, 1e-4);
          float contrib = max(soft, l - uThreshold) / max(l, 1e-4);
          gl_FragColor = vec4(c * contrib, 1.0);
        }
      `,
      depthTest: false, depthWrite: false,
    })
    this.downMat = new THREE.ShaderMaterial({
      uniforms: { tInput: { value: null }, uTexel: { value: new THREE.Vector2() } },
      vertexShader: fsVert,
      fragmentShader: `
        varying vec2 vUv; uniform sampler2D tInput; uniform vec2 uTexel;
        void main() {
          vec3 c = texture2D(tInput, vUv).rgb * 0.5;
          c += (texture2D(tInput, vUv + vec2(-1.0,-1.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2( 1.0,-1.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2(-1.0, 1.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2( 1.0, 1.0)*uTexel).rgb) * 0.125;
          gl_FragColor = vec4(c, 1.0);
        }
      `,
      depthTest: false, depthWrite: false,
    })
    this.upMat = new THREE.ShaderMaterial({
      uniforms: { tInput: { value: null }, uTexel: { value: new THREE.Vector2() }, uWeight: { value: 1.0 } },
      vertexShader: fsVert,
      fragmentShader: `
        varying vec2 vUv; uniform sampler2D tInput; uniform vec2 uTexel; uniform float uWeight;
        void main() {
          vec3 c = texture2D(tInput, vUv).rgb * 4.0;
          c += (texture2D(tInput, vUv + vec2(-1.0,0.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2( 1.0,0.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2(0.0,-1.0)*uTexel).rgb +
                texture2D(tInput, vUv + vec2(0.0, 1.0)*uTexel).rgb) * 2.0;
          c += texture2D(tInput, vUv + vec2(-1.0,-1.0)*uTexel).rgb +
               texture2D(tInput, vUv + vec2( 1.0,-1.0)*uTexel).rgb +
               texture2D(tInput, vUv + vec2(-1.0, 1.0)*uTexel).rgb +
               texture2D(tInput, vUv + vec2( 1.0, 1.0)*uTexel).rgb;
          gl_FragColor = vec4(c / 16.0 * uWeight, 1.0);
        }
      `,
      depthTest: false, depthWrite: false,
      blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
      blendEquation: THREE.AddEquation,
    })
    this.compositeMat = new THREE.ShaderMaterial({
      uniforms: {
        tScene: { value: null },
        tBloom: { value: null },
        uBloomStrength: { value: this.bloomStrength },
        uTransparent: { value: 0.0 },
      },
      vertexShader: fsVert,
      fragmentShader: `
        varying vec2 vUv; uniform sampler2D tScene; uniform sampler2D tBloom;
        uniform float uBloomStrength; uniform float uTransparent;
        vec3 aces(vec3 x) {
          return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
        }
        void main() {
          vec4 sc = texture2D(tScene, vUv);
          vec3 bl = texture2D(tBloom, vUv).rgb * uBloomStrength;
          vec3 col = sc.rgb + bl;
          col = aces(col);
          col = pow(col, vec3(1.0 / 2.2));
          float alpha = 1.0;
          if (uTransparent > 0.5) {
            float lum = max(max(col.r, col.g), col.b);
            alpha = clamp(max(sc.a, lum), 0.0, 1.0);
          }
          gl_FragColor = vec4(col, alpha);
        }
      `,
      depthTest: false, depthWrite: false,
    })
    this.postQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.compositeMat)
    this.postQuad.frustumCulled = false
    this.postScene.add(this.postQuad)

    this.setEnvPreset(this.envPreset)
    this.updateCamera()
    this.bindInput()

    this.resizeObs = new ResizeObserver(() => this.resize())
    this.resizeObs.observe(container)
    this.resize()

    this.lastFrameMs = performance.now()
    this.loop(this.lastFrameMs)
  }

  private buildHelpers() {
    const grid = new THREE.GridHelper(20, 20, 0x56565c, 0x35353a)
    grid.position.y = 0.001
    this.helpersGroup.add(grid)

    const axes = new THREE.AxesHelper(1.2)
    axes.position.y = 0.004
    this.helpersGroup.add(axes)
  }

  private buildCharRef() {
    // 1.65m translucent character height silhouette (neutral studio wire tone)
    const mat = new THREE.MeshBasicMaterial({
      color: 0xa7a7a8,
      wireframe: true,
      transparent: true,
      opacity: 0.24,
      depthWrite: false,
    })
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.24, 0.92, 6, 12), mat)
    body.position.y = 0.72
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.14, 12, 10), mat)
    head.position.y = 1.48
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.32, 0.36, 32), new THREE.MeshBasicMaterial({
      color: 0xf6c86d, transparent: true, opacity: 0.32, side: THREE.DoubleSide, depthWrite: false,
    }))
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.005
    this.charRefGroup.add(body, head, ring)
  }

  private bindInput() {
    const el = this.renderer.domElement
    el.addEventListener('contextmenu', (e) => e.preventDefault())
    el.addEventListener('pointerdown', (e) => {
      el.setPointerCapture(e.pointerId)
      this.lastX = e.clientX
      this.lastY = e.clientY
      this.dragMode = e.button === 0 && !e.shiftKey ? 'orbit' : 'pan'
    })
    el.addEventListener('pointermove', (e) => {
      if (this.dragMode === 'none') return
      const dx = e.clientX - this.lastX
      const dy = e.clientY - this.lastY
      this.lastX = e.clientX
      this.lastY = e.clientY
      if (this.dragMode === 'orbit') {
        this.spherical.theta -= dx * 0.0065
        this.spherical.phi = Math.max(0.08, Math.min(Math.PI - 0.08, this.spherical.phi - dy * 0.0065))
      } else {
        const panScale = this.spherical.radius * 0.0014
        const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 0).multiplyScalar(-dx * panScale)
        const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 1).multiplyScalar(dy * panScale)
        this.target.add(right).add(up)
      }
      this.updateCamera()
    })
    el.addEventListener('pointerup', (e) => {
      this.dragMode = 'none'
      if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId)
    })
    el.addEventListener('wheel', (e) => {
      e.preventDefault()
      const factor = Math.exp(e.deltaY * 0.0012)
      this.spherical.radius = Math.max(0.6, Math.min(60, this.spherical.radius * factor))
      this.updateCamera()
    }, { passive: false })
  }

  private updateCamera() {
    const offset = new THREE.Vector3().setFromSpherical(this.spherical)
    this.camera.position.copy(this.target).add(offset)
    this.camera.lookAt(this.target)
    this.cameraChanged = true
  }

  resetCamera() {
    this.target.set(0, 0.4, 0)
    this.spherical.set(4.2, Math.PI * 0.44, Math.PI * 0.22)
    this.updateCamera()
  }

  getCameraState() {
    return {
      target: [this.target.x, this.target.y, this.target.z] as Vec3,
      radius: this.spherical.radius,
      phi: this.spherical.phi,
      theta: this.spherical.theta,
    }
  }

  setCameraState(state: { target: Vec3; radius: number; phi: number; theta: number }) {
    this.target.set(state.target[0], state.target[1], state.target[2])
    this.spherical.set(state.radius, state.phi, state.theta)
    this.updateCamera()
  }

  setPreviewScale(scale: number) {
    this.previewScale = Math.max(0.1, Math.min(10, scale))
    if (this.compositeCount === 0) {
      this.vfxRoot.scale.setScalar(this.previewScale)
      this.vfxRoot.updateMatrixWorld(true)
    }
  }

  setOnCycleComplete(cb?: () => void) {
    this.onCycleCb = cb
  }

  getEffectDuration() {
    return this.effectDuration
  }

  snapView(view: 'iso' | 'top' | 'front' | 'right') {
    this.target.set(0, 0.4, 0)
    if (view === 'iso') this.spherical.set(4.2, Math.PI * 0.44, Math.PI * 0.22)
    else if (view === 'top') this.spherical.set(5.2, 0.09, 0)
    else if (view === 'front') this.spherical.set(4.0, Math.PI * 0.5, 0)
    else if (view === 'right') this.spherical.set(4.0, Math.PI * 0.5, Math.PI * 0.5)
    this.updateCamera()
  }

  setEnvPreset(preset: VfxEnvPreset) {
    this.envPreset = preset
    const colors: Record<VfxEnvPreset, number> = {
      'studio-dark': 0x1d1d21,
      'studio-gray': 0x323237,
      'teyvat-day': 0x5a7fa6,
      'teyvat-night': 0x131926,
    }
    this.scene.background = new THREE.Color(colors[preset])
  }

  setGridVisible(v: boolean) {
    this.helpersGroup.visible = v
  }

  setCharRefVisible(v: boolean) {
    this.charRefGroup.visible = v
  }

  setBloom(enabled: boolean, strength?: number) {
    this.bloomEnabled = enabled
    if (strength !== undefined) {
      this.bloomStrength = strength
      this.compositeMat.uniforms.uBloomStrength.value = strength
    }
  }

  setPlaying(p: boolean) { this.playing = p && (this.currentPkg !== null || this.compositeCount > 0) }
  setSpeed(s: number) { this.speed = Math.max(0.05, Math.min(4, s)) }
  setLoopOverride(loop: boolean) { this.loopOverride = loop }

  private resetSimulation() {
    this.simTime = 0
    for (const m of this.staticMats) m.setTime(0)
    for (const em of this.emitters) {
      em.reset()
      em.prewarm(this.camera)
    }
  }

  restart() {
    if (!this.currentPkg && this.compositeCount === 0) return
    this.resetSimulation()
    this.playing = true
  }

  stepOnce(dt = 1 / 30) {
    this.playing = false
    this.tickSimulation(dt)
  }

  scrubTo(targetTime: number) {
    const clamped = Math.max(0, Math.min(this.effectDuration, targetTime))
    this.resetSimulation()
    // effectDuration is capped at 10 s, so even the longest seek is at most 300 steps.
    const stepDt = 1 / 30
    const steps = Math.ceil(clamped / stepDt)
    for (let i = 1; i <= steps; i++) {
      const dt = Math.min(i * stepDt, clamped) - this.simTime
      if (dt > 0) this.tickSimulation(dt)
    }
  }

  setNodeVisible(path: string, visible: boolean) {
    const grp = this.nodeGroups.get(path)
    if (grp) grp.visible = visible
    for (const em of this.emitters) {
      if (visible && em.hostGroup === grp) em.refreshGeometry(this.camera)
      else em.syncVisibility()
    }
    const item = this.hierarchyMeta.find((h) => h.path === path)
    if (item) item.visible = visible
  }

  getHierarchy(): VfxHierarchyItem[] {
    for (const h of this.hierarchyMeta) {
      const em = this.emitters.find((e) => e.path === h.path)
      if (em) h.activeParticles = em.activeCount
    }
    return this.hierarchyMeta
  }

  capturePngDataUrl(transparent = false): string {
    if (!transparent) {
      this.renderFrame()
      return this.renderer.domElement.toDataURL('image/png')
    }
    const prevBg = this.scene.background
    const prevGrid = this.helpersGroup.visible
    const prevChar = this.charRefGroup.visible
    this.helpersGroup.visible = false
    this.charRefGroup.visible = false
    this.scene.background = null
    this.renderer.setClearColor(0x000000, 0)
    this.compositeMat.uniforms.uTransparent.value = 1.0
    this.renderFrame()
    const url = this.renderer.domElement.toDataURL('image/png')
    this.compositeMat.uniforms.uTransparent.value = 0.0
    this.renderer.setClearColor(0x000000, 1)
    this.scene.background = prevBg
    this.helpersGroup.visible = prevGrid
    this.charRefGroup.visible = prevChar
    this.renderFrame()
    return url
  }

  captureSpriteSheet(cols = 4, rows = 4, cellSize = 256, transparent = true): string {
    const totalFrames = Math.max(1, cols * rows)
    const wasPlaying = this.playing
    const prevTime = this.simTime
    const prevBg = this.scene.background
    const prevGrid = this.helpersGroup.visible
    const prevChar = this.charRefGroup.visible

    this.playing = false
    if (transparent) {
      this.helpersGroup.visible = false
      this.charRefGroup.visible = false
      this.scene.background = null
      this.renderer.setClearColor(0x000000, 0)
      this.compositeMat.uniforms.uTransparent.value = 1.0
    }

    const out = document.createElement('canvas')
    out.width = cols * cellSize
    out.height = rows * cellSize
    const ctx = out.getContext('2d')!
    const srcCanvas = this.renderer.domElement
    const dur = Math.max(0.2, this.effectDuration || 2.0)

    for (let i = 0; i < totalFrames; i++) {
      const t = totalFrames === 1 ? 0 : (i / (totalFrames - 1)) * dur
      this.scrubTo(t)
      this.renderFrame()
      const cx = (i % cols) * cellSize
      const cy = Math.floor(i / cols) * cellSize
      // Center-crop square from viewport canvas
      const sw = srcCanvas.width
      const sh = srcCanvas.height
      const side = Math.min(sw, sh)
      const sx = (sw - side) * 0.5
      const sy = (sh - side) * 0.5
      ctx.drawImage(srcCanvas, sx, sy, side, side, cx, cy, cellSize, cellSize)
    }

    if (transparent) {
      this.compositeMat.uniforms.uTransparent.value = 0.0
      this.renderer.setClearColor(0x000000, 1)
      this.scene.background = prevBg
      this.helpersGroup.visible = prevGrid
      this.charRefGroup.visible = prevChar
    }
    this.scrubTo(prevTime)
    this.playing = wasPlaying
    this.renderFrame()
    return out.toDataURL('image/png')
  }

  getCanvas(): HTMLCanvasElement {
    return this.renderer.domElement
  }

  private loadTexture(texId: string): THREE.Texture {
    const cached = this.textureCache.get(texId)
    if (cached) return cached
    const url = `/vfx-lib/textures/${encodeURIComponent(texId)}.webp${this.libraryQuery}`
    const tex = this.textureLoader.load(url, undefined, undefined, () => {
      if (this.textureCache.get(texId) === tex) this.textureCache.delete(texId)
      tex.dispose()
    })
    // Respect Genshin's explicit wrap-mode naming conventions (_Mirror / _Clamp)
    const lowerId = texId.toLowerCase()
    const wrap = lowerId.includes('_mirror')
      ? THREE.MirroredRepeatWrapping
      : lowerId.includes('_clamp')
        ? THREE.ClampToEdgeWrapping
        : THREE.RepeatWrapping
    tex.wrapS = wrap
    tex.wrapT = wrap
    // Keep raw linear values so mask, noise, dissolve, and smoke channels are never distorted by sRGB gamma;
    // the fragment shader decodes sRGB -> Linear strictly for full-color RGB base textures.
    tex.colorSpace = THREE.NoColorSpace
    tex.flipY = true
    this.textureCache.set(texId, tex)
    return tex
  }

  private getMeshGeometry(meshId: string): Promise<THREE.BufferGeometry | null> {
    const cached = this.meshGeomCache.get(meshId)
    if (cached) return cached

    const p = (async () => {
      if (meshId === 'builtin:quad') return new THREE.PlaneGeometry(1, 1)
      if (meshId === 'builtin:plane') {
        const g = new THREE.PlaneGeometry(10, 10)
        g.rotateX(-Math.PI / 2)
        return g
      }
      if (meshId === 'builtin:sphere') return new THREE.SphereGeometry(0.5, 20, 14)
      if (meshId === 'builtin:cube') return new THREE.BoxGeometry(1, 1, 1)
      if (meshId === 'builtin:cylinder') return new THREE.CylinderGeometry(0.5, 0.5, 2, 20)
      if (meshId === 'builtin:capsule') return new THREE.CapsuleGeometry(0.5, 1, 8, 16)

      try {
        const res = await fetch(`/vfx-lib/meshes/${encodeURIComponent(meshId)}.json${this.libraryQuery}`)
        if (!res.ok) return null
        const data = (await res.json()) as VfxMeshData
        // Treat empty or truncated positions as a failed load so reselection can retry.
        if (!Number.isInteger(data.vc) || data.vc <= 0 || !Array.isArray(data.p) || data.p.length !== data.vc * 3) return null
        const geom = new THREE.BufferGeometry()
        const pos = new Float32Array(data.p.length)
        for (let i = 0; i < data.p.length; i += 3) {
          pos[i] = -data.p[i]
          pos[i + 1] = data.p[i + 1]
          pos[i + 2] = data.p[i + 2]
        }
        geom.setAttribute('position', new THREE.BufferAttribute(pos, 3))
        if (data.n && data.n.length === data.p.length) {
          const norm = new Float32Array(data.n.length)
          for (let i = 0; i < data.n.length; i += 3) {
            norm[i] = -data.n[i]
            norm[i + 1] = data.n[i + 1]
            norm[i + 2] = data.n[i + 2]
          }
          geom.setAttribute('normal', new THREE.BufferAttribute(norm, 3))
        }
        if (data.uv && data.uv.length >= data.vc * 2) {
          geom.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(data.uv), 2))
        } else {
          geom.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(data.vc * 2), 2))
        }
        if (data.c && data.c.length >= data.vc * 4) {
          geom.setAttribute('color', new THREE.BufferAttribute(new Float32Array(data.c), 4))
        }
        if (data.i && data.i.length > 0) {
          const idx = new Uint32Array(data.i.length)
          // Flip triangle winding after X mirror
          for (let i = 0; i + 2 < data.i.length; i += 3) {
            idx[i] = data.i[i]
            idx[i + 1] = data.i[i + 2]
            idx[i + 2] = data.i[i + 1]
          }
          geom.setIndex(new THREE.BufferAttribute(idx, 1))
        }
        if (!data.n) geom.computeVertexNormals()
        return geom
      } catch {
        return null
      }
    })()

    this.meshGeomCache.set(meshId, p)
    void p.then(geometry => {
      if (!geometry && this.meshGeomCache.get(meshId) === p) this.meshGeomCache.delete(meshId)
    })
    return p
  }

  resetLibrary(query: string) {
    this.clearVfx()
    this.libraryQuery = query
    for (const tex of this.textureCache.values()) tex.dispose()
    this.textureCache.clear()
    for (const geometry of this.meshGeomCache.values()) void geometry.then(g => g?.dispose())
    this.meshGeomCache.clear()
  }

  clearVfx() {
    for (const em of this.emitters) em.dispose()
    this.emitters = []
    for (const m of this.staticMats) m.material.dispose()
    this.staticMats = []
    for (const g of this.lineGeometries) g.dispose()
    this.lineGeometries.length = 0
    this.nodeGroups.clear()
    this.compositeRoots.clear()
    this.hierarchyMeta = []
    while (this.vfxRoot.children.length > 0) this.vfxRoot.remove(this.vfxRoot.children[0])
    while (this.worldParticlesGroup.children.length > 0) this.worldParticlesGroup.remove(this.worldParticlesGroup.children[0])
    this.vfxRoot.scale.set(1, 1, 1)
    this.pendingLoad = null
    this.currentPkg = null
    this.compositeCount = 0
    this.playing = false
    this.simTime = 0
    this.effectDuration = 0
  }

  private mountPackageTree(
    pkg: VfxPackage,
    parentContainer: THREE.Object3D,
    quadGeom: THREE.BufferGeometry,
    meshMap: Map<string, THREE.BufferGeometry | null>,
    pathPrefix: string,
    depthOffset: number,
    rootNameOverride?: string,
  ): number {
    let computedDur = pkg.duration > 0 ? pkg.duration : 0
    const buildTree = (node: VfxNode, parentObj: THREE.Object3D, path: string, depth: number, isRoot: boolean) => {
      const grp = new THREE.Group()
      grp.name = isRoot && rootNameOverride ? rootNameOverride : node.name
      if (isRoot) {
        grp.position.set(0, 0, 0)
        grp.quaternion.identity()
        grp.scale.set(1, 1, 1)
      } else {
        grp.position.copy(unityPos(node.pos))
        grp.quaternion.copy(unityQuat(node.rot))
        grp.scale.set(node.scale[0] || 1, node.scale[1] || 1, node.scale[2] || 1)
      }
      grp.visible = node.active !== false
      parentObj.add(grp)
      this.nodeGroups.set(path, grp)

      const hItem: VfxHierarchyItem = {
        path,
        name: grp.name,
        depth,
        active: node.active,
        visible: grp.visible,
        hasParticleSystem: Boolean(node.particleSystem),
        hasMeshRenderer: Boolean(node.meshRenderer),
        hasTrail: Boolean(node.trailRenderer),
        hasLine: Boolean(node.lineRenderer),
        renderMode: node.particleRenderer?.renderMode,
        materialId: node.particleRenderer?.materialId ?? node.meshRenderer?.materialIds?.[0] ?? node.lineRenderer?.materialId ?? node.trailRenderer?.materialId ?? null,
        activeParticles: 0,
        maxParticles: node.particleSystem?.maxParticles ?? 0,
      }
      this.hierarchyMeta.push(hItem)

      if (node.particleSystem && node.particleRenderer) {
        const ps = node.particleSystem
        const psr = node.particleRenderer
        const isRenderable = Boolean(psr.materialId) && psr.renderMode !== 5
        if (isRenderable) {
          const d = (ps.duration || 1) + evalMinMaxCurve(ps.startDelay, 0, 0.5, 0) + evalMinMaxCurve(ps.startLifetime, 0, 0.5, 0) * 0.5
          if (d > computedDur) computedDur = Math.min(8, d)
        }

        const matDef = psr.materialId ? pkg.materials[psr.materialId] : undefined
        let geom: THREE.BufferGeometry = quadGeom
        if (psr.renderMode === 4) {
          for (const id of psr.meshIds ?? []) {
            const candidate = meshMap.get(id)
            if (!candidate) continue
            geom = candidate
            break
          }
        }
        const hasVCol = Boolean(geom.getAttribute('color'))
        const managedMat = matDef ? buildGenshinVfxMaterial(matDef, (id) => this.loadTexture(id), true, hasVCol) : null
        const trailMatDef = psr.trailMaterialId ? pkg.materials[psr.trailMaterialId] : undefined
        const managedTrailMat = trailMatDef ? buildGenshinVfxMaterial(trailMatDef, (id) => this.loadTexture(id), false, true) : null
        const shapeGeom = ps.shape?.meshId ? (meshMap.get(ps.shape.meshId) ?? null) : null
        const em = new ParticleEmitterInstance(path, node, ps, psr, grp, this.worldParticlesGroup, geom, managedMat, shapeGeom, managedTrailMat)
        this.emitters.push(em)
      }

      if (node.meshRenderer) {
        const g = meshMap.get(node.meshRenderer.meshId)
        if (g) {
          const mid = node.meshRenderer.materialIds?.[0]
          const matDef = mid ? pkg.materials[mid] : undefined
          const hasVCol = Boolean(g.getAttribute('color'))
          const managed = buildGenshinVfxMaterial(matDef, (id) => this.loadTexture(id), false, hasVCol)
          this.staticMats.push(managed)
          const m = new THREE.Mesh(g, managed.material)
          m.frustumCulled = false
          grp.add(m)
        }
      }

      if (node.lineRenderer && node.lineRenderer.positions?.length >= 2) {
        const pts = node.lineRenderer.positions.map((p) => unityPos(p))
        const curve = new THREE.CatmullRomCurve3(pts, node.lineRenderer.loop)
        const radius = Math.max(0.015, (node.lineRenderer.widthMultiplier || 0.1) * 0.5)
        const tube = new THREE.TubeGeometry(curve, Math.max(8, pts.length * 4), radius, 6, node.lineRenderer.loop)
        this.lineGeometries.push(tube)
        const matDef = node.lineRenderer.materialId ? pkg.materials[node.lineRenderer.materialId] : undefined
        const managed = buildGenshinVfxMaterial(matDef, (id) => this.loadTexture(id), false, false)
        this.staticMats.push(managed)
        const mesh = new THREE.Mesh(tube, managed.material)
        grp.add(mesh)
      }

      if (node.children) {
        node.children.forEach((ch, idx) => buildTree(ch, grp, `${path}/${idx}`, depth + 1, false))
      }
    }
    buildTree(pkg.root, parentContainer, pathPrefix, depthOffset, true)
    return computedDur
  }

  async loadVfx(pkg: VfxPackage): Promise<VfxHierarchyItem[]> {
    this.clearVfx()
    const load = this.pendingLoad = Symbol()

    const neededMeshes = new Set<string>()
    const scanMeshes = (n: VfxNode) => {
      if (n.particleRenderer?.meshIds) for (const id of n.particleRenderer.meshIds) neededMeshes.add(id)
      if (n.particleSystem?.shape?.meshId) neededMeshes.add(n.particleSystem.shape.meshId)
      if (n.meshRenderer?.meshId) neededMeshes.add(n.meshRenderer.meshId)
      if (n.children) for (const ch of n.children) scanMeshes(ch)
    }
    scanMeshes(pkg.root)
    const meshMap = new Map<string, THREE.BufferGeometry | null>()
    await Promise.all([...neededMeshes].map(async (id) => {
      meshMap.set(id, await this.getMeshGeometry(id))
    }))
    if (this.pendingLoad !== load) return []
    this.pendingLoad = null

    const quadGeom = new THREE.PlaneGeometry(1, 1)
    const computedDur = this.mountPackageTree(pkg, this.vfxRoot, quadGeom, meshMap, '0', 0)
    this.vfxRoot.scale.setScalar(this.previewScale)
    this.effectDuration = pkg.duration > 0
      ? Math.max(0.6, Math.min(10.0, pkg.duration + 0.5))
      : Math.max(1.5, Math.min(8.0, computedDur || 3.0))
    this.vfxRoot.updateMatrixWorld(true)

    for (const em of this.emitters) em.prewarm(this.camera)
    this.currentPkg = pkg
    this.tickSimulation(0.016)
    this.playing = true
    return this.getHierarchy()
  }

  async loadCompositeVfx(
    entries: {
      uid: string
      label: string
      pkg: VfxPackage
      position: Vec3
      rotation: Vec3
      scale: Vec3
      visible?: boolean
    }[],
  ): Promise<VfxHierarchyItem[]> {
    this.clearVfx()
    if (!entries.length) return []
    const load = this.pendingLoad = Symbol()

    const neededMeshes = new Set<string>()
    const scanMeshes = (n: VfxNode) => {
      if (n.particleRenderer?.meshIds) for (const id of n.particleRenderer.meshIds) neededMeshes.add(id)
      if (n.particleSystem?.shape?.meshId) neededMeshes.add(n.particleSystem.shape.meshId)
      if (n.meshRenderer?.meshId) neededMeshes.add(n.meshRenderer.meshId)
      if (n.children) for (const ch of n.children) scanMeshes(ch)
    }
    for (const e of entries) scanMeshes(e.pkg.root)
    const meshMap = new Map<string, THREE.BufferGeometry | null>()
    await Promise.all([...neededMeshes].map(async (id) => {
      meshMap.set(id, await this.getMeshGeometry(id))
    }))
    if (this.pendingLoad !== load) return []
    this.pendingLoad = null

    const quadGeom = new THREE.PlaneGeometry(1, 1)
    let maxDur = 0
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i]
      const wrapper = new THREE.Group()
      wrapper.name = e.label
      wrapper.position.set(e.position[0], e.position[1], e.position[2])
      wrapper.rotation.set(e.rotation[0] * DEG2RAD, e.rotation[1] * DEG2RAD, e.rotation[2] * DEG2RAD, 'YXZ')
      wrapper.scale.set(e.scale[0] || 1, e.scale[1] || 1, e.scale[2] || 1)
      wrapper.visible = e.visible !== false
      this.vfxRoot.add(wrapper)
      this.compositeRoots.set(e.uid, wrapper)
      const d = this.mountPackageTree(e.pkg, wrapper, quadGeom, meshMap, `q${i}`, 0, e.label)
      const ed = e.pkg.duration > 0 ? Math.max(0.6, Math.min(10.0, e.pkg.duration + 0.5)) : Math.max(1.5, Math.min(8.0, d || 3.0))
      if (ed > maxDur) maxDur = ed
    }

    this.compositeCount = entries.length
    this.currentPkg = entries[0]?.pkg ?? null
    this.effectDuration = maxDur || 3.0
    this.vfxRoot.updateMatrixWorld(true)
    for (const em of this.emitters) {
      em.prewarm(this.camera)
      em.syncVisibility()
    }
    this.tickSimulation(0.016)
    this.playing = true
    return this.getHierarchy()
  }

  updateCompositeTransform(uid: string, position: Vec3, rotation: Vec3, scale: Vec3) {
    const grp = this.compositeRoots.get(uid)
    if (!grp) return
    grp.position.set(position[0], position[1], position[2])
    grp.rotation.set(rotation[0] * DEG2RAD, rotation[1] * DEG2RAD, rotation[2] * DEG2RAD, 'YXZ')
    grp.scale.set(scale[0] || 1, scale[1] || 1, scale[2] || 1)
    grp.updateMatrixWorld(true)
    this.cameraChanged = true
  }

  setCompositeVisible(uid: string, visible: boolean) {
    const grp = this.compositeRoots.get(uid)
    if (!grp) return
    grp.visible = visible
    for (const em of this.emitters) em.syncVisibility()
    this.cameraChanged = true
  }

  private tickSimulation(dt: number) {
    if (!this.currentPkg && this.compositeCount === 0) return
    const prevTime = this.simTime
    this.simTime += dt

    for (const m of this.staticMats) m.setTime(this.simTime)
    for (const em of this.emitters) em.step(dt, this.camera, this.loopOverride, this.effectDuration)
    this.cameraChanged = false

    // Auto-replay one-shot effects cleanly when loopOverride is enabled
    const renderableEmitters = this.emitters.filter((e) => e.mesh !== null || e.trailMesh !== null)
    const anyLoopingEmitter = renderableEmitters.some((e) => e.ps.looping)
    if (!anyLoopingEmitter) {
      const totalActive = renderableEmitters.reduce((sum, e) => sum + e.activeCount, 0)
      const finished = (this.simTime > this.effectDuration + 0.35 && totalActive === 0) || this.simTime > this.effectDuration + 1.2
      if (finished) {
        this.onCycleCb?.()
        if (this.loopOverride) this.resetSimulation()
      }
    } else if (this.simTime >= this.effectDuration && prevTime < this.effectDuration) {
      this.onCycleCb?.()
      if (this.loopOverride) this.simTime = this.simTime % this.effectDuration
    } else if (anyLoopingEmitter && this.loopOverride && this.simTime > this.effectDuration) {
      this.simTime = this.simTime % this.effectDuration
    }
  }

  private renderFrame() {
    // A paused frame or screenshot can follow a camera change without a simulation tick.
    if (this.cameraChanged) {
      for (const em of this.emitters) em.refreshGeometry(this.camera)
      this.cameraChanged = false
    }
    if (!this.bloomEnabled) {
      this.renderer.setRenderTarget(null)
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping
      this.renderer.render(this.scene, this.camera)
      return
    }
    this.renderer.toneMapping = THREE.NoToneMapping
    // 1. Render scene to HDR target
    this.renderer.setRenderTarget(this.hdrTarget)
    this.renderer.clear()
    this.renderer.render(this.scene, this.camera)

    // 2. Prefilter bright HDR pixels
    this.prefilterMat.uniforms.tInput.value = this.hdrTarget.texture
    this.postQuad.material = this.prefilterMat
    this.renderer.setRenderTarget(this.bloomTargets[0])
    this.renderer.render(this.postScene, this.postCam)

    // 3. Downsample pyramid
    for (let i = 1; i < this.bloomTargets.length; i++) {
      const prev = this.bloomTargets[i - 1]
      const cur = this.bloomTargets[i]
      this.downMat.uniforms.tInput.value = prev.texture
      this.downMat.uniforms.uTexel.value.set(1 / Math.max(1, prev.width), 1 / Math.max(1, prev.height))
      this.postQuad.material = this.downMat
      this.renderer.setRenderTarget(cur)
      this.renderer.render(this.postScene, this.postCam)
    }

    // 4. Upsample & accumulate
    for (let i = this.bloomTargets.length - 1; i > 0; i--) {
      const src = this.bloomTargets[i]
      const dst = this.bloomTargets[i - 1]
      this.upMat.uniforms.tInput.value = src.texture
      this.upMat.uniforms.uTexel.value.set(1 / Math.max(1, src.width), 1 / Math.max(1, src.height))
      this.upMat.uniforms.uWeight.value = 0.85
      this.postQuad.material = this.upMat
      this.renderer.setRenderTarget(dst)
      this.renderer.render(this.postScene, this.postCam)
    }

    // 5. Filmic composite to screen
    this.compositeMat.uniforms.tScene.value = this.hdrTarget.texture
    this.compositeMat.uniforms.tBloom.value = this.bloomTargets[0].texture
    this.postQuad.material = this.compositeMat
    this.renderer.setRenderTarget(null)
    this.renderer.render(this.postScene, this.postCam)
  }

  private loop = (now: number) => {
    this.rafId = requestAnimationFrame(this.loop)
    const rawDt = Math.min(0.05, Math.max(0.001, (now - this.lastFrameMs) / 1000))
    this.lastFrameMs = now
    this.fpsSmooth = this.fpsSmooth * 0.9 + (1 / rawDt) * 0.1

    if (this.playing) {
      this.tickSimulation(rawDt * this.speed)
    }
    this.renderFrame()

    if (this.telemetryCb && now - this.lastTelemetryMs > 80) {
      this.lastTelemetryMs = now
      const totalParticles = this.emitters.reduce((sum, e) => sum + e.activeCount, 0)
      this.telemetryCb({
        time: this.simTime,
        duration: this.effectDuration,
        playing: this.playing,
        speed: this.speed,
        loopOverride: this.loopOverride,
        totalParticles,
        emitterCount: this.emitters.length,
        fps: Math.round(this.fpsSmooth),
      })
    }
  }

  resize() {
    const w = Math.max(1, this.container.clientWidth)
    const h = Math.max(1, this.container.clientHeight)
    const dpr = this.renderer.getPixelRatio()
    this.renderer.setSize(w, h, false)
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    const pw = Math.max(1, Math.floor(w * dpr))
    const ph = Math.max(1, Math.floor(h * dpr))
    this.hdrTarget.setSize(pw, ph)
    let bw = Math.max(1, pw >> 1)
    let bh = Math.max(1, ph >> 1)
    for (const rt of this.bloomTargets) {
      rt.setSize(bw, bh)
      bw = Math.max(1, bw >> 1)
      bh = Math.max(1, bh >> 1)
    }
  }

  dispose() {
    cancelAnimationFrame(this.rafId)
    this.resizeObs.disconnect()
    this.resetLibrary('')
    this.postQuad.geometry.dispose()
    for (const mat of [this.prefilterMat, this.downMat, this.upMat, this.compositeMat]) mat.dispose()
    this.hdrTarget.dispose()
    for (const rt of this.bloomTargets) rt.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
