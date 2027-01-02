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
import { t } from '../i18n'
import { patchRockShader } from './rockMaterials'
import { applySkyLook, createSkyDome, createSkyUniforms, genshinLooks, SKY_GLSL } from './genshinSky'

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
  studio: t('工作室默认', 'Studio Default'),
  daylight: t('晴朗昼景', 'Clear Daylight'),
  sunset: t('夕照暖阳', 'Warm Sunset'),
  night: t('静谧夜色', 'Quiet Night'),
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

// Shared by every Genshin-style variant so a single assignment animates them all.
const skyUniforms = createSkyUniforms()
const gsUniforms = {
  uGsTime: { value: 0 },
  uGsWind: { value: 1 },
  uGsRim: { value: new THREE.Color('#d9f0ff') },
  uGsTerminator: { value: new THREE.Color('#ffad7a') },
}
interface FoliageInfo {
  center: THREE.Vector3
  minY: number
  height: number
  grass: boolean
}
const directionalShadowCall =
  'getShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity, directionalLightShadow.shadowBias, directionalLightShadow.shadowRadius, vDirectionalShadowCoord[ i ] )'
const gsLightsBegin = THREE.ShaderChunk.lights_fragment_begin.replace(
  directionalShadowCall,
  `gsShadowFade( ${directionalShadowCall}, vDirectionalShadowCoord[ i ] )`,
)

function isFoliage(m: THREE.MeshStandardMaterial) {
  return (m.alphaTest > 0 && !!m.map) || /leaf|leaves|foliage|grass|flower|bush|vine/i.test(m.name)
}
const foliageCache = new WeakMap<THREE.BufferGeometry, Map<number, FoliageInfo>>()
// Canopy proxy for spherical normals: the bounds of the faces that use this material, cached per geometry.
function foliageInfo(mesh: THREE.Mesh, materialIndex: number | null): FoliageInfo {
  const geometry = mesh.geometry
  const slot = materialIndex ?? -1
  let bySlot = foliageCache.get(geometry)
  const hit = bySlot?.get(slot)
  if (hit) return hit
  const position = geometry.getAttribute('position'),
    index = geometry.index,
    box = new THREE.Box3(),
    v = new THREE.Vector3()
  const groups = materialIndex === null ? [] : geometry.groups.filter((g) => g.materialIndex === materialIndex)
  if (groups.length && position)
    for (const g of groups) {
      const end = Math.min(g.start + g.count, index ? index.count : position.count)
      for (let i = g.start; i < end; i++) box.expandByPoint(v.fromBufferAttribute(position, index ? index.getX(i) : i))
    }
  if (box.isEmpty()) {
    if (!geometry.boundingBox) geometry.computeBoundingBox()
    box.copy(geometry.boundingBox!)
  }
  const size = box.getSize(new THREE.Vector3()),
    center = box.getCenter(new THREE.Vector3())
  center.y = box.min.y + size.y * 0.42
  const info: FoliageInfo = { center, minY: box.min.y, height: Math.max(size.y, 1e-3), grass: size.y < 1.6 }
  if (!bySlot) {
    bySlot = new Map()
    foliageCache.set(geometry, bySlot)
  }
  bySlot.set(slot, info)
  return info
}

