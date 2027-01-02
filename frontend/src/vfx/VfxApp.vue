<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, shallowReactive, shallowRef, toRaw, watch } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import { download, messageOf, safeName } from '../api/client'
import { displayVfxGroup, isZh, t } from '../i18n'
import { VfxViewportEngine } from './VfxViewportEngine'
import { vfxApi, type GiaExportResult, type GiaStatus, type VfxBootData, type VfxQueueItem } from './vfxApi'
import type {
  Vec3,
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
const filterPopover = ref<HTMLElement | null>(null)
const filterBtn = ref<HTMLElement | null>(null)
let engine: VfxViewportEngine | null = null
let mediaRecorder: MediaRecorder | null = null

const boot = ref<VfxBootData | null>(null)
const items = ref<(VfxCatalogItem & { favorite?: boolean })[]>([])
const catalogByName = shallowReactive(new Map<string, VfxCatalogItem>())
const pkgCache = new Map<string, VfxPackage>()
const totalCount = ref(0)
const loadingList = ref(false)
const catalogError = ref('')
const libraryQuery = ref('')
let reloading = false
const loadingVfx = ref(false)
const toasts = ref<{ id: number; text: string; error?: boolean }[]>([])
let nextToastId = 1

// Studio Ribbon & Dock Layout
const ribbonTab = ref<'home' | 'playback' | 'view'>('home')
const docks = reactive({ toolbox: true, explorer: true, properties: true })
const layout = reactive({ toolboxHeight: 184, sceneWidth: 324, explorerHeight: 40 })
const toolboxExpanded = ref(false)
const showDetail = ref(false)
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
      toolboxExpanded.value = false
      layout.toolboxHeight = Math.max(120, Math.min(560, initT - (ev.clientY - startY)))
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

function toggleToolboxExpanded() {
  toolboxExpanded.value = !toolboxExpanded.value
  layout.toolboxHeight = toolboxExpanded.value ? Math.min(520, Math.round(window.innerHeight * 0.52)) : 184
}

function resetLayout() {
  docks.toolbox = true
  docks.explorer = true
  docks.properties = true
  toolboxExpanded.value = false
  layout.toolboxHeight = 184
  layout.sceneWidth = 324
  layout.explorerHeight = 40
}

// Library Filters
const query = ref('')
const selectedTags = ref<number[]>([])
const tagMode = ref<'all' | 'any'>('all')
const selectedGroup = ref('')
const filterTab = ref<'all' | 'loop' | 'once' | 'fav' | 'recent'>('all')
const maxLoadCost = ref<number | null>(null)
const readyOnly = ref(true)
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
const previewScale = ref(1)
const savedCamera = ref<{ target: Vec3; radius: number; phi: number; theta: number } | null>(null)
const recording = ref(false)
const recordingOneCycle = ref(false)
const finishingRecording = ref(false)

// Active VFX & Preview Mode (single vs queue composite)
const previewMode = ref<'single' | 'queue'>('single')
const selectedMeta = ref<VfxCatalogItem | null>(null)
const activePkg = ref<VfxPackage | null>(null)
const canToggleRecording = computed(() => !finishingRecording.value && (recording.value || !!activePkg.value || previewMode.value === 'queue'))
const hierarchy = ref<VfxHierarchyItem[]>([])
const selectedNodePath = ref('0')
const propTab = ref<'params' | 'materials' | 'queue'>('params')
const hiddenQueueUids = reactive(new Set<string>())
const sendingToScene = ref(false)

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
  }, 3000)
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
const hasExtraFilters = computed(
  () => selectedTags.value.length > 0 || maxLoadCost.value !== null || sortBy.value !== 'ready_id' || !readyOnly.value,
)
const hasAnyFilter = computed(
  () => Boolean(query.value || selectedGroup.value || filterTab.value !== 'all' || hasExtraFilters.value),
)

const filteredHierarchy = computed(() => {
  const q = nodeFilter.value.trim().toLowerCase()
  if (!q) return hierarchy.value
  return hierarchy.value.filter((h) => h.name.toLowerCase().includes(q))
})

