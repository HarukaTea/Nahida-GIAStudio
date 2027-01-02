<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import { locale, t } from '../i18n'

interface HomeStatus {
  tool: string
  displayName: string
  version: string
  catalogStatus?: {
    total: number
    ready: number
    libraryAvailable: boolean
  }
  vfxStats?: {
    totalEffects: number
    readyEffects: number
    available: boolean
  }
}

const status = ref<HomeStatus | null>(null)

const versionText = computed(() => {
  const v = status.value?.version?.trim()
  if (!v) return ''
  return v.startsWith('v') ? v : `v${v}`
})

const modelStat = computed(() => {
  const s = status.value?.catalogStatus
  if (!s) return '3D'
  return s.libraryAvailable
    ? t(`${s.total.toLocaleString()} 模型`, `${s.total.toLocaleString()} ${s.total === 1 ? 'Model' : 'Models'}`)
    : t('待安装', 'Not Installed')
})

const vfxStat = computed(() => {
  const s = status.value?.vfxStats
  if (!s) return '3D'
  return s.available
    ? t(`${s.readyEffects.toLocaleString()} 特效`, `${s.readyEffects.toLocaleString()} ${s.readyEffects === 1 ? 'Effect' : 'Effects'}`)
    : t('待安装', 'Not Installed')
})

onMounted(async () => {
  try {
    const res = await fetch('/api/home', { headers: { 'X-NahidaGIAStudio': '1', 'X-NahidaGIAStudio-Lang': locale } })
    if (res.ok) status.value = (await res.json()) as HomeStatus
  } catch {
    // Allow entry cards when offline or initializing.
  }
})
</script>

