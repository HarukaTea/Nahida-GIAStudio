import * as THREE from 'three'
import type { VfxMaterialDef, VfxTexSlot } from './types'

export interface ManagedVfxMaterial {
  material: THREE.ShaderMaterial
  setTime: (t: number) => void
  isAdditive: boolean
}

const WHITE_TEX = (() => {
  const data = new Uint8Array([255, 255, 255, 255])
  const tex = new THREE.DataTexture(data, 1, 1, THREE.RGBAFormat)
  tex.colorSpace = THREE.NoColorSpace
  tex.needsUpdate = true
  return tex
})()

const UNITY_TO_THREE_BLEND: Record<number, THREE.BlendingSrcFactor> = {
  0: THREE.ZeroFactor,
  1: THREE.OneFactor,
  2: THREE.DstColorFactor,
  3: THREE.SrcColorFactor,
  4: THREE.OneMinusDstColorFactor,
  5: THREE.SrcAlphaFactor,
  6: THREE.OneMinusSrcColorFactor,
  7: THREE.DstAlphaFactor,
  8: THREE.OneMinusDstAlphaFactor,
  9: THREE.SrcAlphaSaturateFactor,
  10: THREE.OneMinusSrcAlphaFactor,
}

const VERT_INSTANCED = /* glsl */ `
  attribute vec4 aColor;
  attribute vec4 aUvRect;
  #ifdef USE_VTX_COLOR
    attribute vec4 color;
  #endif
  varying vec2 vUv;
  varying vec2 vRawUv;
  varying vec4 vUvBounds;
  varying vec4 vColor;
  varying vec3 vWorldNormal;
  varying vec3 vViewDir;

  void main() {
    vRawUv = uv;
    vUv = uv * aUvRect.xy + aUvRect.zw;
    vUvBounds = vec4(aUvRect.zw, aUvRect.zw + aUvRect.xy);
    vColor = aColor;
    #ifdef USE_VTX_COLOR
      vColor *= color;
    #endif
    mat4 worldMat = modelMatrix;
    #ifdef USE_INSTANCING
      worldMat = modelMatrix * instanceMatrix;
    #endif
    vec4 wp = worldMat * vec4(position, 1.0);
    vWorldNormal = normalize(mat3(worldMat) * normal);
    vViewDir = normalize(cameraPosition - wp.xyz);
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`

const VERT_STATIC = /* glsl */ `
  #ifdef USE_VTX_COLOR
    attribute vec4 color;
  #endif
  varying vec2 vUv;
  varying vec2 vRawUv;
  varying vec4 vUvBounds;
  varying vec4 vColor;
  varying vec3 vWorldNormal;
  varying vec3 vViewDir;

  void main() {
    vRawUv = uv;
    vUv = uv;
    vUvBounds = vec4(0.0, 0.0, 1.0, 1.0);
    vColor = vec4(1.0);
    #ifdef USE_VTX_COLOR
      vColor = color;
    #endif
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    vViewDir = normalize(cameraPosition - wp.xyz);
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`

