import * as THREE from 'three'
import type { StudioViewportEngine } from './StudioViewportEngine'
import type { CustomDefinition } from '../types'
export function thumbnailRenderer() {
  let renderer: THREE.WebGLRenderer | undefined,
    disposed = false
  const scene = new THREE.Scene(),
    camera = new THREE.PerspectiveCamera(36, 210 / 166, 0.001, 10000)
  const lamp = new THREE.DirectionalLight('#fff6df', 3)
  lamp.position.set(4, 6, 5)
  scene.add(lamp, new THREE.HemisphereLight('#fffbe9', '#859074', 2.4))
  camera.position.set(2.8, 2.1, 3.1)
  camera.lookAt(0, 0, 0)
  const cache = new Map<string | CustomDefinition, string>()
  let queue = Promise.resolve()
  function thumbnail(
    engine: StudioViewportEngine,
    id: string,
    key: string | CustomDefinition,
    valid: () => boolean,
    done: (src: string) => void,
    error: (e: unknown) => void,
  ) {
    queue = queue
      .then(async () => {
        if (!valid() || disposed) return
        let src = cache.get(key)
        if (!src) {
          renderer ??= new THREE.WebGLRenderer({ alpha: true, antialias: true, preserveDrawingBuffer: true })
          renderer.setSize(210, 166)
          renderer.setPixelRatio(1)
          renderer.outputColorSpace = THREE.SRGBColorSpace
          renderer.toneMapping = THREE.ACESFilmicToneMapping
          renderer.toneMappingExposure = 1.2
          const model = await engine.visual(id),
            wrapper = new THREE.Group()
          try {
            if (!valid() || disposed) return
            wrapper.add(model)
            const box = new THREE.Box3().setFromObject(wrapper)
            if (box.isEmpty()) return
            const size = box.getSize(new THREE.Vector3())
            model.position.sub(box.getCenter(new THREE.Vector3()))
            wrapper.scale.setScalar(2 / Math.max(size.x, size.y, size.z, 0.001))
            scene.add(wrapper)
            renderer.render(scene, camera)
            src = renderer.domElement.toDataURL('image/png')
            cache.set(key, src)
            if (cache.size > 250) cache.delete(cache.keys().next().value!)
          } finally {
            wrapper.removeFromParent()
            engine.releaseVisual(model)
          }
        }
        if (valid()) done(src)
        await new Promise((resolve) => setTimeout(resolve, 15))
      })
      .catch(error)
  }
  return {
    thumbnail,
    clearCache: () => cache.clear(),
    dispose() {
      disposed = true
      renderer?.dispose()
      cache.clear()
    },
  }
}
