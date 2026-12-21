import * as THREE from 'three'
import type { RockMaterialSpec } from '../types'

const textureLoader = new THREE.TextureLoader()
const textureCache = new Map<string, THREE.Texture>()
let whiteFallback: THREE.DataTexture | null = null

function getWhiteFallback(): THREE.DataTexture {
  if (!whiteFallback) {
    whiteFallback = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1, THREE.RGBAFormat)
    whiteFallback.colorSpace = THREE.SRGBColorSpace
    whiteFallback.userData.sharedFillTexture = true
    whiteFallback.needsUpdate = true
  }
  return whiteFallback
}

function getRockTexture(url?: string): THREE.Texture {
  if (!url) return getWhiteFallback()
  let tex = textureCache.get(url)
  if (!tex) {
    tex = textureLoader.load(url)
    tex.wrapS = THREE.RepeatWrapping
    tex.wrapT = THREE.RepeatWrapping
    tex.flipY = false
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = 4
    tex.userData.sharedFillTexture = true
    textureCache.set(url, tex)
  }
  return tex
}

function toVec3(rgb?: [number, number, number]): THREE.Vector3 {
  return rgb ? new THREE.Vector3(rgb[0], rgb[1], rgb[2]) : new THREE.Vector3(1, 1, 1)
}

function toVec4(st?: [number, number, number, number], defScale = 1): THREE.Vector4 {
  return st ? new THREE.Vector4(st[0], st[1], st[2], st[3]) : new THREE.Vector4(defScale, defScale, 0, 0)
}

export function patchRockShader(shader: THREE.WebGLProgramParametersWithUniforms, spec: RockMaterialSpec) {
  shader.uniforms.uStoneTint = { value: toVec3(spec.stoneTint) }
  shader.uniforms.uHasMed = { value: spec.medTex ? 1.0 : 0.0 }
  shader.uniforms.uMedMap = { value: getRockTexture(spec.medTex) }
  shader.uniforms.uMedST = { value: toVec4(spec.medST, 1.0) }
  shader.uniforms.uMedTint = { value: toVec3(spec.medTint) }
  shader.uniforms.uMedDarken = { value: spec.medDarken ?? 1.0 }
  shader.uniforms.uHasGrass = { value: spec.grassTex ? 1.0 : 0.0 }
  shader.uniforms.uGrassMap = { value: getRockTexture(spec.grassTex) }
  shader.uniforms.uGrassST = { value: toVec4(spec.grassST, 10.0) }
  shader.uniforms.uHasGrassTint = { value: spec.grassTint ? 1.0 : 0.0 }
  shader.uniforms.uGrassTint = { value: toVec3(spec.grassTint) }

  shader.vertexShader = shader.vertexShader
    .replace(
      '#include <common>',
      `#include <common>
      varying vec2 vRockUv;
      varying vec3 vRockWorldNormal;`,
    )
    .replace(
      '#include <beginnormal_vertex>',
      `#include <beginnormal_vertex>
      vRockWorldNormal = normalize(mat3(modelMatrix) * objectNormal);`,
    )
    .replace(
      '#include <uv_vertex>',
      `#include <uv_vertex>
      #ifdef USE_UV
        vRockUv = uv;
      #else
        vRockUv = vec2(0.0);
      #endif`,
    )

  shader.fragmentShader = shader.fragmentShader
    .replace(
      '#include <common>',
      `#include <common>
      uniform vec3 uStoneTint;
      uniform float uHasMed;
      uniform sampler2D uMedMap;
      uniform vec4 uMedST;
      uniform vec3 uMedTint;
      uniform float uMedDarken;
      uniform float uHasGrass;
      uniform sampler2D uGrassMap;
      uniform vec4 uGrassST;
      uniform float uHasGrassTint;
      uniform vec3 uGrassTint;
      varying vec2 vRockUv;
      varying vec3 vRockWorldNormal;`,
    )
    .replace(
      '#include <map_fragment>',
      `#include <map_fragment>
      {
        vec3 baseSample = diffuseColor.rgb;
        vec3 rockBase = baseSample * uStoneTint;
        if (uHasMed > 0.5) {
          vec2 medUv = vRockUv * uMedST.xy + uMedST.zw;
          vec3 medCol = texture2D(uMedMap, medUv).rgb * uMedTint;
          float detailGain = mix(2.6, 2.25, clamp(uMedDarken, 0.0, 1.0));
          rockBase = rockBase * (medCol * detailGain);
        }
        if (uHasGrass > 0.5) {
          vec2 grassUv = vRockUv * uGrassST.xy + uGrassST.zw;
          vec3 grassCol = texture2D(uGrassMap, grassUv).rgb;
          if (uHasGrassTint > 0.5) {
            grassCol = grassCol * pow(uGrassTint, vec3(1.5)) * 1.85;
          }
          float baseLuma = clamp(dot(baseSample, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0);
          grassCol *= mix(0.86, 1.12, baseLuma);
          float upDot = normalize(vRockWorldNormal).y;
          float edgeNoise = (baseLuma - 0.5) * 0.14;
          float grassMask = smoothstep(0.54, 0.74, upDot + edgeNoise);
          rockBase = mix(rockBase, grassCol, grassMask);
        }
        diffuseColor.rgb = rockBase;
      }`,
    )
}

export function applyRockMaterial(material: THREE.MeshStandardMaterial, spec: RockMaterialSpec) {
  material.userData.rockMaterial = spec
  material.customProgramCacheKey = () => 'rock-multilayer-v1'
  material.onBeforeCompile = (shader) => {
    patchRockShader(shader, spec)
  }
  material.needsUpdate = true
}