const FRAG_UBER = /* glsl */ `
  precision highp float;
  varying vec2 vUv;
  varying vec2 vRawUv;
  varying vec4 vUvBounds;
  varying vec4 vColor;
  varying vec3 vWorldNormal;
  varying vec3 vViewDir;

  uniform float uTime;
  uniform sampler2D uBaseTex;
  uniform sampler2D uMaskTex;
  uniform sampler2D uSecondMaskTex;
  uniform sampler2D uNoiseTex;
  uniform sampler2D uDissolveTex;

  uniform float uHasBase;
  uniform float uHasMask;
  uniform float uHasSecondMask;
  uniform float uHasNoise;
  uniform float uHasDissolve;
  uniform float uShaderMode; // 0=Uber/O, 1=Smoke, 2=Shield/NoiseLight, 3=OpaqueMesh

  uniform vec4 uBaseST;
  uniform vec2 uBaseSpeed;
  uniform float uBaseSwapUV;
  uniform vec2 uBaseFlip;
  uniform vec2 uBaseClamp;
  uniform float uBaseColorCh;    // 0=RGB(sRGB), 1=R, 2=G, 3=B, 4=White(1.0), 5=A
  uniform float uBaseAlphaCh;    // 0=A_or_R, 1=R, 2=G, 3=B, 4=1.0, 5=A_or_B
  uniform float uBaseColorInv;
  uniform float uBaseAlphaInv;
  uniform float uBaseAlphaBright;
  uniform float uUseLerpColor;

  uniform vec4 uMaskST;
  uniform vec2 uMaskSpeed;
  uniform float uMaskCh;         // 0=A_or_R, 1=R, 2=G, 3=B, 4=1.0, 5=A_or_B
  uniform float uMaskBright;
  uniform float uMaskThreshold;
  uniform vec4 uSecondMaskST;
  uniform vec2 uSecondMaskSpeed;
  uniform float uSecondMaskCh;

  uniform vec4 uNoiseST;
  uniform vec2 uNoiseSpeed;
  uniform float uNoiseIntensity;
  uniform float uNoiseOffset;
  uniform float uNoiseOnBase;
  uniform float uNoiseOnMask;

  uniform vec4 uDissolveST;
  uniform vec2 uDissolveSpeed;
  uniform float uDissolveCh;
  uniform float uDissolveVal;
  uniform float uDissolveEdgeFade;
  uniform float uDissolveEdgeWidth;
  uniform vec3 uDissolveEdgeColor;

  uniform vec4 uMainColor;
  uniform vec4 uLerpDark;
  uniform vec4 uLerpLight;
  uniform vec3 uRimColor;
  uniform vec3 uFireColor;
  uniform float uFireToggle;
  uniform float uColorBrightness;
  uniform float uAlpha;
  uniform float uAlphaBrightness;
  uniform float uAlphaClip;
  uniform float uCutOff;

  uniform float uFresnelEnable;
  uniform vec3 uFresnelColor;
  uniform float uFresnelPower;
  uniform float uFresnelAlphaToggle;
  uniform float uFresnelAlphaInvert;
  uniform float uEdgeFade;
  uniform float uEdgeFadeThresh;

  uniform float uUseVertRGB;
  uniform float uUseVertA;
  uniform float uIsAdditive;

  vec3 srgbToLin(vec3 c) {
    return pow(max(c, vec3(0.0)), vec3(2.2));
  }

  vec2 xformUv(vec2 uv, vec4 st, vec2 speed, float swapUv, vec2 flipUv, vec2 clampUv) {
    vec2 u = swapUv > 0.5 ? uv.yx : uv;
    if (flipUv.x > 0.5) u.x = 1.0 - u.x;
    if (flipUv.y > 0.5) u.y = 1.0 - u.y;
    u = u * st.xy + st.zw + speed * uTime;
    if (clampUv.x > 0.5) u.x = clamp(u.x, 0.0, 1.0);
    if (clampUv.y > 0.5) u.y = clamp(u.y, 0.0, 1.0);
    return u;
  }

  // Normalized channel selector (all textures are loaded in raw linear NoColorSpace):
  // 0 = A if A < 0.995 else R
  // 1 = R
  // 2 = G
  // 3 = B
  // 4 = 1.0
  // 5 = A if A < 0.995 else B
  float pickCh(vec4 tex, float ch) {
    int c = int(floor(ch + 0.5));
    if (c == 1) return tex.r;
    if (c == 2) return tex.g;
    if (c == 3) return tex.b;
    if (c == 4) return 1.0;
    if (c == 5) return tex.a < 0.995 ? tex.a : tex.b;
    return tex.a < 0.995 ? tex.a : tex.r;
  }

  void main() {
    vec3 N = normalize(vWorldNormal);
    vec3 V = normalize(vViewDir);
    float ndv = clamp(abs(dot(N, V)), 0.0, 1.0);

    // ── Mode 3: Opaque 3D Mesh (debris, rocks, platforms) ──
    if (uShaderMode > 2.5) {
      vec2 buv = xformUv(vUv, uBaseST, uBaseSpeed, uBaseSwapUV, uBaseFlip, uBaseClamp);
      vec4 baseSample = uHasBase > 0.5 ? texture2D(uBaseTex, buv) : vec4(1.0);
      vec3 rgb = srgbToLin(baseSample.rgb) * max(uMainColor.rgb, vec3(0.0));
      if (uUseVertRGB > 0.5) rgb *= max(vColor.rgb, vec3(0.0));
      vec3 L = normalize(vec3(0.45, 0.8, 0.35));
      float lit = 0.45 + 0.65 * max(dot(N, L), 0.0);
      rgb *= lit;
      if (uAlphaClip > 0.5 && baseSample.a < uCutOff) discard;
      gl_FragColor = vec4(rgb, 1.0);
      return;
    }

    // Shared UV noise distortion (in raw linear [0..1] space!)
    vec2 distort = vec2(0.0);
    float noiseR = 1.0;
    if (uHasNoise > 0.5) {
      vec2 nuv = vUv * uNoiseST.xy + uNoiseST.zw + uNoiseSpeed * uTime;
      vec4 ns = texture2D(uNoiseTex, nuv);
      noiseR = ns.r;
      if (abs(uNoiseIntensity) > 1e-4) {
        distort = (ns.rg + vec2(uNoiseOffset)) * uNoiseIntensity;
      }
    }

    // ── Mode 1: Genshin Smoke Shader (_SmokeShapeTex) ──
    if (uShaderMode > 0.5 && uShaderMode < 1.5) {
      vec2 buv = xformUv(vUv, uBaseST, uBaseSpeed, uBaseSwapUV, uBaseFlip, uBaseClamp) + distort * uNoiseOnBase;
      if ((vUvBounds.z - vUvBounds.x) < 0.99 || (vUvBounds.w - vUvBounds.y) < 0.99) {
        buv = clamp(buv, vUvBounds.xy + vec2(0.002), vUvBounds.zw - vec2(0.002));
      }
      vec4 baseSample = texture2D(uBaseTex, buv);
      // Eff_SmokeShape: R=lit highlight, G=soft volume/fire, B=rim highlight, A=puff contour.
      // IMPORTANT: In Genshin Smoke shader, particle vColor.rgba encodes artistic control scalars
      // (g=fire/glow intensity over lifetime, a=dissolve progress), NOT an RGB color tint!
      vec3 darkC = max(uLerpDark.rgb, vec3(0.0));
      vec3 lightC = max(uLerpLight.rgb, vec3(0.0));
      vec3 rgb = mix(darkC, lightC, clamp(baseSample.r, 0.0, 1.0));
      rgb += max(uRimColor, vec3(0.0)) * baseSample.b * 0.55;
      if (uFireToggle > 0.5) {
        float fireCtrl = clamp(vColor.g, 0.0, 1.0) * (1.0 - clamp(vColor.r, 0.0, 1.0) * 0.65);
        float fireAmt = clamp(baseSample.g * fireCtrl * 1.15, 0.0, 1.0);
        rgb = mix(rgb, max(uFireColor, vec3(0.0)), fireAmt);
      }
      rgb *= clamp(uColorBrightness, 0.0, 20.0);

      // Particle vertex alpha (0 -> 1) drives smoke dissipation dissolve
      float dissolveProg = clamp(vColor.a, 0.0, 1.0);
      float shapeA = baseSample.a;
      float smokeNoise = uHasNoise > 0.5 ? mix(0.55, 1.0, noiseR) : 1.0;
      float a = smoothstep(dissolveProg, dissolveProg + 0.28, shapeA * smokeNoise) * shapeA;
      a *= (1.0 - smoothstep(0.88, 1.0, dissolveProg));
      a = clamp(a * uAlpha * clamp(uAlphaBrightness, 0.25, 2.0), 0.0, 1.0);
      if (a < 0.008) discard;
      gl_FragColor = vec4(rgb, a);
      return;
    }

    // ── Mode 2: Genshin Shield / NoiseLight Shader ──
    if (uShaderMode > 1.5 && uShaderMode < 2.5) {
      float mv = 1.0;
      if (uHasMask > 0.5) {
        vec2 muv = vUv * uMaskST.xy + uMaskST.zw + uMaskSpeed * uTime + distort * uNoiseOnMask;
        vec4 ms = texture2D(uMaskTex, muv);
        mv = pickCh(ms, uMaskCh);
      }
      vec3 rgb;
      if (uUseLerpColor > 0.5) {
        float tLerp = clamp(mv * uMaskBright, 0.0, 1.0);
        rgb = mix(max(uLerpDark.rgb, vec3(0.0)), max(uLerpLight.rgb, vec3(0.0)), tLerp);
      } else {
        rgb = max(uMainColor.rgb, vec3(0.0));
      }

      float a = clamp(mv * uMaskBright, 0.0, 1.0);
      if (uEdgeFade > 0.01) {
        // Volumetric orb edge falloff (e.g. Eff_Sc_NoiseLight_06)
        float ef = smoothstep(0.0, clamp(uEdgeFadeThresh, 0.12, 1.0), ndv);
        a *= pow(ef, clamp(uEdgeFade, 0.35, 4.0));
      }
      if (uFresnelEnable > 0.5 || uFresnelAlphaToggle > 0.5) {
        float fres = pow(clamp(1.0 - ndv, 0.0, 1.0), clamp(uFresnelPower, 0.6, 6.0));
        if (uFresnelEnable > 0.5) {
          // Rim boost tinted softly without replacing the particle's element hue
          rgb += rgb * fres * 1.35 + max(uFresnelColor, vec3(0.0)) * fres * 0.25;
        }
        if (uFresnelAlphaToggle > 0.5) {
          float fa = uFresnelAlphaInvert > 0.5
            ? mix(0.28, 1.0, fres)
            : mix(0.22, 1.0, fres);
          a = max(a * 0.35, fa * mix(0.45, 1.0, mv));
        }
      }

      if (uUseVertRGB > 0.5) rgb *= max(vColor.rgb, vec3(0.0));
      rgb *= clamp(uColorBrightness, 0.0, 20.0);

      a *= uMainColor.a * uAlpha * clamp(uAlphaBrightness, 0.0, 4.0);
      if (uUseVertA > 0.5) a *= vColor.a;
      a = clamp(a, 0.0, 1.0);
      if (a < 0.004) discard;
      gl_FragColor = vec4(rgb, a);
      return;
    }

    // ── Mode 0: Standard Genshin Uber / O / UD Particle Shader ──
    vec2 buv = xformUv(vUv, uBaseST, uBaseSpeed, uBaseSwapUV, uBaseFlip, uBaseClamp) + distort * uNoiseOnBase;
    if (uHasNoise > 0.5 && abs(uNoiseIntensity) > 1e-4 && ((vUvBounds.z - vUvBounds.x) < 0.99 || (vUvBounds.w - vUvBounds.y) < 0.99)) {
      buv = clamp(buv, vUvBounds.xy + vec2(0.002), vUvBounds.zw - vec2(0.002));
    }
    vec4 baseSample = uHasBase > 0.5 ? texture2D(uBaseTex, buv) : vec4(1.0);

    vec3 rgb;
    float baseCh = floor(uBaseColorCh + 0.5);
    if (uHasBase < 0.5) {
      rgb = vec3(1.0);
    } else if (baseCh < 0.5) {
      rgb = srgbToLin(baseSample.rgb);
    } else if (baseCh > 3.5 && baseCh < 4.5) {
      // ColorChannelSwitch == 4 means solid white (tinted by particle color & _MainColor)
      rgb = vec3(1.0);
    } else {
      float lum = baseCh > 4.5 ? baseSample.a : pickCh(baseSample, baseCh);
      if (uBaseColorInv > 0.5) lum = 1.0 - lum;
      rgb = uUseLerpColor > 0.5
        ? mix(max(uLerpDark.rgb, vec3(0.0)), max(uLerpLight.rgb, vec3(0.0)), clamp(lum, 0.0, 1.0))
        : vec3(lum);
    }

    float a;
    if (uHasBase < 0.5) {
      a = 1.0;
    } else {
      a = pickCh(baseSample, uBaseAlphaCh);
    }
    if (uBaseAlphaInv > 0.5) a = 1.0 - a;
    a *= clamp(uBaseAlphaBright, 0.0, 6.0);

    if (uHasMask > 0.5) {
      vec2 muv = vUv * uMaskST.xy + uMaskST.zw + uMaskSpeed * uTime + distort * uNoiseOnMask;
      vec4 ms = texture2D(uMaskTex, muv);
      float mv = pickCh(ms, uMaskCh);
      a *= clamp(mv * uMaskBright, 0.0, 4.0);
    }

    if (uHasSecondMask > 0.5) {
      vec2 m2uv = vUv * uSecondMaskST.xy + uSecondMaskST.zw + uSecondMaskSpeed * uTime;
      vec4 m2s = texture2D(uSecondMaskTex, m2uv);
      a *= pickCh(m2s, uSecondMaskCh);
    }

    if (uHasDissolve > 0.5) {
      vec2 duv = vUv * uDissolveST.xy + uDissolveST.zw + uDissolveSpeed * uTime + distort * 0.5;
      float dv = pickCh(texture2D(uDissolveTex, duv), uDissolveCh);
      float thresh = clamp(uDissolveVal, 0.0, 1.0);
      float fade = max(uDissolveEdgeFade, 0.02);
      float maskD = smoothstep(thresh - fade, thresh + fade, dv);
      a *= maskD;
      float edge = smoothstep(thresh - fade, thresh + uDissolveEdgeWidth, dv)
        * (1.0 - smoothstep(thresh + uDissolveEdgeWidth, thresh + uDissolveEdgeWidth + fade, dv));
      rgb = mix(rgb, max(uDissolveEdgeColor, vec3(0.0)), clamp(edge * 1.4, 0.0, 1.0));
    }

    if (uEdgeFade > 0.01) {
      float ef = smoothstep(0.0, clamp(uEdgeFadeThresh, 0.1, 1.0), ndv);
      a *= pow(ef, clamp(uEdgeFade, 0.25, 4.0));
    }
    if (uFresnelEnable > 0.5 || uFresnelAlphaToggle > 0.5) {
      float fres = pow(clamp(1.0 - ndv, 0.0, 1.0), clamp(uFresnelPower, 0.5, 6.0));
      if (uFresnelEnable > 0.5) {
        rgb = mix(rgb, max(uFresnelColor, vec3(0.0)) * 1.4, fres * 0.75);
      }
      if (uFresnelAlphaToggle > 0.5) {
        float fa = uFresnelAlphaInvert > 0.5 ? (1.0 - fres * 0.85) : mix(0.18, 1.0, fres);
        a *= clamp(fa, 0.0, 1.0);
      }
    }

    rgb *= max(uMainColor.rgb, vec3(0.0));
    if (uUseVertRGB > 0.5) rgb *= max(vColor.rgb, vec3(0.0));

    // Direct linear HDR brightness multiplier (ACES + Bloom handles HDR compression faithfully)
    rgb *= clamp(uColorBrightness, 0.0, 20.0);

    a *= uMainColor.a * uAlpha * clamp(uAlphaBrightness, 0.0, 4.0);
    if (uUseVertA > 0.5) a *= vColor.a;
    a = clamp(a, 0.0, 1.0);

    if (uAlphaClip > 0.5 && a < uCutOff) discard;
    if (a < 0.004) discard;

    gl_FragColor = vec4(rgb, a);
  }
`

