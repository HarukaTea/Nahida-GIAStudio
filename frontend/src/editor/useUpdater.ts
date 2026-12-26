import { computed, ref } from 'vue'
import { api, messageOf } from '../api/client'
import type { UpdateState, UpdateSettings } from '../types'
import { notify } from './useEditorStore'

export const updateState = ref<UpdateState | null>(null)
export const updateRequestError = ref('')
export const updateBusy = ref(false)

let pollTimer: ReturnType<typeof setTimeout> | null = null
let autoChecked = false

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

export async function pollUpdateStatus() {
  try {
    updateState.value = await api<UpdateState>('/api/update')
    updateRequestError.value = ''
    if (isUpdateActive.value) schedulePoll()
  } catch (e) {
    updateRequestError.value = messageOf(e)
  }
}

export async function checkForUpdates(force = true) {
  updateBusy.value = true
  updateRequestError.value = ''
  try {
    updateState.value = await api<UpdateState>('/api/update/check', { force })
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
    const checked = await api<UpdateState>('/api/update/check', { force: false })
    updateState.value = checked
    if (checked.phase === 'available' && !checked.ignored && checked.release) {
      notify(`发现新版本 ${checked.release.version}，可点击顶栏查看更新`)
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
