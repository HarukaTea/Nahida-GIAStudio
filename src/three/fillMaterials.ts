import * as THREE from 'three'

export interface FillMaterialTextures {
  map: THREE.CanvasTexture
  bumpMap: THREE.CanvasTexture
  emissiveMap?: THREE.CanvasTexture
  roughnessMap?: THREE.CanvasTexture
  color: string
  emissive: string
  emissiveIntensity: number
  roughness: number
  metalness: number
  bumpScale: number
}

const cache = new Map<number, FillMaterialTextures>()

function hash2(x: number, y: number, seed: number) {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041)
  n = (n ^ (n >>> 13)) >>> 0
  n = Math.imul(n, 1274126177) >>> 0
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295
}

function tileNoise(u: number, v: number, period: number, seed: number) {
  const x = u * period
  const y = v * period
  const xi = Math.floor(x)
  const yi = Math.floor(y)
  const xf = x - xi
  const yf = y - yi
  const sx = xf * xf * (3 - 2 * xf)
  const sy = yf * yf * (3 - 2 * yf)
  const x0 = ((xi % period) + period) % period
  const y0 = ((yi % period) + period) % period
  const x1 = (x0 + 1) % period
  const y1 = (y0 + 1) % period
  const a = hash2(x0, y0, seed)
  const b = hash2(x1, y0, seed)
  const c = hash2(x0, y1, seed)
  const d = hash2(x1, y1, seed)
  return (a + (b - a) * sx) + ((c + (d - c) * sx) - (a + (b - a) * sx)) * sy
}

function fbm(u: number, v: number, basePeriod: number, octaves: number, seed: number) {
  let sum = 0
  let amp = 0.5
  let norm = 0
  let p = basePeriod
  for (let i = 0; i < octaves; i++) {
    sum += tileNoise(u, v, p, seed + i * 31) * amp
    norm += amp
    amp *= 0.5
    p *= 2
  }
  return sum / norm
}

function makeCanvasTexture(canvas: HTMLCanvasElement, srgb: boolean) {
  const tex = new THREE.CanvasTexture(canvas)
  tex.wrapS = THREE.RepeatWrapping
  tex.wrapT = THREE.RepeatWrapping
  tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace
  tex.anisotropy = 4
  tex.userData.sharedFillTexture = true
  tex.needsUpdate = true
  return tex
}

function buildIceMaterial(): FillMaterialTextures {
  const size = 256
  const diffCanvas = document.createElement('canvas')
  const bumpCanvas = document.createElement('canvas')
  const roughCanvas = document.createElement('canvas')
  diffCanvas.width = diffCanvas.height = size
  bumpCanvas.width = bumpCanvas.height = size
  roughCanvas.width = roughCanvas.height = size

  const dCtx = diffCanvas.getContext('2d')!
  const bCtx = bumpCanvas.getContext('2d')!
  const rCtx = roughCanvas.getContext('2d')!
  const dImg = dCtx.createImageData(size, size)
  const bImg = bCtx.createImageData(size, size)
  const rImg = rCtx.createImageData(size, size)

  for (let y = 0; y < size; y++) {
    const v = y / size
    for (let x = 0; x < size; x++) {
      const u = x / size
      // Domain-warped swirling frost + crystalline ice veins matching Genshin Cryo freeze
      const wx = fbm(u, v, 4, 3, 11) * 0.22
      const wy = fbm(u + 0.37, v + 0.61, 4, 3, 29) * 0.22
      const cloud = fbm(u + wx, v + wy, 5, 4, 47)
      const fine = fbm(u * 1.0 - wy * 0.6, v * 1.0 + wx * 0.6, 12, 3, 73)
      const ridge = 1.0 - Math.abs(fbm(u + wx * 0.5, v - wy * 0.5, 6, 3, 101) * 2.0 - 1.0)
      const frost = Math.min(1, Math.max(0, cloud * 0.68 + fine * 0.2 + Math.pow(ridge, 3.0) * 0.35))

      // Palette: deep frosted blue-grey (#6f8799) -> icy cyan-blue (#a4c9df) -> snowy frost white (#ebf7fd)
      let r: number, g: number, b: number
      if (frost < 0.5) {
        const t = frost / 0.5
        r = 108 + (164 - 108) * t
        g = 132 + (204 - 132) * t
        b = 148 + (226 - 148) * t
      } else {
        const t = (frost - 0.5) / 0.5
        r = 164 + (236 - 164) * t
        g = 204 + (248 - 204) * t
        b = 226 + (254 - 226) * t
      }

      const idx = (y * size + x) * 4
      dImg.data[idx] = Math.round(r)
      dImg.data[idx + 1] = Math.round(g)
      dImg.data[idx + 2] = Math.round(b)
      dImg.data[idx + 3] = 255

      const bump = Math.round(Math.min(255, Math.max(0, (fine * 0.55 + Math.pow(ridge, 2.0) * 0.45) * 255)))
      bImg.data[idx] = bImg.data[idx + 1] = bImg.data[idx + 2] = bump
      bImg.data[idx + 3] = 255

      const rough = Math.round((0.14 + (1.0 - frost) * 0.22) * 255)
      rImg.data[idx] = rImg.data[idx + 1] = rImg.data[idx + 2] = rough
      rImg.data[idx + 3] = 255
    }
  }

  dCtx.putImageData(dImg, 0, 0)
  bCtx.putImageData(bImg, 0, 0)
  rCtx.putImageData(rImg, 0, 0)

  return {
    map: makeCanvasTexture(diffCanvas, true),
    bumpMap: makeCanvasTexture(bumpCanvas, false),
    roughnessMap: makeCanvasTexture(roughCanvas, false),
    color: '#ffffff',
    emissive: '#1d3c52',
    emissiveIntensity: 0.16,
    roughness: 0.24,
    metalness: 0.08,
    bumpScale: 0.035,
  }
}

