import * as THREE from 'three'

// Use the shaded frame's depth so the outline follows cutouts and instanced meshes
// without drawing the scene geometry a second time.
export function toonOutline(renderer: THREE.WebGLRenderer, camera: THREE.PerspectiveCamera) {
  const target = new THREE.WebGLRenderTarget(1, 1, {
    depthTexture: new THREE.DepthTexture(1, 1),
    colorSpace: THREE.SRGBColorSpace,
    samples: 4,
  })
  const material = new THREE.ShaderMaterial({
    depthTest: false,
    depthWrite: false,
    uniforms: {
      frame: { value: target.texture },
      depth: { value: target.depthTexture },
      nearOverFar: { value: 0 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);
      }
    `,
    fragmentShader: `
      varying vec2 vUv;
      uniform sampler2D frame, depth;
      uniform float nearOverFar;
      void main() {
        float z = texture2D(depth, vUv).r;
        // Opposing samples cancel slopes. Ink only the nearer side of a depth jump.
        float dx = textureOffset(depth, vUv, ivec2(1, 0)).r + textureOffset(depth, vUv, ivec2(-1, 0)).r;
        float dy = textureOffset(depth, vUv, ivec2(0, 1)).r + textureOffset(depth, vUv, ivec2(0, -1)).r;
        float jump = (max(dx, dy) - 2.0 * z) / (1.0 - z + nearOverFar);
        float edge = smoothstep(0.012, 0.055, jump);
        vec3 color = texture2D(frame, vUv).rgb;
        vec3 ink = color * vec3(0.30, 0.32, 0.42) + vec3(0.008, 0.008, 0.018);
        gl_FragColor = vec4(mix(color, ink, edge), 1.0);
        #include <colorspace_fragment>
      }
    `,
  })
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material)
  quad.frustumCulled = false
  return {
    begin() {
      target.setSize(renderer.domElement.width, renderer.domElement.height)
      renderer.setRenderTarget(target)
    },
    finish() {
      material.uniforms.nearOverFar.value = camera.near / camera.far
      renderer.setRenderTarget(null)
      renderer.render(quad, camera)
    },
    dispose() {
      target.dispose()
      quad.geometry.dispose()
      material.dispose()
    },
  }
}
