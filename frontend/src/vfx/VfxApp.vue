<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, shallowRef, toRaw, watch } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import { download, messageOf, safeName } from '../api/client'
import { VfxViewportEngine } from './VfxViewportEngine'
import { vfxApi, type GiaExportResult, type GiaStatus, type VfxBootData, type VfxQueueItem } from './vfxApi'
import type {
  VfxCatalogItem,
  VfxEnvPreset,
  VfxHierarchyItem,
  VfxNode,
  VfxPackage,
  VfxPlaybackTelemetry,
  VfxTag,
} from './types'

const emit = defineEmits<{ (e: 'request-install'): void }>()
const canvasHost = ref<HTMLElement | null>(null)
const exportDialog = ref<HTMLDialogElement | null>(null)
let engine: VfxViewportEngine | null = null
let mediaRecorder: MediaRecorder | null = null

const boot = ref<VfxBootData | null>(null)
const items = ref<(VfxCatalogItem & { favorite?: boolean })[]>([])
const totalCount = ref(0)
const loadingList = ref(false)
const catalogError = ref('')
const libraryQuery = ref('')
let reloading = false
const loadingVfx = ref(false)
const toasts = ref<{ id: number; text: string; error?: boolean }[]>([])
let nextToastId = 1

// Studio Ribbon & Dock Layout (matches NahidaGIAStudio exactly)
const ribbonTab = ref<'home' | 'playback' | 'view'>('home')
const docks = reactive({ toolbox: true, explorer: true, properties: true })
const layout = reactive({ toolboxHeight: 270, sceneWidth: 324, explorerHeight: 42 })
const draggingSplitter = ref<string | null>(null)

const paneStyle = computed(() => ({
  '--toolbox-height': `${layout.toolboxHeight}px`,
  '--scene-width': `${layout.sceneWidth}px`,
  '--explorer-height': `${layout.explorerHeight}%`,
}))

function startSplit(kind: 'toolbox' | 'scene' | 'explorer', e: PointerEvent) {
  const target = e.currentTarget as HTMLElement
  target.setPointerCapture(e.pointerId)
  draggingSplitter.value = kind
  const startX = e.clientX
  const startY = e.clientY
  const initT = layout.toolboxHeight
  const initS = layout.sceneWidth
  const initE = layout.explorerHeight
  const sceneEl = document.getElementById('scene-panel')
  const sceneH = sceneEl?.clientHeight || 600

  const onMove = (ev: PointerEvent) => {
    if (kind === 'toolbox') {
      layout.toolboxHeight = Math.max(150, Math.min(540, initT - (ev.clientY - startY)))
    } else if (kind === 'scene') {
      layout.sceneWidth = Math.max(240, Math.min(480, initS - (ev.clientX - startX)))
    } else if (kind === 'explorer') {
      const pct = initE + ((ev.clientY - startY) / Math.max(200, sceneH)) * 100
      layout.explorerHeight = Math.max(18, Math.min(78, Math.round(pct)))
    }
  }
  const onUp = () => {
    draggingSplitter.value = null
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onUp)
  }
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onUp)
}

function resetLayout() {
  docks.toolbox = true
  docks.explorer = true
  docks.properties = true
  layout.toolboxHeight = 270
  layout.sceneWidth = 324
  layout.explorerHeight = 42
}

// Library Filters
const query = ref('')
const selectedTags = ref<number[]>([])
const selectedGroup = ref('')
const loopMode = ref<'all' | 'loop' | 'once'>('all')
const readyOnly = ref(true)
const favOnly = ref(false)
const sortBy = ref('ready_id')
const viewMode = ref<'grid' | 'list'>('grid')
const showAllTags = ref(false)
const nodeFilter = ref('')

// Viewport state
const envPreset = ref<VfxEnvPreset>('studio-dark')
const bloomEnabled = ref(true)
const bloomStrength = ref(0.75)
const showGrid = ref(true)
const showCharRef = ref(false)
const recording = ref(false)
const finishingRecording = ref(false)

// Active VFX & Inspector
const selectedMeta = ref<VfxCatalogItem | null>(null)
const activePkg = ref<VfxPackage | null>(null)
// An in-progress recording must remain stoppable even if the next selection has no preview.
const canToggleRecording = computed(() => !finishingRecording.value && (recording.value || !!activePkg.value))
const hierarchy = ref<VfxHierarchyItem[]>([])
const selectedNodePath = ref('0')
const propTab = ref<'params' | 'materials' | 'queue'>('params')

const telemetry = reactive<VfxPlaybackTelemetry>({
  time: 0,
  duration: 0,
  playing: false,
  speed: 1,
  loopOverride: true,
  totalParticles: 0,
  emitterCount: 0,
  fps: 60,
})

// Favorites, GIA Queue & Calibration
const favorites = ref<string[]>([])
const queue = ref<VfxQueueItem[]>([])
const giaStatus = ref<GiaStatus | null>(null)
const giaPkgName = ref('MiliastraVFX')
const giaShowMarker = ref(false)
const exportingGia = ref(false)
const queuePackageName = computed(() => giaPkgName.value || 'MiliastraVFX')
const completedExport = shallowRef<{
  result: GiaExportResult
  item: VfxCatalogItem | null
  packageName: string
  showMarker: boolean
} | null>(null)
const lastExport = computed(() => {
  const done = completedExport.value
  if (!done || done.showMarker !== giaShowMarker.value) return null
  if (done.item ? done.item !== selectedMeta.value : done.packageName !== queuePackageName.value) return null
  return done.result
})
const calEffectId = ref('')
const calibrating = ref(false)
const giaBusy = computed(() => calibrating.value || exportingGia.value)

function notify(text: string, error = false) {
  const id = nextToastId++
  toasts.value.push({ id, text, error })
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }, 2800)
}

const groupedTags = computed(() => {
  const map = new Map<string, VfxTag[]>()
  for (const t of boot.value?.tags || []) {
    if (!map.has(t.group)) map.set(t.group, [])
    map.get(t.group)!.push(t)
  }
  return [...map.entries()]
})

const quickElementTags = computed(() => (boot.value?.tags || []).filter((t) => t.id >= 1 && t.id <= 18))

const filteredHierarchy = computed(() => {
  const q = nodeFilter.value.trim().toLowerCase()
  if (!q) return hierarchy.value
  return hierarchy.value.filter((h) => h.name.toLowerCase().includes(q))
})

const selectedNodeData = computed<VfxNode | null>(() => {
  if (!activePkg.value) return null
  const parts = selectedNodePath.value.split('/').slice(1).map(Number)
  let cur: VfxNode = activePkg.value.root
  for (const idx of parts) {
    if (!cur.children || !cur.children[idx]) return cur
    cur = cur.children[idx]
  }
  return cur
})

const materialEntries = computed(() => Object.entries(activePkg.value?.materials || {}))

const isCurrentFav = computed(() =>
  selectedMeta.value ? favorites.value.includes(selectedMeta.value.effectName) : false,
)

let searchDebounce: number | undefined
let catalogRequest: AbortController | undefined
let effectRequest: AbortController | undefined
let disposed = false
async function fetchCatalog(append = false) {
  if (disposed || (append && loadingList.value)) return
  window.clearTimeout(searchDebounce)
  catalogRequest?.abort()
  const request = catalogRequest = new AbortController()
  loadingList.value = true
  catalogError.value = ''
  try {
    const res = await vfxApi.catalog({
      q: query.value,
      tags: selectedTags.value,
      group: selectedGroup.value,
      loop: loopMode.value,
      readyOnly: readyOnly.value,
      favOnly: favOnly.value,
      sort: sortBy.value,
      offset: append ? items.value.length : 0,
      limit: 60,
    }, request.signal)
    if (request.signal.aborted) return
    totalCount.value = res.total
    items.value = append ? [...items.value, ...res.items] : res.items
    return true
  } catch (err) {
    if (request.signal.aborted) return
    if (append) {
      notify(messageOf(err), true)
    } else {
      // The previous rows belong to a different query and cannot supply a pagination offset.
      items.value = []
      totalCount.value = 0
      catalogError.value = messageOf(err) || '本机服务连接失败'
    }
  } finally {
    if (!request.signal.aborted) loadingList.value = false
  }
}

