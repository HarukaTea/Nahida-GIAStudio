<script setup lang="ts">
import { computed } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
import { ui } from './useEditorStore'
import {
  updateState,
  updateRequestError,
  updateBusy,
  isUpdateActive,
  pollUpdateStatus,
  checkForUpdates,
  patchUpdateSettings,
  startUpdateDownload,
  applyUpdateAndRestart,
} from './useUpdater'

const { dialog, closed } = useDialog('update', () => {
  if (!updateState.value || updateState.value.phase === 'idle') {
    void checkForUpdates(true)
  } else {
    void pollUpdateStatus()
  }
})

const progress = computed(() => {
  const s = updateState.value
  if (!s || !s.total) return 0
  return Math.min(100, Math.round((100 * s.done) / s.total))
})

const statusLabel = computed(() => {
  const s = updateState.value
  if (!s) return '正在读取更新状态…'
  switch (s.phase) {
    case 'checking':
      return '正在检查 GitHub 最新版本…'
    case 'up-to-date':
      return '当前已是最新版本'
    case 'available':
      return s.ignored ? `发现新版本 ${s.release?.version}（已忽略）` : `发现新版本 ${s.release?.version}`
    case 'downloading':
      return `正在下载更新包… ${formatMB(s.done)} / ${formatMB(s.total)}`
    case 'verifying':
      return '正在校验更新包完整性…'
    case 'ready-to-install':
      return '更新包已就绪，重启后自动完成覆盖安装'
    case 'applying':
      return '正在启动安装程序并重启…'
    case 'error':
      return '更新检查或下载失败'
    default:
      return '点击「检查更新」获取最新版本'
  }
})

const publishedText = computed(() => {
  const raw = updateState.value?.release?.publishedAt
  if (!raw) return ''
  try {
    return new Date(raw).toLocaleString('zh-CN', { hour12: false })
  } catch {
    return raw
  }
})

const errorMessage = computed(() => updateRequestError.value || updateState.value?.error || '')

