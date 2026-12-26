import * as THREE from 'three'
import type { AtmosphereMode, Vec3 } from '../types'

// Genshin-style look: stylised sky dome, cool shadow fill, sky-matched haze and a gentle
// filmic grade. Colours are authored in sRGB; THREE.Color converts them to linear.
export interface GenshinLook {
  zenith: string
  horizon: string
  ground: string
  sunGlow: string
  sun: string
  sunIntensity: number
  sunSize: number
  direction: Vec3
  skyFill: string
  groundFill: string
  fill: number
  rim: string
  terminator: string
  cloudLit: string
  cloudShade: string
  cloudCover: number
  cloudOpacity: number
  stars: number
  haze: number
  heightFog: number
  fogFalloff: number
  bloom: number
  rays: number
  exposure: number
  saturation: number
  contrast: number
  shadowTint: string
  highlightTint: string
  ao: number
}

export const genshinLooks: Record<AtmosphereMode, GenshinLook> = {
  studio: {
    zenith: '#6f8fb8',
    horizon: '#d9e2ea',
    ground: '#a9b1ba',
    sunGlow: '#fff4e0',
    sun: '#fff4e2',
    sunIntensity: 2.8,
    sunSize: 0.02,
    direction: [30, 65, 25],
    skyFill: '#d2dcef',
    groundFill: '#bdb7ad',
    fill: 2.1,
    rim: '#e6efff',
    terminator: '#ffb48a',
    cloudLit: '#ffffff',
    cloudShade: '#b9c3d6',
    cloudCover: 0.62,
    cloudOpacity: 0.55,
    stars: 0,
    haze: 0.0003,
    heightFog: 0,
    fogFalloff: 0.03,
    bloom: 0.12,
    rays: 0,
    exposure: 1.0,
    saturation: 1.04,
    contrast: 1.02,
    shadowTint: '#f2f4ff',
    highlightTint: '#fffaf2',
    ao: 0.65,
  },
  daylight: {
    zenith: '#2a73d6',
    horizon: '#c6ecff',
    ground: '#9cc2da',
    sunGlow: '#fff3d6',
    sun: '#fff0d2',
    sunIntensity: 3.1,
    sunSize: 0.018,
    direction: [26, 52, -18],
    skyFill: '#c4d4f2',
    groundFill: '#cfc6a8',
    fill: 2.3,
    rim: '#d9f0ff',
    terminator: '#ffad7a',
    cloudLit: '#ffffff',
    cloudShade: '#a6b6dc',
    cloudCover: 0.5,
    cloudOpacity: 0.95,
    stars: 0,
    haze: 0.0006,
    heightFog: 0.0035,
    fogFalloff: 0.035,
    bloom: 0.2,
    rays: 0.35,
    exposure: 0.92,
    saturation: 1.08,
    contrast: 1.06,
    shadowTint: '#e8eeff',
    highlightTint: '#fff8ea',
    ao: 0.7,
  },
  sunset: {
    zenith: '#3a4f9e',
    horizon: '#ffbf86',
    ground: '#b98a8e',
    sunGlow: '#ff9a52',
    sun: '#ffb372',
    sunIntensity: 2.9,
    sunSize: 0.026,
    direction: [-50, 18, -23],
    skyFill: '#b9a8dc',
    groundFill: '#cf9a82',
    fill: 2.0,
    rim: '#ffd0a6',
    terminator: '#ff7a52',
    cloudLit: '#ffd2a6',
    cloudShade: '#8a74b4',
    cloudCover: 0.48,
    cloudOpacity: 0.95,
    stars: 0,
    haze: 0.0012,
    heightFog: 0.004,
    fogFalloff: 0.03,
    bloom: 0.3,
    rays: 0.55,
    exposure: 1.0,
    saturation: 1.12,
    contrast: 1.05,
    shadowTint: '#e9e2ff',
    highlightTint: '#fff0dc',
    ao: 0.65,
  },
  night: {
    zenith: '#0a1638',
    horizon: '#38507f',
    ground: '#25335a',
    sunGlow: '#9fb8ff',
    sun: '#c6d4ff',
    sunIntensity: 1.7,
    sunSize: 0.022,
    direction: [-25, 39, 27],
    skyFill: '#8193c0',
    groundFill: '#4a5272',
    fill: 1.4,
    rim: '#9fb8ff',
    terminator: '#8f86ff',
    cloudLit: '#8193c4',
    cloudShade: '#2b3863',
    cloudCover: 0.56,
    cloudOpacity: 0.75,
    stars: 1,
    haze: 0.0011,
    heightFog: 0.003,
    fogFalloff: 0.03,
    bloom: 0.38,
    rays: 0,
    exposure: 1.25,
    saturation: 0.92,
    contrast: 1.03,
    shadowTint: '#dfe6ff',
    highlightTint: '#f2f4ff',
    ao: 0.55,
  },
}

