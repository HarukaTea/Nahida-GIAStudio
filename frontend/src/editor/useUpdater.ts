import { computed, ref } from 'vue'
import { api, messageOf } from '../api/client'
import type { LibraryPackStatus, UpdateSettings, UpdateState } from '../types'
import { notify, reloadCatalog, ui } from './useEditorStore'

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
  const h = libraryState.value?.hotUpdate
  if (!h) return false
  return h.phase === 'available' || h.phase === 'downloading' || h.phase === 'verifying' || h.phase === 'applying'
})

export const isLibraryHotUpdating = computed(() => {
  const p = libraryState.value?.hotUpdate?.phase
  return p === 'downloading' || p === 'verifying' || p === 'applying'
})

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

function schedulePoll() {
  stopPolling()
  pollTimer = setTimeout(() => {
    void pollUpdateStatus()
  }, 450)
}

function stopLibPolling() {
  if (libPollTimer) {
    clearTimeout(libPollTimer)
    libPollTimer = null
  }
}

function scheduleLibPoll() {
  stopLibPolling()
  libPollTimer = setTimeout(() => {
    void pollLibraryStatus()
  }, 450)
}

export async function pollUpdateStatus() {
  try {
    updateState.value = await api<UpdateState>('/api/update')
    updateRequestError.value = ''
    if (isUpdateActive.value) schedulePoll()
  } catch (e) {
    updateRequestError.value = messageOf(e)
  }
}

export async function pollLibraryStatus() {
  try {
    const prevPhase = libraryState.value?.hotUpdate?.phase
    libraryState.value = await api<LibraryPackStatus>('/api/model-pack')
    libraryRequestError.value = ''
    const nextPhase = libraryState.value.hotUpdate?.phase
    if (isLibraryHotUpdating.value) {
      scheduleLibPoll()
    } else if (nextPhase === 'done' && prevPhase !== 'done') {
      const wasSilent = silentHotUpdatePending
      silentHotUpdatePending = false
      const catStatus = await reloadCatalog()
      notify(
        wasSilent
          ? `已自动完成素材库索引热更新（共 ${catStatus.ready} 个可导出模型）`
          : `素材库热更新已生效（共 ${catStatus.ready} 个可导出模型）`,
      )
    } else if (nextPhase === 'error') {
      silentHotUpdatePending = false
    }
  } catch (e) {
    libraryRequestError.value = messageOf(e)
  }
}

export async function checkLibraryHotUpdate(force = true) {
  libraryBusy.value = true
  libraryRequestError.value = ''
  try {
    libraryState.value = await api<LibraryPackStatus>('/api/model-pack/check', { force })
    if (isLibraryHotUpdating.value) scheduleLibPoll()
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
    libraryState.value = await api<LibraryPackStatus>('/api/model-pack/hot-update', {})
    if (isLibraryHotUpdating.value) {
      scheduleLibPoll()
    } else if (libraryState.value.hotUpdate?.phase === 'done') {
      silentHotUpdatePending = false
      const catStatus = await reloadCatalog()
      notify(
        silent
          ? `已自动完成素材库索引热更新（共 ${catStatus.ready} 个可导出模型）`
          : `素材库热更新已生效（共 ${catStatus.ready} 个可导出模型）`,
      )
    }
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
    updateState.value = appRes
    if (isUpdateActive.value) schedulePoll()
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
    updateState.value = initial
    if (!initial.settings.autoCheck) return
    const [checked, libChecked] = await Promise.all([
      api<UpdateState>('/api/update/check', { force: false }).catch(() => null),
      api<LibraryPackStatus>('/api/model-pack/check', { force: false }).catch(() => null),
    ])
    let shouldOpenDialog = false
    if (checked) {
      updateState.value = checked
      if (checked.phase === 'available' && !checked.ignored && checked.release) {
        notify(`发现新版本 ${checked.release.version}`)
        shouldOpenDialog = true
      }
    }
    if (libChecked) {
      libraryState.value = libChecked
      const hot = libChecked.hotUpdate
      if (hot?.phase === 'available' && hot.hasUpdate) {
        if (hot.catalogOnly && hot.downloadBytes > 0 && hot.downloadBytes <= SILENT_CATALOG_MAX_BYTES) {
          void startLibraryHotUpdate({ silent: true })
        } else {
          const mb = (hot.downloadBytes / (1024 * 1024)).toFixed(1)
          const kind = hot.catalogOnly ? '索引热更' : '增量素材更新'
          notify(`发现素材库${kind}（约 ${mb} MB）`)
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
    updateState.value = await api<UpdateState>('/api/update/settings', patch)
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
    updateState.value = await api<UpdateState>('/api/update/download', {})
    if (isUpdateActive.value) schedulePoll()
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
        updateRequestError.value = '有未保存的工程修改未能自动保存，请先手动保存后再重启安装。'
        return
      }
    }
    updateState.value = await api<UpdateState>('/api/update/apply', {})
    notify('正在退出并安装更新，软件将自动重启...')
    setTimeout(() => {
      window.close()
    }, 250)
  } catch (e) {
    updateRequestError.value = messageOf(e)
  } finally {
    updateBusy.value = false
  }
}