function mapZeroBasedSwitch(raw: number): number {
  const v = Math.round(raw)
  if (v === 0) return 1 // R
  if (v === 1) return 2 // G
  if (v === 2) return 3 // B
  if (v === 3) return 5 // A (fallback B if flat 255)
  return 4 // 1.0
}

function mapOneBasedSwitch(raw: number): number {
  const v = Math.round(raw)
  if (v <= 0) return 0 // A (fallback R if flat 255)
  if (v === 1) return 1 // R
  if (v === 2) return 2 // G
  if (v === 3) return 3 // B
  return 4 // 1.0
}

function colorsDiffer(a: number[], b: number[]): boolean {
  return Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) > 0.02
}

export function buildGenshinVfxMaterial(
  def: VfxMaterialDef | undefined,
  loadTexture: (texId: string) => THREE.Texture,
  instanced: boolean,
  hasVertexColor = false,
): ManagedVfxMaterial {
  const f = def?.floats ?? {}
  const c = def?.colors ?? {}
  const t = def?.textures ?? {}

  const num = (key: string, fallback: number) => (Number.isFinite(f[key]) ? f[key] : fallback)
  const col = (key: string, fallback: [number, number, number, number]) => c[key] ?? fallback
  const slot = (...keys: string[]): VfxTexSlot | undefined => {
    for (const k of keys) if (t[k]?.texId) return t[k]
    return undefined
  }

  const srcCode = Math.round(num('_SrcBlendMode', num('_SrcBlend', 5)))
  const dstCode = Math.round(num('_DstBlendMode', num('_DstBlend', 10)))
  const isAdditive = dstCode === 1
  const isOpaqueMesh =
    !t['_BaseTex'] &&
    !t['_SmokeShapeTex'] &&
    Boolean(t['_MainTex']) &&
    !('_BaseTexAlphaChannelSwitch' in f) &&
    ((srcCode === 1 && dstCode === 0) || (!('_DstBlendMode' in f) && !('_DstBlend' in f)))

  const baseSlot = slot('_BaseTex', '_MainTex', '_SmokeShapeTex', '_ShapeTex', '_DiffuseTex')
  const isSmokeShader = Boolean(t['_SmokeShapeTex'] && !t['_BaseTex'] && !t['_MainTex'])
  const isShieldOrNoiseLight = Boolean(
    !isOpaqueMesh &&
      !baseSlot &&
      (t['_MaskTex'] || t['_MaskTexture'] || f['_FresnelPower'] !== undefined || f['_AlphaEdageFade'] !== undefined),
  )
  const isUdShader = '_EnableColorGrading' in f || '_DistortionOpacity' in f

  const shaderMode = isOpaqueMesh ? 3 : isSmokeShader ? 1 : isShieldOrNoiseLight ? 2 : 0

  // Mask & second mask slots
  const maskEnabled = isShieldOrNoiseLight
    ? Boolean(t['_MaskTex'] || t['_MaskTexture'])
    : num('_MaskTexToggle', t['_MaskTex'] || t['_MaskTexture'] ? 1 : 0) > 0.5
  const maskSlot = maskEnabled ? slot('_MaskTex', '_MaskTexture') : undefined
  const secondMaskSlot =
    num('_SecondMaskTexToggle', t['_SecondMaskTex'] || t['_MaskTexture02'] ? 1 : 0) > 0.5
      ? slot('_SecondMaskTex', '_MaskTexture02')
      : undefined

  // Noise slot: respect explicit toggles!
  const noiseToggleDefault = isSmokeShader
    ? num('_DistortionNoiseBrightness', 0) > 1e-4 || Boolean(t['_NoiseTex'])
      ? 1
      : 0
    : isShieldOrNoiseLight
      ? t['_DistortMask'] || t['_NoiseTex']
        ? 1
        : 0
      : num('_NoiseTexToggleOnBaseTex', 0) > 0.5
        ? 1
        : 0
  const noiseEnabled =
    num('_NoiseTexToggle', noiseToggleDefault) > 0.5 ||
    num('_NoiseTexToggleOnBaseTex', 0) > 0.5 ||
    (isSmokeShader && Boolean(t['_NoiseTex']))
  const noiseSlot = noiseEnabled ? slot('_NoiseTex', '_DistortMask', '_DistortionTex', '_NoiseTex01', '_Noise_Tex') : undefined
  const dissolveSlot = num('_DissolveTexToggle', 0) > 0.5 ? slot('_DissolveTex') : undefined

  // Colors
  const rawMainCol = col('_MainColor', col('_BaseColor', col('_TintColor', col('_Color', [1, 1, 1, 1]))))
  // Unity Legacy / Genshin Simple "_O_" shaders store neutral tint as (0.5, 0.5, 0.5, 0.5) with 2x multiplier
  const isHalfTintSimple =
    shaderMode === 0 &&
    !isUdShader &&
    !('_MaskTexToggle' in f) &&
    Math.abs(rawMainCol[0] - 0.5) < 0.01 &&
    Math.abs(rawMainCol[1] - 0.5) < 0.01 &&
    Math.abs(rawMainCol[2] - 0.5) < 0.01
  const mainCol: [number, number, number, number] = isHalfTintSimple
    ? [rawMainCol[0] * 2, rawMainCol[1] * 2, rawMainCol[2] * 2, Math.min(1, rawMainCol[3] * 2)]
    : rawMainCol

  let darkCol: [number, number, number, number] = [0, 0, 0, 1]
  let lightCol: [number, number, number, number] = [1, 1, 1, 1]
  let useLerpColor = false

  if (isSmokeShader) {
    darkCol = col('_DarkColor', [0.5, 0.5, 0.5, 1])
    lightCol = col('_LightColor', [0.9, 0.9, 0.9, 1])
    useLerpColor = true
  } else if (isShieldOrNoiseLight) {
    const maskLerpOn = num('_MaskLerpColor', 0) > 0.5
    if (maskLerpOn && c['_LerpAColor'] && c['_LerpBColor']) {
      const sA = Math.min(8, Math.max(0.1, num('_LerpAColorScale', 1.0)))
      const sB = Math.min(8, Math.max(0.1, num('_LerpBColorScale', 1.0)))
      darkCol = [c['_LerpAColor'][0] * sA, c['_LerpAColor'][1] * sA, c['_LerpAColor'][2] * sA, 1]
      lightCol = [c['_LerpBColor'][0] * sB, c['_LerpBColor'][1] * sB, c['_LerpBColor'][2] * sB, 1]
      useLerpColor = true
    }
  } else {
    const dCandidate = c['_BaseTexLerpColorDark'] ?? c['_LerpColorDark']
    const lCandidate = c['_BaseTexLerpColorLight'] ?? c['_LerpColorLight']
    if (dCandidate && lCandidate && colorsDiffer(dCandidate, lCandidate)) {
      darkCol = dCandidate
      lightCol = lCandidate
      useLerpColor = true
    }
  }

  const rimCol = col('_RimColor', [0, 0, 0, 1])
  const fireCol = col('_FireColor', [2, 0.8, 0.2, 1])
  const dissolveEdgeCol = col('_DissolveEdgeColor', [1, 0.8, 0.3, 1])
  const fresnelCol = col('_Outer_Color', col('_FresnelColor', col('_RimColor', [1, 1, 1, 1])))

  // Noise distortion strength & routing
  let noiseIntensity = 0
  if (isSmokeShader) {
    noiseIntensity = num('_DistortionNoiseBrightness', 0) * 0.1
  } else if (isShieldOrNoiseLight) {
    noiseIntensity = num('_MaskTexUVDistortScale', Math.abs(num('_UVDistort', 0)))
    if (num('_DistortScale', -1) === 0 && !('_MaskTexUVDistortScale' in f)) noiseIntensity = 0
  } else {
    noiseIntensity = num('_Noise_Brightness', num('_NoiseIntensity', num('_NoiseStrength', 0)))
  }
  const noiseOffset = num('_Noise_Offset', isShieldOrNoiseLight ? -0.5 : -0.5)
  const noiseOnBase = isSmokeShader
    ? noiseIntensity > 1e-4
      ? 1
      : 0
    : num('_NoiseIntensityOnBaseTex', num('_NoiseTexToggleOnBaseTex', 1))
  const noiseOnMask = isShieldOrNoiseLight
    ? 1.0
    : num('_NoiseIntensityOnMask', num('_NoiseIntensityOnMaskTex', 0))

  // Mask UV panner speed (supports _MaskPannerXY, _MaskTexPannerXY, _MaskTex_Uspeed, _MaskTexUspeed)
  const maskPanner = c['_MaskPannerXY'] ?? c['_MaskTexPannerXY']
  const maskSpeedU = num(
    '_MaskTex_Uspeed',
    num('_MaskTexUspeed', maskPanner ? maskPanner[0] : isShieldOrNoiseLight ? num('_BaseTex_Uspeed', 0) : 0),
  )
  const maskSpeedV = num(
    '_MaskTex_Vspeed',
    num('_MaskTexVspeed', maskPanner ? maskPanner[1] : isShieldOrNoiseLight ? num('_BaseTex_Vspeed', 0) : 0),
  )
  const distortPanner = c['_DistortMaskPanner'] ?? c['_DistortMaskPannerXY']
  const noiseSpeedU = num('_NoiseTex_Uspeed', distortPanner ? distortPanner[0] : 0)
  const noiseSpeedV = num('_NoiseTex_Vspeed', distortPanner ? distortPanner[1] : 0)

  // Normalized channel switches
  let baseColorCh = num('_BaseTexColorChannelSwitch', isSmokeShader ? 1 : 0)
  // In UD/DO shaders with _LerpColorDark/_LerpColorLight, csw=0 samples R channel for color ramp (not packed RGB!)
  if (isUdShader && useLerpColor && Math.round(baseColorCh) === 0) {
    baseColorCh = 1
  }
  let baseAlphaCh = 0
  if ('_BaseTexAlphaChannelSwitch' in f) {
    baseAlphaCh = isUdShader
      ? mapZeroBasedSwitch(f['_BaseTexAlphaChannelSwitch'])
      : mapOneBasedSwitch(f['_BaseTexAlphaChannelSwitch'])
  } else if (isOpaqueMesh) {
    baseAlphaCh = 4
  }

  let maskCh = 0
  if (isShieldOrNoiseLight && '_MaskChannelNum' in f) {
    maskCh = mapOneBasedSwitch(f['_MaskChannelNum'])
  } else if ('_MaskTexChannelSwitch' in f) {
    maskCh = isUdShader
      ? mapZeroBasedSwitch(f['_MaskTexChannelSwitch'])
      : mapOneBasedSwitch(f['_MaskTexChannelSwitch'])
  }

  const secondMaskCh = '_MaskTex02ChannelToggle' in f ? mapOneBasedSwitch(f['_MaskTex02ChannelToggle']) : 0
  const dissolveCh = '_DissolveTexChannelSwitch' in f ? mapZeroBasedSwitch(f['_DissolveTexChannelSwitch']) : 1

  // Fresnel & Sphere Edge Fade
  const hasShieldFresnel = f['_FresnelPower'] !== undefined && !isOpaqueMesh
  const fresnelEnable = num('_EnableFresnel', hasShieldFresnel ? 1 : 0)
  const fresnelAlphaToggle = num('_FresnelAlphaToggle', hasShieldFresnel ? 1 : 0)
  const fresnelAlphaInvert = num('_FresnelAlphaInvert', num('_InvertFresnel', 0))
  const fresnelPower = num('_FresnelPower', 1.5 + num('_FresnelColorRange', 0.25) * 3.0)
  const edgeFade = isShieldOrNoiseLight
    ? hasShieldFresnel && num('_MaskLerpColor', 0) <= 0.5
      ? 0
      : num('_AlphaEdageFade', 1.4)
    : num('_AlphaSoftedgeToggle', 0) > 0.5
      ? num('_AlphaSoftedgePower', 1.0)
      : 0
  const edgeFadeThresh = isShieldOrNoiseLight
    ? Math.min(1.0, Math.max(0.25, num('_AlphaEdageFadeThreshold', 0.7)))
    : 0.5

  const colorBrightness = isSmokeShader
    ? num('_SmokeBrightness', 1.0)
    : num('_ColorBrightness', num('_EmissionScaler', 1.0))

  const uniforms: Record<string, THREE.IUniform> = {
    uTime: { value: 0 },
    uBaseTex: { value: baseSlot ? loadTexture(baseSlot.texId) : WHITE_TEX },
    uMaskTex: { value: maskSlot ? loadTexture(maskSlot.texId) : WHITE_TEX },
    uSecondMaskTex: { value: secondMaskSlot ? loadTexture(secondMaskSlot.texId) : WHITE_TEX },
    uNoiseTex: { value: noiseSlot ? loadTexture(noiseSlot.texId) : WHITE_TEX },
    uDissolveTex: { value: dissolveSlot ? loadTexture(dissolveSlot.texId) : WHITE_TEX },
    uHasBase: { value: baseSlot ? 1 : 0 },
    uHasMask: { value: maskSlot ? 1 : 0 },
    uHasSecondMask: { value: secondMaskSlot ? 1 : 0 },
    uHasNoise: { value: noiseSlot ? 1 : 0 },
    uHasDissolve: { value: dissolveSlot ? 1 : 0 },
    uShaderMode: { value: shaderMode },

    uBaseST: { value: new THREE.Vector4(baseSlot?.scale[0] ?? 1, baseSlot?.scale[1] ?? 1, baseSlot?.offset[0] ?? 0, baseSlot?.offset[1] ?? 0) },
    uBaseSpeed: { value: new THREE.Vector2(num('_BaseTex_Uspeed', num('_MainTex_Uspeed', 0)), num('_BaseTex_Vspeed', num('_MainTex_Vspeed', 0))) },
    uBaseSwapUV: { value: num('_BaseTex_SwapUV', 0) },
    uBaseFlip: { value: new THREE.Vector2(num('_BaseTex_FlipU', 0), num('_BaseTex_FlipV', 0)) },
    uBaseClamp: { value: new THREE.Vector2(num('_BaseTex_ClampU', 0), num('_BaseTex_ClampV', 0)) },
    uBaseColorCh: { value: baseColorCh },
    uBaseAlphaCh: { value: baseAlphaCh },
    uBaseColorInv: { value: num('_BaseTexColorChannelInvert', 0) },
    uBaseAlphaInv: { value: num('_BaseTexAlphaChannelInvert', 0) },
    uBaseAlphaBright: { value: num('_BaseTexAlphaBrightness', 1.0) },
    uUseLerpColor: { value: useLerpColor ? 1 : 0 },

    uMaskST: { value: new THREE.Vector4(maskSlot?.scale[0] ?? 1, maskSlot?.scale[1] ?? 1, maskSlot?.offset[0] ?? 0, maskSlot?.offset[1] ?? 0) },
    uMaskSpeed: { value: new THREE.Vector2(maskSpeedU, maskSpeedV) },
    uMaskCh: { value: maskCh },
    uMaskBright: { value: num('_MaskTexBrightness', num('_MaskScale', 1.0)) },
    uMaskThreshold: { value: num('_MaskThreshold', 0.5) },
    uSecondMaskST: { value: new THREE.Vector4(secondMaskSlot?.scale[0] ?? 1, secondMaskSlot?.scale[1] ?? 1, secondMaskSlot?.offset[0] ?? 0, secondMaskSlot?.offset[1] ?? 0) },
    uSecondMaskSpeed: { value: new THREE.Vector2(num('_SecondMaskTex_Uspeed', num('_MaskTex02_Uspeed', 0)), num('_SecondMaskTex_Vspeed', num('_MaskTex02_Vspeed', 0))) },
    uSecondMaskCh: { value: secondMaskCh },

    uNoiseST: { value: new THREE.Vector4(noiseSlot?.scale[0] ?? 1, noiseSlot?.scale[1] ?? 1, noiseSlot?.offset[0] ?? 0, noiseSlot?.offset[1] ?? 0) },
    uNoiseSpeed: { value: new THREE.Vector2(noiseSpeedU, noiseSpeedV) },
    uNoiseIntensity: { value: noiseIntensity },
    uNoiseOffset: { value: noiseOffset },
    uNoiseOnBase: { value: noiseOnBase },
    uNoiseOnMask: { value: noiseOnMask },

    uDissolveST: { value: new THREE.Vector4(dissolveSlot?.scale[0] ?? 1, dissolveSlot?.scale[1] ?? 1, dissolveSlot?.offset[0] ?? 0, dissolveSlot?.offset[1] ?? 0) },
    uDissolveSpeed: { value: new THREE.Vector2(num('_DissolveTex_Uspeed', 0), num('_DissolveTex_Vspeed', 0)) },
    uDissolveCh: { value: dissolveCh },
    uDissolveVal: { value: num('_DissolveVal', 0) },
    uDissolveEdgeFade: { value: num('_DissolveEdgeFade', 0.05) },
    uDissolveEdgeWidth: { value: num('_DissolveEdgeColorWidth', 0.04) },
    uDissolveEdgeColor: { value: new THREE.Color(dissolveEdgeCol[0], dissolveEdgeCol[1], dissolveEdgeCol[2]) },

    uMainColor: { value: new THREE.Vector4(mainCol[0], mainCol[1], mainCol[2], mainCol[3]) },
    uLerpDark: { value: new THREE.Vector4(darkCol[0], darkCol[1], darkCol[2], darkCol[3]) },
    uLerpLight: { value: new THREE.Vector4(lightCol[0], lightCol[1], lightCol[2], lightCol[3]) },
    uRimColor: { value: new THREE.Color(rimCol[0], rimCol[1], rimCol[2]) },
    uFireColor: { value: new THREE.Color(fireCol[0], fireCol[1], fireCol[2]) },
    uFireToggle: { value: num('_FireToggle', 0) },
    uColorBrightness: { value: colorBrightness },
    uAlpha: { value: num('_Alpha', 1.0) },
    uAlphaBrightness: { value: num('_AlphaBrightness', 1.0) },
    uAlphaClip: { value: num('_AlphaClipToggle', num('_EnableAlphaTest', 0)) },
    uCutOff: { value: num('_CutOff', 0.1) },

    uFresnelEnable: { value: fresnelEnable },
    uFresnelColor: { value: new THREE.Color(fresnelCol[0], fresnelCol[1], fresnelCol[2]) },
    uFresnelPower: { value: fresnelPower },
    uFresnelAlphaToggle: { value: fresnelAlphaToggle },
    uFresnelAlphaInvert: { value: fresnelAlphaInvert },
    uEdgeFade: { value: edgeFade },
    uEdgeFadeThresh: { value: edgeFadeThresh },

    uUseVertRGB: { value: num('_VertexColorRGBToggle', 1) },
    uUseVertA: { value: num('_VertexColorAToggle', 1) },
    uIsAdditive: { value: isAdditive ? 1 : 0 },
  }

  const cullVal = Math.round(num('_Cull', num('_CullMode', 0)))
  const side = cullVal === 2 ? THREE.FrontSide : cullVal === 1 ? THREE.BackSide : THREE.DoubleSide
  const zWrite = num('_Zwrite', isOpaqueMesh ? 1 : 0) > 0.5

  const defines: Record<string, string> = {}
  if (hasVertexColor) defines.USE_VTX_COLOR = '1'

  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: instanced ? VERT_INSTANCED : VERT_STATIC,
    fragmentShader: FRAG_UBER,
    defines,
    side,
    transparent: !isOpaqueMesh,
    depthWrite: isOpaqueMesh ? true : zWrite && !isAdditive && !isShieldOrNoiseLight,
    depthTest: true,
    blending: isOpaqueMesh ? THREE.NormalBlending : THREE.CustomBlending,
    blendEquation: THREE.AddEquation,
    blendSrc: UNITY_TO_THREE_BLEND[srcCode] ?? THREE.SrcAlphaFactor,
    blendDst: (UNITY_TO_THREE_BLEND[dstCode] ?? THREE.OneMinusSrcAlphaFactor) as THREE.BlendingDstFactor,
    blendSrcAlpha: THREE.OneFactor,
    blendDstAlpha: THREE.OneMinusSrcAlphaFactor,
  })

  return {
    material,
    isAdditive: isAdditive || isShieldOrNoiseLight,
    setTime(time: number) {
      uniforms.uTime.value = time
    },
  }
}