export function createSkyUniforms() {
  return {
    uZenith: { value: new THREE.Color() },
    uHorizon: { value: new THREE.Color() },
    uGround: { value: new THREE.Color() },
    uSunGlow: { value: new THREE.Color() },
    uSunColor: { value: new THREE.Color() },
    uSunDir: { value: new THREE.Vector3(0, 1, 0) },
    uSunSize: { value: 0.02 },
    uCloudLit: { value: new THREE.Color() },
    uCloudShade: { value: new THREE.Color() },
    uCloudCover: { value: 0.5 },
    uCloudOpacity: { value: 1 },
    uStars: { value: 0 },
    uTime: { value: 0 },
  }
}
export type SkyUniforms = ReturnType<typeof createSkyUniforms>

export function applySkyLook(u: SkyUniforms, look: GenshinLook) {
  u.uZenith.value.set(look.zenith)
  u.uHorizon.value.set(look.horizon)
  u.uGround.value.set(look.ground)
  u.uSunGlow.value.set(look.sunGlow)
  u.uSunColor.value.set(look.sun)
  u.uSunDir.value.fromArray(look.direction).normalize()
  u.uSunSize.value = look.sunSize
  u.uCloudLit.value.set(look.cloudLit)
  u.uCloudShade.value.set(look.cloudShade)
  u.uCloudCover.value = look.cloudCover
  u.uCloudOpacity.value = look.cloudOpacity
  u.uStars.value = look.stars
}

// Shared by the dome and the haze pass so distant terrain fades into the same gradient.
export const SKY_GLSL = /* glsl */ `
  uniform vec3 uZenith;
  uniform vec3 uHorizon;
  uniform vec3 uGround;
  uniform vec3 uSunGlow;
  uniform vec3 uSunColor;
  uniform vec3 uSunDir;
  uniform float uSunSize;
  uniform vec3 uCloudLit;
  uniform vec3 uCloudShade;
  uniform float uCloudCover;
  uniform float uCloudOpacity;
  uniform float uStars;
  uniform float uTime;

  vec3 gsSkyGradient(vec3 dir) {
    float y = dir.y;
    float up = pow(clamp(y, 0.0, 1.0), 0.42);
    vec3 col = mix(uHorizon, uZenith, smoothstep(0.0, 1.0, up));
    // A thin bright band sits right on the horizon, as in the in-game sky.
    col = mix(col, uHorizon * 1.08, exp(-abs(y) * 22.0) * 0.6);
    col = mix(col, uGround, smoothstep(0.0, 0.35, -y));
    float s = max(dot(dir, uSunDir), 0.0);
    float glow = pow(s, 5.0) * 0.32 + pow(s, 42.0) * 0.55;
    col += uSunGlow * glow * (1.0 - 0.55 * clamp(y, 0.0, 1.0));
    return col;
  }
`