const selectedNodeData = computed<VfxNode | null>(() => {
  if (!activePkg.value || previewMode.value === 'queue') return null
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

const queueStats = computed(() => {
  let load = 0
  let mem = 0
  for (const q of queue.value) {
    const meta = catalogByName.get(q.effectName)
    if (meta?.loadCost != null) load += meta.loadCost
    if (meta?.memoryCost != null) mem += meta.memoryCost
  }
  return { load: Math.round(load), memKb: +(mem / 1024).toFixed(1), highLoad: load > 3000 }
})

// Virtualized scrolling for smooth 3,500+ VFX browsing
const listEl = ref<HTMLElement | null>(null)
const viewportW = ref(720)
const viewportH = ref(150)
const scrollTop = ref(0)
const GRID_CARD_MIN_W = 96
const GRID_CARD_H = 84
const GRID_GAP = 6
const LIST_ROW_H = 38

const cols = computed(() =>
  viewMode.value === 'list'
    ? 1
    : Math.max(1, Math.floor((Math.max(108, viewportW.value - 16) + GRID_GAP) / (GRID_CARD_MIN_W + GRID_GAP))),
)
const rowHeight = computed(() => (viewMode.value === 'list' ? LIST_ROW_H : GRID_CARD_H + GRID_GAP))
const totalRows = computed(() => Math.ceil(items.value.length / cols.value))
const totalHeight = computed(() => totalRows.value * rowHeight.value)
const startRow = computed(() => Math.max(0, Math.floor(scrollTop.value / rowHeight.value) - 2))
const endRow = computed(() => {
  const visRows = Math.ceil(Math.max(160, viewportH.value) / rowHeight.value) + 5
  return Math.min(totalRows.value, startRow.value + visRows)
})
const offsetY = computed(() => startRow.value * rowHeight.value)
const visibleItems = computed(() => items.value.slice(startRow.value * cols.value, endRow.value * cols.value))

const gridStyle = computed(() =>
  viewMode.value === 'grid'
    ? {
        transform: `translateY(${offsetY.value}px)`,
        gridTemplateColumns: `repeat(${cols.value}, minmax(0, 1fr))`,
      }
    : {
        transform: `translateY(${offsetY.value}px)`,
      },
)

function onListScroll() {
  if (listEl.value) scrollTop.value = listEl.value.scrollTop
}

function scrollIndexIntoView(index: number) {
  const el = listEl.value
  if (!el || index < 0) return
  const row = Math.floor(index / cols.value)
  const top = row * rowHeight.value
  const bottom = top + rowHeight.value
  if (top < el.scrollTop) el.scrollTop = top
  else if (bottom > el.scrollTop + el.clientHeight) el.scrollTop = Math.max(0, bottom - el.clientHeight + 8)
}

function positionFilterPopover(e: Event) {
  const el = filterPopover.value
  const trigger = filterBtn.value
  if (!el || !trigger || (e as ToggleEvent).newState !== 'open') return
  const box = trigger.getBoundingClientRect()
  const popW = Math.min(348, window.innerWidth - 16)
  const left = Math.max(8, Math.min(box.right - popW, window.innerWidth - popW - 8))
  el.style.left = `${left}px`
  if (box.top > 260) {
    el.style.top = 'auto'
    el.style.bottom = `${window.innerHeight - box.top + 6}px`
  } else {
    el.style.bottom = 'auto'
    el.style.top = `${Math.min(box.bottom + 6, window.innerHeight - 160)}px`
  }
}

let searchDebounce: number | undefined
let catalogRequest: AbortController | undefined
let effectRequest: AbortController | undefined
let disposed = false

async function fetchCatalog() {
  if (disposed) return
  window.clearTimeout(searchDebounce)
  catalogRequest?.abort()
  const request = catalogRequest = new AbortController()
  loadingList.value = true
  catalogError.value = ''
  try {
    const res = await vfxApi.catalog({
      q: query.value,
      tags: selectedTags.value,
      tagMode: tagMode.value,
      group: selectedGroup.value,
      loop: filterTab.value === 'loop' || filterTab.value === 'once' ? filterTab.value : 'all',
      readyOnly: readyOnly.value,
      favOnly: filterTab.value === 'fav',
      recentOnly: filterTab.value === 'recent',
      maxLoadCost: maxLoadCost.value,
      sort: sortBy.value,
      offset: 0,
      limit: 5000,
    }, request.signal)
    if (request.signal.aborted) return
    totalCount.value = res.total
    items.value = res.items
    for (const row of res.items) catalogByName.set(row.effectName, row)
    scrollTop.value = 0
    if (listEl.value) listEl.value.scrollTop = 0
    return true
  } catch (err) {
    if (request.signal.aborted) return
    items.value = []
    totalCount.value = 0
    catalogError.value = messageOf(err) || t('本机服务连接失败', 'Local server connection failed')
  } finally {
    if (!request.signal.aborted) loadingList.value = false
  }
}

watch([query, selectedGroup, filterTab, readyOnly, sortBy, maxLoadCost, tagMode], () => {
  catalogRequest?.abort()
  loadingList.value = true
  window.clearTimeout(searchDebounce)
  searchDebounce = window.setTimeout(() => void fetchCatalog(), 110)
}, { flush: 'sync' })

function toggleTag(id: number) {
  const idx = selectedTags.value.indexOf(id)
  if (idx >= 0) selectedTags.value.splice(idx, 1)
  else selectedTags.value.push(id)
  void fetchCatalog()
}

function clearFilters() {
  query.value = ''
  selectedTags.value = []
  tagMode.value = 'all'
  selectedGroup.value = ''
  filterTab.value = 'all'
  maxLoadCost.value = null
  sortBy.value = 'ready_id'
  readyOnly.value = true
  void fetchCatalog()
}

async function fetchPackageCached(effectName: string, signal?: AbortSignal): Promise<VfxPackage> {
  const cached = pkgCache.get(effectName)
  if (cached) return cached
  const res = await vfxApi.effect(effectName, signal)
  pkgCache.set(effectName, res.package)
  if (pkgCache.size > 80) {
    const firstKey = pkgCache.keys().next().value
    if (firstKey) pkgCache.delete(firstKey)
  }
  return res.package
}

async function selectEffect(item: VfxCatalogItem) {
  if (disposed) return
  previewMode.value = 'single'
  effectRequest?.abort()
  const request = effectRequest = new AbortController()
  engine?.clearVfx()
  activePkg.value = null
  hierarchy.value = []
  selectedNodePath.value = '0'
  selectedMeta.value = item
  loadingVfx.value = item.hasVfx
  if (!item.hasVfx) {
    notify(t('该特效暂未解包实时数据，仅显示官方缩略图与属性', 'Real-time data unavailable for this effect; showing thumbnail and metadata only.'))
    return
  }
  try {
    const pkg = await fetchPackageCached(item.effectName, request.signal)
    if (request.signal.aborted || !engine) return
    engine.setPreviewScale(previewScale.value)
    const loaded = await engine.loadVfx(pkg)
    if (request.signal.aborted) return
    activePkg.value = pkg
    hierarchy.value = loaded
    void vfxApi.pushRecent(item.effectName).catch(() => {})
  } catch (err) {
    if (request.signal.aborted) return
    engine?.clearVfx()
    notify(t(`加载特效失败: ${(err as Error).message}`, `Failed to load VFX: ${(err as Error).message}`), true)
  } finally {
    if (!request.signal.aborted) loadingVfx.value = false
  }
}

async function previewQueueComposite() {
  if (disposed || !engine) return
  if (!queue.value.length) return notify(t('GIA 队列为空，请先加入特效', 'GIA queue is empty. Add effects first.'), true)
  previewMode.value = 'queue'
  effectRequest?.abort()
  const request = effectRequest = new AbortController()
  loadingVfx.value = true
  try {
    const loadedEntries: {
      uid: string
      label: string
      pkg: VfxPackage
      position: Vec3
      rotation: Vec3
      scale: Vec3
      visible: boolean
    }[] = []
    let skipped = 0
    await Promise.all(queue.value.map(async (q) => {
      try {
        const pkg = await fetchPackageCached(q.effectName, request.signal)
        loadedEntries.push({
          uid: q.uid,
          label: `${q.name} (#${q.id})`,
          pkg,
          position: q.position,
          rotation: q.rotation,
          scale: q.scale,
          visible: !hiddenQueueUids.has(q.uid),
        })
      } catch {
        skipped++
      }
    }))
    if (request.signal.aborted || !engine) return
    if (!loadedEntries.length) {
      notify(t('队列中没有可实时播放的特效资源', 'No real-time playable effects in the queue'), true)
      return
    }
    // Preserve exact queue ordering
    const order = new Map(queue.value.map((q, i) => [q.uid, i]))
    loadedEntries.sort((a, b) => (order.get(a.uid) ?? 0) - (order.get(b.uid) ?? 0))
    const h = await engine.loadCompositeVfx(loadedEntries)
    if (request.signal.aborted) return
    activePkg.value = loadedEntries[0].pkg
    hierarchy.value = h
    selectedNodePath.value = h[0]?.path || 'q0'
    notify(
      t(
        `合景预览已加载 ${loadedEntries.length} 个特效${skipped ? `（跳过 ${skipped} 个仅图标项）` : ''}`,
        `Composite preview loaded ${loadedEntries.length} effect(s)${skipped ? ` (${skipped} icon-only skipped)` : ''}`,
      ),
    )
  } catch (err) {
    if (request.signal.aborted) return
    notify(t(`合景加载失败: ${(err as Error).message}`, `Composite load failed: ${(err as Error).message}`), true)
  } finally {
    if (!request.signal.aborted) loadingVfx.value = false
  }
}

function togglePreviewMode() {
  if (previewMode.value === 'queue') {
    if (selectedMeta.value) void selectEffect(selectedMeta.value)
    else previewMode.value = 'single'
  } else {
    void previewQueueComposite()
  }
}

// Serialized favorites & queue writes
let favoriteWrites = Promise.resolve(true)
function toggleFav(item: VfxCatalogItem) {
  favoriteWrites = favoriteWrites.then(async () => {
    const next = !favorites.value.includes(item.effectName)
    const res = await vfxApi.setFavorite(item.effectName, next)
    favorites.value = res.favorites
    if (filterTab.value === 'fav') void fetchCatalog()
    notify(next ? t(`已收藏「${item.name}」`, `Favorited "${item.name}"`) : t(`已取消收藏「${item.name}」`, `Unfavorited "${item.name}"`))
    return true
  }).catch((err) => {
    notify(t(`收藏保存失败：${err.message}`, `Failed to save favorite: ${err.message}`), true)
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
      queue.value = next
      queueError.value = (err as Error).message || t('本机服务连接失败', 'Local server connection failed')
      notify(t(`队列保存失败：${queueError.value}`, `Failed to save queue: ${queueError.value}`), true)
      return false
    }
  }).finally(() => { pendingQueueWrites-- })
  return queueWrites
}

async function retryQueueSave() {
  if (retryingQueue.value) return
  retryingQueue.value = true
  try {
    await editQueue(() => {}, t('特效队列已保存', 'VFX queue saved'))
  } finally {
    retryingQueue.value = false
  }
}

function addToQueue(item: VfxCatalogItem) {
  void editQueue((rows) => {
    if (rows.length >= 200) throw new Error(t('特效队列最多 200 项', 'VFX queue is limited to 200 items'))
    rows.push({
      uid: crypto.randomUUID(),
      effectName: item.effectName,
      id: item.id,
      name: item.name,
      position: [0, 0, 0],
      rotation: [0, 0, 0],
      scale: [1, 1, 1],
    })
  }, t(`已加入 GIA 队列：${item.name} (#${item.id})`, `Added to GIA queue: ${item.name} (#${item.id})`)).then(() => {
    if (previewMode.value === 'queue') void previewQueueComposite()
  })
}

function duplicateQueueItem(q: VfxQueueItem) {
  void editQueue((rows) => {
    if (rows.length >= 200) throw new Error(t('特效队列最多 200 项', 'VFX queue is limited to 200 items'))
    const idx = rows.findIndex((r) => r.uid === q.uid)
    const clone: VfxQueueItem = {
      ...structuredClone(toRaw(q)),
      uid: crypto.randomUUID(),
      position: [+(q.position[0] + 1).toFixed(2), q.position[1], q.position[2]],
    }
    rows.splice(idx >= 0 ? idx + 1 : rows.length, 0, clone)
  }, t(`已复制「${q.name}」`, `Duplicated "${q.name}"`)).then(() => {
    if (previewMode.value === 'queue') void previewQueueComposite()
  })
}

function removeQueueItem(uid: string) {
  hiddenQueueUids.delete(uid)
  void editQueue((rows) => {
    const index = rows.findIndex((q) => q.uid === uid)
    if (index >= 0) rows.splice(index, 1)
  }).then(() => {
    if (previewMode.value === 'queue') {
      if (queue.value.length) void previewQueueComposite()
      else if (selectedMeta.value) void selectEffect(selectedMeta.value)
    }
  })
}

function toggleQueueItemVis(uid: string) {
  const nextHidden = !hiddenQueueUids.has(uid)
  if (nextHidden) hiddenQueueUids.add(uid)
  else hiddenQueueUids.delete(uid)
  if (previewMode.value === 'queue') engine?.setCompositeVisible(uid, !nextHidden)
}

function setQueueAxis(item: VfxQueueItem, key: 'position' | 'rotation' | 'scale', axis: number, event: Event) {
  const input = event.target as HTMLInputElement
  const draft = axisKey(item.uid, key, axis)
  const raw = input.value
  const value = input.valueAsNumber
  const invalid = !Number.isFinite(value)
    || (key === 'scale' ? value < 0.001 || value > 1e4 : Math.abs(value) > 1e6)
  if (invalid) {
    delete axisDrafts[draft]
    input.value = String(item[key][axis])
    return notify(
      key === 'scale'
        ? t('缩放范围为 0.001 到 10000', 'Scale must be between 0.001 and 10000')
        : t('数值超出允许范围', 'Value is out of bounds'),
      true,
    )
  }
  // Immediate live viewport update in composite mode
  if (previewMode.value === 'queue') {
    const pos: Vec3 = [...item.position]
    const rot: Vec3 = [...item.rotation]
    const scl: Vec3 = [...item.scale]
    if (key === 'position') pos[axis] = value
    else if (key === 'rotation') rot[axis] = value
    else scl[axis] = value
    engine?.updateCompositeTransform(item.uid, pos, rot, scl)
  }
  void editQueue((rows) => {
    const row = rows.find((q) => q.uid === item.uid)
    if (row) row[key][axis] = value
  }).then(() => {
    if (axisDrafts[draft] === raw) delete axisDrafts[draft]
  })
}

async function sendToEditorScene(singleOnly: boolean) {
  if (sendingToScene.value) return
  const payloadItems: VfxQueueItem[] = singleOnly
    ? (selectedMeta.value ? [{
        uid: 'single',
        effectName: selectedMeta.value.effectName,
        id: selectedMeta.value.id,
        name: selectedMeta.value.name,
        position: [0, 0, 0],
        rotation: [0, 0, 0],
        scale: [previewScale.value, previewScale.value, previewScale.value],
      }] : [])
    : queue.value
  if (!payloadItems.length) return notify(singleOnly ? t('请先选择一个特效', 'Select an effect first') : t('GIA 队列为空', 'GIA queue is empty'), true)
  sendingToScene.value = true
  try {
    const res = await vfxApi.sendToScene({ items: payloadItems, showMarker: true, layer: '特效' })
    notify(
      t(
        `已向主场景编辑器发送 ${res.addedCount} 个特效锚点（图层「特效」）`,
        `Sent ${res.addedCount} VFX anchor(s) to Scene Editor (layer "VFX")`,
      ),
    )
  } catch (err) {
    notify(t(`发送失败：${messageOf(err)}`, `Send failed: ${messageOf(err)}`), true)
  } finally {
    sendingToScene.value = false
  }
}

async function flushVfxEdits() {
  if (document.activeElement instanceof HTMLInputElement) document.activeElement.blur()
  while (true) {
    const queueSave = queueWrites, favoriteSave = favoriteWrites
    const saved = await Promise.all([queueSave, favoriteSave])
    if (queueSave === queueWrites && favoriteSave === favoriteWrites)
      return saved.every(Boolean) && !recording.value && !giaBusy.value
  }
}

async function goHome() {
  const saved = await flushVfxEdits()
  if (recording.value)
    return notify(
      finishingRecording.value
        ? t('正在保存视频，请稍候', 'Saving video, please wait')
        : t('请先停止录制并保存视频', 'Stop recording and save the video first'),
      true,
    )
  if (giaBusy.value) return notify(t('请等待 GIA 校准或导出完成', 'Wait for GIA calibration or export to finish'), true)
  if (!saved && !window.confirm(t('特效队列或收藏未能保存。仍要返回首页吗？', 'VFX queue or favorites could not be saved. Return home anyway?'))) return
  discardQueueOnLeave = !saved
  window.location.assign('/')
}

function openExportDialog() { exportDialog.value?.showModal() }
function closeExportDialog() { exportDialog.value?.close() }

async function exportCurrentOrQueue(singleOnly: boolean) {
  if (giaBusy.value || disposed) return
  const item = singleOnly ? selectedMeta.value : null
  if (singleOnly && !item) return notify(t('请先选择特效', 'Select an effect first'), true)
  const queueSave = queueWrites
  const packageName = item ? `${item.name}_${item.id}` : queuePackageName.value
  const showMarker = giaShowMarker.value
  exportingGia.value = true
  try {
    if (!item) {
      if (!await queueSave || disposed) return
      if (queueSave !== queueWrites || packageName !== queuePackageName.value || showMarker !== giaShowMarker.value) {
        return notify(t('队列或导出选项已更改，请确认后重新导出', 'Queue or export options changed. Review and export again.'), true)
      }
      if (!queue.value.length) return notify(t('请先将特效加入 GIA 队列', 'Add effects to the GIA queue first'), true)
    }
    const payloadItems: VfxQueueItem[] = item ? [{
      uid: 'single', effectName: item.effectName, id: item.id, name: item.name,
      position: [0, 0, 0], rotation: [0, 0, 0], scale: [previewScale.value, previewScale.value, previewScale.value],
    }] : queue.value
    completedExport.value = null
    const res = await vfxApi.exportGia({ items: payloadItems, packageName, showMarker })
    if (disposed) return
    if (item || queueSave === queueWrites) completedExport.value = { result: res, item, packageName, showMarker }
    const mode = res.nativeEffectComponentInjected
      ? t('已写入特效组件', 'native VFX component injected')
      : t('仅静态锚点，特效清单见 ZIP', 'static anchors only; see manifest in ZIP')
    notify(
      lastExport.value
        ? t(`已导出 ${res.giaFile}（${mode}）`, `Exported ${res.giaFile} (${mode})`)
        : t(`已导出 ${res.giaFile}，未包含后续更改`, `Exported ${res.giaFile} (subsequent edits excluded)`),
    )
    const a = document.createElement('a')
    a.href = res.giaUrl
    a.download = res.giaFile
    a.click()
  } catch (err) {
    notify(t(`导出 GIA 失败: ${(err as Error).message}`, `GIA export failed: ${(err as Error).message}`), true)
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
    notify(t('请先输入样本中挂接的已知特效 ID（正整数）', 'Enter the known VFX ID (positive integer) attached in the sample first'), true)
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
    notify(
      t(
        '原生特效组件校准成功！后续导出的 .gia 将直接注入原生特效组件',
        'Native VFX component calibrated! Future .gia exports will inject native VFX components directly.',
      ),
    )
  } catch (err) {
    notify(t(`校准失败: ${(err as Error).message}`, `Calibration failed: ${(err as Error).message}`), true)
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
    const focus = previous === selectedMeta.value ? res.selected : selectedMeta.value
    effectRequest?.abort()
    pkgCache.clear()
    catalogByName.clear()
    libraryQuery.value = '?refresh=' + Date.now()
    engine?.resetLibrary(libraryQuery.value)
    selectedMeta.value = null
    activePkg.value = null
    hierarchy.value = []
    loadingVfx.value = false
    if (focus) void selectEffect(focus)
    if (!await fetchCatalog() || disposed) return
    if (!selectedMeta.value) {
      const first = items.value.find(x => x.hasVfx) || items.value[0]
      if (first) void selectEffect(first)
    }
    notify(t(`已刷新特效库：${res.stats.readyEffects}/${res.stats.totalEffects} 实时可用`, `VFX library reloaded: ${res.stats.readyEffects}/${res.stats.totalEffects} playable`))
  } catch (err) {
    notify(t(`刷新失败: ${(err as Error).message}`, `Reload failed: ${(err as Error).message}`), true)
  } finally {
    reloading = false
  }
}

function copyText(text: string, label: string) {
  void navigator.clipboard?.writeText(text)
  notify(t(`已复制${label}：${text}`, `Copied ${label}: ${text}`))
}

function copyLuaSnippet() {
  if (previewMode.value === 'queue' && queue.value.length) {
    const lines = queue.value.map(
      (q) => `  { id = ${q.id}, name = ${JSON.stringify(q.name)}, key = ${JSON.stringify(q.effectName)}, pos = {${q.position.join(', ')}}, rot = {${q.rotation.join(', ')}}, scale = {${q.scale.join(', ')}} },`,
    )
    copyText(`local VFX_LIST = {\n${lines.join('\n')}\n}`, t('Lua 队列片段', 'Lua queue snippet'))
  } else if (selectedMeta.value) {
    const m = selectedMeta.value
    copyText(`{ id = ${m.id}, name = ${JSON.stringify(m.name)}, key = ${JSON.stringify(m.effectName)} }`, t('Lua 片段', 'Lua snippet'))
  }
}

function togglePlay() {
  if (!activePkg.value && previewMode.value !== 'queue') return
  telemetry.playing = !telemetry.playing
  engine?.setPlaying(telemetry.playing)
}

function restartPlay() {
  if (!activePkg.value && previewMode.value !== 'queue') return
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

function setPreviewScale(s: number) {
  previewScale.value = s
  engine?.setPreviewScale(s)
}

function toggleCameraBookmark() {
  if (!engine) return
  if (savedCamera.value) {
    engine.setCameraState(savedCamera.value)
    notify(t('已恢复锁定机位', 'Restored saved camera'))
  } else {
    savedCamera.value = engine.getCameraState()
    notify(t('已保存当前对比机位（再次点击恢复，右键清除）', 'Camera bookmarked (click to restore, right-click to clear)'))
  }
}

function clearCameraBookmark() {
  savedCamera.value = null
  notify(t('已清除保存的机位', 'Cleared camera bookmark'))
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

function capturePng(transparent = false) {
  if (!engine || (!activePkg.value && previewMode.value !== 'queue')) return
  const url = engine.capturePngDataUrl(transparent)
  const a = document.createElement('a')
  a.href = url
  const base = previewMode.value === 'queue' ? queuePackageName.value : (selectedMeta.value?.effectName || 'vfx')
  a.download = `${safeName(base)}${transparent ? '_alpha' : ''}.png`
  a.click()
  notify(transparent ? t('已保存透明背景 PNG 截图', 'Saved transparent PNG snapshot') : t('已保存当前帧 PNG 截图', 'Saved PNG snapshot'))
}

function exportSpriteSheet() {
  if (!engine || (!activePkg.value && previewMode.value !== 'queue')) return
  const url = engine.captureSpriteSheet(4, 4, 256, true)
  const a = document.createElement('a')
  a.href = url
  const base = previewMode.value === 'queue' ? queuePackageName.value : (selectedMeta.value?.effectName || 'vfx')
  a.download = `${safeName(base)}_spritesheet_4x4.png`
  a.click()
  notify(t('已导出 4×4 透明通道雪碧图 (1024×1024 PNG)', 'Exported 4x4 alpha sprite sheet (1024x1024 PNG)'))
}

function releaseRecorder() {
  engine?.setOnCycleComplete(undefined)
  if (mediaRecorder) {
    mediaRecorder.ondataavailable = mediaRecorder.onstop = mediaRecorder.onerror = null
    for (const track of mediaRecorder.stream.getTracks()) track.stop()
    mediaRecorder = null
  }
  recording.value = false
  recordingOneCycle.value = false
  finishingRecording.value = false
}

function startOrStopRecordWebm(oneCycle = false) {
  if (!engine || !canToggleRecording.value) return
  let stream: MediaStream | undefined
  try {
    if (mediaRecorder) {
      finishingRecording.value = true
      if (mediaRecorder.state !== 'inactive') mediaRecorder.stop()
      return
    }
    const chunks: Blob[] = []
    const base = previewMode.value === 'queue' ? queuePackageName.value : (selectedMeta.value?.effectName || 'vfx')
    const filename = safeName(base) + (oneCycle ? '_1cycle.webm' : '.webm')
    const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp9') ? 'video/webm;codecs=vp9' : 'video/webm'
    stream = engine.getCanvas().captureStream(60)
    mediaRecorder = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 6_000_000 })
    mediaRecorder.ondataavailable = (ev) => { if (ev.data.size > 0) chunks.push(ev.data) }
    mediaRecorder.onerror = () => {
      releaseRecorder()
      notify(t('WebM 录制中断，请重新录制', 'WebM recording interrupted. Please try again.'), true)
    }
    mediaRecorder.onstop = () => {
      const wasOne = recordingOneCycle.value
      releaseRecorder()
      if (!chunks.length) return notify(t('未录制到视频帧，请重新录制', 'No video frames captured. Please try again.'), true)
      download(new Blob(chunks), filename, 'video/webm')
      notify(wasOne ? t('已自动录满 1 周期并导出 WebM 视频', 'Recorded 1 full cycle and exported WebM') : t('已导出 60fps WebM 视频', 'Exported 60fps WebM video'))
    }
    mediaRecorder.start(250)
    recording.value = true
    recordingOneCycle.value = oneCycle
    engine.restart()
    if (oneCycle) {
      engine.setOnCycleComplete(() => {
        if (mediaRecorder && mediaRecorder.state === 'recording') {
          finishingRecording.value = true
          mediaRecorder.stop()
        }
      })
      notify(
        t(
          `正在精准录制 1 个周期（约 ${engine.getEffectDuration().toFixed(1)}s）...`,
          `Recording 1 exact cycle (~${engine.getEffectDuration().toFixed(1)}s)...`,
        ),
      )
    } else {
      notify(t('开始录制 60fps WebM...', 'Recording 60fps WebM...'))
    }
  } catch (err) {
    if (!mediaRecorder) stream?.getTracks().forEach(track => track.stop())
    releaseRecorder()
    notify(t('WebM 录制失败：', 'WebM recording failed: ') + messageOf(err), true)
  }
}

function beforeUnload(event: BeforeUnloadEvent) {
  const draftChanged = queue.value.some(row => (['position', 'rotation', 'scale'] as const).some(field =>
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

function stepCatalogSelection(delta: number) {
  if (!items.value.length) return
  const curIdx = selectedMeta.value
    ? items.value.findIndex((x) => x.effectName === selectedMeta.value?.effectName)
    : -1
  const nextIdx = curIdx < 0 ? 0 : Math.max(0, Math.min(items.value.length - 1, curIdx + delta))
  if (nextIdx === curIdx && curIdx >= 0) return
  const nextItem = items.value[nextIdx]
  if (nextItem) {
    scrollIndexIntoView(nextIdx)
    void selectEffect(nextItem)
  }
}

function onKeyDown(e: KeyboardEvent) {
  if (e.target instanceof Element && e.target.closest('input,textarea,select')) return
  if (document.querySelector('.studio-menu:popover-open')) return
  if (e.code === 'Space') { e.preventDefault(); togglePlay() }
  else if (e.key.toLowerCase() === 'r') { e.preventDefault(); restartPlay() }
  else if (e.key.toLowerCase() === 'f') { e.preventDefault(); engine?.resetCamera() }
  else if (e.key === 'ArrowRight') { e.preventDefault(); stepCatalogSelection(1) }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); stepCatalogSelection(-1) }
  else if (e.key === 'ArrowDown') { e.preventDefault(); stepCatalogSelection(cols.value) }
  else if (e.key === 'ArrowUp') { e.preventDefault(); stepCatalogSelection(-cols.value) }
  else if (e.key === '/') {
    e.preventDefault()
    docks.toolbox = true
    document.getElementById('asset-search')?.focus()
  }
}

function onSearchKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && query.value) {
    e.stopPropagation()
    query.value = ''
  }
}

