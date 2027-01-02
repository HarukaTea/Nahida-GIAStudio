<script setup lang="ts">
import { computed } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
import { ui } from './useEditorStore'
import { dateLocale, t } from '../i18n'
import {
  updateState,
  updateRequestError,
  updateBusy,
  isUpdateActive,
  libraryState,
  libraryRequestError,
  libraryBusy,
  isLibraryHotUpdating,
  pollUpdateStatus,
  pollLibraryStatus,
  checkForUpdates,
  startLibraryHotUpdate,
  patchUpdateSettings,
  startUpdateDownload,
  applyUpdateAndRestart,
} from './useUpdater'

const { dialog, closed } = useDialog('update', () => {
  if (!updateState.value || updateState.value.phase === 'idle') {
    void checkForUpdates(true)
  } else {
    void pollUpdateStatus()
    void pollLibraryStatus()
  }
})

const progress = computed(() => {
  const s = updateState.value
  if (!s || !s.total) return 0
  return Math.min(100, Math.round((100 * s.done) / s.total))
})

const libHot = computed(() => libraryState.value?.hotUpdate ?? null)

const libProgress = computed(() => {
  const h = libHot.value
  if (!h || !h.total) return 0
  return Math.min(100, Math.round((100 * h.done) / h.total))
})

const libError = computed(() => libraryRequestError.value || libHot.value?.error || '')

const libStatusText = computed(() => {
  const h = libHot.value
  if (!h) return t('尚未检查素材库热更新', 'Library hot-updates not checked yet')
  switch (h.phase) {
    case 'checking':
      return t('正在检查素材库热更新...', 'Checking for library hot-updates...')
    case 'up-to-date':
      return t('素材库已是最新', 'Library is up to date')
    case 'available': {
      const size = h.downloadBytes ? formatMB(h.downloadBytes) : '< 0.1 MB'
      if (h.catalogOnly)
        return t(`发现索引热更新（约 ${size}，无需重下模型）`, `Catalog hot-update available (~${size}, no model re-download)`)
      const parts: string[] = []
      if (h.addedModels) parts.push(t(`新增 ${h.addedModels} 个`, `+${h.addedModels} new`))
      if (h.updatedModels) parts.push(t(`更新 ${h.updatedModels} 个`, `${h.updatedModels} updated`))
      const detail = parts.length ? parts.join(t('，', ', ')) + t('，', ', ') : ''
      return t(`发现增量素材更新（${detail}约 ${size}）`, `Incremental library update available (${detail}~${size})`)
    }
    case 'downloading':
      return t(
        `正在下载增量素材... ${formatMB(h.done)} / ${formatMB(h.total)}`,
        `Downloading library patch... ${formatMB(h.done)} / ${formatMB(h.total)}`,
      )
    case 'verifying':
      return t('正在校验 SHA-256 完整性...', 'Verifying SHA-256 integrity...')
    case 'applying':
      return t('正在原子替换并热重载素材索引...', 'Applying patch and hot-reloading catalog...')
    case 'done':
      return isLibraryHotUpdating.value
        ? t('素材已安装，正在刷新编辑器索引...', 'Assets installed, refreshing editor catalog...')
        : t('素材库热更新已生效（无需重启）', 'Library hot-update applied (no restart needed)')
    case 'error':
      return t('素材库热更新检查或应用失败', 'Library hot-update check or install failed')
    default:
      return libraryState.value?.phase === 'ready'
        ? t('本地素材库已就绪', 'Local model library is ready')
        : t('请先完成基础素材库安装', 'Install the base model library first')
  }
})

