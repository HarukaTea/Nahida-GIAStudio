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
  varying vec4 vColor;
  varying vec3 vWorldNormal;
  varying vec3 vViewDir;

  void main() {
    vRawUv = uv;
    vUv = uv * aUvRect.xy + aUvRect.zw;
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
  varying vec4 vColor;
  varying vec3 vWorldNormal;
  varying vec3 vViewDir;

  void main() {
    vRawUv = uv;
    vUv = uv;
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
  uniform float uIsShieldOrNoiseLight;

  uniform vec4 uBaseST;
  uniform vec2 uBaseSpeed;
  uniform float uBaseSwapUV;
  uniform vec2 uBaseFlip;
  uniform vec2 uBaseClamp;
  uniform float uBaseColorCh;
  uniform float uBaseAlphaCh;
  uniform float uBaseColorInv;
  uniform float uBaseAlphaInv;
  uniform float uBaseAlphaBright;
  uniform float uUseLerpColor;

  uniform vec4 uMaskST;
  uniform vec2 uMaskSpeed;
  uniform float uMaskCh;
  uniform float uMaskBright;
  uniform vec4 uSecondMaskST;
  uniform vec2 uSecondMaskSpeed;

  uniform vec4 uNoiseST;
  uniform vec2 uNoiseSpeed;
  uniform float uNoiseIntensity;
  uniform float uNoiseOffset;
  uniform float uNoiseOnMask;

  uniform vec4 uDissolveST;
  uniform vec2 uDissolveSpeed;
  uniform float uDissolveVal;
  uniform float uDissolveEdgeFade;
  uniform float uDissolveEdgeWidth;
  uniform vec3 uDissolveEdgeColor;

  uniform vec4 uMainColor;
  uniform vec4 uLerpDark;
  uniform vec4 uLerpLight;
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

  // Unity Linear-color-space projects already serialize ParticleSystem & Material colors in linear space.
  vec3 toLin(vec3 c) {
    return max(c, vec3(0.0));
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

  float pickChannel(vec4 tex, float ch) {
    int c = int(floor(ch + 0.5));
    if (c == 1) return tex.r;
    if (c == 2) return tex.g;
    if (c == 3) return tex.b;
    if (c == 4) return 1.0;
    return tex.a;
  }

  void main() {
    vec2 distort = vec2(0.0);
    if (uHasNoise > 0.5 && abs(uNoiseIntensity) > 1e-4) {
      vec2 nuv = vUv * uNoiseST.xy + uNoiseST.zw + uNoiseSpeed * uTime;
      vec4 ns = texture2D(uNoiseTex, nuv);
      distort = (ns.rg + vec2(uNoiseOffset)) * uNoiseIntensity;
    }

    vec2 buv = xformUv(vUv, uBaseST, uBaseSpeed, uBaseSwapUV, uBaseFlip, uBaseClamp) + distort;
    vec4 baseSample = uHasBase > 0.5 ? texture2D(uBaseTex, buv) : vec4(1.0);

    vec3 rgb;
    float baseCh = floor(uBaseColorCh + 0.5);
    if (uHasBase < 0.5) {
      rgb = vec3(1.0);
    } else if (baseCh < 0.5) {
      rgb = baseSample.rgb;
    } else if (baseCh > 3.5) {
      // Genshin ColorChannelSwitch == 4 means solid white (tinted by particle vertex color)
      rgb = vec3(1.0);
    } else {
      float lum = pickChannel(baseSample, baseCh);
      if (uBaseColorInv > 0.5) lum = 1.0 - lum;
      rgb = uUseLerpColor > 0.5 ? mix(toLin(uLerpDark.rgb), toLin(uLerpLight.rgb), lum) : vec3(lum);
    }

    float a;
    if (uHasBase < 0.5) {
      a = 1.0;
    } else if (uBaseAlphaCh > 0.5) {
      a = pickChannel(baseSample, uBaseAlphaCh);
    } else {
      a = baseSample.a;
      if (a > 0.995) {
        a = max(max(baseSample.r, baseSample.g), baseSample.b);
      }
    }
    if (uBaseAlphaInv > 0.5) a = 1.0 - a;
    a *= clamp(uBaseAlphaBright, 0.0, 4.0);

    if (uHasMask > 0.5) {
      vec2 muv = vUv * uMaskST.xy + uMaskST.zw + uMaskSpeed * uTime + distort * uNoiseOnMask;
      vec4 ms = texture2D(uMaskTex, muv);
      float mv;
      if (uMaskCh > 0.5) {
        mv = pickChannel(ms, uMaskCh);
      } else {
        mv = ms.a < 0.995 ? ms.a : ms.r;
      }
      a *= clamp(mv * uMaskBright, 0.0, 2.0);
      if (uIsShieldOrNoiseLight > 0.5 && uUseLerpColor > 0.5) {
        rgb = mix(toLin(uLerpDark.rgb), toLin(uLerpLight.rgb), clamp(mv, 0.0, 1.0));
      }
    }

    if (uHasSecondMask > 0.5) {
      vec2 m2uv = vUv * uSecondMaskST.xy + uSecondMaskST.zw + uSecondMaskSpeed * uTime;
      vec4 m2s = texture2D(uSecondMaskTex, m2uv);
      a *= m2s.a < 0.995 ? m2s.a : m2s.r;
    }

    if (uHasDissolve > 0.5) {
      vec2 duv = vUv * uDissolveST.xy + uDissolveST.zw + uDissolveSpeed * uTime + distort * 0.5;
      float dv = texture2D(uDissolveTex, duv).r;
      float thresh = clamp(uDissolveVal, 0.0, 1.0);
      float fade = max(uDissolveEdgeFade, 0.02);
      float maskD = smoothstep(thresh - fade, thresh + fade, dv);
      a *= maskD;
      float edge = smoothstep(thresh - fade, thresh + uDissolveEdgeWidth, dv) * (1.0 - smoothstep(thresh + uDissolveEdgeWidth, thresh + uDissolveEdgeWidth + fade, dv));
      rgb = mix(rgb, toLin(uDissolveEdgeColor), clamp(edge * 1.4, 0.0, 1.0));
    }

    // View-angle Fresnel & Genshin Shield / NoiseLight spherical edge fade
    float ndv = clamp(abs(dot(normalize(vWorldNormal), normalize(vViewDir))), 0.0, 1.0);
    if (uEdgeFade > 0.01) {
      // Softly fade sphere/orb silhouette edges so Eff_Model_Ball meshes look like volumetric light aura
      float ef = smoothstep(0.0, clamp(uEdgeFadeThresh, 0.15, 1.0), ndv);
      a *= pow(ef, clamp(uEdgeFade, 0.3, 4.0));
    }
    if (uFresnelEnable > 0.5 || uFresnelAlphaToggle > 0.5) {
      float fres = pow(clamp(1.0 - ndv, 0.0, 1.0), clamp(uFresnelPower, 0.5, 6.0));
      if (uFresnelEnable > 0.5) {
        rgb = mix(rgb, toLin(uFresnelColor) * 1.4, fres * 0.8);
      }
      if (uFresnelAlphaToggle > 0.5) {
        float fa = uFresnelAlphaInvert > 0.5 ? (1.0 - fres * 0.85) : mix(0.18, 1.0, fres);
        a *= clamp(fa, 0.0, 1.0);
      }
    }

    rgb *= toLin(uMainColor.rgb);
    if (uUseVertRGB > 0.5) rgb *= toLin(vColor.rgb);

    // Genshin HDR brightness curve so high _ColorBrightness triggers rich bloom
    float gain = uColorBrightness <= 1.5
      ? max(0.0, uColorBrightness)
      : 1.5 + log2(1.0 + (uColorBrightness - 1.5) * 0.7) * 1.15;
    rgb *= gain;

    a *= uMainColor.a * uAlpha * clamp(uAlphaBrightness, 0.0, 4.0);
    if (uUseVertA > 0.5) a *= vColor.a;
    a = clamp(a, 0.0, 1.0);

    if (uAlphaClip > 0.5 && a < uCutOff) discard;
    if (a < 0.004) discard;

    gl_FragColor = vec4(rgb, a);
  }
`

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

  const baseSlot = slot('_BaseTex', '_MainTex', '_SmokeShapeTex', '_ShapeTex', '_DiffuseTex')
  const isSmokeShader = Boolean(t['_SmokeShapeTex'] && !t['_BaseTex'] && !t['_MainTex'])
  // Genshin Shield / NoiseLight shaders have NO _BaseTex and ALWAYS use _MaskTex + Fresnel / AlphaEdageFade
  const isShieldOrNoiseLight = Boolean(
    !baseSlot && (t['_MaskTex'] || f['_FresnelPower'] !== undefined || f['_AlphaEdageFade'] !== undefined),
  )

  const maskEnabled = isShieldOrNoiseLight
    ? Boolean(t['_MaskTex'])
    : num('_MaskTexToggle', t['_MaskTex'] ? 1 : 0) > 0.5
  const maskSlot = maskEnabled ? slot('_MaskTex') : undefined
  const secondMaskSlot = num('_SecondMaskTexToggle', t['_SecondMaskTex'] ? 1 : 0) > 0.5 ? slot('_SecondMaskTex') : undefined
  const noiseEnabled = num('_NoiseTexToggle', (isSmokeShader || isShieldOrNoiseLight) && (t['_NoiseTex'] || t['_DistortMask']) ? 1 : 0) > 0.5
  const noiseSlot = noiseEnabled ? slot('_NoiseTex', '_DistortMask', '_DistortionTex') : undefined
  const dissolveSlot = num('_DissolveTexToggle', 0) > 0.5 ? slot('_DissolveTex') : undefined

  const srcCode = Math.round(num('_SrcBlendMode', num('_SrcBlend', 5)))
  const dstCode = Math.round(num('_DstBlendMode', num('_DstBlend', 10)))
  const isAdditive = dstCode === 1

  const mainCol = col('_MainColor', col('_BaseColor', col('_TintColor', col('_Color', [1, 1, 1, 1]))))
  const darkCol = col('_BaseTexLerpColorDark', col('_DarkColor', col('_InnerColor', col('_LerpAColor', [0, 0, 0, 1]))))
  const lightCol = col('_BaseTexLerpColorLight', col('_LightColor', col('_Outer_Color', col('_LerpBColor', [1, 1, 1, 1]))))
  const hasLerpColors = Boolean(
    (c['_BaseTexLerpColorDark'] && c['_BaseTexLerpColorLight']) ||
    (isSmokeShader && c['_DarkColor'] && c['_LightColor']) ||
    (isShieldOrNoiseLight && (c['_InnerColor'] || c['_LerpAColor'])),
  )
  const dissolveEdgeCol = col('_DissolveEdgeColor', [1, 0.8, 0.3, 1])
  const fresnelCol = col('_Outer_Color', col('_FresnelColor', col('_RimColor', [1, 1, 1, 1])))

  // Noise intensity: Genshin uses _Noise_Brightness (0.02..0.3) and _Noise_Offset (-0.5..0.5)
  const noiseIntensity = num(
    '_Noise_Brightness',
    num('_MaskTexUVDistortScale', num('_NoiseIntensity', num('_NoiseStrength', 0.08))),
  )
  const noiseOffset = num('_Noise_Offset', -0.5)

  // Mask UV scroll: Shield/NoiseLight shaders sometimes store scroll speed on _BaseTex_Uspeed/Vspeed
  const maskSpeedU = num('_MaskTex_Uspeed', isShieldOrNoiseLight ? num('_BaseTex_Uspeed', 0) : 0)
  const maskSpeedV = num('_MaskTex_Vspeed', isShieldOrNoiseLight ? num('_BaseTex_Vspeed', 0) : 0)
  const maskCh = num('_MaskTexChannelSwitch', num('_MaskChannelNum', 0))

  // Fresnel & Sphere Edge Fade
  const hasShieldFresnel = f['_FresnelPower'] !== undefined
  const fresnelEnable = num('_EnableFresnel', hasShieldFresnel ? 1 : 0)
  const fresnelAlphaToggle = num('_FresnelAlphaToggle', hasShieldFresnel ? 1 : 0)
  // On Shield shaders (_FresnelPower), keep outer rim glowing (invert=0) and don't kill rim with edgeFade!
  const fresnelAlphaInvert = hasShieldFresnel ? 0 : num('_FresnelAlphaInvert', 0)
  const fresnelPower = num('_FresnelPower', 1.5 + num('_FresnelColorRange', 0.25) * 3.0)
  const edgeFade = hasShieldFresnel ? 0 : num('_AlphaEdageFade', isShieldOrNoiseLight ? 1.2 : 0)
  const edgeFadeThresh = num('_AlphaEdageFadeThreshold', 0.6)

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
    uIsShieldOrNoiseLight: { value: isShieldOrNoiseLight ? 1 : 0 },

    uBaseST: { value: new THREE.Vector4(baseSlot?.scale[0] ?? 1, baseSlot?.scale[1] ?? 1, baseSlot?.offset[0] ?? 0, baseSlot?.offset[1] ?? 0) },
    uBaseSpeed: { value: new THREE.Vector2(num('_BaseTex_Uspeed', num('_MainTex_Uspeed', 0)), num('_BaseTex_Vspeed', num('_MainTex_Vspeed', 0))) },
    uBaseSwapUV: { value: num('_BaseTex_SwapUV', 0) },
    uBaseFlip: { value: new THREE.Vector2(num('_BaseTex_FlipU', 0), num('_BaseTex_FlipV', 0)) },
    uBaseClamp: { value: new THREE.Vector2(num('_BaseTex_ClampU', 0), num('_BaseTex_ClampV', 0)) },
    uBaseColorCh: { value: num('_BaseTexColorChannelSwitch', isSmokeShader ? 1 : 0) },
    uBaseAlphaCh: { value: num('_BaseTexAlphaChannelSwitch', isSmokeShader ? 1 : 0) },
    uBaseColorInv: { value: num('_BaseTexColorChannelInvert', 0) },
    uBaseAlphaInv: { value: num('_BaseTexAlphaChannelInvert', 0) },
    uBaseAlphaBright: { value: num('_BaseTexAlphaBrightness', 1.0) },
    uUseLerpColor: { value: hasLerpColors ? 1 : 0 },

    uMaskST: { value: new THREE.Vector4(maskSlot?.scale[0] ?? 1, maskSlot?.scale[1] ?? 1, maskSlot?.offset[0] ?? 0, maskSlot?.offset[1] ?? 0) },
    uMaskSpeed: { value: new THREE.Vector2(maskSpeedU, maskSpeedV) },
    uMaskCh: { value: maskCh },
    uMaskBright: { value: num('_MaskTexBrightness', num('_MaskScale', 1.0)) },
    uSecondMaskST: { value: new THREE.Vector4(secondMaskSlot?.scale[0] ?? 1, secondMaskSlot?.scale[1] ?? 1, secondMaskSlot?.offset[0] ?? 0, secondMaskSlot?.offset[1] ?? 0) },
    uSecondMaskSpeed: { value: new THREE.Vector2(num('_SecondMaskTex_Uspeed', 0), num('_SecondMaskTex_Vspeed', 0)) },

    uNoiseST: { value: new THREE.Vector4(noiseSlot?.scale[0] ?? 1, noiseSlot?.scale[1] ?? 1, noiseSlot?.offset[0] ?? 0, noiseSlot?.offset[1] ?? 0) },
    uNoiseSpeed: { value: new THREE.Vector2(num('_NoiseTex_Uspeed', 0), num('_NoiseTex_Vspeed', 0)) },
    uNoiseIntensity: { value: noiseIntensity },
    uNoiseOffset: { value: noiseOffset },
    uNoiseOnMask: { value: num('_NoiseIntensityOnMask', isShieldOrNoiseLight ? 1.0 : 0.0) },

    uDissolveST: { value: new THREE.Vector4(dissolveSlot?.scale[0] ?? 1, dissolveSlot?.scale[1] ?? 1, dissolveSlot?.offset[0] ?? 0, dissolveSlot?.offset[1] ?? 0) },
    uDissolveSpeed: { value: new THREE.Vector2(num('_DissolveTex_Uspeed', 0), num('_DissolveTex_Vspeed', 0)) },
    uDissolveVal: { value: num('_DissolveVal', 0) },
    uDissolveEdgeFade: { value: num('_DissolveEdgeFade', 0.05) },
    uDissolveEdgeWidth: { value: num('_DissolveEdgeColorWidth', 0.04) },
    uDissolveEdgeColor: { value: new THREE.Color(dissolveEdgeCol[0], dissolveEdgeCol[1], dissolveEdgeCol[2]) },

    uMainColor: { value: new THREE.Vector4(mainCol[0], mainCol[1], mainCol[2], mainCol[3]) },
    uLerpDark: { value: new THREE.Vector4(darkCol[0], darkCol[1], darkCol[2], darkCol[3]) },
    uLerpLight: { value: new THREE.Vector4(lightCol[0], lightCol[1], lightCol[2], lightCol[3]) },
    uColorBrightness: { value: num('_ColorBrightness', num('_EmissionScaler', 1.0)) },
    uAlpha: { value: num('_Alpha', 1.0) },
    uAlphaBrightness: { value: num('_AlphaBrightness', 1.0) },
    uAlphaClip: { value: num('_AlphaClipToggle', 0) },
    uCutOff: { value: num('_CutOff', 0.1) },

    uFresnelEnable: { value: fresnelEnable },
    uFresnelColor: { value: new THREE.Color(fresnelCol[0], fresnelCol[1], fresnelCol[2]) },
    uFresnelPower: { value: fresnelPower },
    uFresnelAlphaToggle: { value: fresnelAlphaToggle },
    uFresnelAlphaInvert: { value: fresnelAlphaInvert },
    uEdgeFade: { value: edgeFade },
    uEdgeFadeThresh: { value: Math.min(1.0, edgeFadeThresh) },

    uUseVertRGB: { value: num('_VertexColorRGBToggle', 1) },
    uUseVertA: { value: num('_VertexColorAToggle', 1) },
    uIsAdditive: { value: isAdditive ? 1 : 0 },
  }

  const cullVal = Math.round(num('_Cull', 0))
  const side = cullVal === 2 ? THREE.FrontSide : cullVal === 1 ? THREE.BackSide : THREE.DoubleSide
  const zWrite = num('_Zwrite', 0) > 0.5

  const defines: Record<string, string> = {}
  if (hasVertexColor) defines.USE_VTX_COLOR = '1'

  // Genshin NoiseLight / Glow meshes often use SrcAlpha + OneMinusSrcAlpha with high brightness;
  // keeping depthWrite off ensures inner core billboards shine cleanly through outer aura spheres.
  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: instanced ? VERT_INSTANCED : VERT_STATIC,
    fragmentShader: FRAG_UBER,
    defines,
    side,
    transparent: true,
    depthWrite: zWrite && !isAdditive && !isShieldOrNoiseLight,
    depthTest: true,
    blending: THREE.CustomBlending,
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