watch([query, selectedGroup, loopMode, readyOnly, favOnly, sortBy], () => {
  catalogRequest?.abort()
  loadingList.value = true
  window.clearTimeout(searchDebounce)
  searchDebounce = window.setTimeout(() => void fetchCatalog(false), 120)
}, { flush: 'sync' })

function toggleTag(id: number) {
  const idx = selectedTags.value.indexOf(id)
  if (idx >= 0) selectedTags.value.splice(idx, 1)
  else selectedTags.value.push(id)
  void fetchCatalog(false)
}

function clearFilters() {
  query.value = ''
  selectedTags.value = []
  selectedGroup.value = ''
  loopMode.value = 'all'
  favOnly.value = false
  void fetchCatalog(false)
}

async function selectEffect(item: VfxCatalogItem) {
  if (disposed) return
  effectRequest?.abort()
  const request = effectRequest = new AbortController()
  engine?.clearVfx()
  activePkg.value = null
  hierarchy.value = []
  selectedNodePath.value = '0'
  selectedMeta.value = item
  loadingVfx.value = item.hasVfx
  if (!item.hasVfx) {
    notify('该特效暂未解包实时数据，仅显示官方缩略图与属性')
    return
  }
  try {
    const res = await vfxApi.effect(item.effectName, request.signal)
    if (request.signal.aborted || !engine) return
    const loaded = await engine.loadVfx(res.package)
    if (request.signal.aborted) return
    activePkg.value = res.package
    hierarchy.value = loaded
    void vfxApi.pushRecent(item.effectName).catch(() => {})
  } catch (err) {
    if (request.signal.aborted) return
    engine?.clearVfx()
    notify(`加载特效失败: ${(err as Error).message}`, true)
  } finally {
    if (!request.signal.aborted) loadingVfx.value = false
  }
}

// Each write returns a full list. Serialize writes so a slow reply cannot erase later edits.
let favoriteWrites = Promise.resolve(true)
function toggleFav(item: VfxCatalogItem) {
  favoriteWrites = favoriteWrites.then(async () => {
    const next = !favorites.value.includes(item.effectName)
    const res = await vfxApi.setFavorite(item.effectName, next)
    favorites.value = res.favorites
    if (favOnly.value) void fetchCatalog(false)
    notify(next ? `已收藏「${item.name}」` : `已取消收藏「${item.name}」`)
    return true
  }).catch((err) => {
    notify(`收藏保存失败：${err.message}`, true)
    return false
  })
}

let queueWrites = Promise.resolve(true)
let pendingQueueWrites = 0
let discardQueueOnLeave = false
const queueError = ref('')
const retryingQueue = ref(false)
const axisDrafts = reactive<Record<string, string>>({})
const axisKey = (uid: string, field: string, axis: number) => `${uid}:${field}:${axis}`
function editQueue(change: (rows: VfxQueueItem[]) => void, message?: string) {
  pendingQueueWrites++
  discardQueueOnLeave = false
  queueWrites = queueWrites.then(async () => {
    const next = structuredClone(toRaw(queue.value))
    try {
      change(next)
    } catch (err) {
      notify((err as Error).message, true)
      return !queueError.value
    }
    if (!completedExport.value?.item) completedExport.value = null
    try {
      const res = await vfxApi.saveQueue(next)
      queue.value = res.queue
      queueError.value = ''
      if (message) notify(message)
      return true
    } catch (err) {
      // Keep the attempted changes as a local draft. The next edit or retry saves all of them.
      queue.value = next
      queueError.value = (err as Error).message || '本机服务连接失败'
      notify(`队列保存失败：${queueError.value}`, true)
      return false
    }
  }).finally(() => { pendingQueueWrites-- })
  return queueWrites
}

async function retryQueueSave() {
  if (retryingQueue.value) return
  retryingQueue.value = true
  try {
    await editQueue(() => {}, '特效队列已保存')
  } finally {
    retryingQueue.value = false
  }
}

function addToQueue(item: VfxCatalogItem) {
  editQueue((rows) => {
    if (rows.length >= 200) throw new Error('特效队列最多 200 项')
    rows.push({
      uid: crypto.randomUUID(),
      effectName: item.effectName,
      id: item.id,
      name: item.name,
      position: [0, 0, 0],
      rotation: [0, 0, 0],
      scale: [1, 1, 1],
    })
  }, `已加入 GIA 导出队列：${item.name} (#${item.id})`)
}

function removeQueueItem(uid: string) {
  editQueue((rows) => {
    const index = rows.findIndex((q) => q.uid === uid)
    if (index >= 0) rows.splice(index, 1)
  })
}

function setQueueAxis(item: VfxQueueItem, key: 'position' | 'scale', axis: number, event: Event) {
  const input = event.target as HTMLInputElement
  const draft = axisKey(item.uid, key, axis)
  const raw = input.value
  const value = input.valueAsNumber
  if (!Number.isFinite(value) || (key === 'scale' ? value < 0.001 || value > 1e4 : Math.abs(value) > 1e6)) {
    delete axisDrafts[draft]
    input.value = String(item[key][axis])
    return notify(key === 'scale' ? '缩放范围为 0.001 到 10000' : '位置超出允许范围', true)
  }
  editQueue((rows) => {
    const row = rows.find((q) => q.uid === item.uid)
    if (row) row[key][axis] = value
  }).then(() => {
    if (axisDrafts[draft] === raw) delete axisDrafts[draft]
  })
}

async function flushVfxEdits() {
  if (document.activeElement instanceof HTMLInputElement) document.activeElement.blur()
  // More edits can be queued while a slow save is in flight.
  while (true) {
    const queueSave = queueWrites, favoriteSave = favoriteWrites
    const saved = await Promise.all([queueSave, favoriteSave])
    if (queueSave === queueWrites && favoriteSave === favoriteWrites)
      return saved.every(Boolean) && !recording.value && !giaBusy.value
  }
}

async function goHome() {
  const saved = await flushVfxEdits()
  if (recording.value) return notify(finishingRecording.value ? '正在保存视频，请稍候' : '请先停止录制并保存视频', true)
  if (giaBusy.value) return notify('请等待 GIA 校准或导出完成', true)
  if (!saved && !window.confirm('特效队列或收藏未能保存。仍要返回首页吗？')) return
  discardQueueOnLeave = !saved
  window.location.assign('/')
}

function openExportDialog() {
  exportDialog.value?.showModal()
}

function closeExportDialog() {
  exportDialog.value?.close()
}

async function exportCurrentOrQueue(singleOnly: boolean) {
  if (giaBusy.value || disposed) return
  const item = singleOnly ? selectedMeta.value : null
  if (singleOnly && !item) return notify('请先选择特效', true)
  const queueSave = queueWrites
  const packageName = item ? `${item.name}_${item.id}` : queuePackageName.value
  const showMarker = giaShowMarker.value
  exportingGia.value = true
  try {
    if (!item) {
      if (!await queueSave || disposed) return
      // The dialog can be closed while the last coordinate edit is being saved.
      if (queueSave !== queueWrites || packageName !== queuePackageName.value || showMarker !== giaShowMarker.value) {
        return notify('队列或导出选项已更改，请确认后重新导出', true)
      }
      if (!queue.value.length) return notify('请先将特效加入 GIA 队列', true)
    }
    const items: VfxQueueItem[] = item ? [{
      uid: 'single', effectName: item.effectName, id: item.id, name: item.name,
      position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1],
    }] : queue.value
    completedExport.value = null
    const res = await vfxApi.exportGia({ items, packageName, showMarker })
    if (disposed) return
    if (item || queueSave === queueWrites) completedExport.value = { result: res, item, packageName, showMarker }
    const mode = res.nativeEffectComponentInjected ? '已写入特效组件' : '仅静态锚点，特效清单见 ZIP'
    notify(lastExport.value ? `已导出 ${res.giaFile}（${mode}）` : `已导出 ${res.giaFile}，未包含后续更改`)
    const a = document.createElement('a')
    a.href = res.giaUrl
    a.download = res.giaFile
    a.click()
  } catch (err) {
    notify(`导出 GIA 失败: ${(err as Error).message}`, true)
  } finally {
    exportingGia.value = false
  }
}