function renderModeLabel(m?: number) {
  return [
    t('公告板', 'Billboard'),
    t('拉伸公告板', 'Stretched Billboard'),
    t('水平公告板', 'Horizontal Billboard'),
    t('垂直公告板', 'Vertical Billboard'),
    t('3D网格', '3D Mesh'),
    t('无渲染', 'None'),
  ][m ?? 0] ?? String(m)
}

function durationLabel(seconds: VfxCatalogItem['duration'], compact = false) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return t('时长未知', 'Unknown')
  return `${compact ? seconds.toFixed(1) : seconds}s`
}

function costLabel(item: VfxCatalogItem, digits: number) {
  const memory = item.memoryCost == null ? '—' : `${(item.memoryCost / 1024).toFixed(digits)} KB`
  return `${item.loadCost ?? '—'} / ${memory}`
}

function blendLabel(floats: Record<string, number>) {
  const dst = Math.round(floats._DstBlendMode ?? floats._DstBlend ?? 10)
  return dst === 1 ? t('Additive 加法', 'Additive') : t('AlphaBlend 混合', 'Alpha Blend')
}

function colorCss(c?: number[]) {
  if (!c) return '#ffffff'
  const r = Math.round(Math.min(1, Math.max(0, c[0])) * 255)
  const g = Math.round(Math.min(1, Math.max(0, c[1])) * 255)
  const b = Math.round(Math.min(1, Math.max(0, c[2])) * 255)
  return `rgb(${r},${g},${b})`
}

let listResizeObs: ResizeObserver | null = null
onMounted(async () => {
  window.addEventListener('keydown', onKeyDown)
  window.addEventListener('beforeunload', beforeUnload)
  window.flushStudioForClose = flushVfxEdits
  if (listEl.value) {
    const syncList = () => {
      if (!listEl.value) return
      viewportW.value = listEl.value.clientWidth || viewportW.value
      viewportH.value = listEl.value.clientHeight || viewportH.value
    }
    syncList()
    listResizeObs = new ResizeObserver(syncList)
    listResizeObs.observe(listEl.value)
  }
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
    await fetchCatalog()
    const firstPlayable = items.value.find((x) => x.hasVfx) || items.value[0]
    if (firstPlayable && !selectedMeta.value) void selectEffect(firstPlayable)
  } catch (err) {
    notify(t(`初始化失败: ${(err as Error).message}`, `Initialization failed: ${(err as Error).message}`), true)
  }
})

