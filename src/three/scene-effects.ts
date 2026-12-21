import * as THREE from 'three'
import type {
  AtmosphereMode,
  CatalogAsset,
  LookDevPreset,
  RockMaterialSpec,
  SceneNode,
  ShadingMode,
  ShadingOptions,
  TerrainData,
  Vec3,
} from '../types'
import { patchRockShader } from './rockMaterials'

// Keep standalone scene-effects.js consumers on the same Three.js instances as the editor.
export { Scene, Group, Matrix4, Vector3, Mesh, BoxGeometry, MeshBasicMaterial, AgXToneMapping, PCFShadowMap } from 'three'
export { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
export { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js'

type Surface = THREE.Mesh | THREE.LineSegments
type Appearance = Partial<Pick<SceneNode, 'color' | 'tint' | 'assetId' | 'layer' | 'opacity' | 'modelVisible'>>
type Variant = { key: string; material: THREE.Material; refs: number }
interface SkyPreset {
  sky?: string
  horizon: string
  skyLight: string
  ground: string
  ambient: number
  sun: string
  intensity: number
  direction: Vec3
}
export const atmosphereNames = {
  studio: '工作室默认',
  daylight: '晴朗昼景',
  sunset: '夕照暖阳',
  night: '静谧夜色',
}
const presets: Record<AtmosphereMode, SkyPreset> = {
  studio: {
    horizon: '#323237',
    skyLight: '#ffffff',
    ground: '#b8bcc4',
    ambient: 0.7,
    sun: '#ffffff',
    intensity: 1.6,
    direction: [30, 65, 25],
  },
  daylight: {
    sky: '#66a6db',
    horizon: '#dcece4',
    skyLight: '#fff7dd',
    ground: '#799376',
    ambient: 2,
    sun: '#ffedc3',
    intensity: 3.6,
    direction: [26, 52, -18],
  },
  sunset: {
    sky: '#7c82ad',
    horizon: '#ffbd86',
    skyLight: '#ffe0b4',
    ground: '#87695e',
    ambient: 1.6,
    sun: '#ffad68',
    intensity: 3.4,
    direction: [-50, 18, -23],
  },
  night: {
    sky: '#101a38',
    horizon: '#374563',
    skyLight: '#a1b8ed',
    ground: '#48536a',
    ambient: 0.68,
    sun: '#b7cfff',
    intensity: 0.85,
    direction: [-25, 39, 27],
  },
}
// Pull the sky gradient closer to the horizon in the low-angle views used for toon previews.
const toonPresets: Record<AtmosphereMode, SkyPreset> = {
  studio: { ...presets.studio, ambient: 1.85, sun: '#fff1d6', intensity: 2.6 },
  daylight: { ...presets.daylight, sky: '#4196e7', horizon: '#d8f6ff' },
  sunset: { ...presets.sunset, sky: '#7670b4', horizon: '#ffcc91' },
  night: { ...presets.night, sky: '#121b48', horizon: '#4b6196' },
}
const skies = new Map<SkyPreset, THREE.CanvasTexture>()
function skyTexture(preset: SkyPreset, toon: boolean) {
  if (skies.has(preset)) return skies.get(preset)!
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 128
  const ctx = canvas.getContext('2d')!,
    gradient = ctx.createLinearGradient(0, 0, 0, 128)
  gradient.addColorStop(0, preset.sky!)
  if (toon) gradient.addColorStop(0.32, preset.sky!)
  gradient.addColorStop(toon ? 0.5 : 0.48, preset.horizon)
  gradient.addColorStop(0.58, preset.horizon)
  gradient.addColorStop(1, preset.ground)
  ctx.fillStyle = gradient
  ctx.fillRect(0, 0, 256, 128)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.mapping = THREE.EquirectangularReflectionMapping
  skies.set(preset, texture)
  return texture
}

const lookdev = {
  studio: { background: '#919297', key: 4.5, fill: 2, ambient: 0.55, direct: 1.2 },
  bright: { background: '#b3b6ba', key: 5, fill: 3.5, ambient: 0.8, direct: 1.35 },
  contrast: { background: '#55565a', key: 6, fill: 0.75, ambient: 0.25, direct: 1.65 },
}

function studioEnvironment(generator: THREE.PMREMGenerator, rig: typeof lookdev.studio) {
  const room = new THREE.Scene(),
    panel = new THREE.PlaneGeometry()
  room.background = new THREE.Color(rig.background)
  function reflector(position: Vec3, width: number, height: number, color: string, intensity: number) {
    const material = new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(intensity) })
    const mesh = new THREE.Mesh(panel, material)
    mesh.position.fromArray(position)
    mesh.lookAt(0, 0, 0)
    mesh.scale.set(width, height, 1)
    room.add(mesh)
  }
  reflector([0, 6, 0], 9, 7, '#ffffff', rig.key)
  reflector([-6, 2, 2], 5, 6, '#fdfaf8', rig.key)
  reflector([5, 1, -4], 7, 5, '#f6f8fc', rig.fill)
  reflector([0, -4, 0], 18, 18, '#9b9c9e', 1)
  try {
    return generator.fromScene(room, 0.04, 0.1, 40)
  } finally {
    panel.dispose()
    room.children.forEach((o) => {
      if (o instanceof THREE.Mesh) (o.material as THREE.Material).dispose()
    })
  }
}