function toonMaterial(source: THREE.MeshStandardMaterial, foliage?: FoliageInfo) {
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
  const grass = !!foliage?.grass
  const water = !!source.userData?.water
  if (water) toon.defines = { ...toon.defines, GS_WATER: '' }
  if (foliage) toon.defines = { ...toon.defines, GS_FOLIAGE: '', ...(grass ? { GS_GRASS: '' } : {}) }
  toon.customProgramCacheKey = () =>
    'genshin-' + (hasFinish ? 'finish' : 'base') + (rock ? '-rock' : '') + (foliage ? (grass ? '-grass' : '-foliage') : '') + (water ? '-water' : '')
  toon.onBeforeCompile = (shader) => {
    if (rock) patchRockShader(shader, rock)
    Object.assign(shader.uniforms, gsUniforms)
    if (water) Object.assign(shader.uniforms, skyUniforms)
    shader.uniforms.uMetalness = { value: metalness }
    shader.uniforms.uSmoothness = { value: smoothness }
    shader.uniforms.uHasFinish = { value: hasFinish ? 1.0 : 0.0 }
    shader.uniforms.uGsCenter = { value: foliage?.center ?? new THREE.Vector3() }
    shader.uniforms.uGsSpan = { value: new THREE.Vector2(foliage?.minY ?? 0, foliage?.height ?? 1) }
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>
        uniform float uGsTime;
        uniform float uGsWind;
        #ifdef GS_FOLIAGE
          uniform vec3 uGsCenter;
          uniform vec2 uGsSpan;
          varying vec3 vGsSphereNormal;
        #endif
        #ifdef GS_WATER
          varying vec3 vGsWorldPos;
        #endif
      `)
      .replace('#include <project_vertex>', `#include <project_vertex>
        #ifdef GS_WATER
          vec4 gsWp = vec4(transformed, 1.0);
          #ifdef USE_INSTANCING
            gsWp = instanceMatrix * gsWp;
          #endif
          vGsWorldPos = (modelMatrix * gsWp).xyz;
        #endif
      `)
      .replace('#include <beginnormal_vertex>', `#include <beginnormal_vertex>
        #ifdef GS_FOLIAGE
          // Genshin trees shade their canopy as one soft volume instead of per card.
          vec3 gsSphere = normalize(position - uGsCenter + vec3(0.0, 1e-4, 0.0));
          #ifdef GS_GRASS
            gsSphere = normalize(mix(vec3(0.0, 1.0, 0.0), gsSphere, 0.3));
          #endif
          vGsSphereNormal = normalize(normalMatrix * gsSphere);
        #endif
      `)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        #ifdef GS_FOLIAGE
          float gsH = clamp((position.y - uGsSpan.x) / uGsSpan.y, 0.0, 1.0);
          vec3 gsRoot = modelMatrix[3].xyz;
          float gsPhase = uGsTime * 1.5 + dot(gsRoot.xz, vec2(0.21, 0.17));
          float gsAmp = uGsWind * min(uGsSpan.y, 12.0) * 0.016 * gsH * gsH;
          float gsFlutter = sin(uGsTime * 4.1 + dot(position, vec3(2.3, 1.7, 2.9)));
          transformed.x += (sin(gsPhase) + 0.3 * gsFlutter) * gsAmp;
          transformed.z += (cos(gsPhase * 0.83) * 0.6 + 0.2 * gsFlutter) * gsAmp;
        #endif
      `)
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
        uniform vec3 uGsRim;
        uniform vec3 uGsTerminator;
        #ifdef GS_FOLIAGE
          varying vec3 vGsSphereNormal;
        #endif
        #ifdef GS_WATER
          varying vec3 vGsWorldPos;
          ${SKY_GLSL}
        #endif
        float gsShadowFade(float shadow, vec4 coord) {
          vec3 c = coord.xyz / coord.w;
          vec2 e = min(c.xy, 1.0 - c.xy);
          float fade = smoothstep(0.0, 0.08, min(e.x, e.y));
          #ifdef GS_FOLIAGE
            // Card-on-card self shadowing reads as noise; keep canopies soft like the game.
            fade *= 0.5;
          #endif
          return mix(1.0, shadow, fade);
        }
      `)
      .replace('#include <gradientmap_pars_fragment>', `
        uniform float uMetalness;
        uniform float uSmoothness;
        uniform float uHasFinish;
        // Soft cel terminator with a slight Lambert roll-off on the lit side and a warm
        // scattering band where light turns into shade.
        vec3 getGradientIrradiance(vec3 normal, vec3 lightDirection) {
          float nl = dot(normal, lightDirection);
          float w = max(0.015, fwidth(nl));
          float band = smoothstep(-0.04 - w, 0.14 + w, nl);
          float form = mix(0.78, 1.0, smoothstep(0.05, 0.85, nl));
          return vec3(band * form) + uGsTerminator * band * (1.0 - band) * 0.7;
        }
      `)
      .replace('#include <lights_toon_pars_fragment>', `
        varying vec3 vViewPosition;
        struct ToonMaterial { vec3 diffuseColor; };
        void RE_Direct_Toon(const in IncidentLight directLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in ToonMaterial material, inout ReflectedLight reflectedLight) {
          vec3 ramp = getGradientIrradiance(geometryNormal, directLight.direction);
          vec3 irradiance = ramp * directLight.color;
          #ifdef GS_FOLIAGE
            // Leaves glow when the sun is behind them.
            float back = pow(saturate(dot(geometryViewDir, -directLight.direction)), 3.0);
            irradiance += directLight.color * back * 0.22 * (1.0 - 0.6 * ramp.x);
          #endif
          reflectedLight.directDiffuse += irradiance * BRDF_Lambert(material.diffuseColor);
        }
        void RE_IndirectDiffuse_Toon(const in vec3 irradiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in ToonMaterial material, inout ReflectedLight reflectedLight) {
          // Shade keeps its colour: a slightly more saturated albedo under cool sky fill.
          vec3 c = material.diffuseColor;
          float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
          reflectedLight.indirectDiffuse += irradiance * BRDF_Lambert(max(mix(vec3(l), c, 1.04), 0.0));
        }
        #define RE_Direct RE_Direct_Toon
        #define RE_IndirectDiffuse RE_IndirectDiffuse_Toon
      `)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        #ifdef GS_FOLIAGE
          normal = normalize(mix(normal, normalize(vGsSphereNormal), 0.8));
        #endif
      `)
      .replace('#include <lights_fragment_begin>', gsLightsBegin)
      .replace('#include <lights_toon_fragment>', `
        // Lift dark painted textures without washing out the sunlit areas.
        float luma = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));
        diffuseColor.rgb *= inversesqrt(0.3 + 0.7 * luma);
        #include <lights_toon_fragment>
      `)
      .replace('#include <opaque_fragment>', `
        float facing = abs(dot(normal, geometryViewDir));
        // Keep grazing highlights on rounded contours, off flat ground and roof planes.
        float rim = (1.0 - smoothstep(0.14, 0.4, facing)) * smoothstep(0.0001, 0.002, length(fwidth(normal)));
        outgoingLight += rim * (reflectedLight.directDiffuse * 0.4 + uGsRim * diffuseColor.rgb * 0.12);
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
        #ifdef GS_WATER
        {
          // Genshin water: clear teal body, sky reflection by Fresnel, sharp sun glints.
          vec3 V = normalize(cameraPosition - vGsWorldPos);
          vec2 p = vGsWorldPos.xz;
          float t = uTime;
          vec2 g = vec2(cos(p.x * 0.9 + t * 1.1), cos(p.y * 0.7 - t * 0.9)) * 0.05;
          vec2 d1 = vec2(1.7, -1.3), d2 = vec2(-2.9, 2.3), d3 = vec2(4.3, 3.7);
          g += d1 * cos(dot(p, d1) + t * 1.7) * 0.018;
          g += d2 * cos(dot(p, d2) + t * 2.3) * 0.008;
          g += d3 * cos(dot(p, d3) - t * 3.1) * 0.004;
          vec3 wN = inverseTransformDirection(normal, viewMatrix);
          float top = smoothstep(0.5, 0.9, abs(wN.y));
          vec3 N = normalize(wN + vec3(-g.x, 0.0, -g.y) * top);
          float fres = 0.03 + 0.97 * pow(1.0 - max(dot(N, V), 0.0), 5.0);
          vec3 R = reflect(-V, N);
          vec3 sky = gsSkyGradient(normalize(vec3(R.x, max(R.y, 0.03), R.z)));
          vec3 body = outgoingLight * vec3(0.75, 0.95, 1.0);
          vec3 col = mix(body, sky, clamp(fres * 0.9 + 0.08, 0.0, 1.0) * mix(0.35, 1.0, top));
          float glint = (pow(max(dot(R, uSunDir), 0.0), 900.0) * 30.0 + pow(max(dot(R, uSunDir), 0.0), 90.0) * 0.6) * top;
          col += uSunColor * glint * step(0.0, uSunDir.y);
          outgoingLight = col;
          diffuseColor.a = clamp(mix(diffuseColor.a, 1.0, fres) + glint * 0.2, 0.0, 1.0);
        }
        #endif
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
  const skyDome = createSkyDome(skyUniforms)
  skyDome.visible = false
  scene.add(skyDome)
  // Genshin mode fits the shadow map to what the camera sees instead of the whole world.
  const follow = {
    active: false,
    dirty: true,
    pendingExact: false,
    bounds: new THREE.Box3(),
    light: new THREE.Vector3(0, 1, 0),
    last: new Float64Array(20),
    curr: new Float64Array(20),
    lastCenter: new THREE.Vector3(),
    lastRadius: 0,
    lastUpdateMs: 0,
  }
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
    if (opts.mode === 'toon' && line) return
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
      let allGrass = false
      let anyNonGrass = false
      const shade = (m: THREE.Material, index: number | null) => {
        if (!(m instanceof THREE.MeshStandardMaterial)) {
          anyNonGrass = true
          return m
        }
        if (mesh instanceof THREE.Mesh && !(mesh instanceof THREE.SkinnedMesh) && isFoliage(m)) {
          const info = foliageInfo(mesh, index)
          if (info.grass) allGrass = true
          else anyNonGrass = true
          return variant(m.uuid + '/' + mesh.geometry.uuid + '/' + index, () => toonMaterial(m, info))
        }
        anyNonGrass = true
        return variant(m.uuid, () => toonMaterial(m))
      }
      mesh.material = Array.isArray(material) ? material.map((m, i) => shade(m, i)) : shade(material, null)
      // Low grass and small ground foliage skip shadow casting to cut expensive alphaTest shadow draws.
      if (allGrass && !anyNonGrass) mesh.castShadow = false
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
    const look = genshinLooks[atmosphere]
    skyDome.visible = toon
    follow.active = toon && opts.shadows
    follow.dirty = true
    follow.bounds.copy(bounds)
    gsUniforms.uGsWind.value = opts.wind === false ? 0 : 1
    // Toon keeps a sharper, larger map that tracks the camera; other modes keep the classic fit.
    // Keep 2048x2048 camera-fitted shadow map in toon mode (4x less rasterization & VRAM than 4096).
    const mapSize = 2048
    if (sun.shadow.mapSize.x !== mapSize) {
      sun.shadow.map?.dispose()
      sun.shadow.map = null
      sun.shadow.mapSize.set(mapSize, mapSize)
    }
    sun.shadow.radius = toon ? 1.5 : 1
    scene.background = toon
      ? new THREE.Color(look.horizon)
      : sky || new THREE.Color(opts.mode === 'wireframe' ? '#2b2b30' : '#323237')
    // MeshToonMaterial does not sample PBR IBL environment maps; skip PMREM generation in toon mode.
    scene.environment = lit && !toon ? environment(material ? opts.lookdev : 'studio', sky) : null
    renderer.toneMapping = lit && !toon ? THREE.AgXToneMapping : THREE.NoToneMapping
    renderer.toneMappingExposure = 1
    scene.fog = rendered && !toon ? fog : null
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
      // Warm key against cool sky fill: the shade side reads lavender-blue, never grey.
      applySkyLook(skyUniforms, look)
      hemisphere.color.set(look.skyFill)
      hemisphere.groundColor.set(look.groundFill)
      hemisphere.intensity = look.fill
      sun.color.set(look.sun)
      sun.intensity = look.sunIntensity
      gsUniforms.uGsRim.value.set(look.rim)
      gsUniforms.uGsTerminator.value.set(look.terminator)
      follow.light.fromArray(look.direction).normalize()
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
    if (!sun.castShadow || toon) return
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
  const fitBasis = new THREE.Matrix4(),
    fitInverse = new THREE.Matrix4(),
    fitForward = new THREE.Vector3(),
    fitCenter = new THREE.Vector3(),
    fitCorner = new THREE.Vector3(),
    origin = new THREE.Vector3()
  // Stable camera-fitted shadow: bounding sphere of the visible slice (+18% hysteresis pad),
  // snapped to texels, depth range from the whole world so off-screen casters still throw shadows.
  function computeShadowSlice(camera: THREE.PerspectiveCamera, target: THREE.Vector3) {
    const focus = camera.position.distanceTo(target)
    const near = camera.near,
      far = THREE.MathUtils.clamp(focus * 2.4 + 30, 45, 650)
    const tanY = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)),
      tanX = tanY * camera.aspect
    const k = tanX * tanX + tanY * tanY
    const mid = THREE.MathUtils.clamp(((far + near) / 2) * (1 + k), near, far)
    // 1.18x margin lets small camera nudges / damping tails skip redundant shadow re-renders.
    const radius = Math.ceil(
      Math.max(Math.hypot(far * tanX, far * tanY, far - mid), Math.hypot(near * tanX, near * tanY, mid - near)) * 1.18,
    )
    camera.getWorldDirection(fitForward)
    fitCenter.copy(camera.position).addScaledVector(fitForward, mid)
    return radius
  }
  function fitShadow(radius: number, nowMs: number) {
    const size = sun.shadow.mapSize.x,
      texel = (2 * radius) / size
    fitBasis.lookAt(follow.light, origin, THREE.Object3D.DEFAULT_UP)
    fitInverse.copy(fitBasis).transpose()
    fitCenter.applyMatrix4(fitInverse)
    fitCenter.x = Math.round(fitCenter.x / texel) * texel
    fitCenter.y = Math.round(fitCenter.y / texel) * texel
    fitCenter.applyMatrix4(fitBasis)
    let tMin = -radius,
      tMax = radius
    if (!follow.bounds.isEmpty()) {
      const { min, max } = follow.bounds
      for (const x of [min.x, max.x])
        for (const y of [min.y, max.y])
          for (const z of [min.z, max.z]) {
            const t = fitCorner.set(x, y, z).sub(fitCenter).dot(follow.light)
            tMin = Math.min(tMin, t)
            tMax = Math.max(tMax, t)
          }
    }
    sun.target.position.copy(fitCenter)
    sun.position.copy(fitCenter).addScaledVector(follow.light, tMax + 2)
    const shadowCamera = sun.shadow.camera
    Object.assign(shadowCamera, { left: -radius, right: radius, bottom: -radius, top: radius, near: 0.5, far: tMax - tMin + 4 })
    shadowCamera.updateProjectionMatrix()
    sun.updateMatrixWorld()
    sun.target.updateMatrixWorld()
    sun.shadow.bias = -0.00008
    sun.shadow.normalBias = texel * 1.6
    sun.shadow.needsUpdate = true
    follow.lastCenter.copy(fitCenter)
    follow.lastRadius = radius
    follow.lastUpdateMs = nowMs
    follow.dirty = false
    follow.pendingExact = false
  }
  return {
    apply,
    restore,
    illuminate,
    sky: skyUniforms,
    // Per-frame hook: animate wind and clouds, keep the fitted shadow under the camera with hysteresis & throttle.
    frame(camera: THREE.PerspectiveCamera, target: THREE.Vector3, seconds: number, forceExact = false) {
      gsUniforms.uGsTime.value = seconds
      skyUniforms.uTime.value = seconds
      if (!follow.active || !sun.castShadow) return
      camera.updateMatrixWorld()
      const els = camera.matrixWorld.elements
      const curr = follow.curr
      for (let i = 0; i < 16; i++) curr[i] = els[i]
      curr[16] = camera.fov
      curr[17] = camera.aspect
      curr[18] = target.distanceTo(camera.position)
      curr[19] = camera.near
      let moved = follow.dirty || forceExact
      for (let i = 0; i < 20 && !moved; i++) moved = Math.abs(curr[i] - follow.last[i]) > 1e-4
      const nowMs = seconds * 1000
      if (!moved) {
        if (follow.pendingExact) {
          const radius = computeShadowSlice(camera, target)
          fitShadow(radius, nowMs)
        }
        return
      }
      follow.last.set(curr)
      const radius = computeShadowSlice(camera, target)
      if (!follow.dirty && !forceExact && follow.lastRadius > 0) {
        const centerShift = fitCenter.distanceTo(follow.lastCenter)
        const radiusShift = Math.abs(radius - follow.lastRadius)
        // Skip shadow re-render if still comfortably inside padded frustum slice.
        if (centerShift < radius * 0.06 && radiusShift < follow.lastRadius * 0.08) {
          follow.pendingExact = true
          return
        }
        // Throttle shadow updates during continuous camera drag to ~20 Hz; final settled frame catches up.
        if (nowMs - follow.lastUpdateMs < 50) {
          follow.pendingExact = true
          return
        }
      }
      fitShadow(radius, nowMs)
    },
    dispose() {
      for (const rt of environments.values()) rt.dispose()
      for (const tex of matcaps.values()) tex.dispose()
      for (const variant of variants.values()) variant.material.dispose()
      for (const m of [...wires, ...wireLines]) m.dispose()
      ;(skyDome.userData.cloudTex as THREE.Texture | undefined)?.dispose()
      skyDome.geometry.dispose()
      ;(skyDome.material as THREE.Material).dispose()
      sun.shadow.dispose()
      generator.dispose()
    },
    invalidateShadow: () => {
      follow.dirty = true
      sun.shadow.needsUpdate = true
    },
  }
}

let glowTexture: THREE.CanvasTexture | null = null,
  glowUsers = 0
export function lampGlow(object: THREE.Object3D, night: boolean, point: boolean, boost = 1) {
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
  // HDR pipelines push the core above the bloom threshold.
  material.color.setScalar(boost)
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
    terrainCatalog: CatalogAsset[] | undefined,
    currentBuild = Promise.resolve()
  const cleanup: (() => void)[] = []
  function update(next: TerrainData | null, catalog: CatalogAsset[]) {
    group.visible = !!next && next.visible !== false
    if (next === terrain && (!next || catalog === terrainCatalog)) return currentBuild
    terrain = next
    terrainCatalog = next ? catalog : undefined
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
      liquid.userData.water = true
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