function formatMB(bytes: number) {
  if (!bytes) return '0 MB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

async function toggleAutoCheck(e: Event) {
  const checked = (e.target as HTMLInputElement).checked
  await patchUpdateSettings({ autoCheck: checked })
}

async function togglePreview(e: Event) {
  const checked = (e.target as HTMLInputElement).checked
  await patchUpdateSettings({ enablePreview: checked })
  await checkForUpdates(true)
}

async function ignoreRelease() {
  const ver = updateState.value?.release?.version
  if (!ver) return
  await patchUpdateSettings({ ignoreVersion: ver })
  ui.dialog = ''
}

async function clearIgnore() {
  await patchUpdateSettings({ ignoreVersion: '' })
}
</script>

<template>
  <dialog
    id="update-dialog"
    :ref="(el) => (dialog = el as HTMLDialogElement)"
    class="modal update-modal"
    aria-labelledby="update-title"
    @close="closed()"
  >
    <h2 id="update-title">软件更新</h2>
    <section v-if="ui.dialog === 'update'" class="update-body">
      <div class="version-bar">
        <div>
          <span class="label">当前版本</span>
          <strong>{{ updateState?.currentVersion || ui.studioVersion || 'dev' }}</strong>
        </div>
        <div v-if="updateState?.release">
          <span class="label">最新版本</span>
          <strong>
            {{ updateState.release.version }}
            <em v-if="updateState.release.isPrerelease" class="badge preview">预览版</em>
          </strong>
        </div>
        <button
          class="secondary"
          :disabled="updateBusy || isUpdateActive"
          @click="checkForUpdates(true)"
        >
          {{ updateState?.phase === 'checking' ? '检查中…' : '重新检查' }}
        </button>
      </div>

      <p class="status-line" role="status">{{ statusLabel }}</p>

      <div v-if="isUpdateActive" class="progress-wrap">
        <div class="progress-meta">
          <span>{{ updateState?.phase === 'verifying' ? '校验 SHA-256 与压缩包' : '下载中' }}</span>
          <span>{{ progress }}%</span>
        </div>
        <progress :value="progress" max="100" />
      </div>

      <p v-if="errorMessage" class="update-error" role="alert">{{ errorMessage }}</p>

      <div v-if="updateState?.release" class="release-card">
        <header class="release-head">
          <div>
            <strong>{{ updateState.release.name || updateState.release.version }}</strong>
            <small v-if="publishedText">发布于 {{ publishedText }}</small>
          </div>
          <a
            v-if="updateState.release.htmlUrl"
            :href="updateState.release.htmlUrl"
            target="_blank"
            rel="noreferrer"
          >
            GitHub 发行页
          </a>
        </header>
        <pre class="release-notes">{{ updateState.release.releaseNotes || '本次发布未填写详细更新日志。' }}</pre>
        <div v-if="updateState.release.assetName" class="asset-meta">
          安装包：<code>{{ updateState.release.assetName }}</code>
          <span v-if="updateState.release.assetSize"> · {{ formatMB(updateState.release.assetSize) }}</span>
        </div>
      </div>

      <div v-if="updateState" class="update-prefs">
        <label>
          <input
            type="checkbox"
            :checked="updateState.settings.autoCheck"
            :disabled="updateBusy"
            @change="toggleAutoCheck"
          />
          启动时自动检查更新
        </label>
        <label>
          <input
            type="checkbox"
            :checked="updateState.settings.enablePreview"
            :disabled="updateBusy || isUpdateActive"
            @change="togglePreview"
          />
          接收预览版（Pre-release）
        </label>
        <p v-if="updateState.settings.ignoreVersion" class="ignored-hint">
          已忽略版本 <code>{{ updateState.settings.ignoreVersion }}</code>
          <button type="button" class="link-btn" @click="clearIgnore">取消忽略</button>
        </p>
      </div>
    </section>

    <footer class="update-actions">
      <div class="left-actions">
        <button
          v-if="updateState?.phase === 'available' && updateState.release && !updateState.ignored"
          type="button"
          class="secondary"
          :disabled="updateBusy"
          @click="ignoreRelease"
        >
          忽略此版本
        </button>
      </div>
      <div class="right-actions">
        <template v-if="updateState?.phase === 'ready-to-install'">
          <button
            v-if="updateState.canSelfUpdate"
            type="button"
            class="primary"
            :disabled="updateBusy"
            @click="applyUpdateAndRestart"
          >
            立即重启并安装
          </button>
          <a
            v-else-if="updateState.release?.htmlUrl"
            class="button primary"
            :href="updateState.release.htmlUrl"
            target="_blank"
            rel="noreferrer"
          >
            打开 GitHub 发行页
          </a>
        </template>
        <template v-else-if="updateState?.phase === 'available' && updateState.release">
          <button
            v-if="updateState.release.downloadUrl && updateState.canSelfUpdate"
            type="button"
            class="primary"
            :disabled="updateBusy"
            @click="startUpdateDownload"
          >
            <StudioIcon name="download" />下载并准备更新
          </button>
          <a
            v-else-if="updateState.release.htmlUrl || updateState.releasesUrl"
            class="button primary"
            :href="updateState.release.htmlUrl || updateState.releasesUrl"
            target="_blank"
            rel="noreferrer"
          >
            前往 GitHub 下载
          </a>
        </template>
        <form method="dialog">
          <button class="close" aria-label="关闭更新窗口" data-icon="close">
            <StudioIcon name="close" />
          </button>
          <button class="secondary">关闭</button>
        </form>
      </div>
    </footer>
  </dialog>
</template>

<style scoped>
.update-modal {
  width: min(600px, calc(100vw - 24px));
  max-height: 88dvh;
  padding: 0;
  overflow: hidden;
  font-size: 13px;
}
.update-modal[open] {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
}
.update-modal > h2 {
  margin: 0;
  padding-block: 6px;
}
.update-body {
  overflow: auto;
  padding: 14px 16px;
  background: var(--studio-bg);
  border-block: 1px solid var(--studio-line);
  display: grid;
  gap: 12px;
  align-content: start;
}
.version-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px 20px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--studio-line);
}
.version-bar > div {
  display: grid;
  gap: 2px;
}
.version-bar .label {
  font-size: 11px;
  color: var(--studio-muted);
}
.version-bar button {
  margin-left: auto;
}
.badge.preview {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  font-style: normal;
  font-size: 11px;
  border-radius: 3px;
  background: #4e3f21;
  color: #f6d37a;
}
.status-line {
  margin: 0;
  color: var(--studio-secondary);
}
.progress-wrap {
  display: grid;
  gap: 6px;
}
.progress-meta {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--studio-secondary);
  font-variant-numeric: tabular-nums;
}
.progress-wrap progress {
  width: 100%;
  height: 8px;
}
.update-error {
  margin: 0;
  color: var(--studio-error);
  overflow-wrap: anywhere;
}
.release-card {
  border: 1px solid var(--studio-line);
  border-radius: 4px;
  background: var(--studio-panel);
  padding: 10px 12px;
  display: grid;
  gap: 8px;
}
.release-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
}
.release-head small {
  display: block;
  margin-top: 2px;
  color: var(--studio-muted);
  font-size: 11px;
}
.release-notes {
  margin: 0;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--studio-text);
  padding: 8px 10px;
  border-radius: 3px;
  background: var(--studio-bg);
}
.asset-meta {
  font-size: 12px;
  color: var(--studio-muted);
}
.update-prefs {
  display: grid;
  gap: 8px;
  padding-top: 4px;
}
.update-prefs label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
.ignored-hint {
  margin: 0;
  font-size: 12px;
  color: var(--studio-muted);
}
.link-btn {
  border: 0;
  background: none;
  padding: 0 4px;
  color: var(--studio-accent);
  text-decoration: underline;
  cursor: pointer;
}
.update-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 8px 14px;
}
.left-actions,
.right-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.right-actions form {
  display: flex;
  align-items: center;
  gap: 8px;
}
a.button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 3px;
  text-decoration: none;
  background: var(--studio-accent);
  color: #111;
  font-weight: 600;
}
</style>
