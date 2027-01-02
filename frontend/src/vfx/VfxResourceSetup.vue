<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, messageOf } from '../api/client'
import StudioIcon from '../components/StudioIcon.vue'
import VfxApp from './VfxApp.vue'
import { t } from '../i18n'

type Phase = 'missing' | 'download' | 'verify' | 'extract' | 'ready' | 'error'

interface VfxPackStatus {
  phase: Phase
  directory: string
  done: number
  total: number
  error: string
  packVersion?: string
  gameVersion?: string
  size?: number
  expectedEffects?: number
  expectedThumbs?: number
}

const status = ref<VfxPackStatus>()
const requestError = ref('')
const pending = ref(false)
const skipped = ref(false)

const activeStep = computed(() => {
  const phase = status.value?.phase
  return phase === 'download' || phase === 'verify' || phase === 'extract' ? phase : null
})

const stepLabel = computed(() => {
  const phase = activeStep.value
  if (!phase) return ''
  return {
    download: t('下载 VFX 特效资源包', 'Downloading VFX resource pack'),
    verify: t('校验 VFX 特效资源包', 'Verifying VFX resource pack'),
    extract: t('解压 VFX 特效资源包', 'Extracting VFX resource pack'),
  }[phase]
})

const sizeMB = computed(() =>
  status.value?.size ? (status.value.size / (1024 * 1024)).toFixed(1) : '65.5',
)

const progress = computed(() => (status.value?.total ? (100 * status.value.done) / status.value.total : 0))
const error = computed(() => requestError.value || status.value?.error)

let timer: ReturnType<typeof setTimeout>
let disposed = false

async function refresh(start = false) {
  pending.value = true
  requestError.value = ''
  try {
    status.value = await api<VfxPackStatus>('/api/vfx-pack', start ? {} : undefined)
    if (activeStep.value && !disposed) timer = setTimeout(refresh, 500)
  } catch (e) {
    requestError.value = t('无法连接本机资源服务。', 'Cannot connect to local asset service. ') + messageOf(e)
  } finally {
    pending.value = false
  }
}

function reopenInstaller() {
  skipped.value = false
  void refresh(false)
}

onMounted(() => void refresh(false))
onUnmounted(() => {
  disposed = true
  clearTimeout(timer)
})
</script>

<template>
  <VfxApp v-if="skipped || status?.phase === 'ready'" @request-install="reopenInstaller" />
  <main v-else class="pack-setup">
    <header>
      <a class="home-back-link" href="/" :title="t('返回功能选择首页', 'Back to Home')"><StudioIcon name="home" /><span>{{ t('首页', 'Home') }}</span></a>
      <img src="/favicon.png" alt="" />NahidaGIAStudio
    </header>
    <section aria-labelledby="vfx-pack-title" class="pack-content">
      <StudioIcon name="sparkles" class="pack-icon" />
      <h1 id="vfx-pack-title">{{ t('安装 VFX 特效资源包', 'Install VFX Resource Pack') }}</h1>
      <p>
        {{
          t(
            '安装千星奇域 VFX 特效资源包后，即可在 3D 视口中实时预览全部原生粒子与材质特效，支持参数检视、录制导出与千星 GIA 导出。',
            'Install the Miliastra VFX resource pack to preview native particle and shader effects in real-time 3D, inspect parameters, record videos, and export GIA packages.',
          )
        }}
      </p>
      <div class="pack-file">
        <StudioIcon name="folder" />
        <div>
          <strong>{{ t(`NahidaGIAStudio VFX 特效库 ${status?.packVersion || '7.3.0-261228'}`, `NahidaGIAStudio VFX Library ${status?.packVersion || '7.3.0-261228'}`) }}</strong>
          <small>
            {{
              t(
                `${(status?.expectedEffects || 3549).toLocaleString()} 个实时特效 + ${(status?.expectedThumbs || 3569).toLocaleString()} 张官方缩略图 | 下载约 ${sizeMB} MB`,
                `${(status?.expectedEffects || 3549).toLocaleString()} real-time effects + ${(status?.expectedThumbs || 3569).toLocaleString()} thumbnails | ~${sizeMB} MB download`,
              )
            }}
          </small>
        </div>
      </div>
      <p v-if="status" class="pack-path">{{ t('安装位置', 'Install Path') }} <span>{{ status.directory }}</span></p>
      <div v-if="activeStep" class="pack-progress">
        <div>
          <b role="status">{{ stepLabel }}</b><span>{{ Math.floor(progress) }}%</span>
        </div>
        <progress :value="progress" max="100" :aria-label="stepLabel" />
      </div>
      <p v-if="error" class="pack-error" role="alert">{{ error }}</p>
      <p v-else-if="!status" role="status">{{ t('正在检查本机 VFX 特效库...', 'Checking local VFX library...') }}</p>
      <div v-if="(!activeStep && status) || error" class="pack-actions">
        <button class="primary" :disabled="pending" @click="refresh(!requestError)">
          <StudioIcon name="download" />{{
            requestError ? t('重新连接', 'Reconnect') : error ? t('重试安装', 'Retry Install') : t('下载并安装', 'Download & Install')
          }}
        </button>
        <button :disabled="pending" @click="skipped = true">{{ t('暂时跳过', 'Skip for Now') }}</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.pack-setup {
  grid-area: 1 / 1 / -1 / -1;
  display: grid;
  grid-template-rows: auto 1fr;
  overflow: auto;
  background-color: var(--studio-title);
  background-image: linear-gradient(#ffffff04 1px, transparent 1px), linear-gradient(90deg, #ffffff04 1px, transparent 1px);
  background-size: 32px 32px;
}
.pack-setup header { display: flex; align-items: center; gap: 9px; padding: 16px 24px; font-size: 15px; font-weight: 650; }
.pack-setup header img { width: 24px; height: 24px; }
.pack-content { width: min(470px, calc(100% - 40px)); margin: auto; padding: 32px 0 56px; }
.pack-icon { width: 48px; height: 48px; color: var(--studio-accent); }
.pack-content h1 { margin: 16px 0 8px; font-size: clamp(24px, 4vw, 32px); line-height: 1.25; }
.pack-content p { font-size: 14px; line-height: 1.7; color: var(--studio-secondary); }
.pack-file { margin-top: 24px; padding: 16px 0; border-block: 1px solid var(--studio-line); display: flex; align-items: center; gap: 12px; }
.pack-file svg { width: 24px; height: 24px; color: var(--studio-accent); }
.pack-file strong, .pack-file small { display: block; }
.pack-file strong { font-size: 16px; }
.pack-file small { margin-top: 3px; font-size: 12px; }
.pack-content .pack-path { display: flex; flex-wrap: wrap; gap: 3px 10px; margin: 12px 0 20px; color: var(--studio-muted); font-size: 12px; }
.pack-path span { overflow-wrap: anywhere; }
.pack-actions { display: flex; gap: 12px; }
.pack-actions button { min-height: 36px; padding-inline: 14px; }
.pack-progress > div { display: flex; justify-content: space-between; font-variant-numeric: tabular-nums; }
.pack-progress progress { width: 100%; height: 8px; margin-top: 8px; }
.pack-content .pack-error { margin-block: 12px; overflow-wrap: anywhere; color: var(--studio-error); }
</style>