async function onCalibrateFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || giaBusy.value) return
  const eid = Number(calEffectId.value)
  if (!Number.isInteger(eid) || eid <= 0) {
    notify('请先输入样本中挂接的已知特效 ID（正整数）', true)
    return
  }
  calibrating.value = true
  try {
    const buf = await file.arrayBuffer()
    const bytes = new Uint8Array(buf)
    let bin = ''
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
    const res = await vfxApi.calibrateGia(eid, btoa(bin))
    giaStatus.value = res.giaStatus
    completedExport.value = null
    notify('原生特效组件校准成功！后续导出的 .gia 将直接注入原生特效组件')
  } catch (err) {
    notify(`校准失败: ${(err as Error).message}`, true)
  } finally {
    calibrating.value = false
  }
}

async function reloadLibrary() {
  if (reloading || disposed) return
  reloading = true
  const previous = selectedMeta.value
  try {
    const res = await vfxApi.reload(previous?.effectName)
    if (disposed) return
    if (boot.value) {
      boot.value.stats = res.stats
      boot.value.sourceGroups = res.sourceGroups
      boot.value.gameVersion = res.gameVersion
      boot.value.tags = res.tags
    }
    if (!res.sourceGroups.some((g) => g.name === selectedGroup.value)) selectedGroup.value = ''
    selectedTags.value = selectedTags.value.filter(id => res.tags.some(t => t.id === id))
    // Keep the current preview even if it is outside the active search results.
    const focus = previous === selectedMeta.value ? res.selected : selectedMeta.value
    effectRequest?.abort()
    libraryQuery.value = '?refresh=' + Date.now()
    engine?.resetLibrary(libraryQuery.value)
    selectedMeta.value = null
    activePkg.value = null
    hierarchy.value = []
    loadingVfx.value = false
    if (focus) void selectEffect(focus)
    if (!await fetchCatalog(false) || disposed) return
    if (!selectedMeta.value) {
      const first = items.value.find(x => x.hasVfx) || items.value[0]
      if (first) void selectEffect(first)
    }
    notify(`已刷新特效库：${res.stats.readyEffects}/${res.stats.totalEffects} 实时可用`)
  } catch (err) {
    notify(`刷新失败: ${(err as Error).message}`, true)
  } finally {
    reloading = false
  }
}

function copyText(text: string, label: string) {
  void navigator.clipboard?.writeText(text)
  notify(`已复制${label}：${text}`)
}

function togglePlay() {
  if (!activePkg.value) return
  telemetry.playing = !telemetry.playing
  engine?.setPlaying(telemetry.playing)
}

function restartPlay() {
  if (!activePkg.value) return
  engine?.restart()
  telemetry.playing = true
}

function stepFrame() {
  engine?.stepOnce(1 / 30)
  telemetry.playing = false
}

function setSpeed(s: number) {
  telemetry.speed = s
  engine?.setSpeed(s)
}

function toggleLoop() {
  telemetry.loopOverride = !telemetry.loopOverride
  engine?.setLoopOverride(telemetry.loopOverride)
}

function onScrub(e: Event) {
  const t = Number((e.target as HTMLInputElement).value)
  telemetry.playing = false
  engine?.setPlaying(false)
  engine?.scrubTo(t)
}

function setEnv(p: VfxEnvPreset) {
  envPreset.value = p
  engine?.setEnvPreset(p)
}

function toggleBloom() {
  bloomEnabled.value = !bloomEnabled.value
  engine?.setBloom(bloomEnabled.value, bloomStrength.value)
}

function onBloomStrength(e: Event) {
  bloomStrength.value = Number((e.target as HTMLInputElement).value)
  engine?.setBloom(bloomEnabled.value, bloomStrength.value)
}

function toggleGrid() {
  showGrid.value = !showGrid.value
  engine?.setGridVisible(showGrid.value)
}

function toggleCharRef() {
  showCharRef.value = !showCharRef.value
  engine?.setCharRefVisible(showCharRef.value)
}

function toggleNodeVis(item: VfxHierarchyItem) {
  item.visible = !item.visible
  engine?.setNodeVisible(item.path, item.visible)
}

function capturePng() {
  if (!engine || !activePkg.value) return
  const url = engine.capturePngDataUrl()
  const a = document.createElement('a')
  a.href = url
  a.download = `${selectedMeta.value?.effectName || 'vfx'}.png`
  a.click()
  notify('已保存当前帧 PNG 截图')
}

function releaseRecorder() {
  if (mediaRecorder) {
    mediaRecorder.ondataavailable = mediaRecorder.onstop = mediaRecorder.onerror = null
    for (const track of mediaRecorder.stream.getTracks()) track.stop()
    mediaRecorder = null
  }
  recording.value = finishingRecording.value = false
}

function toggleRecordWebm() {
  if (!engine || !canToggleRecording.value) return
  let stream: MediaStream | undefined
  try {
    if (mediaRecorder) {
      // stop() returns before the final dataavailable and stop events arrive.
      finishingRecording.value = true
      if (mediaRecorder.state !== 'inactive') mediaRecorder.stop()
      return
    }
    const chunks: Blob[] = []
    const filename = safeName(selectedMeta.value?.effectName || 'vfx') + '.webm'
    const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp9') ? 'video/webm;codecs=vp9' : 'video/webm'
    stream = engine.getCanvas().captureStream(60)
    mediaRecorder = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 6_000_000 })
    mediaRecorder.ondataavailable = (ev) => { if (ev.data.size > 0) chunks.push(ev.data) }
    mediaRecorder.onerror = () => {
      releaseRecorder()
      notify('WebM 录制中断，请重新录制', true)
    }
    mediaRecorder.onstop = () => {
      releaseRecorder()
      if (!chunks.length) return notify('未录制到视频帧，请重新录制', true)
      download(new Blob(chunks), filename, 'video/webm')
      notify('已导出 60fps WebM 视频')
    }
    // Stream chunks as frames arrive. Without a timeslice Edge can emit a
    // nonempty WebM header even when stopped before encoding the first frame.
    mediaRecorder.start(250)
    recording.value = true
    engine.restart()
    notify('开始录制 60fps WebM...')
  } catch (err) {
    if (!mediaRecorder) stream?.getTracks().forEach(track => track.stop())
    releaseRecorder()
    notify('WebM 录制失败：' + messageOf(err), true)
  }
}

function beforeUnload(event: BeforeUnloadEvent) {
  // Reload can happen before a number input fires change, or while a save is queued.
  const draftChanged = queue.value.some(row => (['position', 'scale'] as const).some(field =>
    row[field].some((value, axis) => {
      const draft = axisDrafts[axisKey(row.uid, field, axis)]
      return draft !== undefined && (draft === '' || Number(draft) !== value)
    }),
  ))
  const unsaved = pendingQueueWrites || draftChanged || (queueError.value && !discardQueueOnLeave)
  discardQueueOnLeave = false
  if (!recording.value && !giaBusy.value && !unsaved) return
  event.preventDefault()
  event.returnValue = ''
}

function onKeyDown(e: KeyboardEvent) {
  if (e.target instanceof Element && e.target.closest('input,textarea,select')) return
  if (e.code === 'Space') { e.preventDefault(); togglePlay() }
  else if (e.key.toLowerCase() === 'r') { e.preventDefault(); restartPlay() }
  else if (e.key.toLowerCase() === 'f') { e.preventDefault(); engine?.resetCamera() }
  else if (e.key === '/') {
    e.preventDefault()
    docks.toolbox = true
    document.getElementById('asset-search')?.focus()
  }
}

function renderModeLabel(m?: number) {
  return ['公告板', '拉伸公告板', '水平公告板', '垂直公告板', '3D网格', '无渲染'][m ?? 0] ?? String(m)
}

function durationLabel(seconds: VfxCatalogItem['duration'], compact = false) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '时长未知'
  return `${compact ? seconds.toFixed(1) : seconds}s`
}

function costLabel(item: VfxCatalogItem, digits: number) {
  const memory = item.memoryCost == null ? '—' : `${(item.memoryCost / 1024).toFixed(digits)} KB`
  return `${item.loadCost ?? '—'} / ${memory}`
}