// Bake view-space lighting into a sphere once. Cavity deepens the grazing contour.
function studioMatcap(cavity: boolean) {
  const size = 512,
    canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const ctx = canvas.getContext('2d')!,
    pixels = ctx.createImageData(size, size)
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const nx = (2 * x + 1) / size - 1,
        ny = 1 - (2 * y + 1) / size,
        nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny))
      const key = Math.max(0, -0.54 * nx + 0.64 * ny + 0.55 * nz)
      const fill = Math.max(0, 0.72 * nx + 0.22 * ny + 0.65 * nz)
      const rim = cavity ? 0.23 : 0.09
      const shade = 0.66 + 0.27 * key + 0.13 * fill + 0.075 * key ** 7 - rim * (1 - nz) ** 3
      const i = 4 * (y * size + x)
      pixels.data[i] = 214 * shade
      pixels.data[i + 1] = 216 * shade
      pixels.data[i + 2] = 222 * shade
      pixels.data[i + 3] = 255
    }
  ctx.putImageData(pixels, 0, 0)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

const objectPalette = ['#d9bfb6', '#bfccd9', '#bbcfbd', '#d9cfb3', '#c8bfda', '#aed1d0', '#d5becb', '#bec5cd']
function objectColor(node?: Appearance) {
  const color = node?.color || node?.tint
  if (color) return color
  let hash = 0
  for (const ch of node?.layer || node?.assetId || 'Terrain') hash = (31 * hash + ch.charCodeAt(0)) | 0
  return objectPalette[(hash >>> 0) % objectPalette.length]
}

export function usesSceneLighting(mode: ShadingMode) {
  return mode === 'rendered' || mode === 'toon'
}