function buildPetrifiedMaterial(): FillMaterialTextures {
  const size = 256
  const diffCanvas = document.createElement('canvas')
  const bumpCanvas = document.createElement('canvas')
  const emisCanvas = document.createElement('canvas')
  diffCanvas.width = diffCanvas.height = size
  bumpCanvas.width = bumpCanvas.height = size
  emisCanvas.width = emisCanvas.height = size

  const dCtx = diffCanvas.getContext('2d')!
  const bCtx = bumpCanvas.getContext('2d')!
  const eCtx = emisCanvas.getContext('2d')!
  const dImg = dCtx.createImageData(size, size)
  const bImg = bCtx.createImageData(size, size)
  const eImg = eCtx.createImageData(size, size)

  // Draw base slate stone + subtle porous speckles + diagonal golden Geo crack bands
  for (let y = 0; y < size; y++) {
    const v = y / size
    for (let x = 0; x < size; x++) {
      const u = x / size
      const base = fbm(u, v, 5, 3, 211)
      const grain = fbm(u, v, 16, 2, 239)

      // Dark stone blotches / porous spots (as in Genshin Geo petrification)
      const spotA = fbm(u, v, 10, 3, 307)
      const spotB = fbm(u + 0.5, v + 0.25, 18, 2, 353)
      const darkSpot = spotA < 0.30 ? (0.30 - spotA) / 0.30 : 0
      const tinyPit = spotB < 0.24 ? (0.24 - spotB) / 0.24 : 0
      const pit = Math.min(1, darkSpot * 1.6 + tinyPit * 1.1)

      // Diagonal meandering golden Geo fissures
      const warp = fbm(u, v, 4, 3, 409) * 0.18 + fbm(u, v, 12, 2, 433) * 0.045
      const diag = (u * 0.55 + v * 1.0 + warp) % 1.0
      const crackDist1 = Math.abs(diag - 0.32)
      const crackDist2 = Math.abs(((u * 0.8 - v * 0.45 + warp * 1.1) % 1.0 + 1.0) % 1.0 - 0.72)
      const breakMask1 = fbm(u, v, 6, 2, 503)
      const breakMask2 = fbm(u + 0.2, v + 0.7, 7, 2, 541)
      const gold1 = crackDist1 < 0.022 && breakMask1 > 0.42 ? 1.0 - crackDist1 / 0.022 : 0
      const gold2 = crackDist2 < 0.015 && breakMask2 > 0.56 ? 1.0 - crackDist2 / 0.015 : 0
      const goldMask = Math.min(1, Math.max(gold1, gold2) * 1.8)

      // Matte slate stone base (#727576 -> darker pits #3c3f41)
      let r = 112 + (base - 0.5) * 18 + (grain - 0.5) * 10 - pit * 52
      let g = 115 + (base - 0.5) * 18 + (grain - 0.5) * 10 - pit * 52
      let b = 117 + (base - 0.5) * 18 + (grain - 0.5) * 10 - pit * 50

      // Vivid golden Geo veins (#ffe024)
      let er = 0, eg = 0, eb = 0
      if (goldMask > 0.15) {
        const gt = Math.min(1, (goldMask - 0.15) / 0.55)
        r = r * (1 - gt) + 252 * gt
        g = g * (1 - gt) + 218 * gt
        b = b * (1 - gt) + 26 * gt
        er = Math.round(255 * gt)
        eg = Math.round(214 * gt)
        eb = Math.round(24 * gt)
      }

      const idx = (y * size + x) * 4
      dImg.data[idx] = Math.round(Math.min(255, Math.max(0, r)))
      dImg.data[idx + 1] = Math.round(Math.min(255, Math.max(0, g)))
      dImg.data[idx + 2] = Math.round(Math.min(255, Math.max(0, b)))
      dImg.data[idx + 3] = 255

      const bump = Math.round(Math.min(255, Math.max(0, (0.62 + (grain - 0.5) * 0.25 - pit * 0.4 - goldMask * 0.35) * 255)))
      bImg.data[idx] = bImg.data[idx + 1] = bImg.data[idx + 2] = bump
      bImg.data[idx + 3] = 255

      eImg.data[idx] = er
      eImg.data[idx + 1] = eg
      eImg.data[idx + 2] = eb
      eImg.data[idx + 3] = 255
    }
  }

  dCtx.putImageData(dImg, 0, 0)
  bCtx.putImageData(bImg, 0, 0)
  eCtx.putImageData(eImg, 0, 0)

  return {
    map: makeCanvasTexture(diffCanvas, true),
    bumpMap: makeCanvasTexture(bumpCanvas, false),
    emissiveMap: makeCanvasTexture(emisCanvas, true),
    color: '#ffffff',
    emissive: '#ffda24',
    emissiveIntensity: 0.95,
    roughness: 0.88,
    metalness: 0.05,
    bumpScale: 0.04,
  }
}

export function getFillMaterialTextures(fillId: number): FillMaterialTextures | null {
  if (fillId !== 6710 && fillId !== 6711) return null
  let entry = cache.get(fillId)
  if (!entry) {
    entry = fillId === 6710 ? buildIceMaterial() : buildPetrifiedMaterial()
    cache.set(fillId, entry)
  }
  return entry
}
