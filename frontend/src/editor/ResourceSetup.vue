<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, messageOf } from '../api/client'
import StudioIcon from '../components/StudioIcon.vue'
import EditorApp from './EditorApp.vue'

type Phase = 'missing' | 'outdated' | 'thumbs_missing' | 'cleanup' | 'download' | 'verify' | 'extract' | 'ready' | 'error'
interface PackStatus {
  phase: Phase
  directory: string
  done: number
  total: number
  error: string
  packVersion?: string
  thumbsVersion?: string
  size?: number
  thumbsOnly?: boolean
  currentItem?: 'models' | 'thumbs'
  legacyDetected?: boolean
}
const status = ref<PackStatus>()
const requestError = ref('')
const pending = ref(false)
const skipped = ref(false)
const autoUpgradeTriggered = ref(false)
const stepLabel = computed(() => {
  const phase = activeStep.value
  if (!phase) return ''
  if (status.value?.currentItem === 'thumbs') {
    return { cleanup: '清理旧版文件', download: '下载缩略图包', verify: '校验缩略图包', extract: '解压缩略图' }[phase]
  }
  return { cleanup: '清理旧版模型库', download: '下载模型资源包', verify: '校验模型资源包', extract: '解压模型' }[phase]
})
const activeStep = computed(() => {
  const phase = status.value?.phase
  return phase === 'cleanup' || phase === 'download' || phase === 'verify' || phase === 'extract' ? phase : null
})
const sizeMB = computed(() =>
  status.value?.size ? (status.value.size / (1024 * 1024)).toFixed(1) : '719.5',
)
const progress = computed(() => status.value?.total ? 100 * status.value.done / status.value.total : 0)
const error = computed(() => requestError.value || status.value?.error)
let timer: ReturnType<typeof setTimeout>
let disposed = false

async function refresh(start = false) {
  pending.value = true
  requestError.value = ''
  try {
    status.value = await api<PackStatus>('/api/model-pack', start ? {} : undefined)
    if (status.value.phase === 'outdated' && !start && !autoUpgradeTriggered.value) {
      autoUpgradeTriggered.value = true
      status.value = await api<PackStatus>('/api/model-pack', {})
    }
    if (activeStep.value && !disposed) timer = setTimeout(refresh, 500)
  } catch (e) {
    requestError.value = '无法连接本机资源服务。' + messageOf(e)
  } finally {
    pending.value = false
  }
}
onMounted(refresh)
onUnmounted(() => { disposed = true; clearTimeout(timer) })
</script>

<template>
  <EditorApp v-if="skipped || status?.phase === 'ready'" />
  <main v-else class="pack-setup">
    <header><img src="/favicon.png" alt="" />NahidaGIAStudio</header>
    <section aria-labelledby="pack-title" class="pack-content">
      <StudioIcon name="meshpart" class="pack-icon" />
      <h1 id="pack-title">{{
        status?.legacyDetected ? '更新模型资源包' : status?.thumbsOnly ? '补充安装缩略图包' : '安装模型资源包'
      }}</h1>
      <p>
        {{
          status?.legacyDetected
            ? '检测到旧版模型库，将自动删除旧版文件并下载新版模型库与缩略图包（工程文件与自定义绑定不受影响）。'
            : status?.thumbsOnly
              ? '主模型库已就绪，仅需补充下载独立缩略图包即可加速工具箱浏览（无需重下 704.9 MB 主模型包）。'
              : '安装模型库与缩略图包后，即可在工具箱中快速浏览并使用房屋，植被和场景模型。'
        }}
      </p>
      <div class="pack-file">
        <StudioIcon name="folder" />
        <div>
          <strong>{{
            status?.thumbsOnly
              ? `NahidaGIAStudio 缩略图包 ${status?.packVersion || '7.3.0-261221'}`
              : `NahidaGIAStudio 模型库 ${status?.packVersion || '7.3.0-261220'}`
          }}</strong>
          <small>{{
            status?.thumbsOnly
              ? `2,877 张官方缩略图 | 下载约 ${sizeMB} MB`
              : `3,412 个模型 + 2,877 张缩略图 | 下载约 ${sizeMB} MB`
          }}</small>
        </div>
      </div>
      <p v-if="status" class="pack-path">安装位置 <span>{{ status.directory }}</span></p>
      <div v-if="activeStep" class="pack-progress">
        <div><b role="status">{{ stepLabel }}</b><span>{{ Math.floor(progress) }}%</span></div>
        <progress :value="progress" max="100" :aria-label="stepLabel" />
      </div>
      <p v-if="error" class="pack-error" role="alert">{{ error }}</p>
      <p v-else-if="!status" role="status">正在检查本机模型库...</p>
      <div v-if="(!activeStep && status) || error" class="pack-actions">
        <button class="primary" :disabled="pending" @click="refresh(!requestError)">
          <StudioIcon name="download" />{{
            requestError ? '重新连接' : error ? '重试安装' : status?.legacyDetected ? '删除旧版并下载新版' : status?.thumbsOnly ? '下载缩略图包' : '下载并安装'
          }}
        </button>
        <button :disabled="pending" @click="skipped = true">暂时跳过</button>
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