const statusLabel = computed(() => {
  const s = updateState.value
  if (!s) return t('正在读取更新状态...', 'Reading update status...')
  switch (s.phase) {
    case 'checking':
      return t('正在检查最新版本...', 'Checking for latest release...')
    case 'up-to-date':
      return t('当前已是最新版本', 'You are on the latest version')
    case 'available':
      return s.ignored
        ? t(`发现新版本 ${s.release?.version}（已忽略）`, `Update ${s.release?.version} available (ignored)`)
        : t(`发现新版本 ${s.release?.version}`, `Update ${s.release?.version} available`)
    case 'downloading':
      return t(
        `正在下载更新包... ${formatMB(s.done)} / ${formatMB(s.total)}`,
        `Downloading update... ${formatMB(s.done)} / ${formatMB(s.total)}`,
      )
    case 'verifying':
      return t('正在校验更新包完整性...', 'Verifying package integrity...')
    case 'ready-to-install':
      return t('更新包已就绪，重启后自动完成覆盖安装', 'Update ready — restart to install automatically')
    case 'applying':
      return t('正在启动安装程序并重启...', 'Launching updater and restarting...')
    case 'error':
      return t('更新检查或下载失败', 'Update check or download failed')
    default:
      return t('点击检查更新获取最新版本', 'Click Check Again to look for updates')
  }
})

const publishedText = computed(() => {
  const raw = updateState.value?.release?.publishedAt
  if (!raw) return ''
  try {
    return new Date(raw).toLocaleString(dateLocale, { hour12: false })
  } catch {
    return raw
  }
})

