import { defineConfig, type Plugin, type ProxyOptions } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createReadStream, existsSync, readFileSync, rmSync } from 'node:fs'
import { resolve, sep, extname } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('./src', import.meta.url))
const web = resolve(root, '../../web')
const styles = ['style.css', 'guide.css', 'mcp.css']

function studioFiles(): Plugin {
  return {
    name: 'studio-static-files',
    enforce: 'pre',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const path = (req.url || '/').split('?')[0]
        if (path === '/editor') req.url = '/editor.html'
        else if (path === '/vfx') req.url = '/vfx.html'
        else if (path === '/guide') req.url = '/guide.html'
        if (path === '/scene-effects.js') {
          res.writeHead(302, { Location: '/three/scene-effects.ts' })
          res.end()
          return
        }
        const css = styles.includes(path.slice(1))
        if (!css && !/^\/(fonts\/|textures\/|favicon\.png$)/.test(path)) return next()
        const base = css ? resolve(root, 'styles') : web
        const file = resolve(base, '.' + path)
        if (!file.startsWith(base + sep) || !existsSync(file)) return next()
        const mime: Record<string, string> = {
          '.css': 'text/css',
          '.ttf': 'font/ttf',
          '.png': 'image/png',
          '.webp': 'image/webp',
        }
        res.setHeader('Content-Type', mime[extname(file)] || 'application/octet-stream')
        createReadStream(file).on('error', next).pipe(res)
      })
    },
    generateBundle() {
      for (const name of [
        'assets',
        'index.html',
        'editor.html',
        'vfx.html',
        'guide.html',
        'scene-effects.js',
        ...styles,
        'app.js',
        'guide.js',
        'icons.js',
        'mcp.js',
      ]) {
        rmSync(resolve(web, name), { recursive: name === 'assets', force: true })
      }
      for (const fileName of styles)
        this.emitFile({ type: 'asset', fileName, source: readFileSync(resolve(root, 'styles', fileName)) })
      this.emitFile({
        type: 'asset',
        fileName: 'assets/three-LICENSE.txt',
        source: readFileSync(resolve(root, '../node_modules/three/LICENSE')),
      })
    },
  }
}
const backend: ProxyOptions = {
  target: 'http://127.0.0.1:8770',
  changeOrigin: true,
  configure(proxy) {
    proxy.on('proxyReq', (outgoing, req) => {
      if (req.headers.origin === 'http://' + req.headers.host)
        outgoing.setHeader('Origin', 'http://127.0.0.1:8770')
    })
  },
}
export default defineConfig({
  root,
  publicDir: false,
  plugins: [studioFiles(), vue({ template: { transformAssetUrls: false } })],
  server: {
    preTransformRequests: false,
    // The typed API client lives under the Vite source root at /api/client.ts.
    proxy: Object.fromEntries(
      ['^/api/(?!client\\.ts(?:\\?|$))', '/models', '/thumbs', '/vfx-lib', '/tutorial', '/download'].map((prefix) => [
        prefix,
        backend,
      ]),
    ),
  },
  esbuild: {
    drop: ['debugger'],
  },
  build: {
    outDir: web,
    emptyOutDir: false,
    target: 'es2022',
    sourcemap: false,
    cssMinify: true,
    rollupOptions: {
      preserveEntrySignatures: 'exports-only',
      input: {
        home: resolve(root, 'index.html'),
        editor: resolve(root, 'editor.html'),
        vfx: resolve(root, 'vfx.html'),
        guide: resolve(root, 'guide.html'),
        'scene-effects': resolve(root, 'three/scene-effects.ts'),
      },
      output: {
        chunkFileNames: 'assets/shared-[hash].js',
        entryFileNames: (chunk) =>
          chunk.name === 'scene-effects' ? 'scene-effects.js' : 'assets/[name]-[hash].js',
      },
    },
  },
})
