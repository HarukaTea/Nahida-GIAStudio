import * as THREE from 'three'
import { SKY_GLSL, type GenshinLook, type SkyUniforms } from './genshinSky'

export interface GenshinPostOptions {
  outline: boolean
  bloom: boolean
}

const FULLSCREEN_VERTEX = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`

function pass(fragmentShader: string, uniforms: Record<string, THREE.IUniform>, extra: Partial<THREE.ShaderMaterialParameters> = {}) {
  return new THREE.ShaderMaterial({
    uniforms,
    vertexShader: FULLSCREEN_VERTEX,
    fragmentShader,
    depthTest: false,
    depthWrite: false,
    ...extra,
  })
}

function target(type: THREE.TextureDataType = THREE.HalfFloatType) {
  return new THREE.WebGLRenderTarget(1, 1, {
    type,
    colorSpace: THREE.LinearSRGBColorSpace,
    depthBuffer: false,
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
  })
}

const BLOOM_LEVELS = 6

// HDR frame -> outline -> sky-matched aerial haze -> bloom + light shafts -> filmic grade.
// The colour target keeps linear HDR so the sun, sky and lamps can bloom like the game.
export function genshinPost(renderer: THREE.WebGLRenderer, camera: THREE.PerspectiveCamera, sky: SkyUniforms) {
  const frame = new THREE.WebGLRenderTarget(1, 1, {
    type: THREE.HalfFloatType,
    colorSpace: THREE.LinearSRGBColorSpace,
    depthTexture: new THREE.DepthTexture(1, 1),
    samples: 4,
  })
  const levels = Array.from({ length: BLOOM_LEVELS }, () => target())
  const rays = target()
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2))
  quad.frustumCulled = false
  const texel = (v = new THREE.Vector2()) => ({ value: v })

  const prefilter = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tInput;
      uniform vec2 uTexel;
      uniform float uThreshold;
      vec3 tap(vec2 o) { return texture2D(tInput, vUv + o * uTexel).rgb; }
      float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
      void main() {
        // 13-tap box filter with Karis-style weighting to tame fireflies.
        vec3 a = tap(vec2(-1.0, -1.0)), b = tap(vec2(1.0, -1.0)), c = tap(vec2(-1.0, 1.0)), d = tap(vec2(1.0, 1.0));
        vec3 e = tap(vec2(0.0)), f = tap(vec2(-2.0, 0.0)), g = tap(vec2(2.0, 0.0)), h = tap(vec2(0.0, -2.0)), i = tap(vec2(0.0, 2.0));
        vec3 col = (a + b + c + d) * 0.125 + e * 0.25 + (f + g + h + i) * 0.0625;
        col = min(col, vec3(64.0));
        float l = luma(col);
        float knee = uThreshold * 0.6;
        float soft = clamp(l - uThreshold + knee, 0.0, 2.0 * knee);
        soft = soft * soft / (4.0 * knee + 1e-4);
        float w = max(soft, l - uThreshold) / max(l, 1e-4);
        gl_FragColor = vec4(col * w / (1.0 + l * 0.08), 1.0);
      }
    `,
    { tInput: { value: null }, uTexel: texel(), uThreshold: { value: 0.9 } },
  )
  const down = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tInput;
      uniform vec2 uTexel;
      vec3 tap(vec2 o) { return texture2D(tInput, vUv + o * uTexel).rgb; }
      void main() {
        vec3 col = tap(vec2(0.0)) * 0.25;
        col += (tap(vec2(-1.0, -1.0)) + tap(vec2(1.0, -1.0)) + tap(vec2(-1.0, 1.0)) + tap(vec2(1.0, 1.0))) * 0.125;
        col += (tap(vec2(-2.0, 0.0)) + tap(vec2(2.0, 0.0)) + tap(vec2(0.0, -2.0)) + tap(vec2(0.0, 2.0))) * 0.0625;
        gl_FragColor = vec4(col, 1.0);
      }
    `,
    { tInput: { value: null }, uTexel: texel() },
  )
  const up = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tInput;
      uniform vec2 uTexel;
      uniform float uWeight;
      vec3 tap(vec2 o) { return texture2D(tInput, vUv + o * uTexel).rgb; }
      void main() {
        vec3 col = tap(vec2(0.0)) * 4.0;
        col += (tap(vec2(-1.0, 0.0)) + tap(vec2(1.0, 0.0)) + tap(vec2(0.0, -1.0)) + tap(vec2(0.0, 1.0))) * 2.0;
        col += tap(vec2(-1.0, -1.0)) + tap(vec2(1.0, -1.0)) + tap(vec2(-1.0, 1.0)) + tap(vec2(1.0, 1.0));
        gl_FragColor = vec4(col / 16.0 * uWeight, 1.0);
      }
    `,
    { tInput: { value: null }, uTexel: texel(), uWeight: { value: 1 } },
    { blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendEquation: THREE.AddEquation },
  )
  const shafts = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tFrame;
      uniform sampler2D tDepth;
      uniform vec2 uSun;
      uniform float uAspect;
      void main() {
        vec2 delta = (uSun - vUv) / 40.0;
        vec2 uv = vUv;
        float decay = 1.0, sum = 0.0;
        for (int i = 0; i < 40; i++) {
          float sky = step(0.99999, textureLod(tDepth, uv, 0.0).r);
          vec3 c = textureLod(tFrame, uv, 0.0).rgb;
          vec2 d = (uv - uSun) * vec2(uAspect, 1.0);
          float near = exp(-dot(d, d) * 9.0);
          sum += sky * max(dot(c, vec3(0.3333)) - 0.7, 0.0) * near * decay;
          decay *= 0.955;
          uv += delta;
        }
        gl_FragColor = vec4(vec3(sum / 40.0), 1.0);
      }
    `,
    { tFrame: { value: frame.texture }, tDepth: { value: frame.depthTexture }, uSun: { value: new THREE.Vector2() }, uAspect: { value: 1 } },
  )
  // Half-resolution SSAO from depth only; normals are rebuilt from neighbouring depths.
  const aoRaw = target(THREE.UnsignedByteType),
    aoBlur = target(THREE.UnsignedByteType)
  const viewPosGlsl = /* glsl */ `
    uniform sampler2D tDepth;
    uniform mat4 uProjInv;
    vec3 viewPos(vec2 uv) {
      vec4 p = uProjInv * vec4(uv * 2.0 - 1.0, textureLod(tDepth, uv, 0.0).r * 2.0 - 1.0, 1.0);
      return p.xyz / p.w;
    }
  `
  const ao = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform mat4 uProj;
      uniform vec2 uTexel;
      uniform float uRadius;
      ${viewPosGlsl}
      float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
      void main() {
        float z = texture2D(tDepth, vUv).r;
        if (z >= 0.99999) { gl_FragColor = vec4(1.0); return; }
        vec3 P = viewPos(vUv);
        vec3 r = viewPos(vUv + vec2(uTexel.x, 0.0)) - P, l = P - viewPos(vUv - vec2(uTexel.x, 0.0));
        vec3 u = viewPos(vUv + vec2(0.0, uTexel.y)) - P, d = P - viewPos(vUv - vec2(0.0, uTexel.y));
        vec3 N = normalize(cross(abs(r.z) < abs(l.z) ? r : l, abs(u.z) < abs(d.z) ? u : d));
        float radius = uRadius * (1.0 + 0.012 * -P.z);
        float phi = ign(gl_FragCoord.xy) * 6.2831853;
        vec3 T = normalize(abs(N.z) < 0.9 ? cross(N, vec3(0.0, 0.0, 1.0)) : cross(N, vec3(1.0, 0.0, 0.0)));
        vec3 B = cross(N, T);
        float occ = 0.0;
        for (int i = 0; i < 12; i++) {
          float fi = float(i);
          float t = (fi + 0.5) / 12.0;
          float a = phi + fi * 2.39996;
          float rr = sqrt(t);
          vec3 h = T * cos(a) * rr + B * sin(a) * rr + N * sqrt(max(0.0, 1.0 - t));
          vec3 Q = P + h * radius * mix(0.25, 1.0, t);
          vec4 clip = uProj * vec4(Q, 1.0);
          vec2 uv = clip.xy / clip.w * 0.5 + 0.5;
          float sceneZ = viewPos(uv).z;
          float range = smoothstep(0.0, 1.0, radius / max(abs(P.z - sceneZ), 1e-3));
          occ += step(Q.z + 0.02 * radius, sceneZ) * range;
        }
        gl_FragColor = vec4(vec3(1.0 - occ / 12.0), 1.0);
      }
    `,
    { tDepth: { value: frame.depthTexture }, uProjInv: { value: new THREE.Matrix4() }, uProj: { value: new THREE.Matrix4() }, uTexel: texel(), uRadius: { value: 0.9 } },
  )
  const aoFilter = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tAO;
      uniform vec2 uTexel;
      ${viewPosGlsl}
      void main() {
        float z0 = viewPos(vUv).z, sum = 0.0, wsum = 0.0;
        for (int x = -2; x <= 2; x++)
          for (int y = -2; y <= 2; y++) {
            vec2 uv = vUv + vec2(float(x), float(y)) * uTexel;
            float w = 1.0 / (1.0 + abs(viewPos(uv).z - z0) * 4.0 / (0.3 - z0 * 0.02));
            sum += textureLod(tAO, uv, 0.0).r * w;
            wsum += w;
          }
        gl_FragColor = vec4(vec3(sum / wsum), 1.0);
      }
    `,
    { tAO: { value: aoRaw.texture }, tDepth: { value: frame.depthTexture }, uProjInv: { value: new THREE.Matrix4() }, uTexel: texel() },
  )
  const compositeUniforms = {
    ...sky,
    tFrame: { value: frame.texture },
    tDepth: { value: frame.depthTexture },
    tBloom: { value: levels[0].texture },
    tRays: { value: rays.texture },
    tAO: { value: aoBlur.texture },
    uAO: { value: 0.6 },
    uTexel: texel(),
    uProjInv: { value: new THREE.Matrix4() },
    uCamWorld: { value: new THREE.Matrix4() },
    uCamPos: { value: new THREE.Vector3() },
    uNearOverFar: { value: 0 },
    uOutline: { value: 0 },
    uBloom: { value: 0.2 },
    uRays: { value: 0 },
    uHaze: { value: 0.001 },
    uHeightFog: { value: 0.003 },
    uFogFalloff: { value: 0.03 },
    uFogBase: { value: 0 },
    uExposure: { value: 1 },
    uSaturation: { value: 1.1 },
    uContrast: { value: 1.04 },
    uShadowTint: { value: new THREE.Color('#ffffff') },
    uHighlightTint: { value: new THREE.Color('#ffffff') },
  }
  const composite = pass(
    /* glsl */ `
      varying vec2 vUv;
      uniform sampler2D tFrame;
      uniform sampler2D tDepth;
      uniform sampler2D tBloom;
      uniform sampler2D tRays;
      uniform sampler2D tAO;
      uniform float uAO;
      uniform vec2 uTexel;
      uniform mat4 uProjInv;
      uniform mat4 uCamWorld;
      uniform vec3 uCamPos;
      uniform float uNearOverFar;
      uniform float uOutline;
      uniform float uBloom;
      uniform float uRays;
      uniform float uHaze;
      uniform float uHeightFog;
      uniform float uFogFalloff;
      uniform float uFogBase;
      uniform float uExposure;
      uniform float uSaturation;
      uniform float uContrast;
      uniform vec3 uShadowTint;
      uniform vec3 uHighlightTint;
      ${SKY_GLSL}

      // Uchimura's GT curve keeps a long linear toe, so saturated anime colours stay clean.
      vec3 gtTonemap(vec3 x) {
        const float P = 1.0, a = 1.0, m = 0.24, l = 0.42, c = 1.25, b = 0.0;
        float l0 = ((P - m) * l) / a;
        float S0 = m + l0;
        float S1 = m + a * l0;
        float C2 = (a * P) / (P - S1);
        float CP = -C2 / P;
        vec3 w0 = 1.0 - smoothstep(0.0, m, x);
        vec3 w2 = step(m + l0, x);
        vec3 w1 = 1.0 - w0 - w2;
        vec3 T = m * pow(x / m, vec3(c)) + b;
        vec3 S = P - (P - S1) * exp(CP * (x - S0));
        vec3 L = m + a * (x - m);
        return T * w0 + L * w1 + S * w2;
      }
      float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
      float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }

      void main() {
        vec3 col = texture2D(tFrame, vUv).rgb;
        float z = texture2D(tDepth, vUv).r;
        col *= mix(1.0, texture2D(tAO, vUv).r, uAO);

        if (uOutline > 0.5) {
          // Opposing samples cancel slopes; ink only the nearer side of a depth jump.
          float dx = texture2D(tDepth, vUv + vec2(uTexel.x, 0.0)).r + texture2D(tDepth, vUv - vec2(uTexel.x, 0.0)).r;
          float dy = texture2D(tDepth, vUv + vec2(0.0, uTexel.y)).r + texture2D(tDepth, vUv - vec2(0.0, uTexel.y)).r;
          float jump = (max(dx, dy) - 2.0 * z) / (1.0 - z + uNearOverFar);
          float edge = smoothstep(0.012, 0.055, jump);
          vec3 ink = col * vec3(0.36, 0.36, 0.5) + vec3(0.004, 0.004, 0.012);
          col = mix(col, ink, edge * 0.85);
        }

        if (z < 0.99999) {
          vec4 view = uProjInv * vec4(vUv * 2.0 - 1.0, z * 2.0 - 1.0, 1.0);
          view /= view.w;
          vec3 ray = mat3(uCamWorld) * view.xyz;
          float dist = length(ray);
          vec3 dir = ray / max(dist, 1e-4);
          // Exponential height fog integrated along the view ray plus a thin uniform haze.
          float h0 = uCamPos.y - uFogBase;
          float dy = ray.y * uFogFalloff;
          float integral = abs(dy) > 1e-4 ? (1.0 - exp(-dy)) / dy : 1.0;
          float heightFog = uHeightFog * exp(-uFogFalloff * h0) * dist * integral;
          float fog = 1.0 - exp(-(uHaze * dist + heightFog));
          vec3 hazeDir = normalize(vec3(dir.x, clamp(dir.y, -0.02, 0.18), dir.z));
          vec3 fogCol = gsSkyGradient(hazeDir);
          col = mix(col, fogCol, clamp(fog, 0.0, 0.96));
        }

        col += texture2D(tBloom, vUv).rgb * uBloom;
        col += texture2D(tRays, vUv).rgb * uSunGlow * uRays;

        col *= uExposure;
        // Split tone: cool lift in the shade, warm highlights, before the curve.
        float l = luma(col);
        col *= mix(uShadowTint, uHighlightTint, smoothstep(0.05, 0.8, l));
        col = gtTonemap(max(col, 0.0));
        l = luma(col);
        col = mix(vec3(l), col, uSaturation);
        col = clamp((col - 0.5) * uContrast + 0.5, 0.0, 1.0);
        vec2 v = vUv - 0.5;
        col *= 1.0 - dot(v, v) * 0.32;
        col += (ign(gl_FragCoord.xy) - 0.5) / 255.0;
        gl_FragColor = vec4(col, 1.0);
        #include <colorspace_fragment>
      }
    `,
    compositeUniforms,
  )

  const options: GenshinPostOptions = { outline: false, bloom: true }
  const strength = { bloom: 0.2, rays: 0, ao: 0.6 }
  const sunScreen = new THREE.Vector3()
  function run(material: THREE.ShaderMaterial, output: THREE.WebGLRenderTarget | null) {
    quad.material = material
    renderer.setRenderTarget(output)
    renderer.render(quad, camera)
  }
  function resize() {
    const w = renderer.domElement.width,
      h = renderer.domElement.height
    if (frame.width === w && frame.height === h) return
    frame.setSize(w, h)
    let lw = w,
      lh = h
    for (const level of levels) {
      lw = Math.max(1, Math.ceil(lw / 2))
      lh = Math.max(1, Math.ceil(lh / 2))
      level.setSize(lw, lh)
    }
    rays.setSize(Math.max(1, Math.ceil(w / 4)), Math.max(1, Math.ceil(h / 4)))
    aoRaw.setSize(Math.max(1, Math.ceil(w / 2)), Math.max(1, Math.ceil(h / 2)))
    aoBlur.setSize(aoRaw.width, aoRaw.height)
    ao.uniforms.uTexel.value.set(1 / w, 1 / h)
    aoFilter.uniforms.uTexel.value.set(1 / aoRaw.width, 1 / aoRaw.height)
    compositeUniforms.uTexel.value.set(1 / w, 1 / h)
  }
  return {
    options,
    begin() {
      resize()
      renderer.setRenderTarget(frame)
    },
    finish() {
      const autoClear = renderer.autoClear
      const toneMapping = renderer.toneMapping
      renderer.toneMapping = THREE.NoToneMapping
      try {
        if (options.bloom) {
          prefilter.uniforms.tInput.value = frame.texture
          prefilter.uniforms.uTexel.value.set(1 / frame.width, 1 / frame.height)
          run(prefilter, levels[0])
          for (let i = 1; i < levels.length; i++) {
            down.uniforms.tInput.value = levels[i - 1].texture
            down.uniforms.uTexel.value.set(1 / levels[i - 1].width, 1 / levels[i - 1].height)
            run(down, levels[i])
          }
          renderer.autoClear = false
          for (let i = levels.length - 2; i >= 0; i--) {
            up.uniforms.tInput.value = levels[i + 1].texture
            up.uniforms.uTexel.value.set(1 / levels[i + 1].width, 1 / levels[i + 1].height)
            up.uniforms.uWeight.value = 0.85
            run(up, levels[i])
          }
          renderer.autoClear = autoClear
        }
        // Light shafts only while the sun is in front of the lens.
        sunScreen.copy(sky.uSunDir.value).multiplyScalar(1000).add(camera.position).project(camera)
        const facing = camera.getWorldDirection(new THREE.Vector3()).dot(sky.uSunDir.value)
        const shaftsOn = options.bloom && strength.rays > 0 && facing > 0.05 && Math.abs(sunScreen.x) < 1.6 && Math.abs(sunScreen.y) < 1.6
        if (shaftsOn) {
          shafts.uniforms.uSun.value.set(sunScreen.x * 0.5 + 0.5, sunScreen.y * 0.5 + 0.5)
          shafts.uniforms.uAspect.value = camera.aspect
          run(shafts, rays)
        }
        camera.updateMatrixWorld()
        if (strength.ao > 0) {
          ao.uniforms.uProjInv.value.copy(camera.projectionMatrixInverse)
          ao.uniforms.uProj.value.copy(camera.projectionMatrix)
          aoFilter.uniforms.uProjInv.value.copy(camera.projectionMatrixInverse)
          run(ao, aoRaw)
          run(aoFilter, aoBlur)
        }
        compositeUniforms.uAO.value = strength.ao
        compositeUniforms.uProjInv.value.copy(camera.projectionMatrixInverse)
        compositeUniforms.uCamWorld.value.copy(camera.matrixWorld)
        compositeUniforms.uCamPos.value.copy(camera.position)
        compositeUniforms.uNearOverFar.value = camera.near / camera.far
        compositeUniforms.uOutline.value = options.outline ? 1 : 0
        compositeUniforms.uBloom.value = options.bloom ? strength.bloom : 0
        compositeUniforms.uRays.value = shaftsOn ? strength.rays : 0
        run(composite, null)
      } finally {
        renderer.autoClear = autoClear
        renderer.toneMapping = toneMapping
      }
    },
    setLook(look: GenshinLook, fogBase: number) {
      strength.bloom = look.bloom
      strength.rays = look.rays
      strength.ao = look.ao
      compositeUniforms.uHaze.value = look.haze
      compositeUniforms.uHeightFog.value = look.heightFog
      compositeUniforms.uFogFalloff.value = look.fogFalloff
      compositeUniforms.uFogBase.value = fogBase
      compositeUniforms.uExposure.value = look.exposure
      compositeUniforms.uSaturation.value = look.saturation
      compositeUniforms.uContrast.value = look.contrast
      compositeUniforms.uShadowTint.value.set(look.shadowTint)
      compositeUniforms.uHighlightTint.value.set(look.highlightTint)
    },
    dispose() {
      frame.depthTexture?.dispose()
      frame.dispose()
      levels.forEach((l) => l.dispose())
      rays.dispose()
      aoRaw.dispose()
      aoBlur.dispose()
      quad.geometry.dispose()
      for (const m of [prefilter, down, up, shafts, ao, aoFilter, composite]) m.dispose()
    },
  }
}
export type GenshinPost = ReturnType<typeof genshinPost>
