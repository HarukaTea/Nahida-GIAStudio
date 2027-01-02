import { computed, ref } from 'vue'
import { api, messageOf } from '../api/client'
import type { LibraryPackStatus, UpdateSettings, UpdateState } from '../types'
import { notify, reloadCatalog, ui } from './useEditorStore'
import { t } from '../i18n'

const SILENT_CATALOG_MAX_BYTES = 1024 * 1024

export const updateState = ref<UpdateState | null>(null)
export const updateRequestError = ref('')
export const updateBusy = ref(false)

export const libraryState = ref<LibraryPackStatus | null>(null)
export const libraryRequestError = ref('')
export const libraryBusy = ref(false)

let pollTimer: ReturnType<typeof setTimeout> | null = null
let libPollTimer: ReturnType<typeof setTimeout> | null = null
let autoChecked = false
let silentHotUpdatePending = false
let pollDelay = 450
let libPollDelay = 450
let refreshingCatalog = false
const catalogRefreshPending = ref(false)

export const hasAvailableUpdate = computed(() => {
  const s = updateState.value
  if (!s || !s.release) return false
  if (s.phase === 'ready-to-install' || s.phase === 'downloading' || s.phase === 'verifying') return true
  return s.phase === 'available' && !s.ignored
})

export const isUpdateActive = computed(() => {
  const p = updateState.value?.phase
  return p === 'downloading' || p === 'verifying' || p === 'applying'
})

export const hasAvailableLibraryUpdate = computed(() => {
  if (catalogRefreshPending.value) return true
  const h = libraryState.value?.hotUpdate
  if (!h) return false
  return h.phase === 'available' || h.phase === 'downloading' || h.phase === 'verifying' || h.phase === 'applying'
})

export const isLibraryHotUpdating = computed(() => {
  const p = libraryState.value?.hotUpdate?.phase
  return catalogRefreshPending.value || p === 'downloading' || p === 'verifying' || p === 'applying'
})

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

function schedulePoll(retry = false) {
  stopPolling()
  pollDelay = retry ? Math.min(pollDelay * 2, 8000) : 450
  pollTimer = setTimeout(() => {
    void pollUpdateStatus()
  }, pollDelay)
}

function receiveUpdateStatus(next: UpdateState) {
  updateState.value = next
  updateRequestError.value = ''
  if (isUpdateActive.value) schedulePoll()
  else stopPolling()
}

function stopLibPolling() {
  if (libPollTimer) {
    clearTimeout(libPollTimer)
    libPollTimer = null
  }
}

function scheduleLibPoll(retry = false) {
  stopLibPolling()
  libPollDelay = retry ? Math.min(libPollDelay * 2, 8000) : 450
  libPollTimer = setTimeout(() => {
    void pollLibraryStatus()
  }, libPollDelay)
}

export async function pollUpdateStatus() {
  const previous = updateState.value
  try {
    const next = await api<UpdateState>('/api/update')
    // A slow status read must not undo a newer action or a completed download.
    if (previous === updateState.value) receiveUpdateStatus(next)
  } catch (e) {
    if (previous !== updateState.value) return
    updateRequestError.value = messageOf(e)
    if (isUpdateActive.value) schedulePoll(true)
  }
}

// A completed installation still needs a successful read of the new catalog.
// Retry only the read, never the installation request.
async function refreshInstalledCatalog() {
  if (refreshingCatalog) return
  refreshingCatalog = true
  try {
    const catStatus = await reloadCatalog()
    catalogRefreshPending.value = false
    libraryRequestError.value = ''
    stopLibPolling()
    libPollDelay = 450
    notify(
      silentHotUpdatePending
        ? t(
            `已自动完成素材库索引热更新（共 ${catStatus.ready} 个可导出模型）`,
            `Catalog hot-update completed (${catStatus.ready} exportable models)`,
          )
        : t(
            `素材库热更新已生效（共 ${catStatus.ready} 个可导出模型）`,
            `Library hot-update applied (${catStatus.ready} exportable models)`,
          ),
    )
    silentHotUpdatePending = false
  } catch (e) {
    libraryRequestError.value =
      t('暂时无法读取新素材索引，正在重试。', 'Unable to read updated catalog yet, retrying. ') + messageOf(e)
    scheduleLibPoll(true)
  } finally {
    refreshingCatalog = false
  }
}

async function receiveLibraryStatus(next: LibraryPackStatus) {
  const previous = libraryState.value?.hotUpdate?.phase
  libraryState.value = next
  libraryRequestError.value = ''
  const phase = next.hotUpdate?.phase
  if (phase === 'done' && previous !== 'done') catalogRefreshPending.value = true
  if (catalogRefreshPending.value) await refreshInstalledCatalog()
  else if (isLibraryHotUpdating.value) scheduleLibPoll()
  else if (phase === 'error') silentHotUpdatePending = false
}

export async function pollLibraryStatus() {
  if (catalogRefreshPending.value) return refreshInstalledCatalog()
  try {
    await receiveLibraryStatus(await api<LibraryPackStatus>('/api/model-pack'))
  } catch (e) {
    libraryRequestError.value = messageOf(e)
    if (isLibraryHotUpdating.value) scheduleLibPoll(true)
  }
}