<template>
  <main class="home-shell">
    <div class="home-ambient" aria-hidden="true">
      <span class="ambient-orb orb-gold" />
      <span class="ambient-orb orb-jade" />
    </div>

    <header class="home-brand home-anim home-anim-1">
      <div class="brand-avatar-ring">
        <img src="/favicon.png" alt="NahidaGIAStudio" class="brand-avatar" />
      </div>
      <div class="brand-text">
        <h1 class="brand-title">{{ status?.displayName || 'NahidaGIAStudio' }}</h1>
        <span v-if="versionText" class="brand-ver">{{ versionText }}</span>
      </div>
    </header>

    <nav class="home-stage" :aria-label="t('选择你要进入的功能', 'Choose a workspace')">
      <!-- Card 1: Scene Editor -->
      <a href="/editor" class="studio-portal portal-scene home-anim home-anim-2">
        <div class="portal-visual" aria-hidden="true">
          <svg class="portal-art" viewBox="0 0 320 150" fill="none">
            <!-- Subtle isometric floor grid -->
            <g stroke="currentColor" stroke-opacity="0.14" stroke-width="1">
              <path d="M40 112 L160 64 L280 112 L160 144 Z" />
              <path d="M80 96 L200 133 M120 80 L240 122 M240 96 L120 133 M200 80 L80 122" />
            </g>
            <!-- Wireframe architectural blocks -->
            <g class="art-float-slow">
              <path d="M160 28 L212 52 L160 76 L108 52 Z" fill="url(#sceneTop)" stroke="#f6c86d" stroke-opacity="0.7" stroke-width="1.2" />
              <path d="M108 52 L160 76 L160 118 L108 94 Z" fill="url(#sceneLeft)" stroke="#f6c86d" stroke-opacity="0.4" stroke-width="1.1" />
              <path d="M212 52 L160 76 L160 118 L212 94 Z" fill="url(#sceneRight)" stroke="#f6c86d" stroke-opacity="0.5" stroke-width="1.1" />
            </g>
            <!-- Floating accent block -->
            <g class="art-float-fast">
              <path d="M228 42 L252 53 L228 64 L204 53 Z" fill="#f6c86d" fill-opacity="0.22" stroke="#f6c86d" stroke-opacity="0.65" stroke-width="1" />
              <path d="M204 53 L228 64 L228 84 L204 73 Z" fill="#f6c86d" fill-opacity="0.08" stroke="#f6c86d" stroke-opacity="0.35" stroke-width="1" />
              <path d="M252 53 L228 64 L228 84 L252 73 Z" fill="#f6c86d" fill-opacity="0.14" stroke="#f6c86d" stroke-opacity="0.45" stroke-width="1" />
            </g>
            <!-- Axis hints -->
            <circle cx="96" cy="108" r="2.5" fill="#f6c86d" fill-opacity="0.65" />
            <circle cx="224" cy="108" r="2" fill="#8fd694" fill-opacity="0.55" />
            <defs>
              <linearGradient id="sceneTop" x1="108" y1="28" x2="212" y2="76" gradientUnits="userSpaceOnUse">
                <stop stop-color="#f6c86d" stop-opacity="0.34" />
                <stop offset="1" stop-color="#f6c86d" stop-opacity="0.08" />
              </linearGradient>
              <linearGradient id="sceneLeft" x1="108" y1="52" x2="160" y2="118" gradientUnits="userSpaceOnUse">
                <stop stop-color="#f6c86d" stop-opacity="0.14" />
                <stop offset="1" stop-color="#f6c86d" stop-opacity="0.02" />
              </linearGradient>
              <linearGradient id="sceneRight" x1="212" y1="52" x2="160" y2="118" gradientUnits="userSpaceOnUse">
                <stop stop-color="#f6c86d" stop-opacity="0.22" />
                <stop offset="1" stop-color="#f6c86d" stop-opacity="0.04" />
              </linearGradient>
            </defs>
          </svg>
        </div>

        <div class="portal-bar">
          <div class="portal-ident">
            <span class="portal-icon"><StudioIcon name="meshpart" /></span>
            <span class="portal-name">{{ t('场景编辑器', 'Scene Editor') }}</span>
          </div>
          <div class="portal-tail">
            <span class="portal-stat">{{ modelStat }}</span>
            <span class="portal-arrow" aria-hidden="true">
              <StudioIcon name="chevronRight" />
            </span>
          </div>
        </div>
      </a>

      <!-- Card 2: VFX Preview -->
      <a href="/vfx" class="studio-portal portal-vfx home-anim home-anim-3">
        <div class="portal-visual" aria-hidden="true">
          <svg class="portal-art" viewBox="0 0 320 150" fill="none">
            <!-- Orbital energy rings -->
            <g class="art-orbit">
              <ellipse cx="160" cy="78" rx="76" ry="26" stroke="url(#vfxRing)" stroke-width="1.3" transform="rotate(-14 160 78)" />
              <ellipse cx="160" cy="78" rx="54" ry="18" stroke="#f6c86d" stroke-opacity="0.32" stroke-width="1" stroke-dasharray="4 5" transform="rotate(18 160 78)" />
            </g>
            <!-- Core star -->
            <g class="art-float-slow">
              <circle cx="160" cy="76" r="24" fill="url(#vfxCore)" />
              <path d="M160 44 L165.5 69.5 L191 75 L165.5 80.5 L160 106 L154.5 80.5 L129 75 L154.5 69.5 Z" fill="#f6c86d" fill-opacity="0.82" />
              <circle cx="160" cy="75" r="5" fill="#fff7e2" />
            </g>
            <!-- Floating particles -->
            <g class="art-float-fast">
              <circle cx="106" cy="54" r="3" fill="#8fd694" fill-opacity="0.8" />
              <circle cx="222" cy="52" r="2.5" fill="#f6c86d" fill-opacity="0.85" />
              <circle cx="206" cy="108" r="3.2" fill="#9bc2ff" fill-opacity="0.7" />
              <circle cx="118" cy="104" r="2" fill="#f6c86d" fill-opacity="0.6" />
              <path d="M232 82 L234 87 L239 89 L234 91 L232 96 L230 91 L225 89 L230 87 Z" fill="#f6c86d" fill-opacity="0.65" />
            </g>
            <defs>
              <radialGradient id="vfxCore" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(160 76) scale(24)">
                <stop stop-color="#f6c86d" stop-opacity="0.45" />
                <stop offset="1" stop-color="#f6c86d" stop-opacity="0" />
              </radialGradient>
              <linearGradient id="vfxRing" x1="84" y1="78" x2="236" y2="78" gradientUnits="userSpaceOnUse">
                <stop stop-color="#8fd694" stop-opacity="0.15" />
                <stop offset="0.5" stop-color="#f6c86d" stop-opacity="0.8" />
                <stop offset="1" stop-color="#9bc2ff" stop-opacity="0.25" />
              </linearGradient>
            </defs>
          </svg>
        </div>

        <div class="portal-bar">
          <div class="portal-ident">
            <span class="portal-icon"><StudioIcon name="sparkles" /></span>
            <span class="portal-name">{{ t('VFX 特效预览', 'VFX Preview') }}</span>
          </div>
          <div class="portal-tail">
            <span class="portal-stat">{{ vfxStat }}</span>
            <span class="portal-arrow" aria-hidden="true">
              <StudioIcon name="chevronRight" />
            </span>
          </div>
        </div>
      </a>
    </nav>
  </main>
</template>