onUnmounted(() => {
  disposed = true
  delete window.flushStudioForClose
  window.clearTimeout(searchDebounce)
  catalogRequest?.abort()
  effectRequest?.abort()
  listResizeObs?.disconnect()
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
    <a class="home-back-link" href="/" :title="t('返回功能选择首页', 'Back to Home')" @click.prevent="goHome">
      <StudioIcon name="home" /><span>{{ t('首页', 'Home') }}</span>
    </a>
    <button class="file-button" popovertarget="vfx-file-menu" aria-haspopup="menu">
      {{ t('文件', 'File') }}<span data-icon="chevronDown"><StudioIcon name="chevronDown" /></span>
    </button>
    <div class="quick-access">
      <button @click="restartPlay" :title="t('重播特效 R', 'Replay VFX (R)')"><StudioIcon name="rotate" /></button>
      <button @click="engine?.resetCamera()" :title="t('重置视角 F', 'Reset Camera (F)')"><StudioIcon name="focus" /></button>
      <button @click="reloadLibrary" :title="t('刷新特效库', 'Reload VFX Library')"><StudioIcon name="layers" /></button>
    </div>
    <div role="tablist" :aria-label="t('功能区', 'Ribbon')" class="ribbon-tabs">
      <button role="tab" :aria-selected="ribbonTab === 'home'" @click="ribbonTab = 'home'">{{ t('主页', 'Home') }}</button>
      <button role="tab" :aria-selected="ribbonTab === 'playback'" @click="ribbonTab = 'playback'">{{ t('播放与采集', 'Playback & Capture') }}</button>
      <button role="tab" :aria-selected="ribbonTab === 'view'" @click="ribbonTab = 'view'">{{ t('视图', 'View') }}</button>
    </div>
    <div class="project-title">
      <i class="dot" :class="{ dirty: queue.length > 0 }"></i>
      <input v-model="giaPkgName" :disabled="exportingGia" :aria-label="t('导出包名称', 'Export Package Name')" maxlength="120" />
      <span id="save-state" v-if="boot">
        {{ t(`千星 ${boot.gameVersion} | ${boot.stats.readyEffects}/${boot.stats.totalEffects} 实时特效`, `Miliastra ${boot.gameVersion} | ${boot.stats.readyEffects}/${boot.stats.totalEffects} Live VFX`) }}
      </span>
    </div>
    <nav>
      <button
        class="secondary"
        :disabled="sendingToScene || (!selectedMeta && !queue.length)"
        :title="t('将当前特效或队列锚点发送到场景编辑器', 'Send current effect or queue anchors to Scene Editor')"
        @click="sendToEditorScene(previewMode === 'single')"
      >
        <StudioIcon name="export" />{{ t('发至场景', 'Send to Scene') }}
      </button>
      <button id="export" class="primary" :disabled="exportingGia" @click="openExportDialog">
        <StudioIcon name="download" />{{ t('导出 GIA', 'Export GIA') }}{{ queue.length ? ` (${queue.length})` : '' }}
      </button>
    </nav>
  </header>

  <div id="vfx-file-menu" popover class="studio-menu" role="menu">
    <button role="menuitem" @click="reloadLibrary"><StudioIcon name="layers" />{{ t('刷新本地特效库', 'Reload Local VFX Library') }}</button>
    <button role="menuitem" :disabled="!activePkg" @click="capturePng(false)"><StudioIcon name="export" />{{ t('保存当前帧 PNG', 'Save Frame PNG') }}</button>
    <button role="menuitem" :disabled="!activePkg" @click="capturePng(true)"><StudioIcon name="sparkles" />{{ t('保存透明背景 PNG', 'Save Transparent PNG') }}</button>
    <button role="menuitem" :disabled="!activePkg" @click="exportSpriteSheet"><StudioIcon name="grid" />{{ t('导出 4×4 雪碧图 PNG', 'Export 4x4 Sprite Sheet PNG') }}</button>
    <button role="menuitem" :disabled="!canToggleRecording" @click="startOrStopRecordWebm(true)"><StudioIcon name="clock" />{{ recording ? t('停止录制 WebM', 'Stop Recording WebM') : t('精准录制 1 周期 WebM', 'Record 1 Cycle WebM') }}</button>
    <hr />
    <button role="menuitem" :disabled="sendingToScene" @click="sendToEditorScene(previewMode === 'single')"><StudioIcon name="place" />{{ t('发送到主场景编辑器', 'Send to Scene Editor') }}</button>
    <button role="menuitem" @click="openExportDialog"><StudioIcon name="download" />{{ t('导出千星 GIA...', 'Export Miliastra GIA...') }}</button>
  </div>

  <!-- Row 2: Studio RibbonBar (66px) -->
  <div class="ribbon">
    <section :hidden="ribbonTab !== 'home'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: telemetry.playing }" @click="togglePlay" :title="t('播放/暂停 Space', 'Play/Pause (Space)')">
            <StudioIcon name="clock" />{{ telemetry.playing ? t('暂停', 'Pause') : t('播放', 'Play') }}
          </button>
          <button @click="restartPlay" :title="t('重播 R', 'Replay (R)')">
            <StudioIcon name="rotate" />{{ t('重播', 'Replay') }}
          </button>
          <button @click="stepFrame" :title="t('单步前进 1 帧', 'Step forward 1 frame')">
            <StudioIcon name="chevronRight" />{{ t('单步', 'Step') }}
          </button>
          <button :class="{ active: telemetry.loopOverride }" :aria-pressed="telemetry.loopOverride" @click="toggleLoop">
            <StudioIcon name="undo" />{{ t('循环', 'Loop') }}
          </button>
        </div>
        <span class="group-label">{{ t('播放控制', 'Playback') }}</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: envPreset === 'studio-dark' }" @click="setEnv('studio-dark')">
            <StudioIcon name="shadeSolid" />{{ t('暗影', 'Dark') }}
          </button>
          <button :class="{ active: envPreset === 'studio-gray' }" @click="setEnv('studio-gray')">
            <StudioIcon name="shadeMaterial" />{{ t('中性灰', 'Gray') }}
          </button>
          <button :class="{ active: envPreset === 'teyvat-day' }" @click="setEnv('teyvat-day')">
            <StudioIcon name="shadeRendered" />{{ t('昼景', 'Day') }}
          </button>
          <button :class="{ active: envPreset === 'teyvat-night' }" @click="setEnv('teyvat-night')">
            <StudioIcon name="shadeToon" />{{ t('星夜', 'Night') }}
          </button>
        </div>
        <span class="group-label">{{ t('背景环境', 'Backdrop') }}</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: bloomEnabled }" :aria-pressed="bloomEnabled" @click="toggleBloom">
            <StudioIcon name="sun" />{{ t('泛光', 'Bloom') }}
          </button>
          <button :class="{ active: showGrid }" :aria-pressed="showGrid" @click="toggleGrid">
            <StudioIcon name="grid" />{{ t('网格', 'Grid') }}
          </button>
          <button :class="{ active: showCharRef }" :aria-pressed="showCharRef" @click="toggleCharRef">
            <StudioIcon name="wirecylinder" />{{ t('角色比例', 'Char Scale') }}
          </button>
          <button
            :class="{ active: !!savedCamera }"
            @click="toggleCameraBookmark"
            @contextmenu.prevent="clearCameraBookmark"
            :title="t('左键保存/恢复对比机位，右键清除', 'Click to save/restore comparison camera; right-click to clear')"
          >
            <StudioIcon name="focus" />{{ savedCamera ? t('恢复机位', 'Restore Cam') : t('锁定机位', 'Save Cam') }}
          </button>
        </div>
        <span class="group-label">{{ t('视口辅助', 'Viewport') }}</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :disabled="!selectedMeta" @click="selectedMeta && addToQueue(selectedMeta)">
            <StudioIcon name="plusCircle" />{{ t('加入队列', 'Add Queue') }}
          </button>
          <button
            :class="{ active: previewMode === 'queue' }"
            :disabled="!queue.length"
            @click="togglePreviewMode"
            :title="t('在 3D 视口中同时叠加预览队列里的所有特效', 'Preview all queued effects together in 3D')"
          >
            <StudioIcon name="layers" />{{ t('合景预览', 'Composite') }}
          </button>
          <button :disabled="!activePkg" @click="capturePng(true)" :title="t('导出透明背景 PNG', 'Export transparent PNG')">
            <StudioIcon name="sparkles" />{{ t('透明 PNG', 'Alpha PNG') }}
          </button>
          <button
            :class="{ active: recording }"
            :disabled="!canToggleRecording"
            @click="startOrStopRecordWebm(true)"
            :title="t('从 t=0 自动录满 1 个完整周期并停止', 'Auto-record 1 full cycle from t=0 and stop')"
          >
            <StudioIcon name="clock" />{{ recording ? t('停止录制', 'Stop Rec') : t('录 1 周期', 'Rec 1 Cycle') }}
          </button>
        </div>
        <span class="group-label">{{ t('编排与采集', 'Stage & Capture') }}</span>
      </div>

      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: docks.toolbox }" :aria-pressed="docks.toolbox" @click="docks.toolbox = !docks.toolbox">
            <StudioIcon name="toolbox" />{{ t('特效库', 'Library') }}
          </button>
          <button :class="{ active: docks.explorer }" :aria-pressed="docks.explorer" @click="docks.explorer = !docks.explorer">
            <StudioIcon name="explorer" />{{ t('层级树', 'Hierarchy') }}
          </button>
          <button :class="{ active: docks.properties }" :aria-pressed="docks.properties" @click="docks.properties = !docks.properties">
            <StudioIcon name="sliders" />{{ t('属性', 'Properties') }}
          </button>
        </div>
        <span class="group-label">{{ t('面板', 'Panels') }}</span>
      </div>
    </section>

    <section :hidden="ribbonTab !== 'playback'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button v-for="s in [0.25, 0.5, 1, 1.5, 2]" :key="s" :class="{ active: telemetry.speed === s }" @click="setSpeed(s)">
            <StudioIcon name="clock" />{{ s }}x
          </button>
        </div>
        <span class="group-label">{{ t('播放倍速', 'Speed') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button v-for="sc in [0.5, 1, 2, 3]" :key="sc" :class="{ active: previewScale === sc }" :disabled="previewMode === 'queue'" @click="setPreviewScale(sc)">
            <StudioIcon name="scale" />{{ sc }}x
          </button>
        </div>
        <span class="group-label">{{ t('预览尺寸', 'Scale') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button :disabled="!activePkg" @click="capturePng(false)"><StudioIcon name="export" />{{ t('带底 PNG', 'Frame PNG') }}</button>
          <button :disabled="!activePkg" @click="capturePng(true)"><StudioIcon name="sparkles" />{{ t('透明 PNG', 'Alpha PNG') }}</button>
          <button :disabled="!activePkg" @click="exportSpriteSheet"><StudioIcon name="grid" />{{ t('4×4 雪碧图', '4x4 Sheet') }}</button>
          <button :class="{ active: recording && recordingOneCycle }" :disabled="!canToggleRecording" @click="startOrStopRecordWebm(true)">
            <StudioIcon name="clock" />{{ recording ? t('停止录制', 'Stop Rec') : t('录 1 周期', 'Rec 1 Cycle') }}
          </button>
          <button :class="{ active: recording && !recordingOneCycle }" :disabled="!canToggleRecording" @click="startOrStopRecordWebm(false)">
            <StudioIcon name="clock" />{{ t('自由录制', 'Free Rec') }}
          </button>
        </div>
        <span class="group-label">{{ t('导出素材', 'Capture') }}</span>
      </div>
    </section>

    <section :hidden="ribbonTab !== 'view'" role="tabpanel">
      <div class="ribbon-group">
        <div class="commands">
          <button :class="{ active: docks.toolbox }" @click="docks.toolbox = !docks.toolbox"><StudioIcon name="toolbox" />{{ t('特效库', 'Library') }}</button>
          <button :class="{ active: docks.explorer }" @click="docks.explorer = !docks.explorer"><StudioIcon name="explorer" />{{ t('层级树', 'Hierarchy') }}</button>
          <button :class="{ active: docks.properties }" @click="docks.properties = !docks.properties"><StudioIcon name="sliders" />{{ t('属性', 'Properties') }}</button>
          <button @click="resetLayout"><StudioIcon name="layout" />{{ t('重置布局', 'Reset Layout') }}</button>
        </div>
        <span class="group-label">{{ t('窗口', 'Panels') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button @click="engine?.snapView('iso')"><StudioIcon name="cube" />{{ t('总览', 'Overview') }}</button>
          <button @click="engine?.snapView('top')"><StudioIcon name="layers" />{{ t('俯视', 'Top') }}</button>
          <button @click="engine?.snapView('front')"><StudioIcon name="front" />{{ t('正视', 'Front') }}</button>
          <button @click="engine?.snapView('right')"><StudioIcon name="right" />{{ t('右视', 'Right') }}</button>
          <button :class="{ active: !!savedCamera }" @click="toggleCameraBookmark" @contextmenu.prevent="clearCameraBookmark">
            <StudioIcon name="focus" />{{ savedCamera ? t('恢复机位', 'Restore Cam') : t('保存机位', 'Save Cam') }}
          </button>
        </div>
        <span class="group-label">{{ t('视角与对比', 'Camera') }}</span>
      </div>
    </section>
  </div>

  <!-- Row 3: Studio Workspace -->
  <main class="workspace" :style="paneStyle">
    <div class="center-column">
      <!-- Top: 3D Real-Time VFX Viewport -->
      <section class="viewport-wrap">
        <div class="document-bar">
          <div class="document-tabs" role="tablist">
            <div class="document-tab" role="tab" aria-selected="true" v-if="previewMode === 'queue'">
              <StudioIcon name="layers" />
              <span class="tab-name">{{ t(`合景队列预览（${queue.length} 项）`, `Composite Queue (${queue.length})`) }}</span>
            </div>
            <div class="document-tab" role="tab" aria-selected="true" v-else-if="selectedMeta">
              <StudioIcon name="sun" />
              <span class="tab-name">{{ selectedMeta.name }} (#{{ selectedMeta.id }})</span>
            </div>
            <div class="document-tab" role="tab" aria-selected="true" v-else>
              <StudioIcon name="workspace" />
              <span class="tab-name">{{ t('未选择特效', 'No Effect Selected') }}</span>
            </div>
          </div>
          <span id="viewport-tool" style="margin-left:auto;display:flex;align-items:center;gap:4px;" v-if="selectedMeta">
            <button style="height:22px;padding:0 6px;font-size:11px;color:var(--studio-secondary)" :title="t('点击复制官方数字 ID', 'Click to copy official ID')" @click="copyText(String(selectedMeta.id), t('特效 ID', 'VFX ID'))">
              #{{ selectedMeta.id }}
            </button>
            <button style="height:22px;padding:0 6px;font-size:11px;color:var(--studio-secondary)" :title="t('点击复制内部名', 'Click to copy internal name')" @click="copyText(selectedMeta.effectName, t('内部名', 'Internal Name'))">
              {{ selectedMeta.effectName }}
            </button>
            <button style="height:22px;padding:0 6px;font-size:11px;color:var(--studio-accent)" :title="t('复制 Lua 代码片段', 'Copy Lua snippet')" @click="copyLuaSnippet">
              Lua
            </button>
          </span>
        </div>

        <div id="viewport">
          <div ref="canvasHost" style="width:100%;height:100%;position:relative;"></div>

          <div id="selection-toolbar" v-if="previewMode === 'queue'">
            <span data-icon="layers"><StudioIcon name="layers" /></span>
            <span id="selection-label">
              {{ t(`队列合景 (${queue.length}) | 总负荷 ${queueStats.load} | ${queueStats.memKb} KB`, `Composite (${queue.length}) | Load ${queueStats.load} | ${queueStats.memKb} KB`) }}
            </span>
          </div>
          <div id="selection-toolbar" v-else-if="selectedMeta">
            <span data-icon="sun"><StudioIcon name="sun" /></span>
            <span id="selection-label">
              {{ selectedMeta.name }} #{{ selectedMeta.id }} | {{ selectedMeta.isLoop ? t('循环', 'Loop') : durationLabel(selectedMeta.duration) }}
            </span>
          </div>

          <div id="viewport-shading" :aria-label="t('快捷环境切换', 'Quick backdrop switch')">
            <button :class="{ active: envPreset === 'studio-dark' }" :title="t('暗影工作室', 'Dark Studio')" @click="setEnv('studio-dark')"><StudioIcon name="shadeSolid" /></button>
            <button :class="{ active: envPreset === 'studio-gray' }" :title="t('中性灰', 'Neutral Gray')" @click="setEnv('studio-gray')"><StudioIcon name="shadeMaterial" /></button>
            <button :class="{ active: envPreset === 'teyvat-day' }" :title="t('提瓦特昼景', 'Teyvat Day')" @click="setEnv('teyvat-day')"><StudioIcon name="shadeRendered" /></button>
            <button :class="{ active: envPreset === 'teyvat-night' }" :title="t('星夜蓝幕', 'Starry Night')" @click="setEnv('teyvat-night')"><StudioIcon name="shadeToon" /></button>
          </div>

          <div id="viewport-help">
            <span>{{ t('左键 旋转', 'LMB Orbit') }}</span>
            <span>{{ t('右键/Shift 平移', 'RMB/Shift Pan') }}</span>
            <span>{{ t('滚轮 缩放', 'Wheel Zoom') }}</span>
            <span>{{ t('Space 播放', 'Space Play') }}</span>
            <span>{{ t('↑↓←→ 切特效', 'Arrows Switch') }}</span>
            <span>{{ t('R 重播', 'R Replay') }}</span>
            <span>{{ t('F 聚焦', 'F Focus') }}</span>
          </div>

          <div class="loading-overlay" v-if="loadingVfx">
            <div class="loader"></div>
            <span>{{ t('正在加载实时特效资源...', 'Loading real-time VFX assets...') }}</span>
          </div>
        </div>

        <!-- Compact Studio Playback Timeline Bar -->
        <div class="vfx-timeline">
          <button :class="{ active: telemetry.playing }" @click="togglePlay" title="Space">
            {{ telemetry.playing ? t('暂停', 'Pause') : t('播放', 'Play') }}
          </button>
          <button @click="restartPlay" title="R">{{ t('重播', 'Replay') }}</button>
          <button @click="stepFrame">{{ t('+1帧', '+1f') }}</button>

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

          <div class="vfx-speed-group" :title="t('播放倍速', 'Playback speed')">
            <button v-for="s in [0.25, 0.5, 1, 1.5, 2]" :key="s" :class="{ active: telemetry.speed === s }" @click="setSpeed(s)">
              {{ s }}x
            </button>
          </div>

          <div class="vfx-speed-group" v-if="previewMode === 'single'" :title="t('临时预览缩放比例', 'Preview scale multiplier')">
            <button v-for="sc in [0.5, 1, 2, 3]" :key="sc" :class="{ active: previewScale === sc }" @click="setPreviewScale(sc)">
              {{ sc }}×
            </button>
          </div>
          <span v-if="previewMode === 'single' && previewScale !== 1 && selectedMeta?.notRecommendedScale" class="vfx-scale-warn" :title="t('官方标记此特效不建议缩放', 'Officially marked as not recommended for scaling')">
            {{ t('不建议缩放', 'Avoid scaling') }}
          </span>

          <button :class="{ active: telemetry.loopOverride }" @click="toggleLoop">{{ t('循环', 'Loop') }}</button>

          <label class="vfx-bloom-slider" v-if="bloomEnabled">
            {{ t('泛光', 'Bloom') }}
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
        :title="t('拖拽调整特效库高度', 'Drag to resize VFX library height')"
      ></div>

      <!-- Bottom: Sleek Visual-First VFX Toolbox -->
      <section id="toolbox-panel" class="panel library" :hidden="!docks.toolbox" :aria-label="t('特效工具箱', 'VFX Toolbox')">
        <header class="dock-title vfx-tb-bar">
          <span data-icon="toolbox"><StudioIcon name="toolbox" /></span>
          <h2>{{ t('特效库', 'VFX Library') }}</h2>

          <div class="library-tabs vfx-tb-tabs" role="tablist">
            <button :class="{ active: filterTab === 'all' }" @click="filterTab = 'all'">{{ t('全部', 'All') }}</button>
            <button :class="{ active: filterTab === 'loop' }" @click="filterTab = 'loop'">{{ t('循环', 'Loop') }}</button>
            <button :class="{ active: filterTab === 'once' }" @click="filterTab = 'once'">{{ t('单次', 'One-Shot') }}</button>
            <button :class="{ active: filterTab === 'fav' }" @click="filterTab = 'fav'">{{ t('收藏', 'Fav') }}</button>
            <button :class="{ active: filterTab === 'recent' }" @click="filterTab = 'recent'">{{ t('最近', 'Recent') }}</button>
          </div>

          <select v-model="selectedGroup" class="vfx-tb-select" :aria-label="t('特效来源', 'VFX source')">
            <option value="">{{ t('全部来源', 'All Sources') }}</option>
            <option v-for="g in boot?.sourceGroups || []" :key="g.name" :value="g.name">
              {{ displayVfxGroup(g.name) }} ({{ g.count }})
            </option>
          </select>

          <button
            v-if="selectedTags.length"
            type="button"
            class="vfx-tb-pill"
            :title="t('点击清除已选标签', 'Click to clear selected tags')"
            @click="selectedTags = []; void fetchCatalog()"
          >
            {{ t(`${selectedTags.length} 标签`, `${selectedTags.length} tag(s)`) }} <StudioIcon name="close" />
          </button>
          <button
            v-if="maxLoadCost != null"
            type="button"
            class="vfx-tb-pill"
            :title="t('点击取消负荷上限', 'Click to clear load limit')"
            @click="maxLoadCost = null"
          >
            {{ t(`负荷≤${maxLoadCost}`, `Load≤${maxLoadCost}`) }} <StudioIcon name="close" />
          </button>

          <div class="vfx-tb-right">
            <label class="search vfx-tb-search">
              <span data-icon="search"><StudioIcon name="search" /></span>
              <input
                id="asset-search"
                v-model="query"
                :placeholder="t('搜索...', 'Search...')"
                autocomplete="off"
                :aria-label="t('搜索特效', 'Search effects')"
                @keydown="onSearchKeydown"
              />
              <button v-if="query" type="button" class="search-clear" :title="t('清空 (Esc)', 'Clear (Esc)')" @click="query = ''">
                <StudioIcon name="close" />
              </button>
              <kbd v-else>/</kbd>
            </label>

            <button
              ref="filterBtn"
              type="button"
              class="vfx-tb-icon-btn"
              :class="{ 'has-dot': hasExtraFilters }"
              popovertarget="vfx-filter-menu"
              aria-haspopup="true"
              :title="t('标签、负荷上限与排序', 'Tags, load budget, and sort')"
              :aria-label="t('筛选与标签', 'Filter and tags')"
            >
              <StudioIcon name="sliders" />
            </button>

            <span id="result-count" class="vfx-tb-count" :title="boot ? t(`${boot.stats.readyEffects}/${boot.stats.totalEffects} 可实时预览`, `${boot.stats.readyEffects}/${boot.stats.totalEffects} playable in 3D`) : ''">
              {{ totalCount.toLocaleString() }}
            </span>

            <div class="library-view-switch" role="group" :aria-label="t('显示方式', 'View mode')">
              <button :aria-pressed="viewMode === 'grid'" :title="t('网格视图', 'Grid view')" @click="viewMode = 'grid'">
                <StudioIcon name="grid" />
              </button>
              <button :aria-pressed="viewMode === 'list'" :title="t('列表视图', 'List view')" @click="viewMode = 'list'">
                <StudioIcon name="list" />
              </button>
              <button :aria-pressed="showDetail" :title="t('切换详情栏', 'Toggle detail drawer')" @click="showDetail = !showDetail">
                <StudioIcon name="sidebarRight" />
              </button>
              <button :aria-pressed="toolboxExpanded" :title="toolboxExpanded ? t('还原高度', 'Restore height') : t('展开特效库', 'Expand library')" @click="toggleToolboxExpanded">
                <StudioIcon :name="toolboxExpanded ? 'shrink' : 'expand'" />
              </button>
            </div>

            <button class="dock-close" :title="t('关闭特效库', 'Close VFX Library')" @click="docks.toolbox = false">
              <StudioIcon name="close" />
            </button>
          </div>
        </header>

        <!-- Floating Filter, Load Budget & Tag Popover -->
        <div
          id="vfx-filter-menu"
          ref="filterPopover"
          class="studio-menu vfx-filter-popover"
          popover
          :aria-label="t('特效筛选与标签', 'VFX filters and tags')"
          @beforetoggle="positionFilterPopover"
        >
          <div class="vfx-pop-section">
            <div class="vfx-pop-title">{{ t('负荷上限', 'Load Budget') }}</div>
            <div class="vfx-pop-grid-4">
              <button type="button" class="vfx-pop-seg" :class="{ active: maxLoadCost === null }" @click="maxLoadCost = null">{{ t('不限', 'Any') }}</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: maxLoadCost === 100 }" @click="maxLoadCost = 100">≤100</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: maxLoadCost === 300 }" @click="maxLoadCost = 300">≤300</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: maxLoadCost === 600 }" @click="maxLoadCost = 600">≤600</button>
            </div>
          </div>

          <div class="vfx-pop-section">
            <div class="vfx-pop-title">{{ t('排序', 'Sort') }}</div>
            <div class="vfx-pop-grid-3">
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'ready_id' }" @click="sortBy = 'ready_id'">{{ t('默认', 'Default') }}</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'id' }" @click="sortBy = 'id'">ID</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'name' }" @click="sortBy = 'name'">{{ t('名称', 'Name') }}</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'duration' }" @click="sortBy = 'duration'">{{ t('时长', 'Duration') }}</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'loadCost' }" @click="sortBy = 'loadCost'">{{ t('负荷高→低', 'Load High→Low') }}</button>
              <button type="button" class="vfx-pop-seg" :class="{ active: sortBy === 'loadCostAsc' }" @click="sortBy = 'loadCostAsc'">{{ t('负荷低→高', 'Load Low→High') }}</button>
            </div>
          </div>

          <div class="vfx-pop-section" v-if="quickElementTags.length || groupedTags.length">
            <div class="vfx-pop-head">
              <span class="vfx-pop-title">{{ t('标签', 'Tags') }}{{ selectedTags.length ? ` (${selectedTags.length})` : '' }}</span>
              <div style="display:flex;gap:4px;">
                <button
                  type="button"
                  class="vfx-pop-inline-btn"
                  :class="{ active: tagMode === 'any' }"
                  :title="t('切换多标签匹配为交集(AND)或并集(OR)', 'Switch multi-tag matching between AND and OR')"
                  @click="tagMode = tagMode === 'all' ? 'any' : 'all'"
                >
                  {{ tagMode === 'all' ? t('交集 AND', 'Match ALL') : t('并集 OR', 'Match ANY') }}
                </button>
                <button
                  type="button"
                  class="vfx-pop-inline-btn"
                  :class="{ active: showAllTags }"
                  @click="showAllTags = !showAllTags"
                >
                  {{ showAllTags ? t('收起全部', 'Collapse') : t('全部标签', 'All Tags') }}
                </button>
              </div>
            </div>

            <div class="vfx-pop-chips" v-if="!showAllTags">
              <button
                v-for="tag in quickElementTags"
                :key="tag.id"
                type="button"
                class="vfx-pop-chip"
                :class="{ active: selectedTags.includes(tag.id) }"
                @click="toggleTag(tag.id)"
              >
                {{ tag.name }}
              </button>
            </div>

            <div v-else class="vfx-pop-all-tags">
              <div v-for="[gName, tags] in groupedTags" :key="gName" class="vfx-tag-row">
                <span class="vfx-tag-group-label">{{ gName }}</span>
                <button
                  v-for="tag in tags"
                  :key="tag.id"
                  type="button"
                  class="vfx-pop-chip"
                  :class="{ active: selectedTags.includes(tag.id) }"
                  @click="toggleTag(tag.id)"
                >
                  {{ tag.name }}
                </button>
              </div>
            </div>
          </div>

          <div class="vfx-pop-footer">
            <label class="vfx-pop-check">
              <input type="checkbox" v-model="readyOnly" />{{ t('仅实时 3D', 'Live 3D Only') }}
            </label>
            <button v-if="hasAnyFilter" type="button" class="vfx-pop-reset" @click="clearFilters">{{ t('重置', 'Reset') }}</button>
          </div>
        </div>

        <!-- Visual-First Virtualized Gallery Body -->
        <div class="vfx-tb-body">
          <div ref="listEl" class="vfx-tb-viewport" :data-layout="viewMode" @scroll.passive="onListScroll">
            <div v-if="items.length" class="asset-spacer" :style="{ height: totalHeight + 'px' }">
              <div class="vfx-tb-grid" :data-layout="viewMode" :style="gridStyle">
                <div
                  v-for="item in visibleItems"
                  :key="item.effectName"
                  class="vfx-tb-card"
                  :class="{ selected: previewMode === 'single' && selectedMeta?.effectName === item.effectName }"
                  :title="[item.name, `#${item.id}`, item.effectName, item.isLoop ? t('循环', 'Loop') : durationLabel(item.duration), t(`负荷 ${costLabel(item, 0)}`, `Load ${costLabel(item, 0)}`)].join('\n')"
                  @click="selectEffect(item)"
                >
                  <div class="vfx-tb-thumb">
                    <img v-if="item.thumbUrl" :src="item.thumbUrl + libraryQuery" :alt="item.name" loading="lazy" decoding="async" />
                    <StudioIcon v-else name="sun" />
                  </div>

                  <span v-if="!item.hasVfx" class="vfx-tb-dot icon-only" :title="t('仅图标', 'Icon only')" />
                  <span v-else-if="item.isLoop" class="vfx-tb-dot loop" :title="t('循环特效', 'Looping VFX')" />

                  <div v-if="viewMode === 'grid'" class="vfx-tb-caption">
                    <span>{{ item.name }}</span>
                  </div>
                  <div v-else class="vfx-tb-list-body">
                    <span class="vfx-tb-list-name">{{ item.name }}</span>
                    <span class="vfx-tb-list-desc">{{ item.effectName }}</span>
                    <span class="vfx-tb-list-meta">
                      <span class="card-size">{{ item.isLoop ? t('循环', 'Loop') : durationLabel(item.duration, true) }}</span>
                      <span class="card-size" v-if="item.loadCost != null">{{ item.loadCost }}</span>
                      <span class="card-id">#{{ item.id }}</span>
                    </span>
                  </div>

                  <div class="card-actions" @click.stop>
                    <button
                      type="button"
                      class="card-act-btn"
                      :class="{ favorited: favorites.includes(item.effectName) }"
                      :title="t('收藏', 'Favorite')"
                      @click="toggleFav(item)"
                    >
                      <StudioIcon :name="favorites.includes(item.effectName) ? 'starFilled' : 'star'" />
                    </button>
                    <button type="button" class="card-act-btn add-btn" :title="t('加入 GIA 队列', 'Add to GIA queue')" @click="addToQueue(item)">
                      <StudioIcon name="plus" />
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <div v-else-if="!loadingList" class="toolbox-empty">
              <template v-if="catalogError">
                <p role="alert">{{ t('特效列表加载失败，', 'Failed to load VFX list: ') }}{{ catalogError }}</p>
                <div class="empty-actions">
                  <button @click="fetchCatalog()">{{ t('重新加载', 'Reload') }}</button>
                </div>
              </template>
              <template v-else-if="boot && !boot.stats.available">
                <p>{{ t('未检测到本地 VFX 特效库', 'Local VFX Library Not Found') }}</p>
                <small v-if="isZh" style="max-width:420px;text-align:center;line-height:1.6;">
                  请将 VFX 素材目录放置于工作区 <code>vfx_library/</code>，或在 <code>config.local.json</code> 中设置 <code>vfxRoot</code> 后刷新。
                </small>
                <small v-else style="max-width:420px;text-align:center;line-height:1.6;">
                  Place the VFX library folder in <code>vfx_library/</code> or configure <code>vfxRoot</code> in <code>config.local.json</code>, then reload.
                </small>
                <div class="empty-actions">
                  <button class="primary" :disabled="recording || giaBusy" @click="emit('request-install')">
                    <StudioIcon name="download" />{{ t('下载并安装特效库 (65.5 MB)', 'Download & Install VFX Library (65.5 MB)') }}
                  </button>
                  <button @click="reloadLibrary">{{ t('刷新特效库', 'Reload Library') }}</button>
                </div>
              </template>
              <template v-else>
                <p>{{
                  filterTab === 'recent'
                    ? t('还没有最近浏览记录', 'No recently viewed effects')
                    : filterTab === 'fav'
                      ? t('还没有收藏的特效', 'No favorite effects yet')
                      : t('当前筛选条件下没有匹配的特效', 'No effects match current filters')
                }}</p>
                <div class="empty-actions" v-if="hasAnyFilter">
                  <button @click="clearFilters">{{ t('重置筛选', 'Reset Filters') }}</button>
                </div>
              </template>
            </div>
          </div>

          <!-- Optional Right Compact Detail Drawer (OFF by default) -->
          <aside class="vfx-tb-detail" v-if="showDetail && selectedMeta" :aria-label="t('选中特效详情', 'Selected VFX details')">
            <div class="vfx-tb-detail-top">
              <div class="vfx-tb-detail-preview">
                <img v-if="selectedMeta.thumbUrl" :src="selectedMeta.thumbUrl + libraryQuery" :alt="selectedMeta.name" />
                <StudioIcon v-else name="sun" />
              </div>
              <div class="vfx-tb-detail-info">
                <div class="vfx-tb-detail-head">
                  <h3 :title="selectedMeta.name">{{ selectedMeta.name }}</h3>
                  <button class="detail-fav" :class="{ favorited: isCurrentFav }" :title="t('收藏', 'Favorite')" @click="toggleFav(selectedMeta)">
                    <StudioIcon :name="isCurrentFav ? 'starFilled' : 'star'" />
                  </button>
                </div>
                <div class="vfx-tb-detail-meta">
                  <span>#{{ selectedMeta.id }}</span>
                  <span>{{ selectedMeta.isLoop ? t('循环', 'Loop') : durationLabel(selectedMeta.duration) }}</span>
                  <span>{{ t('负荷 ', 'Load ') }}{{ costLabel(selectedMeta, 0) }}</span>
                </div>
                <div class="vfx-tb-detail-btns">
                  <button class="primary" @click="addToQueue(selectedMeta)">
                    <StudioIcon name="plus" />{{ t('加入队列', 'Add Queue') }}
                  </button>
                  <button class="secondary" :title="t('复制 Lua 片段', 'Copy Lua snippet')" @click="copyLuaSnippet">Lua</button>
                </div>
              </div>
            </div>
            <div class="detail-tags" v-if="selectedMeta.tags?.length">
              <button
                v-for="(tag, ti) in selectedMeta.tags.slice(0, 8)"
                :key="tag"
                class="detail-tag"
                @click="selectedMeta.tagIds[ti] && toggleTag(selectedMeta.tagIds[ti])"
              >
                {{ tag }}
              </button>
            </div>
          </aside>
        </div>
      </section>
    </div>

    <!-- Vertical Pane Splitter -->
    <div
      v-if="docks.explorer || docks.properties"
      class="pane-splitter vertical"
      :class="{ dragging: draggingSplitter === 'scene' }"
      @pointerdown="startSplit('scene', $event)"
      :title="t('拖拽调整右侧面板宽度', 'Drag to resize right panel width')"
    ></div>

    <!-- Right Docked Panel: Explorer + Properties -->
    <aside id="scene-panel" :hidden="!docks.explorer && !docks.properties" :aria-label="t('层级与属性', 'Hierarchy and Properties')">
      <section id="explorer-panel" class="panel" :hidden="!docks.explorer">
        <div class="dock-title">
          <span data-icon="explorer"><StudioIcon name="explorer" /></span>
          <h2>{{ t('层级树', 'Hierarchy') }}</h2>
          <span id="node-count">{{ t(`${hierarchy.length} 节点`, `${hierarchy.length} nodes`) }}</span>
          <span class="vfx-panel-badge" v-if="telemetry.emitterCount">{{ t(`${telemetry.emitterCount} 发射器`, `${telemetry.emitterCount} emitters`) }}</span>
          <button class="dock-close" :title="t('关闭层级树', 'Close Hierarchy')" @click="docks.explorer = false"><StudioIcon name="close" /></button>
        </div>

        <div class="search vfx-tree-search">
          <StudioIcon name="search" />
          <input v-model="nodeFilter" :placeholder="t('筛选节点...', 'Filter nodes...')" />
          <button v-if="nodeFilter" class="search-clear" @click="nodeFilter = ''"><StudioIcon name="close" /></button>
        </div>

        <div class="outliner vfx-tree-list">
          <div class="vfx-tree-banner" v-if="previewMode === 'queue' && activePkg">
            <StudioIcon name="layers" />
            <span>{{ t(`合景队列（${queue.length} 项）`, `Composite Queue (${queue.length})`) }}</span>
          </div>

          <div
            v-for="h in filteredHierarchy"
            :key="h.path"
            class="vfx-tree-row"
            :class="{
              selected: selectedNodePath === h.path,
              'hidden-row': !h.visible,
              'is-root': h.depth === 0,
            }"
            :style="{ '--tree-depth': h.depth }"
            @click="selectedNodePath = h.path"
          >
            <span v-if="h.depth > 0" class="vfx-tree-guide" aria-hidden="true" />
            <StudioIcon
              class="vfx-tree-ico"
              :class="{ 'ico-ps': h.hasParticleSystem, 'ico-mesh': h.hasMeshRenderer }"
              :name="h.depth === 0 && !h.hasParticleSystem ? 'workspace' : h.hasParticleSystem ? 'sun' : h.hasMeshRenderer ? 'meshpart' : 'folder'"
            />
            <span class="vfx-tree-label" :title="h.name">{{ h.name }}</span>
            <span
              v-if="h.hasParticleSystem"
              class="vfx-tree-pill"
              :class="{ active: h.activeParticles > 0 }"
            >
              {{ h.activeParticles }}/{{ h.maxParticles }}
            </span>
            <button
              class="vfx-tree-eye"
              :title="h.visible ? t('隐藏该层', 'Hide layer') : t('显示该层', 'Show layer')"
              @click.stop="toggleNodeVis(h)"
            >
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
        :title="t('拖拽调整层级树高度', 'Drag to resize hierarchy height')"
      ></div>

      <section id="properties-panel" class="panel" :hidden="!docks.properties">
        <div class="dock-title">
          <span data-icon="sliders"><StudioIcon name="sliders" /></span>
          <h2 id="properties-title">{{ t('属性', 'Properties') }}</h2>
          <div class="prop-tabs">
            <button :class="{ active: propTab === 'params' }" @click="propTab = 'params'">{{ t('参数', 'Params') }}</button>
            <button :class="{ active: propTab === 'materials' }" @click="propTab = 'materials'">{{ t('材质', 'Mats') }}({{ materialEntries.length }})</button>
            <button :class="{ active: propTab === 'queue' }" @click="propTab = 'queue'">{{ t('队列', 'Queue') }}({{ queue.length }})</button>
          </div>
          <button class="dock-close" :title="t('关闭属性', 'Close Properties')" @click="docks.properties = false"><StudioIcon name="close" /></button>
        </div>

        <!-- Tab 1: ParticleSystem & Node Parameters -->
        <div class="object-inspector vfx-inspector" v-if="propTab === 'params'">
          <div class="vfx-meta-card" v-if="selectedMeta">
            <div class="vfx-meta-head">
              <strong class="vfx-meta-name" :title="selectedMeta.name">{{ selectedMeta.name }}</strong>
              <button class="vfx-id-pill" :title="t('点击复制官方 ID', 'Click to copy official ID')" @click="copyText(String(selectedMeta.id), t('特效 ID', 'VFX ID'))">
                #{{ selectedMeta.id }}
              </button>
            </div>
            <div class="vfx-meta-code-row">
              <button class="vfx-code-btn" :title="t(`点击复制内部名：${selectedMeta.effectName}`, `Click to copy internal name: ${selectedMeta.effectName}`)" @click="copyText(selectedMeta.effectName, t('内部名', 'Internal Name'))">
                {{ selectedMeta.effectName }}
              </button>
              <button class="vfx-lua-btn" :title="t('复制 Lua 代码片段', 'Copy Lua snippet')" @click="copyLuaSnippet">Lua</button>
            </div>
            <div class="vfx-stat-grid">
              <div class="vfx-stat-cell">
                <span>{{ t('类型', 'Type') }}</span>
                <strong>{{ selectedMeta.isLoop ? t('循环常驻', 'Looping') : t(`单次 ${durationLabel(selectedMeta.duration)}`, `One-Shot ${durationLabel(selectedMeta.duration)}`) }}</strong>
              </div>
              <div class="vfx-stat-cell">
                <span>{{ t('负荷', 'Load') }}</span>
                <strong>{{ selectedMeta.loadCost ?? '—' }}</strong>
              </div>
              <div class="vfx-stat-cell">
                <span>{{ t('内存', 'Memory') }}</span>
                <strong>{{ selectedMeta.memoryCost == null ? '—' : `${(selectedMeta.memoryCost / 1024).toFixed(1)} KB` }}</strong>
              </div>
              <div class="vfx-stat-cell" :class="{ warn: selectedMeta.notRecommendedScale }">
                <span>{{ t('缩放', 'Scaling') }}</span>
                <strong>{{ selectedMeta.notRecommendedScale ? t('不建议', 'Avoid') : t('支持', 'Supported') }}</strong>
              </div>
            </div>
          </div>

          <details open v-if="selectedNodeData" class="vfx-prop-section">
            <summary class="vfx-prop-summary">
              <StudioIcon name="chevronRight" />
              <span>{{ t('节点变换', 'Node Transform') }}</span>
              <span class="vfx-summary-sub" :title="selectedNodeData.name">{{ selectedNodeData.name }}</span>
            </summary>
            <div class="vfx-vec-row">
              <span class="vfx-vec-label">{{ t('位置', 'Position') }}</span>
              <div class="vfx-vec-chips">
                <span class="vfx-vec-chip" data-axis="X"><i>X</i>{{ selectedNodeData.pos[0] }}</span>
                <span class="vfx-vec-chip" data-axis="Y"><i>Y</i>{{ selectedNodeData.pos[1] }}</span>
                <span class="vfx-vec-chip" data-axis="Z"><i>Z</i>{{ selectedNodeData.pos[2] }}</span>
              </div>
            </div>
            <div class="vfx-vec-row">
              <span class="vfx-vec-label">{{ t('缩放', 'Scale') }}</span>
              <div class="vfx-vec-chips">
                <span class="vfx-vec-chip" data-axis="X"><i>X</i>{{ selectedNodeData.scale[0] }}</span>
                <span class="vfx-vec-chip" data-axis="Y"><i>Y</i>{{ selectedNodeData.scale[1] }}</span>
                <span class="vfx-vec-chip" data-axis="Z"><i>Z</i>{{ selectedNodeData.scale[2] }}</span>
              </div>
            </div>
          </details>

          <details open v-if="selectedNodeData?.particleSystem" class="vfx-prop-section">
            <summary class="vfx-prop-summary">
              <StudioIcon name="chevronRight" />
              <span>{{ t('发射器参数', 'Emitter Parameters') }}</span>
              <span class="vfx-summary-sub">{{ renderModeLabel(selectedNodeData.particleRenderer?.renderMode) }}</span>
            </summary>
            <div class="vfx-kv-grid">
              <div class="vfx-kv-cell"><span>{{ t('模拟空间', 'Sim Space') }}</span><strong>{{ selectedNodeData.particleSystem.worldSpace ? 'World' : 'Local' }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('最大粒子', 'Max Particles') }}</span><strong>{{ selectedNodeData.particleSystem.maxParticles }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('时长', 'Duration') }}</span><strong>{{ selectedNodeData.particleSystem.duration }}s</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('生命周期', 'Lifetime') }}</span><strong>{{ selectedNodeData.particleSystem.startLifetime?.scalar ?? '—' }}s</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('初始速度', 'Start Speed') }}</span><strong>{{ selectedNodeData.particleSystem.startSpeed?.scalar ?? '—' }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('初始尺寸', 'Start Size') }}</span><strong>{{ selectedNodeData.particleSystem.startSize?.scalar ?? '—' }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('发射速率', 'Rate/Time') }}</span><strong>{{ selectedNodeData.particleSystem.emission?.rateOverTime?.scalar ?? 0 }}/s</strong></div>
              <div class="vfx-kv-cell"><span>Burst</span><strong>{{ selectedNodeData.particleSystem.emission?.bursts?.length ?? 0 }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('循环', 'Looping') }}</span><strong>{{ selectedNodeData.particleSystem.looping ? t('是', 'Yes') : t('否', 'No') }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('预热', 'Prewarm') }}</span><strong>{{ selectedNodeData.particleSystem.prewarm ? t('是', 'Yes') : t('否', 'No') }}</strong></div>
            </div>
          </details>
        </div>

        <!-- Tab 2: Materials & Textures -->
        <div class="object-inspector vfx-inspector" v-if="propTab === 'materials'">
          <p class="inspector-hint" v-if="!materialEntries.length">{{ t('当前特效没有可检视的材质', 'No inspectable materials for this effect') }}</p>
          <details open v-for="[mid, mat] in materialEntries" :key="mid" class="vfx-prop-section">
            <summary class="vfx-prop-summary">
              <StudioIcon name="chevronRight" />
              <span class="vfx-mat-title" :title="mat.name">{{ mat.name }}</span>
            </summary>
            <div class="vfx-kv-grid">
              <div class="vfx-kv-cell"><span>{{ t('混合模式', 'Blend Mode') }}</span><strong>{{ blendLabel(mat.floats) }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('亮度倍率', 'Brightness') }}</span><strong>{{ mat.floats._ColorBrightness ?? 1 }}</strong></div>
              <div class="vfx-kv-cell"><span>{{ t('UV 滚动', 'UV Scroll') }}</span><strong>{{ mat.floats._BaseTex_Uspeed ?? 0 }}, {{ mat.floats._BaseTex_Vspeed ?? 0 }}</strong></div>
              <div class="vfx-kv-cell">
                <span>{{ t('主色调', 'Tint') }}</span>
                <strong>
                  <span class="vfx-color-swatch" :style="{ background: colorCss(mat.colors._MainColor || mat.colors._BaseColor) }"></span>
                  {{ (mat.colors._MainColor || mat.colors._BaseColor || [1, 1, 1, 1]).slice(0, 3).map((v) => v.toFixed(2)).join(', ') }}
                </strong>
              </div>
            </div>
            <div class="vfx-tex-grid" v-if="Object.keys(mat.textures || {}).length">
              <div v-for="(slot, sname) in mat.textures" :key="sname" class="vfx-tex-slot">
                <img :src="`/vfx-lib/textures/${encodeURIComponent(slot.texId)}.webp${libraryQuery}`" :alt="sname" loading="lazy" />
                <span :title="slot.texId">{{ sname }}</span>
              </div>
            </div>
          </details>
        </div>

        <!-- Tab 3: GIA Export Queue & Composite Staging -->
        <div class="object-inspector" v-if="propTab === 'queue'">
          <div class="vfx-budget-bar" :class="{ warn: queueStats.highLoad }">
            <span>{{ t('总负荷 ', 'Total Load ') }}<strong>{{ queueStats.load }}</strong></span>
            <span>{{ t('内存 ', 'Memory ') }}<strong>{{ queueStats.memKb }} KB</strong></span>
          </div>

          <div class="vfx-queue-toolbar">
            <button
              class="secondary"
              :class="{ active: previewMode === 'queue' }"
              :disabled="!queue.length"
              @click="togglePreviewMode"
            >
              <StudioIcon name="layers" />{{ previewMode === 'queue' ? t('退出合景', 'Exit Composite') : t('合景预览', 'Composite Preview') }}
            </button>
            <button
              class="secondary"
              :disabled="!queue.length || sendingToScene"
              @click="sendToEditorScene(false)"
            >
              <StudioIcon name="place" />{{ t('发至场景', 'Send to Scene') }}
            </button>
          </div>

          <div v-if="queueError" class="binding-box" role="alert">
            <p>{{ t('队列修改暂存在当前窗口。', 'Queue edits are kept locally in this window. ') }}{{ queueError }}</p>
            <button :disabled="retryingQueue" @click="retryQueueSave">{{ t('重试保存队列', 'Retry Save Queue') }}</button>
          </div>

          <div
            v-for="q in queue"
            :key="q.uid"
            class="vfx-queue-card"
            :class="{ dimmed: hiddenQueueUids.has(q.uid) }"
          >
            <div class="vfx-queue-head">
              <span :title="`${q.name} (#${q.id})`"><strong>{{ q.name }}</strong> <small>#{{ q.id }}</small></span>
              <div class="vfx-queue-head-btns">
                <button :title="hiddenQueueUids.has(q.uid) ? t('显示', 'Show') : t('隐藏', 'Hide')" @click="toggleQueueItemVis(q.uid)">
                  <StudioIcon :name="hiddenQueueUids.has(q.uid) ? 'eyeOff' : 'eye'" />
                </button>
                <button :title="t('复制一份', 'Duplicate')" @click="duplicateQueueItem(q)">
                  <StudioIcon name="copy" />
                </button>
                <button :title="t('移除', 'Remove')" @click="removeQueueItem(q.uid)">
                  <StudioIcon name="trash" />
                </button>
              </div>
            </div>
            <div v-for="key in (['position', 'rotation', 'scale'] as const)" :key="key" class="vector-row">
              <span class="prop-label">{{ key === 'position' ? t('位置', 'Position') : key === 'rotation' ? t('旋转', 'Rotation') : t('缩放', 'Scale') }}</span>
              <div class="vector-fields">
                <label v-for="(axis, i) in ['X', 'Y', 'Z']" :key="axis" class="axis-field" :data-axis="axis">
                  <span>{{ axis }}</span>
                  <input
                    type="number"
                    :step="key === 'position' ? 0.5 : key === 'rotation' ? 15 : 0.1"
                    :value="axisDrafts[axisKey(q.uid, key, i)] ?? q[key][i]"
                    @input="axisDrafts[axisKey(q.uid, key, i)] = ($event.target as HTMLInputElement).value"
                    @change="setQueueAxis(q, key, i, $event)"
                  />
                </label>
              </div>
            </div>
          </div>

          <p class="inspector-hint" v-if="!queue.length">{{ t('队列为空，点击特效卡片上的「+」即可批量编排、合景预览并导出 GIA。', 'Queue is empty. Click "+" on any VFX card to stage, preview together, and export GIA.') }}</p>

          <div style="display:flex;gap:6px;margin-top:8px;">
            <button class="secondary" :disabled="!queue.length" @click="copyLuaSnippet">{{ t('复制 Lua', 'Copy Lua') }}</button>
            <button class="primary" style="flex:1;" :disabled="!queue.length || exportingGia" @click="openExportDialog">
              <StudioIcon name="download" />{{ t('导出 GIA', 'Export GIA') }}
            </button>
          </div>
        </div>
      </section>
    </aside>
  </main>

  <!-- Row 4: Studio StatusBar (24px) -->
  <footer class="statusbar">
    <div>
      <span id="tool-status">{{ telemetry.playing ? t('实时播放中', 'Playing') : t('已暂停', 'Paused') }} ({{ telemetry.speed }}x)</span>
      <span id="load-status" v-if="boot">{{ t(`特效库 ${boot.stats.readyEffects}/${boot.stats.totalEffects} 就绪`, `VFX Library ${boot.stats.readyEffects}/${boot.stats.totalEffects} Ready`) }}</span>
      <span id="render-stats">FPS {{ telemetry.fps }}</span>
      <span>{{ t(`粒子 ${telemetry.totalParticles}`, `Particles ${telemetry.totalParticles}`) }}</span>
      <span>{{ t(`发射器 ${telemetry.emitterCount}`, `Emitters ${telemetry.emitterCount}`) }}</span>
      <span v-if="recording" style="color:var(--studio-error);display:inline-flex;align-items:center;gap:4px;">
        <span class="vfx-rec-dot"></span>{{ finishingRecording ? t('正在保存视频', 'Saving video') : recordingOneCycle ? t('正在录制 1 周期', 'Recording 1 cycle') : t('正在录制 WebM', 'Recording WebM') }}
      </span>
    </div>
    <div>
      <span>NahidaGIAStudio</span>
      <span id="camera-status">{{ t('千星奇域实时特效预览', 'Miliastra Real-Time VFX Preview') }}</span>
    </div>
  </footer>

  <!-- Export GIA Modal -->
  <dialog ref="exportDialog" class="modal export-modal" :aria-label="t('导出千星 GIA', 'Export Miliastra GIA')">
    <h2>{{ t('导出千星 GIA', 'Export Miliastra GIA') }}</h2>
    <button class="close" :aria-label="t('关闭', 'Close')" @click="closeExportDialog">×</button>

    <dl class="export-counts">
      <div><dt>{{ t('队列特效数', 'Queued VFX') }}</dt><dd>{{ queue.length }}</dd></div>
      <div><dt>{{ t('队列总负荷', 'Total Load') }}</dt><dd>{{ queueStats.load }}</dd></div>
      <div><dt>{{ t('组件模式', 'Component Mode') }}</dt><dd style="font-size:14px;padding-top:6px;">{{ giaStatus?.calibrated ? t('原生组件', 'Native VFX') : t('静态锚点', 'Static Anchor') }}</dd></div>
    </dl>

    <label class="export-option">
      <span>
        {{ t('导出可见占位方块', 'Export Visible Placeholder Cubes') }}
        <small>{{ t('关闭时将导出隐藏锚点实体（不遮挡特效画面），并在同目录 ZIP 内附带完整特效 ID 清单', 'When off, exports hidden anchor entities and includes the full VFX ID manifest in the accompanying ZIP.') }}</small>
      </span>
      <input type="checkbox" role="switch" v-model="giaShowMarker" :disabled="exportingGia" />
    </label>

    <div class="export-file">
      <span data-icon="meshpart"><StudioIcon name="meshpart" /></span>
      <span class="export-name">{{ selectedMeta ? t(`单特效：${selectedMeta.name} (#${selectedMeta.id})`, `Single: ${selectedMeta.name} (#${selectedMeta.id})`) : t('未选中特效', 'No effect selected') }}</span>
      <button class="secondary" :disabled="!selectedMeta || giaBusy" @click="exportCurrentOrQueue(true)">{{ t('导出当前', 'Export Current') }}</button>
    </div>

    <div class="export-file">
      <span data-icon="meshpart"><StudioIcon name="meshpart" /></span>
      <span class="export-name">{{ t(`队列包：${queuePackageName}.gia（${queue.length} 项，${queueStats.memKb} KB）`, `Queue: ${queuePackageName}.gia (${queue.length} items, ${queueStats.memKb} KB)`) }}</span>
      <button class="primary" :disabled="!queue.length || giaBusy || !!queueError" @click="exportCurrentOrQueue(false)">{{ t('保存 GIA', 'Save GIA') }}</button>
    </div>

    <div v-if="queueError" class="export-file" role="alert">
      <span class="export-warning">{{ t('队列尚未保存，重试成功后即可导出。', 'Queue is unsaved. Retry saving before exporting. ') }}{{ queueError }}</span>
      <button class="secondary" :disabled="retryingQueue" @click="retryQueueSave">{{ t('重试保存队列', 'Retry Save Queue') }}</button>
    </div>

    <div class="export-file" v-if="lastExport">
      <span data-icon="download"><StudioIcon name="download" /></span>
      <span class="export-name">{{ lastExport.giaFile }} ({{ (lastExport.fileSize / 1024).toFixed(1) }} KB)</span>
      <a class="download-button" :href="lastExport.zipUrl" :download="lastExport.zipFile">{{ t('下载 ZIP', 'Download ZIP') }}</a>
    </div>

    <hr />
    <h3>{{ t('原生特效组件自动校准', 'Native VFX Component Auto-Calibration') }}</h3>
    <p style="margin-top:6px;color:var(--studio-secondary);line-height:1.5;">
      {{ t('在千星编辑器中给空实体挂接 1 个已知 ID 的特效并导出 ', 'In the Miliastra Editor, attach 1 effect with a known ID to an empty entity and export a ') }}<code>.gia</code>{{ t('。输入该 ID 并选择样本后，请在千星编辑器中验证导出效果。', '. Enter that ID and load the sample file, then verify exports in Miliastra.') }}
    </p>
    <div style="display:flex;gap:6px;margin-top:8px;align-items:center;">
      <input v-model="calEffectId" :disabled="giaBusy" :placeholder="t('样本特效 ID（如 6）', 'Sample VFX ID (e.g. 6)')" style="width:140px;height:28px;padding:4px 8px;" />
      <label class="vfx-cal-btn">
        <span data-icon="import"><StudioIcon name="import" /></span>
        <span>{{ calibrating ? t('正在校准...', 'Calibrating...') : t('选择千星样本 .gia 自动校准', 'Select Sample .gia to Calibrate') }}</span>
        <input type="file" accept=".gia" hidden :disabled="giaBusy" @change="onCalibrateFile" />
      </label>
    </div>

    <div class="modal-actions">
      <button class="secondary" @click="closeExportDialog">{{ t('关闭', 'Close') }}</button>
    </div>
  </dialog>

  <!-- Toast Stack -->
  <div class="toast-stack" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast" :class="{ error: t.error }">{{ t.text }}</div>
  </div>
</template>