export async function checkLibraryHotUpdate(force = true) {
  libraryBusy.value = true
  libraryRequestError.value = ''
  try {
    await receiveLibraryStatus(await api<LibraryPackStatus>('/api/model-pack/check', { force }))
    return libraryState.value
  } catch (e) {
    libraryRequestError.value = messageOf(e)
    return null
  } finally {
    libraryBusy.value = false
  }
}

export async function startLibraryHotUpdate(options?: { silent?: boolean }) {
  const silent = Boolean(options?.silent)
  silentHotUpdatePending = silent
  libraryBusy.value = true
  libraryRequestError.value = ''
  try {
    await receiveLibraryStatus(await api<LibraryPackStatus>('/api/model-pack/hot-update', {}))
  } catch (e) {
    silentHotUpdatePending = false
    if (!silent) libraryRequestError.value = messageOf(e)
  } finally {
    libraryBusy.value = false
  }
}

export async function checkForUpdates(force = true) {
  updateBusy.value = true
  updateRequestError.value = ''
  try {
    const [appRes] = await Promise.all([
      api<UpdateState>('/api/update/check', { force }),
      checkLibraryHotUpdate(force).catch(() => null),
    ])
    receiveUpdateStatus(appRes)
    return updateState.value
  } catch (e) {
    updateRequestError.value = messageOf(e)
    return null
  } finally {
    updateBusy.value = false
  }
}

export async function initAutoUpdateCheck() {
  if (autoChecked) return
  autoChecked = true
  try {
    const initial = await api<UpdateState>('/api/update')
    if (updateState.value || updateBusy.value) return
    receiveUpdateStatus(initial)
    if (!initial.settings.autoCheck) return
    const startupState = updateState.value
    // Reopening the editor must not reset a download or a prepared package.
    const [checked, libChecked] = await Promise.all([
      isUpdateActive.value || initial.phase === 'ready-to-install'
        ? null
        : api<UpdateState>('/api/update/check', { force: false }).catch(() => null),
      api<LibraryPackStatus>('/api/model-pack/check', { force: false }).catch(() => null),
    ])
    let shouldOpenDialog = false
    if (checked && updateState.value === startupState) {
      receiveUpdateStatus(checked)
      if (checked.phase === 'available' && !checked.ignored && checked.release) {
        notify(t(`发现新版本 ${checked.release.version}`, `New version available: ${checked.release.version}`))
        shouldOpenDialog = true
      }
    }
    if (libChecked) {
      await receiveLibraryStatus(libChecked)
      const hot = libChecked.hotUpdate
      if (hot?.phase === 'available' && hot.hasUpdate) {
        if (hot.catalogOnly && hot.downloadBytes > 0 && hot.downloadBytes <= SILENT_CATALOG_MAX_BYTES) {
          void startLibraryHotUpdate({ silent: true })
        } else {
          const mb = (hot.downloadBytes / (1024 * 1024)).toFixed(1)
          const kind = hot.catalogOnly ? t('索引热更', 'catalog hot-update') : t('增量素材更新', 'library patch')
          notify(t(`发现素材库${kind}（约 ${mb} MB）`, `Library ${kind} available (~${mb} MB)`))
          shouldOpenDialog = true
        }
      }
    }
    if (shouldOpenDialog && !ui.dialog) {
      ui.dialog = 'update'
    }
  } catch {
    // Silent failure on startup background check (offline / rate-limited)
  }
}

export async function patchUpdateSettings(patch: Partial<Pick<UpdateSettings, 'autoCheck' | 'enablePreview' | 'ignoreVersion'>>) {
  updateBusy.value = true
  updateRequestError.value = ''
  try {
    receiveUpdateStatus(await api<UpdateState>('/api/update/settings', patch))
    return updateState.value
  } catch (e) {
    updateRequestError.value = messageOf(e)
    return null
  } finally {
    updateBusy.value = false
  }
}

export async function startUpdateDownload() {
  updateBusy.value = true
  updateRequestError.value = ''
  try {
    receiveUpdateStatus(await api<UpdateState>('/api/update/download', {}))
  } catch (e) {
    updateRequestError.value = messageOf(e)
  } finally {
    updateBusy.value = false
  }
}

export async function applyUpdateAndRestart() {
  updateBusy.value = true
  updateRequestError.value = ''
  try {
    if (window.flushStudioForClose) {
      const saved = await window.flushStudioForClose()
      if (!saved) {
        updateRequestError.value = t(
          '有未保存的工程修改未能自动保存，请先手动保存后再重启安装。',
          'Some unsaved edits could not be auto-saved. Please save manually before restarting.',
        )
        return
      }
    }
    updateState.value = await api<UpdateState>('/api/update/apply', {})
    notify(t('正在退出并安装更新，软件将自动重启...', 'Exiting to install update; the app will restart automatically...'))
    setTimeout(() => {
      window.close()
    }, 250)
  } catch (e) {
    updateRequestError.value = messageOf(e)
  } finally {
    updateBusy.value = false
  }
}