const sourceLabel = computed(() => {
  switch (updateState.value?.source) {
    case 'manifest':
      return t('镜像清单', 'Mirror Manifest')
    case 'github-api':
      return 'GitHub API'
    case 'github-atom':
      return t('GitHub 备用源', 'GitHub Fallback')
    default:
      return ''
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
    <h2 id="update-title">{{ t('软件更新', 'Software Updates') }}</h2>
    <section v-if="ui.dialog === 'update'" class="update-body">
      <div class="version-bar">
        <div>
          <span class="label">{{ t('当前版本', 'Current Version') }}</span>
          <strong>{{ updateState?.currentVersion || ui.studioVersion || 'dev' }}</strong>
        </div>
        <div v-if="updateState?.release">
          <span class="label">{{ t('最新版本', 'Latest Version') }}</span>
          <strong>
            {{ updateState.release.version }}
            <em v-if="updateState.release.isPrerelease" class="badge preview">{{ t('预览版', 'Preview') }}</em>
          </strong>
        </div>
        <button
          class="secondary"
          :disabled="updateBusy || isUpdateActive || libraryBusy || isLibraryHotUpdating"
          @click="checkForUpdates(true)"
        >
          {{ updateState?.phase === 'checking' ? t('检查中...', 'Checking...') : t('重新检查', 'Check Again') }}
        </button>
      </div>

      <p class="status-line" role="status">
        {{ statusLabel }}<span v-if="sourceLabel && updateState?.phase !== 'checking'">{{ t(`（${sourceLabel}）`, ` (${sourceLabel})`) }}</span>
      </p>

      <div v-if="isUpdateActive" class="progress-wrap">
        <div class="progress-meta">
          <span>{{ updateState?.phase === 'verifying' ? t('校验 SHA-256 与压缩包', 'Verifying SHA-256 & archive') : t('下载中', 'Downloading') }}</span>
          <span>{{ progress }}%</span>
        </div>
        <progress :value="progress" max="100" />
      </div>

      <p v-if="errorMessage" class="update-error" role="alert">{{ errorMessage }}</p>

      <div v-if="updateState?.release" class="release-card">
        <header class="release-head">
          <div>
            <strong>{{ updateState.release.name || updateState.release.version }}</strong>
            <small v-if="publishedText">{{ t('发布于 ', 'Published ') }}{{ publishedText }}</small>
          </div>
          <a
            v-if="updateState.release.htmlUrl"
            :href="updateState.release.htmlUrl"
            target="_blank"
            rel="noreferrer"
          >
            {{ t('GitHub 发行页', 'GitHub Release') }}
          </a>
        </header>
        <pre class="release-notes">{{ updateState.release.releaseNotes || t('本次发布未填写详细更新日志。', 'No release notes provided for this build.') }}</pre>
        <div v-if="updateState.release.assetName" class="asset-meta">
          {{ t('安装包：', 'Package: ') }}<code>{{ updateState.release.assetName }}</code>
          <span v-if="updateState.release.assetSize"> | {{ formatMB(updateState.release.assetSize) }}</span>
        </div>
      </div>

      <div v-if="libraryState?.phase === 'ready'" class="release-card library-card">
        <header class="release-head">
          <div>
            <strong>{{ t('素材库热更新', 'Library Hot-Updates') }}</strong>
            <small>
              {{ t('基线 ', 'Base ') }}{{ libraryState.packState?.baseVersion || libraryState.packVersion || '7.3' }}
              <template v-if="libraryState.packState?.catalogVersion">
                | {{ t('索引 ', 'Catalog ') }}{{ libraryState.packState.catalogVersion }}
              </template>
              <template v-if="libraryState.packState?.appliedPatches?.length">
                | {{ t(`已打 ${libraryState.packState.appliedPatches.length} 个补丁`, `${libraryState.packState.appliedPatches.length} patch(es) applied`) }}
              </template>
            </small>
          </div>
          <button
            v-if="libHot?.phase === 'available' || (libHot?.phase === 'error' && libHot.hasUpdate)"
            type="button"
            class="primary compact-btn"
            :disabled="libraryBusy || isLibraryHotUpdating"
            @click="startLibraryHotUpdate()"
          >
            <StudioIcon name="download" />{{ t('应用热更新', 'Apply Hot-Update') }}
          </button>
        </header>
        <p class="status-line" role="status">{{ libStatusText }}</p>
        <div v-if="isLibraryHotUpdating && libHot?.phase !== 'done'" class="progress-wrap">
          <div class="progress-meta">
            <span>{{
              libHot?.phase === 'verifying'
                ? t('校验 SHA-256', 'Verifying SHA-256')
                : libHot?.phase === 'applying'
                  ? t('应用补丁', 'Applying patch')
                  : t('下载中', 'Downloading')
            }}</span>
            <span>{{ libProgress }}%</span>
          </div>
          <progress :value="libProgress" max="100" />
        </div>
        <p v-if="libError" class="update-error" role="alert">{{ libError }}</p>
        <pre v-if="libHot?.notes && libHot.phase === 'available'" class="release-notes">{{ libHot.notes }}</pre>
      </div>

      <div v-if="updateState" class="update-prefs">
        <label>
          <input
            type="checkbox"
            :checked="updateState.settings.autoCheck"
            :disabled="updateBusy"
            @change="toggleAutoCheck"
          />
          {{ t('启动时自动检查更新', 'Automatically check for updates on startup') }}
        </label>
        <label>
          <input
            type="checkbox"
            :checked="updateState.settings.enablePreview"
            :disabled="updateBusy || isUpdateActive"
            @change="togglePreview"
          />
          {{ t('接收预览版', 'Include pre-release builds') }}
        </label>
        <p v-if="updateState.settings.ignoreVersion" class="ignored-hint">
          {{ t('已忽略版本 ', 'Ignored version ') }}<code>{{ updateState.settings.ignoreVersion }}</code>
          <button type="button" class="link-btn" @click="clearIgnore">{{ t('取消忽略', 'Unignore') }}</button>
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
          {{ t('忽略此版本', 'Ignore Version') }}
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
            {{ t('立即重启并安装', 'Restart & Install Now') }}
          </button>
          <a
            v-else-if="updateState.release?.htmlUrl"
            class="button primary"
            :href="updateState.release.htmlUrl"
            target="_blank"
            rel="noreferrer"
          >
            {{ t('打开 GitHub 发行页', 'Open GitHub Release') }}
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
            <StudioIcon name="download" />{{ t('下载并准备更新', 'Download Update') }}
          </button>
          <a
            v-else-if="updateState.release.htmlUrl || updateState.releasesUrl"
            class="button primary"
            :href="updateState.release.htmlUrl || updateState.releasesUrl"
            target="_blank"
            rel="noreferrer"
          >
            {{ t('前往 GitHub 下载', 'Download on GitHub') }}
          </a>
        </template>
        <form method="dialog">
          <button class="close" :aria-label="t('关闭更新窗口', 'Close Update dialog')" data-icon="close">
            <StudioIcon name="close" />
          </button>
          <button class="secondary">{{ t('关闭', 'Close') }}</button>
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
.library-card {
  gap: 6px;
}
.compact-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  font-size: 12px;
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