function blendLabel(floats: Record<string, number>) {
  const dst = Math.round(floats._DstBlendMode ?? floats._DstBlend ?? 10)
  return dst === 1 ? 'Additive 加法' : 'AlphaBlend 混合'
}

function colorCss(c?: number[]) {
  if (!c) return '#ffffff'
  const r = Math.round(Math.min(1, Math.max(0, c[0])) * 255)
  const g = Math.round(Math.min(1, Math.max(0, c[1])) * 255)
  const b = Math.round(Math.min(1, Math.max(0, c[2])) * 255)
  return `rgb(${r},${g},${b})`
}

onMounted(async () => {
  window.addEventListener('keydown', onKeyDown)
  window.addEventListener('beforeunload', beforeUnload)
  window.flushStudioForClose = flushVfxEdits
  if (canvasHost.value) {
    engine = new VfxViewportEngine(canvasHost.value, (t) => {
      Object.assign(telemetry, t)
      if (hierarchy.value.length > 0 && engine) {
        hierarchy.value = [...engine.getHierarchy()]
      }
    })
  }
  try {
    const b = await vfxApi.boot()
    if (disposed) return
    boot.value = b
    favorites.value = b.favorites || []
    queue.value = b.queue || []
    if (b.stateWarning) notify(b.stateWarning, true)
    giaStatus.value = b.giaStatus
    await fetchCatalog(false)
    const firstPlayable = items.value.find((x) => x.hasVfx) || items.value[0]
    if (firstPlayable && !selectedMeta.value) void selectEffect(firstPlayable)
  } catch (err) {
    notify(`初始化失败: ${(err as Error).message}`, true)
  }
})

onUnmounted(() => {
  disposed = true
  delete window.flushStudioForClose
  window.clearTimeout(searchDebounce)
  catalogRequest?.abort()
  effectRequest?.abort()
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('beforeunload', beforeUnload)
  releaseRecorder()
  engine?.dispose()
  engine = null
})
</script>