function toonMaterial(source: THREE.MeshStandardMaterial) {
  const toon = new THREE.MeshToonMaterial({
    color: source.color,
    map: source.map,
    bumpMap: source.bumpMap,
    bumpScale: source.bumpScale,
    normalMap: source.normalMap,
    normalScale: source.normalScale,
    vertexColors: source.vertexColors,
    side: source.side,
    alphaMap: source.alphaMap,
    alphaTest: source.alphaTest,
    opacity: source.opacity,
    transparent: source.transparent,
    depthWrite: source.depthWrite,
    emissive: source.emissive,
    emissiveMap: source.emissiveMap,
    emissiveIntensity: source.emissiveIntensity,
    aoMap: source.aoMap,
    aoMapIntensity: source.aoMapIntensity,
  })
  const metalness = Math.min(1, Math.max(0, source.metalness ?? 0))
  const smoothness = Math.min(1, Math.max(0, 1 - (source.roughness ?? 0.8)))
  const hasFinish = Boolean(source.userData?.customFinish) || metalness > 0.05 || smoothness > 0.45
  const rock = source.userData?.rockMaterial as RockMaterialSpec | undefined
  toon.customProgramCacheKey = () => (hasFinish ? 'toon-finish' : 'toon-base') + (rock ? '-rock' : '')
  toon.onBeforeCompile = (shader) => {
    if (rock) patchRockShader(shader, rock)
    shader.uniforms.uMetalness = { value: metalness }
    shader.uniforms.uSmoothness = { value: smoothness }
    shader.uniforms.uHasFinish = { value: hasFinish ? 1.0 : 0.0 }
    // Keep Three's shadow sampling and lamp attenuation. Soften each band by about one pixel.
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <gradientmap_pars_fragment>', `
        uniform float uMetalness;
        uniform float uSmoothness;
        uniform float uHasFinish;
        vec3 getGradientIrradiance(vec3 normal, vec3 lightDirection) {
          float nl = dot(normal, lightDirection);
          float w = max(0.018, 0.5 * fwidth(nl));
          float light = smoothstep(0.06 - w, 0.06 + w, nl);
          float sun = smoothstep(0.64 - w, 0.64 + w, nl);
          return vec3(0.54 * light + 0.46 * sun);
        }
      `)
      .replace('#include <lights_toon_fragment>', `
        // Lift dark painted textures without washing out the sunlit areas.
        float luma = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));
        diffuseColor.rgb *= inversesqrt(0.22 + 0.78 * luma);
        #include <lights_toon_fragment>
      `)
      .replace('#include <opaque_fragment>', `
        float facing = abs(dot(normal, geometryViewDir));
        // Keep grazing highlights on rounded contours, off flat ground and roof planes.
        float rim = (1.0 - smoothstep(0.18, 0.35, facing)) * smoothstep(0.0001, 0.002, length(fwidth(normal)));
        outgoingLight += rim * reflectedLight.directDiffuse * vec3(0.55, 0.51, 0.42);
        if (uHasFinish > 0.5) {
          vec3 N = normalize(normal);
          vec3 V = normalize(geometryViewDir);
          vec3 R = reflect(-V, N);
          // View-space fake studio/sky reflection gradient + direct specular highlight
          float up = clamp(R.y * 0.5 + 0.5, 0.0, 1.0);
          vec3 envCol = mix(vec3(0.22, 0.24, 0.28), vec3(0.92, 0.96, 1.0), smoothstep(0.18, 0.85, up));
          float horizonBand = exp(-pow((up - 0.52) * 7.0, 2.0));
          envCol += vec3(0.35, 0.36, 0.38) * horizonBand * (0.25 + 0.75 * uSmoothness);
          vec3 keyDir = normalize(vec3(0.42, 0.76, 0.49));
          vec3 H = normalize(keyDir + V);
          float specPow = mix(6.0, 140.0, uSmoothness * uSmoothness);
          float spec = pow(max(dot(N, H), 0.0), specPow) * mix(0.04, 1.35, uSmoothness);
          float fresnel = pow(1.0 - max(dot(N, V), 0.0), 4.0);
          vec3 f0 = mix(vec3(0.04), diffuseColor.rgb, uMetalness);
          vec3 reflTint = mix(f0, vec3(1.0), fresnel * (0.35 + 0.65 * uSmoothness));
          // Metals attenuate diffuse and emphasize tinted environment + crisp specular
          outgoingLight *= (1.0 - uMetalness * 0.62);
          outgoingLight += envCol * reflTint * (uMetalness * (0.35 + 0.85 * uSmoothness) + (1.0 - uMetalness) * fresnel * uSmoothness * 0.55);
          outgoingLight += mix(vec3(1.0), diffuseColor.rgb, uMetalness * 0.75) * spec * (0.25 + 0.75 * max(uSmoothness, uMetalness));
        }
        #include <opaque_fragment>
      `)
  }
  return toon
}

// Only live meshes enter this controller. Original materials (including arrays) retain
// their identity. Variants share a reference count; their textures belong to the rig or GLB.
export function viewportShading(renderer: THREE.WebGLRenderer, scene: THREE.Scene, lamps: THREE.Group) {
  const hemisphere = new THREE.HemisphereLight(),
    sun = new THREE.DirectionalLight(),
    fill = new THREE.DirectionalLight()
  scene.add(hemisphere, sun, sun.target, fill, fill.target)
  sun.shadow.mapSize.set(2048, 2048)
  sun.shadow.autoUpdate = false
  renderer.shadowMap.type = THREE.PCFShadowMap
  const fog = new THREE.Fog('#323237', 170, 420),
    generator = new THREE.PMREMGenerator(renderer)
  const environments = new Map<string, THREE.WebGLCubeRenderTarget>(),
    matcaps = new Map<boolean, THREE.Texture>(),
    variants = new Map<string, Variant>(),
    originals = new WeakMap<Surface, { material: THREE.Material | THREE.Material[]; variants: Variant[] }>()
  const wire = new THREE.MeshBasicMaterial({ color: '#bfc4ce', wireframe: true, side: THREE.DoubleSide })
  const xray = wire.clone()
  xray.transparent = true
  xray.opacity = 0.55
  xray.depthWrite = false
  xray.depthTest = false
  const wires = [wire, xray],
    wireLines = wires.map(
      (m) =>
        new THREE.LineBasicMaterial({
          color: m.color,
          transparent: m.transparent,
          opacity: m.opacity,
          depthWrite: m.depthWrite,
          depthTest: m.depthTest,
        }),
    )
  function restore(mesh: THREE.Object3D) {
    if (!(mesh instanceof THREE.Mesh || mesh instanceof THREE.LineSegments)) return
    const record = originals.get(mesh)
    if (!record) return
    mesh.material = record.material
    for (const entry of record.variants)
      if (--entry.refs === 0) {
        entry.material.dispose()
        variants.delete(entry.key)
      }
    originals.delete(mesh)
  }
  function apply(mesh: THREE.Object3D, opts: ShadingOptions, node?: Appearance, water = false) {
    const line = mesh instanceof THREE.LineSegments
    if (!(mesh instanceof THREE.Mesh) && !line) return
    restore(mesh)
    mesh.castShadow = !water && !line && node?.modelVisible !== false
    mesh.receiveShadow = true
    if (opts.mode === 'material' || opts.mode === 'rendered') return
    if (opts.mode === 'toon' && (line || water)) return
    const material: THREE.Material | THREE.Material[] = mesh.material,
      record = { material, variants: [] as Variant[] }
    originals.set(mesh, record)
    if (opts.mode === 'wireframe') {
      mesh.material = (line ? wireLines : wires)[Number(opts.xray)]
      return
    }
    function variant(key: string, create: () => THREE.Material) {
      let entry = variants.get(key)
      if (!entry) {
        entry = { key, material: create(), refs: 0 }
        variants.set(key, entry)
      }
      entry.refs++
      record.variants.push(entry)
      return entry.material
    }
    if (opts.mode === 'toon') {
      const shade = (m: THREE.Material) =>
        m instanceof THREE.MeshStandardMaterial ? variant(m.uuid, () => toonMaterial(m)) : m
      mesh.material = Array.isArray(material) ? material.map(shade) : shade(material)
      return
    }
    if (!matcaps.has(opts.cavity)) matcaps.set(opts.cavity, studioMatcap(opts.cavity))
    const color = water
      ? '#94afc2'
      : opts.color === 'object'
        ? objectColor(node)
        : line
          ? '#aeb1b9'
          : '#ffffff'
    const baseOpacity = (node?.opacity ?? 100) / 100
    const opacity = node?.modelVisible === false ? Math.min(0.25, baseOpacity) : baseOpacity
    function override(pbr: THREE.Material) {
      const mask = pbr.alphaTest > 0 && 'map' in pbr && pbr.map instanceof THREE.Texture ? pbr.map : null
      const key = [
        line ? 'line' : 'mesh',
        color,
        opacity,
        opts.cavity,
        pbr.side,
        mask?.uuid,
        pbr.alphaTest,
      ].join('/')
      return variant(key, () => {
        const base = { color, opacity, transparent: opacity < 1, depthWrite: opacity >= 1 }
        const clay = line
          ? new THREE.LineBasicMaterial(base)
          : new THREE.MeshMatcapMaterial({
              ...base,
              matcap: matcaps.get(opts.cavity),
              side: pbr.side,
              alphaMap: mask,
              alphaTest: pbr.alphaTest,
            })
        // glTF MASK stores coverage in baseColor.a. Keep its UV set and transform
        // while sampling only coverage, so foliage silhouettes survive solid shading.
        if (mask)
          clay.onBeforeCompile = (shader) => {
            shader.fragmentShader = shader.fragmentShader.replace(
              '#include <alphamap_fragment>',
              THREE.ShaderChunk.alphamap_fragment.replace('.g;', '.a;'),
            )
          }
        return clay
      })
    }
    mesh.material = Array.isArray(material) ? material.map(override) : override(material)
  }
  function environment(rig: LookDevPreset, sky: THREE.Texture | null) {
    const id = sky?.uuid ?? rig
    if (!environments.has(id))
      environments.set(
        id,
        sky ? generator.fromEquirectangular(sky) : studioEnvironment(generator, lookdev[rig]),
      )
    return environments.get(id)!.texture
  }
  function illuminate(opts: ShadingOptions, atmosphere: AtmosphereMode, bounds: THREE.Box3) {
    const rendered = usesSceneLighting(opts.mode),
      toon = opts.mode === 'toon',
      material = opts.mode === 'material',
      lit = material || rendered
    const p = (toon ? toonPresets : presets)[atmosphere],
      rig = lookdev[opts.lookdev],
      sky = rendered && p.sky ? skyTexture(p, toon) : null
    scene.background = sky || new THREE.Color(opts.mode === 'wireframe' ? '#2b2b30' : '#323237')
    scene.environment = lit ? environment(material ? opts.lookdev : 'studio', sky) : null
    renderer.toneMapping = lit && !toon ? THREE.AgXToneMapping : THREE.NoToneMapping
    renderer.toneMappingExposure = 1
    scene.fog = rendered ? fog : null
    lamps.visible = rendered
    hemisphere.visible = sun.visible = lit
    fill.visible = material
    renderer.shadowMap.enabled = sun.castShadow = rendered && opts.shadows
    // The low sunset angle needs extra separation on double-sided surfaces.
    sun.shadow.bias = toon ? (atmosphere === 'sunset' ? -0.0012 : -0.00085) : -0.00015
    if (!lit) return
    hemisphere.color.set(rendered ? p.skyLight : '#ffffff')
    hemisphere.groundColor.set(rendered ? p.ground : '#b8bcc4')
    hemisphere.intensity = rendered ? p.ambient : rig.ambient
    sun.color.set(rendered ? p.sun : '#ffffff')
    sun.intensity = rendered ? p.intensity : rig.direct
    if (toon) {
      // Blue skylight separates the shadow band from the warmer key light.
      hemisphere.color.set(atmosphere === 'night' ? '#94b3ff' : '#bfdaff')
      hemisphere.groundColor.set(atmosphere === 'night' ? '#716998' : '#b0a6d9')
    }
    fill.color.set('#ffffff')
    fill.intensity = rig.direct * 0.45
    const center = bounds.getCenter(new THREE.Vector3()),
      extent = bounds.getSize(new THREE.Vector3()).length()
    sun.target.position.copy(center)
    fill.target.position.copy(center)
    sun.position
      .fromArray(rendered ? p.direction : [-4, 7, 5])
      .normalize()
      .multiplyScalar(Math.max(8, extent))
      .add(center)
    fill.position.copy(center).add(new THREE.Vector3(5, 3, -6))
    if (!rendered) return
    fog.color.set(p.horizon)
    fog.near = Math.max(170, extent * 2.7)
    fog.far = Math.max(420, extent * 5.5)
    if (!sun.castShadow) return
    sun.updateMatrixWorld()
    sun.target.updateMatrixWorld()
    sun.shadow.updateMatrices(sun)
    const camera = sun.shadow.camera,
      box = bounds.clone().applyMatrix4(camera.matrixWorldInverse)
    if (box.isEmpty()) box.set(new THREE.Vector3(-4, -4, -12), new THREE.Vector3(4, 4, -4))
    const pad = Math.max(0.25, extent * 0.015)
    Object.assign(camera, {
      left: box.min.x - pad,
      right: box.max.x + pad,
      bottom: box.min.y - pad,
      top: box.max.y + pad,
      near: Math.max(0.01, -box.max.z - pad),
      far: -box.min.z + pad,
    })
    camera.updateProjectionMatrix()
    sun.shadow.normalBias = Math.min(0.15, Math.max(0.005, extent / 5000))
    sun.shadow.needsUpdate = true
  }
  return {
    apply,
    restore,
    illuminate,
    dispose() {
      for (const rt of environments.values()) rt.dispose()
      for (const tex of matcaps.values()) tex.dispose()
      for (const variant of variants.values()) variant.material.dispose()
      for (const m of [...wires, ...wireLines]) m.dispose()
      sun.shadow.dispose()
      generator.dispose()
    },
    invalidateShadow: () => {
      sun.shadow.needsUpdate = true
    },
  }
}

let glowTexture: THREE.CanvasTexture | null = null,
  glowUsers = 0
export function lampGlow(object: THREE.Object3D, night: boolean, point: boolean) {
  const bounds = new THREE.Box3().setFromObject(object)
  if (bounds.isEmpty()) return null
  if (!glowTexture) {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 64
    const ctx = canvas.getContext('2d')!,
      g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
    g.addColorStop(0, '#fff8cf')
    g.addColorStop(0.15, '#ffd68dcc')
    g.addColorStop(0.45, '#ffbd6e55')
    g.addColorStop(1, '#ffba6800')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, 64, 64)
    glowTexture = new THREE.CanvasTexture(canvas)
    glowTexture.colorSpace = THREE.SRGBColorSpace
  }
  const center = bounds.getCenter(new THREE.Vector3())
  center.y = THREE.MathUtils.lerp(bounds.min.y, bounds.max.y, 0.86)
  const group = new THREE.Group()
  group.position.copy(center)
  const material = new THREE.SpriteMaterial({
    map: glowTexture,
    transparent: true,
    opacity: night ? 0.92 : 0.38,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  })
  const sprite = new THREE.Sprite(material)
  sprite.scale.setScalar(Math.max(0.4, (bounds.max.y - bounds.min.y) * (night ? 0.48 : 0.27)))
  group.add(sprite)
  if (point) group.add(new THREE.PointLight(0xffb869, night ? 22 : 3, 10, 2))
  glowUsers++
  group.userData.dispose = () => {
    material.dispose()
    if (--glowUsers === 0) {
      glowTexture?.dispose()
      glowTexture = null
    }
  }
  return group
}

export function unknownProxy(id: string) {
  const group = new THREE.Group(),
    tid = Number(id.slice(9))
  group.userData.templateId = tid
  if (tid === 10005018) return group
  const geometry = new THREE.BoxGeometry(1, 1, 1)
  const solid = new THREE.Mesh(
    geometry,
    new THREE.MeshStandardMaterial({ color: 0x637e93, transparent: true, opacity: 0.6 }),
  )
  group.add(
    solid,
    new THREE.LineSegments(
      new THREE.EdgesGeometry(geometry),
      new THREE.LineBasicMaterial({ color: 0xd4e6ec }),
    ),
  )
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 44
  const ctx = canvas.getContext('2d')!
  const font = `26px ${getComputedStyle(document.documentElement).fontFamily}`
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  function drawLabel() {
    ctx.fillStyle = '#29333c'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.font = font
    ctx.textAlign = 'center'
    ctx.fillStyle = 'white'
    ctx.fillText('#' + id.slice(9), 128, 31)
    map.needsUpdate = true
  }
  drawLabel()
  // Canvas pixels don't follow the CSS font swap automatically.
  if (document.fonts.status === 'loading') void document.fonts.ready.then(drawLabel)
  const label = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthWrite: false }))
  label.position.y = 0.72
  label.scale.set(1.65, 0.28, 1)
  group.add(label)
  group.userData.ownedGeometry = true
  return group
}

const biomes: Record<number, string> = {
  1: 'Stone',
  2: 'Gravel',
  3: 'Sand',
  4: 'DrySoil',
  5: 'Grass',
  6: 'Ruin',
  7: 'Lava',
}
const palette: Record<string, number> = {
  Grass: 0x83a557,
  DrySoil: 0xab8866,
  Stone: 0x9d9b92,
  Gravel: 0x908a79,
  Sand: 0xd9bf81,
  Ruin: 0x939283,
  Lava: 0x984d34,
  Bed: 0x789074,
}

// One instance batch per source mesh, including the GLB's original local matrix.
export function terrainRenderer(
  group: THREE.Group,
  getModel?: (id: string) => Promise<THREE.Object3D>,
  releaseModel?: (model: THREE.Object3D) => void,
  onBatch?: (mesh: THREE.InstancedMesh) => void,
  onRelease?: (mesh: THREE.InstancedMesh) => void,
) {
  let generation = 0,
    terrain: TerrainData | null = null,
    currentBuild = Promise.resolve()
  const cleanup: (() => void)[] = []
  function update(next: TerrainData | null, catalog: CatalogAsset[]) {
    group.visible = !!next && next.visible !== false
    if (next === terrain) return currentBuild
    terrain = next
    const token = ++generation
    group.clear()
    cleanup.splice(0).forEach((dispose) => dispose())
    if (!next) return (currentBuild = Promise.resolve())
    const batches = new Map<string, Vec3[]>(),
      water: Vec3[] = []
    function add(kind: string, x: number, y: number, z: number) {
      if (!batches.has(kind)) batches.set(kind, [])
      batches.get(kind)!.push([x, y, z])
    }
    for (const c of next.cells) {
      const oy = (c.origin || next.origin)[1]
      if (c.water) {
        add('Bed', c.x, oy, c.z)
        water.push([c.x, c.waterY, c.z])
        continue
      }
      for (let layer = 0; layer < c.layers; layer++) {
        const kind = c.surface && layer === c.layers - 1 ? biomes[c.biome] || 'Grass' : 'DrySoil'
        for (const dx of [-1.25, 1.25])
          for (const dz of [-1.25, 1.25]) add(kind, c.x + dx, oy + layer * 2.5, c.z + dz)
      }
    }
    function batch(
      geometry: THREE.BufferGeometry,
      material: THREE.Material | THREE.Material[],
      points: Vec3[],
      local: THREE.Matrix4,
      name: string,
    ) {
      const mesh = new THREE.InstancedMesh(geometry, material, points.length),
        matrix = new THREE.Matrix4()
      points.forEach(([x, y, z], i) => mesh.setMatrixAt(i, matrix.makeTranslation(x, y, z).multiply(local)))
      mesh.name = name
      mesh.computeBoundingSphere()
      group.add(mesh)
      onBatch?.(mesh)
      cleanup.push(() => {
        onRelease?.(mesh)
        mesh.dispose()
      })
    }
    function shoreline() {
      if (!next) return
      const wet = next.cells.filter((c) => c.water)
      const neighbors = new Map(
        next.cells.map((c) => [[c.x, (c.origin || next.origin)[1], c.z].join(','), c]),
      )
      const banks = new THREE.BoxGeometry(1, 1, 1),
        soil = new THREE.MeshStandardMaterial({ color: palette.DrySoil, roughness: 1 })
      cleanup.push(() => {
        banks.dispose()
        soil.dispose()
      })
      for (const [dx, dz] of [
        [1, 0],
        [-1, 0],
        [0, 1],
        [0, -1],
      ]) {
        const edges = new Map<number, Vec3[]>()
        for (const c of wet) {
          const base = (c.origin || next.origin)[1]
          const neighbor = neighbors.get([c.x + dx * 5, base, c.z + dz * 5].join(','))
          if (neighbor?.water) continue
          const height = (neighbor?.topY ?? base + 2.5) - base
          if (height <= 0) continue
          if (!edges.has(height)) edges.set(height, [])
          edges.get(height)!.push([c.x + dx * 2.48, base + height / 2, c.z + dz * 2.48])
        }
        for (const [height, points] of edges)
          batch(
            banks,
            soil,
            points,
            new THREE.Matrix4().makeScale(dx ? 0.04 : 5, height, dz ? 0.04 : 5),
            'Bank',
          )
      }
    }
    if (water.length) {
      const sheet = new THREE.PlaneGeometry(5, 5).rotateX(-Math.PI / 2)
      const liquid = new THREE.MeshStandardMaterial({
        color: '#489aa4',
        transparent: true,
        opacity: 0.72,
        roughness: 0.18,
        metalness: 0.18,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
      group.userData.waterMaterial = liquid
      batch(sheet, liquid, water, new THREE.Matrix4(), 'Water')
      cleanup.push(() => {
        sheet.dispose()
        liquid.dispose()
        delete group.userData.waterMaterial
      })
    }
    currentBuild = Promise.all(
      [...batches].map(async ([kind, points]) => {
        const name =
          kind === 'Bed' ? 'Beyd_Tile_Grass_WaterBottom_01_01_Lod0' : 'Beyd_Tile_' + kind + '_111_Lod0'
        const asset = catalog.find((a) => a.internalName === name && a.modelUrl)
        if (asset && getModel && releaseModel) {
          let model
          try {
            model = await getModel(asset.id)
          } catch {
            /* Library may contain metadata only. */
          }
          if (model) {
            if (token !== generation) {
              releaseModel(model)
              return
            }
            cleanup.push(() => releaseModel(model))
            model.updateMatrixWorld(true)
            model.traverse((o) => {
              if (o instanceof THREE.Mesh) batch(o.geometry, o.material, points, o.matrixWorld, kind)
            })
            if (kind === 'Bed') shoreline()
            return
          }
        }
        if (token !== generation) return
        const bed = kind === 'Bed',
          h = bed ? 0.25 : 2.5,
          side = bed ? 5 : 2.5
        const geometry = new THREE.BoxGeometry(side, h, side),
          material = new THREE.MeshStandardMaterial({ color: palette[kind], roughness: 0.9 })
        batch(geometry, material, points, new THREE.Matrix4().makeTranslation(0, bed ? 0 : h / 2, 0), kind)
        cleanup.push(() => {
          geometry.dispose()
          material.dispose()
        })
        if (bed) shoreline()
      }),
    ).then(() => undefined)
    return currentBuild
  }
  return { update }
}