function createCloudNoiseTexture(size = 256) {
  const data = new Uint8Array(size * size * 4)
  const hash2 = (x: number, y: number, period: number) => {
    const wx = ((x % period) + period) % period
    const wy = ((y % period) + period) % period
    let n = Math.sin(wx * 127.1 + wy * 311.7 + period * 19.19) * 43758.5453123
    return n - Math.floor(n)
  }
  const valueNoise = (u: number, v: number, period: number) => {
    const px = u * period
    const py = v * period
    const ix = Math.floor(px)
    const iy = Math.floor(py)
    const fx = px - ix
    const fy = py - iy
    const ux = fx * fx * (3 - 2 * fx)
    const uy = fy * fy * (3 - 2 * fy)
    const a = hash2(ix, iy, period)
    const b = hash2(ix + 1, iy, period)
    const c = hash2(ix, iy + 1, period)
    const d = hash2(ix + 1, iy + 1, period)
    return (a + (b - a) * ux) * (1 - uy) + (c + (d - c) * ux) * uy
  }
  const fbm = (u: number, v: number, basePeriod: number) => {
    let val = 0,
      amp = 0.5,
      period = basePeriod
    for (let o = 0; o < 5; o++) {
      val += amp * valueNoise(u, v, period)
      period *= 2
      amp *= 0.5
    }
    return val
  }
  for (let y = 0; y < size; y++) {
    const v = y / size
    for (let x = 0; x < size; x++) {
      const u = x / size
      const primary = Math.min(255, Math.max(0, Math.round(fbm(u, v, 4) * 255)))
      const detail = Math.min(255, Math.max(0, Math.round(fbm(u + 0.37, v + 0.61, 8) * 255)))
      const idx = (y * size + x) * 4
      data[idx] = primary
      data[idx + 1] = detail
      data[idx + 2] = primary
      data[idx + 3] = 255
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat, THREE.UnsignedByteType)
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.minFilter = THREE.LinearFilter
  tex.magFilter = THREE.LinearFilter
  tex.generateMipmaps = false
  tex.needsUpdate = true
  return tex
}

const STAR_HASH_GLSL = /* glsl */ `
  float gsHash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }
`

export function createSkyDome(uniforms: SkyUniforms) {
  const cloudTex = createCloudNoiseTexture(256)
  const material = new THREE.ShaderMaterial({
    name: 'GenshinSky',
    uniforms: { ...uniforms, uCloudTex: { value: cloudTex } },
    side: THREE.BackSide,
    depthTest: true,
    depthWrite: false,
    depthFunc: THREE.LessEqualDepth,
    fog: false,
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = position;
        vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_Position = p.xyww;
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vDir;
      uniform sampler2D uCloudTex;
      ${SKY_GLSL}
      ${STAR_HASH_GLSL}
      float sampleCloud(vec2 uv) {
        vec2 c = texture2D(uCloudTex, uv).rg;
        return c.r * 0.82 + c.g * 0.18;
      }
      void main() {
        vec3 dir = normalize(vDir);
        vec3 col = gsSkyGradient(dir);
        float s = dot(dir, uSunDir);

        // Stars and a cool moon disc for the night preset.
        if (uStars > 0.0 && dir.y > 0.0) {
          vec2 cell = dir.xz / (dir.y + 0.35) * 160.0;
          float h = gsHash(floor(cell));
          vec2 f = fract(cell) - 0.5;
          float star = step(0.985, h) * smoothstep(0.32, 0.0, length(f)) * (0.6 + 0.4 * sin(uTime * 2.0 + h * 40.0));
          col += vec3(0.8, 0.86, 1.0) * star * uStars * smoothstep(0.02, 0.25, dir.y) * 1.6;
        }

        // Sun or moon disc: HDR so bloom and light shafts pick it up.
        float r = uSunSize;
        float disc = smoothstep(cos(r * 1.15), cos(r * 0.85), s);
        col += uSunColor * disc * (uStars > 0.0 ? 2.5 : 18.0);

        // Painterly cumulus using pre-baked seamless FBM texture (2 taps instead of 10-octave noise).
        if (dir.y > -0.02) {
          float hy = max(dir.y, 0.0);
          vec2 uv = dir.xz / (hy + 0.16) * 0.18 + uTime * vec2(0.0014, 0.0005);
          float n = sampleCloud(uv);
          float cover = mix(uCloudCover - 0.06, uCloudCover + 0.12, smoothstep(0.04, 0.6, hy));
          float dens = smoothstep(cover, cover + 0.055, n);
          if (dens > 0.001) {
            vec2 toSun = normalize(uSunDir.xz + vec2(1e-4)) * 0.045;
            float occl = sampleCloud(uv + toSun);
            float lit = smoothstep(-0.05, 0.06, n - occl + 0.03);
            vec3 cloud = mix(uCloudShade, uCloudLit, lit);
            // Silver lining around clouds that cross the sun.
            float edge = smoothstep(cover + 0.055, cover, n) * dens;
            cloud += uSunGlow * pow(max(s, 0.0), 10.0) * (0.6 + 2.2 * edge);
            float fade = smoothstep(-0.02, 0.1, dir.y);
            cloud = mix(uHorizon, cloud, smoothstep(0.0, 0.22, hy) * 0.65 + 0.35);
            col = mix(col, cloud, dens * fade * uCloudOpacity);
          }
        }
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  })
  const dome = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 16), material)
  dome.name = 'Genshin sky'
  dome.frustumCulled = false
  // Render after opaque geometry so hardware Early-Z skips occluded sky pixels, before transparents.
  dome.renderOrder = 1e5
  dome.castShadow = dome.receiveShadow = false
  dome.matrixAutoUpdate = false
  dome.userData.cloudTex = cloudTex
  // Keep the dome centred on whichever camera renders it.
  dome.onBeforeRender = (_r, _s, camera) => {
    dome.matrixWorld.makeTranslation(camera.matrixWorld.elements[12], camera.matrixWorld.elements[13], camera.matrixWorld.elements[14])
    dome.modelViewMatrix.multiplyMatrices(camera.matrixWorldInverse, dome.matrixWorld)
  }
  dome.raycast = () => {}
  return dome
}