<template>
  <!-- Row 1: Studio TopBar (34px) -->
  <header class="topbar">
    <a class="home-back-link" href="/" title="返回功能选择首页" @click.prevent="goHome">
      <StudioIcon name="home" /><span>首页</span>
    </a>
    <button class="file-button" popovertarget="vfx-file-menu" aria-haspopup="menu">
      文件<span data-icon="chevronDown"><StudioIcon name="chevronDown" /></span>
    </button>
    <div class="quick-access">
      <button @click="restartPlay" title="重播特效 R"><StudioIcon name="rotate" /></button>
      <button @click="engine?.resetCamera()" title="重置视角 F"><StudioIcon name="focus" /></button>
      <button @click="reloadLibrary" title="刷新特效库"><StudioIcon name="layers" /></button>
    </div>
    <div role="tablist" aria-label="功能区" class="ribbon-tabs">
      <button role="tab" :aria-selected="ribbonTab === 'home'" @click="ribbonTab = 'home'">主页</button>
      <button role="tab" :aria-selected="ribbonTab === 'playback'" @click="ribbonTab = 'playback'">播放与录制</button>
      <button role="tab" :aria-selected="ribbonTab === 'view'" @click="ribbonTab = 'view'">视图</button>
    </div>
    <div class="project-title">
      <i class="dot" :class="{ dirty: queue.length > 0 }"></i>
      <input v-model="giaPkgName" :disabled="exportingGia" aria-label="导出包名称" maxlength="120" />
      <span id="save-state" v-if="boot">
        千星 {{ boot.gameVersion }} · {{ boot.stats.readyEffects }}/{{ boot.stats.totalEffects }} 实时特效
      </span>
    </div>
    <nav>
      <button id="export" class="primary" :disabled="exportingGia" @click="openExportDialog">
        <StudioIcon name="download" />导出 GIA{{ queue.length ? ` (${queue.length})` : '' }}
      </button>
    </nav>
  </header>

  <div id="vfx-file-menu" popover class="studio-menu" role="menu">
    <button role="menuitem" @click="reloadLibrary"><StudioIcon name="layers" />刷新本地特效库</button>
    <button role="menuitem" :disabled="!activePkg" @click="capturePng"><StudioIcon name="export" />保存当前帧 PNG</button>
    <button role="menuitem" :disabled="!canToggleRecording" @click="toggleRecordWebm"><StudioIcon name="clock" />{{ recording ? '停止录制 WebM' : '录制 60fps WebM' }}</button>
    <hr />
    <button role="menuitem" @click="openExportDialog"><StudioIcon name="download" />导出千星 GIA...</button>
  </div>

  <!-- Row 2: Studio RibbonBar (66px) -->
  <div class="ribbon">
    <section :hidden="ribbonTab !== 'home'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: telemetry.playing }" @click="togglePlay" title="播放/暂停 Space">
            <StudioIcon name="clock" />{{ telemetry.playing ? '暂停' : '播放' }}
          </button>
          <button @click="restartPlay" title="重播 R">
            <StudioIcon name="rotate" />重播
          </button>
          <button @click="stepFrame" title="单步前进 1 帧">
            <StudioIcon name="chevronRight" />单步
          </button>
          <button :class="{ active: telemetry.loopOverride }" :aria-pressed="telemetry.loopOverride" @click="toggleLoop">
            <StudioIcon name="undo" />循环重播
          </button>
        </div>
        <span class="group-label">播放控制</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: envPreset === 'studio-dark' }" @click="setEnv('studio-dark')">
            <StudioIcon name="shadeSolid" />暗影
          </button>
          <button :class="{ active: envPreset === 'studio-gray' }" @click="setEnv('studio-gray')">
            <StudioIcon name="shadeMaterial" />中性灰
          </button>
          <button :class="{ active: envPreset === 'teyvat-day' }" @click="setEnv('teyvat-day')">
            <StudioIcon name="shadeRendered" />昼景
          </button>
          <button :class="{ active: envPreset === 'teyvat-night' }" @click="setEnv('teyvat-night')">
            <StudioIcon name="shadeToon" />星夜
          </button>
        </div>
        <span class="group-label">背景环境</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: bloomEnabled }" :aria-pressed="bloomEnabled" @click="toggleBloom">
            <StudioIcon name="sun" />泛光
          </button>
          <button :class="{ active: showGrid }" :aria-pressed="showGrid" @click="toggleGrid">
            <StudioIcon name="grid" />网格
          </button>
          <button :class="{ active: showCharRef }" :aria-pressed="showCharRef" @click="toggleCharRef">
            <StudioIcon name="wirecylinder" />角色比例
          </button>
          <button @click="engine?.resetCamera()" title="重置相机 F">
            <StudioIcon name="focus" />聚焦
          </button>
        </div>
        <span class="group-label">视口辅助</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :disabled="!selectedMeta" @click="selectedMeta && addToQueue(selectedMeta)">
            <StudioIcon name="plusCircle" />加入 GIA
          </button>
          <button :disabled="!selectedMeta || giaBusy" @click="exportCurrentOrQueue(true)">
            <StudioIcon name="download" />单特效导出
          </button>
          <button :disabled="!activePkg" @click="capturePng">
            <StudioIcon name="export" />截图 PNG
          </button>
          <button :class="{ active: recording }" :disabled="!canToggleRecording" @click="toggleRecordWebm">
            <StudioIcon name="clock" />{{ recording ? '停止录制' : '录制视频' }}
          </button>
        </div>
        <span class="group-label">采集与导出</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: docks.toolbox }" :aria-pressed="docks.toolbox" @click="docks.toolbox = !docks.toolbox">
            <StudioIcon name="toolbox" />特效库
          </button>
          <button :class="{ active: docks.explorer }" :aria-pressed="docks.explorer" @click="docks.explorer = !docks.explorer">
            <StudioIcon name="explorer" />层级树
          </button>
          <button :class="{ active: docks.properties }" :aria-pressed="docks.properties" @click="docks.properties = !docks.properties">
            <StudioIcon name="sliders" />属性
          </button>
        </div>
        <span class="group-label">面板</span>
      </div>
    </section>

    <section :hidden="ribbonTab !== 'playback'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button v-for="s in [0.25, 0.5, 1, 1.5, 2]" :key="s" :class="{ active: telemetry.speed === s }" @click="setSpeed(s)">
            <StudioIcon name="clock" />{{ s }}x
          </button>
        </div>
        <span class="group-label">播放倍速</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button :disabled="!activePkg" @click="capturePng"><StudioIcon name="export" />PNG 截图</button>
          <button :class="{ active: recording }" :disabled="!canToggleRecording" @click="toggleRecordWebm">
            <StudioIcon name="clock" />{{ recording ? '停止录制' : '60fps WebM' }}
          </button>
        </div>
        <span class="group-label">画面录制</span>
      </div>
    </section>

    <section :hidden="ribbonTab !== 'view'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: docks.toolbox }" @click="docks.toolbox = !docks.toolbox"><StudioIcon name="toolbox" />特效库</button>
          <button :class="{ active: docks.explorer }" @click="docks.explorer = !docks.explorer"><StudioIcon name="explorer" />层级树</button>
          <button :class="{ active: docks.properties }" @click="docks.properties = !docks.properties"><StudioIcon name="sliders" />属性</button>
          <button @click="resetLayout"><StudioIcon name="layout" />重置布局</button>
        </div>
        <span class="group-label">窗口</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button @click="engine?.snapView('iso')"><StudioIcon name="cube" />总览</button>
          <button @click="engine?.snapView('top')"><StudioIcon name="layers" />俯视</button>
          <button @click="engine?.snapView('front')"><StudioIcon name="front" />正视</button>
          <button @click="engine?.snapView('right')"><StudioIcon name="right" />右视</button>
        </div>
        <span class="group-label">视角预设</span>
      </div>
    </section>
  </div>

  <!-- Row 3: Studio Workspace (Center Top Viewport + Bottom Toolbox | Right Explorer + Properties) -->
  <main class="workspace" :style="paneStyle">
    <div class="center-column">
      <!-- Top: 3D Real-Time VFX Viewport -->
      <section class="viewport-wrap">
        <div class="document-bar">
          <div class="document-tabs" role="tablist">
            <div class="document-tab" role="tab" aria-selected="true" v-if="selectedMeta">
              <StudioIcon name="sun" />
              <span class="tab-name">{{ selectedMeta.name }} (#{{ selectedMeta.id }})</span>
            </div>
            <div class="document-tab" role="tab" aria-selected="true" v-else>
              <StudioIcon name="workspace" />
              <span class="tab-name">未选择特效</span>
            </div>
          </div>
          <span id="viewport-tool" style="margin-left:auto" v-if="selectedMeta">
            <button style="height:22px;padding:0 6px;font-size:11px;color:var(--studio-secondary)" title="点击复制内部名" @click="copyText(selectedMeta.effectName, '内部名')">
              {{ selectedMeta.effectName }}
            </button>
          </span>
        </div>

        <div id="viewport">
          <div ref="canvasHost" style="width:100%;height:100%;position:relative;"></div>

          <div id="selection-toolbar" v-if="selectedMeta">
            <span data-icon="sun"><StudioIcon name="sun" /></span>
            <span id="selection-label">
              {{ selectedMeta.name }} · #{{ selectedMeta.id }} · {{ selectedMeta.isLoop ? '循环' : durationLabel(selectedMeta.duration) }}
            </span>
          </div>

          <div id="viewport-shading" aria-label="快捷环境切换">
            <button :class="{ active: envPreset === 'studio-dark' }" title="暗影工作室" @click="setEnv('studio-dark')"><StudioIcon name="shadeSolid" /></button>
            <button :class="{ active: envPreset === 'studio-gray' }" title="中性灰" @click="setEnv('studio-gray')"><StudioIcon name="shadeMaterial" /></button>
            <button :class="{ active: envPreset === 'teyvat-day' }" title="提瓦特昼景" @click="setEnv('teyvat-day')"><StudioIcon name="shadeRendered" /></button>
            <button :class="{ active: envPreset === 'teyvat-night' }" title="星夜蓝幕" @click="setEnv('teyvat-night')"><StudioIcon name="shadeToon" /></button>
          </div>

          <div id="viewport-help">
            <span>左键拖拽 旋转</span>
            <span>右键/Shift 平移</span>
            <span>滚轮 缩放</span>
            <span>Space 播放/暂停</span>
            <span>R 重播</span>
            <span>F 聚焦</span>
          </div>

          <div class="loading-overlay" v-if="loadingVfx">
            <div class="loader"></div>
            <span>正在加载实时特效资源...</span>
          </div>
        </div>

        <!-- Compact Studio Playback Timeline Bar -->
        <div class="vfx-timeline">
          <button :class="{ active: telemetry.playing }" @click="togglePlay" title="Space">
            {{ telemetry.playing ? '暂停' : '播放' }}
          </button>
          <button @click="restartPlay" title="R">重播</button>
          <button @click="stepFrame">+1帧</button>

          <input
            type="range"
            class="vfx-scrubber"
            min="0"
            :max="telemetry.duration"
            step="0.01"
            :value="Math.min(telemetry.time, telemetry.duration)"
            @input="onScrub"
          />
          <span class="vfx-time">{{ telemetry.time.toFixed(2) }}s / {{ telemetry.duration.toFixed(2) }}s</span>

          <div class="vfx-speed-group">
            <button v-for="s in [0.25, 0.5, 1, 1.5, 2]" :key="s" :class="{ active: telemetry.speed === s }" @click="setSpeed(s)">
              {{ s }}x
            </button>
          </div>

          <button :class="{ active: telemetry.loopOverride }" @click="toggleLoop">循环</button>

          <label class="vfx-bloom-slider" v-if="bloomEnabled">
            泛光
            <input type="range" min="0" max="1.6" step="0.05" :value="bloomStrength" @input="onBloomStrength" />
          </label>
        </div>
      </section>

      <!-- Horizontal Pane Splitter -->
      <div
        v-if="docks.toolbox"
        class="pane-splitter horizontal"
        :class="{ dragging: draggingSplitter === 'toolbox' }"
        @pointerdown="startSplit('toolbox', $event)"
        title="拖拽调整特效工具箱高度"
      ></div>

      <!-- Bottom: Exact 3-Column NahidaGIAStudio Toolbox Content Browser -->
      <section id="toolbox-panel" class="panel library" :hidden="!docks.toolbox" aria-label="特效工具箱">
        <div class="dock-title">
          <span data-icon="toolbox"><StudioIcon name="toolbox" /></span>
          <h2>特效工具箱</h2>
          <div class="library-tabs" role="tablist">
            <button :class="{ active: loopMode === 'all' && !favOnly }" @click="loopMode = 'all'; favOnly = false">全部</button>
            <button :class="{ active: loopMode === 'loop' && !favOnly }" @click="loopMode = 'loop'; favOnly = false">循环</button>
            <button :class="{ active: loopMode === 'once' && !favOnly }" @click="loopMode = 'once'; favOnly = false">单次</button>
            <button :class="{ active: favOnly }" @click="favOnly = true; loopMode = 'all'">收藏</button>
          </div>
          <span id="library-count" v-if="boot">{{ boot.stats.readyEffects }}/{{ boot.stats.totalEffects }} 可实时预览</span>
          <span class="library-hint"><span data-icon="mouse"><StudioIcon name="mouse" /></span>点击卡片立即在上方 3D 视口实时播放</span>
          <div class="library-view-switch">
            <button :aria-pressed="viewMode === 'grid'" title="网格视图" @click="viewMode = 'grid'"><StudioIcon name="grid" /></button>
            <button :aria-pressed="viewMode === 'list'" title="列表视图" @click="viewMode = 'list'"><StudioIcon name="list" /></button>
          </div>
          <button class="dock-close" title="关闭特效工具箱" @click="docks.toolbox = false"><StudioIcon name="close" /></button>
        </div>

        <div class="toolbox-body">
          <!-- Toolbox Left Sidebar: Source Groups -->
          <div class="toolbox-sidebar">
            <div class="nav-group">
              <div class="nav-group-title">特效来源</div>
              <button :class="{ active: selectedGroup === '' }" @click="selectedGroup = ''">
                <span>全部来源</span>
                <small>{{ boot?.stats.totalEffects ?? 0 }}</small>
              </button>
              <button
                v-for="g in boot?.sourceGroups || []"
                :key="g.name"
                :class="{ active: selectedGroup === g.name }"
                @click="selectedGroup = g.name"
              >
                <span>{{ g.name }}</span>
                <small>{{ g.count }}</small>
              </button>
            </div>
          </div>

          <!-- Toolbox Center: Search + Chips + Card Grid -->
          <div class="toolbox-main">
            <div class="library-filter-header">
              <div class="search">
                <StudioIcon name="search" />
                <input id="asset-search" v-model="query" placeholder="按中文名、ID、Beyd_Eff_ 或标签搜索..." />
                <button v-if="query" class="search-clear" title="清空" @click="query = ''"><StudioIcon name="close" /></button>
                <kbd v-else>/</kbd>
              </div>
              <select v-model="selectedGroup" class="narrow-category-select">
                <option value="">全部来源</option>
                <option v-for="g in boot?.sourceGroups || []" :key="g.name" :value="g.name">{{ g.name }}</option>
              </select>
              <select v-model="sortBy" class="toolbox-sort">
                <option value="ready_id">默认（实时优先）</option>
                <option value="id">ID 升序</option>
                <option value="name">中文名</option>
                <option value="duration">时长</option>
                <option value="loadCost">负荷降序</option>
              </select>
              <label class="ready-filter">
                <input type="checkbox" v-model="readyOnly" />仅实时3D
              </label>
              <span id="result-count">{{ totalCount }} 项</span>
            </div>

            <!-- Official Tag Chip Bar -->
            <div class="toolbox-chipbar">
              <button class="chip" :class="{ active: showAllTags || selectedTags.length > 0 }" @click="showAllTags = !showAllTags">
                全部标签{{ selectedTags.length ? ` (${selectedTags.length})` : '' }}
              </button>
              <button
                v-for="t in quickElementTags"
                :key="t.id"
                class="chip"
                :class="{ active: selectedTags.includes(t.id) }"
                @click="toggleTag(t.id)"
              >
                {{ t.name }}
              </button>
              <button
                v-if="query || selectedTags.length || selectedGroup || loopMode !== 'all' || favOnly"
                class="chip chip-global"
                @click="clearFilters"
              >
                重置筛选
              </button>
            </div>

            <!-- Expanded 100 Official Tags Drawer -->
            <div v-if="showAllTags" class="vfx-tag-popover">
              <div v-for="[gName, tags] in groupedTags" :key="gName" class="vfx-tag-row">
                <span class="vfx-tag-group-label">{{ gName }}</span>
                <button
                  v-for="t in tags"
                  :key="t.id"
                  class="chip"
                  :class="{ active: selectedTags.includes(t.id) }"
                  style="padding:1px 6px;font-size:10.5px;border:1px solid var(--studio-hover);border-radius:99px"
                  @click="toggleTag(t.id)"
                >
                  {{ t.name }}
                </button>
              </div>
            </div>

            <!-- Scrollable Asset Cards -->
            <div class="asset-viewport">
              <div class="vfx-asset-grid-flow" :data-layout="viewMode">
                <div
                  v-for="item in items"
                  :key="item.effectName"
                  class="asset-card"
                  :class="{ selected: selectedMeta?.effectName === item.effectName }"
                  @click="selectEffect(item)"
                >
                  <div class="thumb">
                    <img v-if="item.thumbUrl" :src="item.thumbUrl + libraryQuery" :alt="item.name" loading="lazy" />
                    <StudioIcon v-else name="sun" />
                  </div>
                  <div class="card-body">
                    <div class="card-name" :title="item.name">{{ item.name }}</div>
                    <div class="card-desc" :title="item.effectName">{{ item.effectName }}</div>
                    <div class="card-meta">
                      <span class="card-size">{{ item.isLoop ? '循环' : durationLabel(item.duration, true) }}</span>
                      <span class="card-id">#{{ item.id }}</span>
                      <span class="unbound-tag" v-if="!item.hasVfx">仅图标</span>
                    </div>
                  </div>
                  <div class="card-actions" @click.stop>
                    <button
                      class="card-act-btn"
                      :class="{ favorited: favorites.includes(item.effectName) }"
                      title="收藏"
                      @click="toggleFav(item)"
                    >
                      <StudioIcon :name="favorites.includes(item.effectName) ? 'starFilled' : 'star'" />
                    </button>
                    <button class="card-act-btn add-btn" title="加入 GIA 队列" @click="addToQueue(item)">
                      <StudioIcon name="plus" />
                    </button>
                  </div>
                </div>

                <button
                  v-if="items.length < totalCount"
                  class="secondary vfx-load-more"
                  :disabled="loadingList"
                  @click="fetchCatalog(true)"
                >
                  {{ loadingList ? '正在加载...' : `加载更多（已显示 ${items.length} / ${totalCount}）` }}
                </button>
              </div>

              <div v-if="!items.length && !loadingList" class="toolbox-empty">
                <template v-if="catalogError">
                  <p role="alert">特效列表加载失败，{{ catalogError }}</p>
                  <div class="empty-actions">
                    <button @click="fetchCatalog(false)">重新加载</button>
                  </div>
                </template>
                <template v-else-if="boot && !boot.stats.available">
                  <p>未检测到本地 VFX 特效库</p>
                  <small style="max-width:420px;text-align:center;line-height:1.6;">
                    请将 VFX 素材目录放置于工作区 <code>vfx_library/</code>（包含 <code>catalog.json</code>、<code>effects/</code>、<code>textures/</code>、<code>meshes/</code>、<code>thumbs/</code>），或在 <code>config.local.json</code> 中设置 <code>vfxRoot</code> 后点击刷新。
                  </small>
                  <div class="empty-actions">
                    <button class="primary" :disabled="recording || giaBusy" @click="emit('request-install')">
                      <StudioIcon name="download" />下载并安装特效库 (65.5 MB)
                    </button>
                    <button @click="reloadLibrary">刷新特效库</button>
                  </div>
                </template>
                <template v-else>
                  <p>当前筛选条件下没有匹配的特效</p>
                  <div class="empty-actions">
                    <button @click="clearFilters">重置所有筛选</button>
                  </div>
                </template>
              </div>
            </div>
          </div>

          <!-- Toolbox Right Detail Preview Drawer -->
          <div class="toolbox-detail" v-if="selectedMeta">
            <div class="detail-preview">
              <img v-if="selectedMeta.thumbUrl" :src="selectedMeta.thumbUrl + libraryQuery" :alt="selectedMeta.name" />
              <StudioIcon v-else name="sun" />
              <span class="detail-badge">{{ selectedMeta.isLoop ? '循环特效' : `${durationLabel(selectedMeta.duration)} 单次` }}</span>
            </div>
            <div class="detail-head">
              <h3>{{ selectedMeta.name }}</h3>
              <button class="detail-fav" :class="{ favorited: isCurrentFav }" title="收藏" @click="toggleFav(selectedMeta)">
                <StudioIcon :name="isCurrentFav ? 'starFilled' : 'star'" />
              </button>
            </div>
            <dl class="detail-specs">
              <div><dt>官方 ID</dt><dd>#{{ selectedMeta.id }}</dd></div>
              <div><dt>来源分类</dt><dd>{{ selectedMeta.sourceGroup }}</dd></div>
              <div><dt>负荷 / 内存</dt><dd>{{ costLabel(selectedMeta, 0) }}</dd></div>
              <div><dt>缩放建议</dt><dd>{{ selectedMeta.notRecommendedScale ? '不建议缩放' : '支持缩放' }}</dd></div>
            </dl>
            <div class="detail-tags" v-if="selectedMeta.tags?.length">
              <button
                v-for="(t, ti) in selectedMeta.tags"
                :key="t"
                class="detail-tag"
                @click="selectedMeta.tagIds[ti] && toggleTag(selectedMeta.tagIds[ti])"
              >
                {{ t }}
              </button>
            </div>
            <div class="detail-actions">
              <button class="primary" @click="addToQueue(selectedMeta)">
                <StudioIcon name="plus" />加入 GIA 队列
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>

    <!-- Vertical Pane Splitter -->
    <div
      v-if="docks.explorer || docks.properties"
      class="pane-splitter vertical"
      :class="{ dragging: draggingSplitter === 'scene' }"
      @pointerdown="startSplit('scene', $event)"
      title="拖拽调整右侧面板宽度"
    ></div>

    <!-- Right Docked Panel: Top Explorer (Unity Hierarchy) + Bottom Properties (Params / Materials / GIA Queue) -->
    <aside id="scene-panel" :hidden="!docks.explorer && !docks.properties" aria-label="层级与属性">
      <section id="explorer-panel" class="panel" :hidden="!docks.explorer">
        <div class="dock-title">
          <span data-icon="explorer"><StudioIcon name="explorer" /></span>
          <h2>资源管理器</h2>
          <span id="node-count">{{ hierarchy.length }} 节点</span>
          <button class="dock-close" title="关闭资源管理器" @click="docks.explorer = false"><StudioIcon name="close" /></button>
        </div>

        <div class="search">
          <StudioIcon name="search" />
          <input v-model="nodeFilter" placeholder="筛选 Unity 节点..." />
          <button v-if="nodeFilter" class="search-clear" @click="nodeFilter = ''"><StudioIcon name="close" /></button>
        </div>

        <div class="outliner">
          <div class="tree-root" v-if="activePkg">
            <span class="tree-branch" style="display:flex;align-items:center;flex:1;min-width:0;overflow:hidden;">
              <StudioIcon name="workspace" />
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ activePkg.effectName }}</span>
            </span>
            <span class="tree-count" style="flex:none;white-space:nowrap;">{{ activePkg.stats.particleSystems }}粒子/{{ activePkg.stats.materials }}材质</span>
          </div>

          <div
            v-for="h in filteredHierarchy"
            :key="h.path"
            class="outliner-row"
            :class="{ selected: selectedNodePath === h.path, 'hidden-row': !h.visible }"
            :style="{ paddingLeft: `${14 + h.depth * 14}px` }"
            @click="selectedNodePath = h.path"
          >
            <StudioIcon :name="h.hasParticleSystem ? 'sun' : h.hasMeshRenderer ? 'meshpart' : 'folder'" />
            <span class="row-label" :title="h.name">{{ h.name }}</span>
            <span class="tree-count" v-if="h.hasParticleSystem">{{ h.activeParticles }}/{{ h.maxParticles }}</span>
            <button :title="h.visible ? '隐藏该层' : '显示该层'" @click.stop="toggleNodeVis(h)">
              <StudioIcon :name="h.visible ? 'eye' : 'eyeOff'" />
            </button>
          </div>
        </div>
      </section>

      <div
        v-if="docks.explorer && docks.properties"
        class="pane-splitter horizontal"
        :class="{ dragging: draggingSplitter === 'explorer' }"
        @pointerdown="startSplit('explorer', $event)"
        title="拖拽调整资源管理器高度"
      ></div>

      <section id="properties-panel" class="panel" :hidden="!docks.properties">
        <div class="dock-title">
          <span data-icon="sliders"><StudioIcon name="sliders" /></span>
          <h2 id="properties-title">属性</h2>
          <div class="prop-tabs">
            <button :class="{ active: propTab === 'params' }" @click="propTab = 'params'">参数</button>
            <button :class="{ active: propTab === 'materials' }" @click="propTab = 'materials'">材质({{ materialEntries.length }})</button>
            <button :class="{ active: propTab === 'queue' }" @click="propTab = 'queue'">GIA队列({{ queue.length }})</button>
          </div>
          <button class="dock-close" title="关闭属性" @click="docks.properties = false"><StudioIcon name="close" /></button>
        </div>

        <!-- Tab 1: ParticleSystem & Node Parameters -->
        <div class="object-inspector" v-if="propTab === 'params'">
          <details open v-if="selectedMeta">
            <summary><StudioIcon name="chevronRight" />特效信息</summary>
            <div class="prop-row"><span class="prop-label">中文名称</span><span class="prop-value">{{ selectedMeta.name }}</span></div>
            <div class="prop-row"><span class="prop-label">官方 ID</span><span class="prop-value">#{{ selectedMeta.id }}</span></div>
            <div class="prop-row"><span class="prop-label">内部名</span><span class="prop-value">{{ selectedMeta.effectName }}</span></div>
            <div class="prop-row"><span class="prop-label">时长 / 循环</span><span class="prop-value">{{ selectedMeta.isLoop ? '循环常驻' : `${durationLabel(selectedMeta.duration)} 单次` }}</span></div>
            <div class="prop-row"><span class="prop-label">负荷 / 内存</span><span class="prop-value">{{ costLabel(selectedMeta, 1) }}</span></div>
          </details>

          <details open v-if="selectedNodeData">
            <summary><StudioIcon name="chevronRight" />节点变换 · {{ selectedNodeData.name }}</summary>
            <div class="vector-row">
              <span class="prop-label">位置</span>
              <div class="vector-fields">
                <div class="axis-field" data-axis="X"><span>X</span><input :value="selectedNodeData.pos[0]" disabled /></div>
                <div class="axis-field" data-axis="Y"><span>Y</span><input :value="selectedNodeData.pos[1]" disabled /></div>
                <div class="axis-field" data-axis="Z"><span>Z</span><input :value="selectedNodeData.pos[2]" disabled /></div>
              </div>
            </div>
            <div class="vector-row">
              <span class="prop-label">缩放</span>
              <div class="vector-fields">
                <div class="axis-field" data-axis="X"><span>X</span><input :value="selectedNodeData.scale[0]" disabled /></div>
                <div class="axis-field" data-axis="Y"><span>Y</span><input :value="selectedNodeData.scale[1]" disabled /></div>
                <div class="axis-field" data-axis="Z"><span>Z</span><input :value="selectedNodeData.scale[2]" disabled /></div>
              </div>
            </div>
          </details>

          <details open v-if="selectedNodeData?.particleSystem">
            <summary><StudioIcon name="chevronRight" />ParticleSystem 发射器</summary>
            <div class="prop-row"><span class="prop-label">渲染模式</span><span class="prop-value">{{ renderModeLabel(selectedNodeData.particleRenderer?.renderMode) }}</span></div>
            <div class="prop-row"><span class="prop-label">Duration</span><span class="prop-value">{{ selectedNodeData.particleSystem.duration }}s</span></div>
            <div class="prop-row"><span class="prop-label">Loop / Prewarm</span><span class="prop-value">{{ selectedNodeData.particleSystem.looping ? '是' : '否' }} / {{ selectedNodeData.particleSystem.prewarm ? '是' : '否' }}</span></div>
            <div class="prop-row"><span class="prop-label">模拟空间</span><span class="prop-value">{{ selectedNodeData.particleSystem.worldSpace ? 'World' : 'Local' }}</span></div>
            <div class="prop-row"><span class="prop-label">最大粒子数</span><span class="prop-value">{{ selectedNodeData.particleSystem.maxParticles }}</span></div>
            <div class="prop-row"><span class="prop-label">生命周期</span><span class="prop-value">{{ selectedNodeData.particleSystem.startLifetime?.scalar }}s</span></div>
            <div class="prop-row"><span class="prop-label">初始速度</span><span class="prop-value">{{ selectedNodeData.particleSystem.startSpeed?.scalar }}</span></div>
            <div class="prop-row"><span class="prop-label">初始尺寸</span><span class="prop-value">{{ selectedNodeData.particleSystem.startSize?.scalar }}</span></div>
            <div class="prop-row">
              <span class="prop-label">发射速率</span>
              <span class="prop-value">
                {{ selectedNodeData.particleSystem.emission?.rateOverTime?.scalar ?? 0 }}/s · {{ selectedNodeData.particleSystem.emission?.bursts?.length ?? 0 }} Burst
              </span>
            </div>
          </details>
        </div>

        <!-- Tab 2: Materials & Textures -->
        <div class="object-inspector" v-if="propTab === 'materials'">
          <p class="inspector-hint" v-if="!materialEntries.length">当前特效没有可检视的材质</p>
          <details open v-for="[mid, mat] in materialEntries" :key="mid">
            <summary><StudioIcon name="chevronRight" />{{ mat.name }}</summary>
            <div class="prop-row"><span class="prop-label">混合模式</span><span class="prop-value">{{ blendLabel(mat.floats) }}</span></div>
            <div class="prop-row"><span class="prop-label">亮度倍率</span><span class="prop-value">{{ mat.floats._ColorBrightness ?? 1 }}</span></div>
            <div class="prop-row"><span class="prop-label">UV 滚动</span><span class="prop-value">{{ mat.floats._BaseTex_Uspeed ?? 0 }}, {{ mat.floats._BaseTex_Vspeed ?? 0 }}</span></div>
            <div class="prop-row">
              <span class="prop-label">主色调</span>
              <span class="prop-value">
                <span class="vfx-color-swatch" :style="{ background: colorCss(mat.colors._MainColor || mat.colors._BaseColor) }"></span>
                {{ (mat.colors._MainColor || mat.colors._BaseColor || [1, 1, 1, 1]).map((v) => v.toFixed(2)).join(', ') }}
              </span>
            </div>
            <div class="vfx-tex-grid" v-if="Object.keys(mat.textures || {}).length">
              <div v-for="(slot, sname) in mat.textures" :key="sname" class="vfx-tex-slot">
                <img :src="`/vfx-lib/textures/${encodeURIComponent(slot.texId)}.webp${libraryQuery}`" :alt="sname" loading="lazy" />
                <span :title="slot.texId">{{ sname }}</span>
              </div>
            </div>
          </details>
        </div>

        <!-- Tab 3: GIA Export Queue -->
        <div class="object-inspector" v-if="propTab === 'queue'">
          <div class="binding-box" style="margin-top:6px;">
            <template v-if="giaStatus?.calibrated">
              <strong>✓ 已校准原生特效组件</strong>（core.f{{ giaStatus.componentField }} / kind={{ giaStatus.componentKind }}）
            </template>
            <template v-else>
              <strong>静态锚点 + 特效清单模式</strong><br />
              {{ giaStatus?.hint }} 点击右上角「导出 GIA」进行校准。
            </template>
          </div>

          <div v-if="queueError" class="binding-box" role="alert">
            <p>队列修改暂存在当前窗口。{{ queueError }}</p>
            <button :disabled="retryingQueue" @click="retryQueueSave">重试保存队列</button>
          </div>
          <div v-for="q in queue" :key="q.uid" class="vfx-queue-card">
            <div class="vfx-queue-head">
              <span><strong>{{ q.name }}</strong> <small>#{{ q.id }}</small></span>
              <button @click="removeQueueItem(q.uid)" title="移除"><StudioIcon name="trash" /></button>
            </div>
            <div v-for="key in (['position', 'scale'] as const)" :key="key" class="vector-row">
              <span class="prop-label">{{ key === 'position' ? '位置' : '缩放' }}</span>
              <div class="vector-fields">
                <label v-for="(axis, i) in ['X', 'Y', 'Z']" :key="axis" class="axis-field" :data-axis="axis">
                  <span>{{ axis }}</span>
                  <input type="number" :step="key === 'position' ? 0.5 : 0.1"
                    :value="axisDrafts[axisKey(q.uid, key, i)] ?? q[key][i]"
                    @input="axisDrafts[axisKey(q.uid, key, i)] = ($event.target as HTMLInputElement).value"
                    @change="setQueueAxis(q, key, i, $event)" />
                </label>
              </div>
            </div>
          </div>

          <p class="inspector-hint" v-if="!queue.length">队列为空，点击特效卡片上的「+」即可批量编排并导出 GIA。</p>

          <div style="display:flex;gap:6px;margin-top:8px;">
            <button class="primary wide" :disabled="!queue.length || exportingGia" @click="openExportDialog">
              <StudioIcon name="download" />打开 GIA 导出弹窗
            </button>
          </div>
        </div>
      </section>
    </aside>
  </main>

  <!-- Row 4: Studio StatusBar (24px) -->
  <footer class="statusbar">
    <div>
      <span id="tool-status">{{ telemetry.playing ? '实时播放中' : '已暂停' }} ({{ telemetry.speed }}x)</span>
      <span id="load-status" v-if="boot">特效库 {{ boot.stats.readyEffects }}/{{ boot.stats.totalEffects }} 就绪</span>
      <span id="render-stats">FPS {{ telemetry.fps }} · 粒子 {{ telemetry.totalParticles }} · 发射器 {{ telemetry.emitterCount }}</span>
      <span v-if="recording" style="color:var(--studio-error);display:inline-flex;align-items:center;gap:4px;">
        <span class="vfx-rec-dot"></span>{{ finishingRecording ? '正在保存视频' : '正在录制 WebM' }}
      </span>
    </div>
    <div>
      <span id="camera-status">NahidaGIAStudio · 千星奇域实时特效预览</span>
    </div>
  </footer>

  <!-- Export GIA Modal (Matches NahidaGIAStudio ExportDialog.vue) -->
  <dialog ref="exportDialog" class="modal export-modal" aria-label="导出千星 GIA">
    <h2>导出千星 GIA</h2>
    <button class="close" aria-label="关闭" @click="closeExportDialog">×</button>

    <dl class="export-counts">
      <div><dt>当前预览</dt><dd>{{ selectedMeta ? `#${selectedMeta.id}` : '-' }}</dd></div>
      <div><dt>队列特效数</dt><dd>{{ queue.length }}</dd></div>
      <div><dt>组件模式</dt><dd style="font-size:14px;padding-top:6px;">{{ giaStatus?.calibrated ? '原生组件' : '静态锚点' }}</dd></div>
    </dl>

    <label class="export-option">
      <span>
        导出可见占位方块
        <small>关闭时将导出隐藏锚点实体（不遮挡特效画面），并在同目录 ZIP 内附带完整特效 ID 清单</small>
      </span>
      <input type="checkbox" role="switch" v-model="giaShowMarker" :disabled="exportingGia" />
    </label>

    <div class="export-file">
      <span data-icon="meshpart"><StudioIcon name="meshpart" /></span>
      <span class="export-name">{{ selectedMeta ? `单特效：${selectedMeta.name} (#${selectedMeta.id})` : '未选中特效' }}</span>
      <button class="secondary" :disabled="!selectedMeta || giaBusy" @click="exportCurrentOrQueue(true)">导出当前</button>
    </div>

    <div class="export-file">
      <span data-icon="meshpart"><StudioIcon name="meshpart" /></span>
      <span class="export-name">队列包：{{ queuePackageName }}.gia（{{ queue.length }} 项）</span>
      <button class="primary" :disabled="!queue.length || giaBusy || !!queueError" @click="exportCurrentOrQueue(false)">保存 GIA</button>
    </div>

    <div v-if="queueError" class="export-file" role="alert">
      <span class="export-warning">队列尚未保存，重试成功后即可导出。{{ queueError }}</span>
      <button class="secondary" :disabled="retryingQueue" @click="retryQueueSave">重试保存队列</button>
    </div>

    <div class="export-file" v-if="lastExport">
      <span data-icon="download"><StudioIcon name="download" /></span>
      <span class="export-name">{{ lastExport.giaFile }} ({{ (lastExport.fileSize / 1024).toFixed(1) }} KB)</span>
      <a class="download-button" :href="lastExport.zipUrl" :download="lastExport.zipFile">下载 ZIP</a>
    </div>

    <hr />
    <h3>原生特效组件自动校准</h3>
    <p style="margin-top:6px;color:var(--studio-secondary);line-height:1.5;">
      在千星编辑器中给空实体挂接 1 个已知 ID 的特效并导出 <code>.gia</code>。输入该 ID 并选择样本后，请在千星编辑器中验证导出效果。
    </p>
    <div style="display:flex;gap:6px;margin-top:8px;align-items:center;">
      <input v-model="calEffectId" :disabled="giaBusy" placeholder="样本特效 ID（如 6）" style="width:140px;height:28px;padding:4px 8px;" />
      <label class="vfx-cal-btn">
        <span data-icon="import"><StudioIcon name="import" /></span>
        <span>{{ calibrating ? '正在校准...' : '选择千星样本 .gia 自动校准' }}</span>
        <input type="file" accept=".gia" hidden :disabled="giaBusy" @change="onCalibrateFile" />
      </label>
    </div>

    <div class="modal-actions">
      <button class="secondary" @click="closeExportDialog">关闭</button>
    </div>
  </dialog>

  <!-- Toast Stack -->
  <div class="toast-stack" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast" :class="{ error: t.error }">{{ t.text }}</div>
  </div>
</template>
