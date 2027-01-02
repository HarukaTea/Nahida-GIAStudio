<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { computed, ref, shallowReactive, watch, onMounted, onUnmounted } from 'vue'
import {
  engine,
  project,
  catalog,
  catalogStatus,
  classFor,
  assetSource,
  placeAsset,
  docks,
  toggleDock,
  paneSizes,
} from './useEditorStore'
import { thumbnailRenderer } from '../three/thumbnails'
import { messageOf } from '../api/client'
import {
  displayCategory,
  displayStyle,
  displayTag,
  englishSearchKeywords,
  isZh,
  t,
} from '../i18n'
import type { CatalogAsset } from '../types'

const FAVORITES_KEY = 'nahidagia.toolbox.favorites.v1'
const RECENT_KEY = 'nahidagia.toolbox.recent.v1'

const FEATURED_IDS = [
  '20002078',
  '20002218',
  '20002064',
  '20002505',
  '20002087',
  '20002273',
  '20001470',
  '20001002',
  '20002346',
  '20002388',
  '20003043',
  '20003075',
  '20003086',
  '20002204',
  '20002217',
  '20002428',
]
const FEATURED_SET = new Set(FEATURED_IDS)

const OFFICIAL_CATEGORIES = [
  '建筑装饰',
  '建筑构件',
  '自然景观',
  '交互机关',
  '几何体',
  '生物模型',
  '地块',
] as const

const FUNCTION_GROUPS: { key: string; label: string; pattern: RegExp }[] = [
  { key: 'house', label: t('房屋建筑', 'Buildings'), pattern: /房屋|木屋|建筑|塔楼|门楼|亭|阁|酒馆|商铺|城墙|屋顶|风车|民居|商铺/ },
  { key: 'rock', label: t('岩石平台', 'Rocks & Cliffs'), pattern: /岩|石|崖|平台|山柱|山壁|巨石|石柱|台阶/ },
  { key: 'plant', label: t('树木植被', 'Trees & Foliage'), pattern: /树|草|花|灌木|藤|林|竹|苔|菇|荷|莲|树干/ },
  { key: 'road', label: t('道路桥梁', 'Roads & Bridges'), pattern: /路|桥|梯|阶|栏杆|栈道|地砖|地板|步道|围墙|栅栏/ },
  { key: 'furniture', label: t('家具摆设', 'Furniture & Props'), pattern: /桌|椅|凳|床|柜|架|箱|桶|罐|帘|毯|屏风|牌|旗|摊/ },
  { key: 'light', label: t('灯具光源', 'Lights & Lamps'), pattern: /灯|烛|火把|篝火|路灯|发光|吊灯/ },
  { key: 'mech', label: t('机关玩法', 'Gadgets & Mechanics'), pattern: /机关|开关|触发|跳|障碍|陷阱|传送|得分|铃铛|目标|试炼/ },
  { key: 'water', label: t('水体冰雪', 'Water & Ice'), pattern: /水|瀑|泉|池|冰|雪/ },
]

const STYLE_FILTERS = [
  '蒙德',
  '璃月',
  '稻妻',
  '须弥',
  '枫丹',
  '纳塔',
  '挪德卡莱',
  '工业',
  '宠物乐园',
] as const

type SortMode = 'default' | 'size-desc' | 'size-asc' | 'name'

interface IndexedAsset {
  raw: CatalogAsset
  nameLower: string
  descLower: string
  tagsLower: string
  catLower: string
  internalLower: string
  aliasIds: string[]
  idLower: string
  templateLower: string
  searchBlob: string
  maxDim: number
  volume: number
  fns: Set<string>
  styles: Set<string>
}

interface ToolboxRow {
  id: string
  name: string
  description: string
  internalName: string
  identifier: string
  category: string
  tags: string[]
  dimensions: [number, number, number] | null
  triangles: number
  unbound: boolean
  thumbUrl: string | null
  isCustom: boolean
}

function loadStringList(key: string): string[] {
  try {
    const raw = localStorage.getItem(key)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

function saveStringList(key: string, items: string[]) {
  try {
    localStorage.setItem(key, JSON.stringify(items))
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

function formatDims(dims: [number, number, number] | null): string {
  if (!dims) return ''
  const fmt = (n: number) => (n >= 10 ? n.toFixed(0) : n >= 1 ? n.toFixed(1) : n.toFixed(2))
  return `${fmt(dims[0])}×${fmt(dims[1])}×${fmt(dims[2])}m`
}

function formatShortSize(dims: [number, number, number] | null): string {
  if (!dims) return ''
  const m = Math.max(dims[0], dims[1], dims[2])
  if (!Number.isFinite(m) || m <= 0) return ''
  return m >= 10 ? `${m.toFixed(0)}m` : `${m.toFixed(1)}m`
}

const search = ref('')
const category = ref('all')
const lastNonFavCategory = ref('all')
const styleFilter = ref('')
const sortBy = ref<SortMode>('default')
const tab = ref<'native' | 'custom'>('native')
const layout = ref<'grid' | 'list'>('grid')
const ready = ref(true)
const showDetail = ref(false)
const expanded = ref(false)
const selectedId = ref('')
const filterPopover = ref<HTMLElement>()
const filterBtn = ref<HTMLElement>()

const favorites = ref<string[]>(loadStringList(FAVORITES_KEY))
const recent = ref<string[]>(loadStringList(RECENT_KEY))
const favoriteSet = computed(() => new Set(favorites.value))
const recentRank = computed(() => {
  const m = new Map<string, number>()
  recent.value.forEach((id, i) => m.set(id, i))
  return m
})

const customCount = computed(() => Object.keys(project.value.definitions).length)
const hasExtraFilters = computed(
  () => Boolean(styleFilter.value) || sortBy.value !== 'default' || !ready.value,
)
const hasAnyFilter = computed(
  () => Boolean(search.value || styleFilter.value || category.value !== 'all' || sortBy.value !== 'default' || !ready.value),
)
const catalogTooltip = computed(() =>
  catalogStatus.value
    ? t(
        `本机模型 ${catalogStatus.value.total.toLocaleString()} | 已绑定 ${catalogStatus.value.ready.toLocaleString()} | 双击或拖入场景`,
        `Local models ${catalogStatus.value.total.toLocaleString()} | Bound ${catalogStatus.value.ready.toLocaleString()} | Double-click or drag to place`,
      )
    : t('双击或拖入场景', 'Double-click or drag into scene'),
)

function toggleFavorite(id: string) {
  const next = favoriteSet.value.has(id)
    ? favorites.value.filter((x) => x !== id)
    : [id, ...favorites.value]
  favorites.value = next
  saveStringList(FAVORITES_KEY, next)
}

function toggleFavoritesView() {
  if (tab.value !== 'native') tab.value = 'native'
  if (category.value === 'favorites') {
    category.value = lastNonFavCategory.value || 'all'
  } else {
    lastNonFavCategory.value = category.value
    category.value = 'favorites'
  }
}

function recordRecent(id: string) {
  const next = [id, ...recent.value.filter((x) => x !== id)].slice(0, 48)
  recent.value = next
  saveStringList(RECENT_KEY, next)
}

function handlePlace(id: string) {
  selectedId.value = id
  if (!project.value.definitions[id]) recordRecent(id)
  placeAsset(id)
}

function toggleExpanded() {
  expanded.value = !expanded.value
  if (expanded.value) {
    paneSizes['--toolbox-height'] = '54vh'
  } else {
    delete paneSizes['--toolbox-height']
  }
}

function selectCategory(key: string) {
  if (key !== 'favorites') lastNonFavCategory.value = key
  category.value = key
  if (key === 'cat:地块' || key === 'cat:生物模型') {
    const hasReady = catalogIndex.value.some((x) => x.raw.category === key.slice(4) && x.raw.exportable)
    if (!hasReady) ready.value = false
  }
}

function clearFilters() {
  search.value = ''
  styleFilter.value = ''
  category.value = 'all'
  lastNonFavCategory.value = 'all'
  sortBy.value = 'default'
  ready.value = true
}

function onSearchKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && search.value) {
    e.stopPropagation()
    search.value = ''
  }
}

function applyTagShortcut(tag: string) {
  if ((STYLE_FILTERS as readonly string[]).includes(tag)) {
    styleFilter.value = styleFilter.value === tag ? '' : tag
  } else {
    search.value = tag
  }
}

function positionFilterPopover(e: Event) {
  const el = filterPopover.value
  const trigger = filterBtn.value
  if (!el || !trigger || (e as ToggleEvent).newState !== 'open') return
  const box = trigger.getBoundingClientRect()
  const popW = 268
  const popH = 230
  const left = Math.max(8, Math.min(box.right - popW, window.innerWidth - popW - 8))
  const above = box.top - popH - 6
  el.style.left = `${left}px`
  if (above >= 8) {
    el.style.top = 'auto'
    el.style.bottom = `${window.innerHeight - box.top + 6}px`
  } else {
    el.style.bottom = 'auto'
    el.style.top = `${Math.min(box.bottom + 6, window.innerHeight - 120)}px`
  }
}

// Precomputed normalized index over catalog for <1ms filtering & counting
const catalogIndex = computed<IndexedAsset[]>(() =>
  catalog.value.map((a) => {
    const desc = a.desc || ''
    const textForFn = a.name + ' ' + desc + ' ' + a.tags.join(' ')
    const fns = new Set<string>()
    for (const fg of FUNCTION_GROUPS) {
      if (fg.pattern.test(textForFn)) fns.add(fg.key)
    }
    const styles = new Set<string>()
    for (const st of STYLE_FILTERS) {
      if (a.tags.includes(st) || desc.includes(st) || a.name.includes(st)) styles.add(st)
    }
    const dims = a.dimensions || [1, 1, 1]
    const nameLower = a.name.toLowerCase()
    const descLower = desc.toLowerCase()
    const tagsLower = a.tags.join(' ').toLowerCase()
    const catLower = a.category.toLowerCase()
    const internalLower = a.internalName.toLowerCase()
    const aliasesLower = a.aliases.map((x) => x.name).join(' ').toLowerCase()
    const aliasIds = a.aliases.map((x) => x.id.toLowerCase())
    const idLower = a.id.toLowerCase()
    const templateLower = a.templateId ? String(a.templateId) : ''
    const enExtra = englishSearchKeywords(a.category, a.tags, a.name)
    return {
      raw: a,
      nameLower,
      descLower,
      tagsLower,
      catLower,
      internalLower,
      aliasIds,
      idLower,
      templateLower,
      searchBlob: [idLower, templateLower, ...aliasIds, nameLower, descLower, tagsLower, catLower, internalLower, aliasesLower, enExtra].join(' '),
      maxDim: Math.max(dims[0] || 0, dims[1] || 0, dims[2] || 0),
      volume: Math.max(0, (dims[0] || 0) * (dims[1] || 0) * (dims[2] || 0)),
      fns,
      styles,
    }
  }),
)

const basePool = computed(() =>
  ready.value ? catalogIndex.value.filter((x) => x.raw.exportable) : catalogIndex.value,
)

function matchesCategory(item: IndexedAsset, catKey: string): boolean {
  if (catKey === 'all') return true
  if (catKey === 'featured') return FEATURED_SET.has(item.raw.id)
  if (catKey === 'favorites') return favoriteSet.value.has(item.raw.id)
  if (catKey === 'recent') return recentRank.value.has(item.raw.id)
  if (catKey.startsWith('cat:')) return item.raw.category === catKey.slice(4)
  if (catKey.startsWith('fn:')) return item.fns.has(catKey.slice(3))
  return true
}

const categoryCounts = computed(() => {
  const counts: Record<string, number> = {
    all: basePool.value.length,
    featured: 0,
    favorites: 0,
    recent: 0,
  }
  for (const c of OFFICIAL_CATEGORIES) counts['cat:' + c] = 0
  for (const f of FUNCTION_GROUPS) counts['fn:' + f.key] = 0
  for (const item of basePool.value) {
    if (FEATURED_SET.has(item.raw.id)) counts.featured++
    if (favoriteSet.value.has(item.raw.id)) counts.favorites++
    if (recentRank.value.has(item.raw.id)) counts.recent++
    const ck = 'cat:' + item.raw.category
    if (ck in counts) counts[ck]++
    for (const fk of item.fns) counts['fn:' + fk]++
  }
  return counts
})

const totalByOfficialCategory = computed(() => {
  const counts: Record<string, number> = {}
  for (const c of OFFICIAL_CATEGORIES) counts[c] = 0
  for (const item of catalogIndex.value) {
    if (item.raw.category in counts) counts[item.raw.category]++
  }
  return counts
})

const queryTokens = computed(() =>
  search.value
    .trim()
    .toLowerCase()
    .split(/[\s,，]+/)
    .map((t) => t.replace(/^#/, ''))
    .filter(Boolean),
)

function scoreMatch(item: IndexedAsset, tokens: string[]): number {
  if (!tokens.length) return 1
  let score = 0
  for (const t of tokens) {
    if (!item.searchBlob.includes(t)) return 0
    if (item.idLower === t || item.templateLower === t || item.aliasIds.includes(t)) score += 30
    else if (item.nameLower === t) score += 20
    else if (item.nameLower.includes(t)) score += 6
    else if (item.descLower.includes(t)) score += 4
    else if (item.tagsLower.includes(t) || item.catLower.includes(t)) score += 3
    else score += 2
  }
  return score
}

const categoryPool = computed(() => basePool.value.filter((x) => matchesCategory(x, category.value)))

const styleCounts = computed(() => {
  const tokens = queryTokens.value
  const counts = new Map<string, number>()
  for (const st of STYLE_FILTERS) counts.set(st, 0)
  for (const item of categoryPool.value) {
    if (tokens.length && !scoreMatch(item, tokens)) continue
    for (const st of item.styles) counts.set(st, (counts.get(st) || 0) + 1)
  }
  return STYLE_FILTERS.map((name) => ({ name, count: counts.get(name) || 0 })).filter(
    (x) => x.count > 0 || styleFilter.value === x.name,
  )
})

const globalSearchCount = computed(() => {
  const tokens = queryTokens.value
  if (tab.value !== 'native' || !tokens.length || (category.value === 'all' && !styleFilter.value)) return 0
  let count = 0
  for (const item of basePool.value) {
    if (scoreMatch(item, tokens) > 0) count++
  }
  return count
})

const rows = computed<ToolboxRow[]>(() => {
  const tokens = queryTokens.value
  if (tab.value === 'custom') {
    return Object.entries(project.value.definitions)
      .filter(([id, a]) => {
        if (!tokens.length) return true
        const blob = (a.name + ' ' + id + ' ' + (a.description || '')).toLowerCase()
        return tokens.every((t) => blob.includes(t))
      })
      .map(([id, a]) => ({
        id,
        name: a.name,
        description: a.description || t('场景资产组合', 'Scene Asset Group'),
        internalName: id,
        identifier: t(a.components.length + ' 组件', `${a.components.length} parts`),
        category: '我的组合',
        tags: ['组合'],
        dimensions: null,
        triangles: 0,
        unbound: false,
        thumbUrl: null,
        isCustom: true,
      }))
  }

  const scored: { item: IndexedAsset; score: number }[] = []
  for (const item of categoryPool.value) {
    if (styleFilter.value && !item.styles.has(styleFilter.value)) continue
    const s = scoreMatch(item, tokens)
    if (!s) continue
    scored.push({ item, score: s })
  }

  const collatorLocale = isZh ? 'zh-Hans-CN' : 'en-US'
  if (sortBy.value === 'size-desc') {
    scored.sort((a, b) => b.item.maxDim - a.item.maxDim || b.item.volume - a.item.volume)
  } else if (sortBy.value === 'size-asc') {
    scored.sort((a, b) => a.item.maxDim - b.item.maxDim || a.item.volume - b.item.volume)
  } else if (sortBy.value === 'name') {
    scored.sort((a, b) => a.item.raw.name.localeCompare(b.item.raw.name, collatorLocale))
  } else if (tokens.length) {
    scored.sort((a, b) => b.score - a.score || a.item.raw.name.localeCompare(b.item.raw.name, collatorLocale))
  } else if (category.value === 'featured') {
    scored.sort((a, b) => FEATURED_IDS.indexOf(a.item.raw.id) - FEATURED_IDS.indexOf(b.item.raw.id))
  } else if (category.value === 'recent') {
    scored.sort((a, b) => (recentRank.value.get(a.item.raw.id) ?? 999) - (recentRank.value.get(b.item.raw.id) ?? 999))
  } else if (category.value === 'favorites') {
    scored.sort((a, b) => favorites.value.indexOf(a.item.raw.id) - favorites.value.indexOf(b.item.raw.id))
  }

  return scored.map(({ item: { raw: a } }) => ({
    id: a.id,
    name: a.name,
    description: a.desc || a.internalName,
    internalName: a.internalName,
    identifier: a.templateId ? '#' + a.templateId : a.id,
    category: a.category,
    tags: a.tags,
    dimensions: a.dimensions,
    triangles: a.triangles,
    unbound: !a.exportable,
    thumbUrl: a.thumbUrl || null,
    isCustom: false,
  }))
})

const rowById = computed(() => {
  const m = new Map<string, ToolboxRow>()
  for (const r of rows.value) m.set(r.id, r)
  return m
})

const selectedRow = computed<ToolboxRow | null>(() => {
  if (selectedId.value) {
    const inCurrent = rowById.value.get(selectedId.value)
    if (inCurrent) return inCurrent
    if (tab.value === 'native') {
      const raw = catalog.value.find((a) => a.id === selectedId.value)
      if (raw) {
        return {
          id: raw.id,
          name: raw.name,
          description: raw.desc || raw.internalName,
          internalName: raw.internalName,
          identifier: raw.templateId ? '#' + raw.templateId : raw.id,
          category: raw.category,
          tags: raw.tags,
          dimensions: raw.dimensions,
          triangles: raw.triangles,
          unbound: !raw.exportable,
          thumbUrl: raw.thumbUrl || null,
          isCustom: false,
        }
      }
    } else {
      const custom = project.value.definitions[selectedId.value]
      if (custom) {
        return {
          id: selectedId.value,
          name: custom.name,
          description: custom.description || t('场景资产组合', 'Scene Asset Group'),
          internalName: selectedId.value,
          identifier: t(custom.components.length + ' 组件', `${custom.components.length} parts`),
          category: '我的组合',
          tags: ['组合'],
          dimensions: null,
          triangles: 0,
          unbound: false,
          thumbUrl: null,
          isCustom: true,
        }
      }
    }
  }
  return rows.value[0] || null
})

// Virtualized scrolling — compact visual-first gallery tiles
const list = ref<HTMLElement>()
const viewportW = ref(720)
const viewportH = ref(160)
const scrollTop = ref(0)

const GRID_CARD_MIN_W = 96
const GRID_CARD_H = 84
const GRID_GAP = 6
const LIST_ROW_H = 38

const cols = computed(() =>
  layout.value === 'list'
    ? 1
    : Math.max(1, Math.floor((Math.max(108, viewportW.value - 16) + GRID_GAP) / (GRID_CARD_MIN_W + GRID_GAP))),
)
const rowHeight = computed(() => (layout.value === 'list' ? LIST_ROW_H : GRID_CARD_H + GRID_GAP))
const totalRows = computed(() => Math.ceil(rows.value.length / cols.value))
const totalHeight = computed(() => totalRows.value * rowHeight.value)
const startRow = computed(() => Math.max(0, Math.floor(scrollTop.value / rowHeight.value) - 2))
const endRow = computed(() => {
  const visibleRows = Math.ceil(Math.max(160, viewportH.value) / rowHeight.value) + 5
  return Math.min(totalRows.value, startRow.value + visibleRows)
})
const offsetY = computed(() => startRow.value * rowHeight.value)
const visible = computed(() => rows.value.slice(startRow.value * cols.value, endRow.value * cols.value))

const gridStyle = computed(() =>
  layout.value === 'grid'
    ? {
        transform: `translateY(${offsetY.value}px)`,
        gridTemplateColumns: `repeat(${cols.value}, minmax(0, 1fr))`,
      }
    : {
        transform: `translateY(${offsetY.value}px)`,
      },
)

function onScroll() {
  if (list.value) scrollTop.value = list.value.scrollTop
}

watch(tab, () => {
  selectedId.value = ''
})

watch(search, (val) => {
  if (val.trim() && category.value === 'featured') {
    category.value = 'all'
  }
})

watch([search, category, styleFilter, tab, ready, sortBy, layout], () => {
  scrollTop.value = 0
  if (list.value) list.value.scrollTop = 0
})

let resizeObserver: ResizeObserver | null = null
onMounted(() => {
  const el = list.value
  if (!el) return
  const syncSize = () => {
    viewportW.value = el.clientWidth || viewportW.value
    viewportH.value = el.clientHeight || viewportH.value
  }
  syncSize()
  resizeObserver = new ResizeObserver(syncSize)
  resizeObserver.observe(el)
})

// WebGL fallback thumbnail rendering (cached across scrolls)
const images = shallowReactive(new Map<string, string>())
const thumbs = thumbnailRenderer()
const thumbnailRevision = ref(0)

watch(() => catalog.value, () => {
  images.clear()
  thumbs.clearCache()
  thumbnailRevision.value++
})

watch([() => engine.value, () => project.value.definitions], () => {
  images.clear()
})

watch(
  [list, visible, () => engine.value, thumbnailRevision],
  (_, __, onCleanup) => {
    const root = list.value
    const viewport = engine.value
    if (!root || !viewport) return
    let current = true
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue
          const card = entry.target as HTMLElement
          const id = card.dataset.assetId!
          observer.unobserve(card)
          if (images.has(id)) continue
          thumbs.thumbnail(
            viewport,
            id,
            project.value.definitions[id] || id,
            () => current && card.isConnected,
            (src) => images.set(id, src),
            (e) => {
              card.title += t('\n预览失败：', '\nPreview failed: ') + messageOf(e)
            },
          )
        }
      },
      { root, rootMargin: '260px' },
    )
    for (const card of root.querySelectorAll('.asset-card:not([data-has-thumb="1"])')) {
      const id = (card as HTMLElement).dataset.assetId
      if (id && !images.has(id)) observer.observe(card)
    }
    onCleanup(() => {
      current = false
      observer.disconnect()
    })
  },
  { flush: 'post' },
)

onUnmounted(() => {
  resizeObserver?.disconnect()
  thumbs.dispose()
})

function drag(e: DragEvent, id: string) {
  selectedId.value = id
  if (!project.value.definitions[id]) recordRecent(id)
  if (e.dataTransfer) {
    e.dataTransfer.setData('text/nahidagia-asset', id)
    e.dataTransfer.effectAllowed = 'copy'
  }
}

const currentCategoryLabel = computed(() => {
  if (category.value === 'all') return t('全部模型', 'All Models')
  if (category.value === 'featured') return t('精选常用', 'Featured')
  if (category.value === 'recent') return t('最近使用', 'Recent')
  if (category.value === 'favorites') return t('我的收藏', 'Favorites')
  if (category.value.startsWith('cat:')) return displayCategory(category.value.slice(4))
  if (category.value.startsWith('fn:')) {
    return FUNCTION_GROUPS.find((x) => x.key === category.value.slice(3))?.label || t('用途', 'Usage')
  }
  return t('全部模型', 'All Models')
})
</script>

<template>
  <aside class="library panel tb-compact" id="toolbox-panel" :hidden="!docks.toolbox" :aria-label="t('工具箱', 'Toolbox')">
    <!-- Single unified slim bar -->
    <header class="dock-title tb-bar">
      <span data-icon="toolbox" :title="catalogTooltip"><StudioIcon name="toolbox" /></span>
      <h2 :title="catalogTooltip">{{ t('工具箱', 'Toolbox') }}</h2>

      <div class="library-tabs tb-tabs">
        <button data-library="native" :class="{ active: tab === 'native' }" @click="tab = 'native'">
          {{ t('模型', 'Models') }}
        </button>
        <button data-library="custom" :class="{ active: tab === 'custom' }" @click="tab = 'custom'">
          {{ t('组合', 'Groups') }}<span v-if="customCount" id="custom-count" class="tb-badge">{{ customCount }}</span>
        </button>
      </div>

      <select
        v-if="tab === 'native'"
        class="tb-cat-select"
        :value="category"
        :aria-label="t('选择分类', 'Select category')"
        @change="selectCategory(($event.target as HTMLSelectElement).value)"
      >
        <option value="all">{{ t('全部', 'All') }}</option>
        <option value="featured">{{ t('精选', 'Featured') }} ({{ categoryCounts.featured }})</option>
        <option value="recent">{{ t('最近', 'Recent') }} ({{ categoryCounts.recent }})</option>
        <option value="favorites">{{ t('收藏', 'Favorites') }} ({{ categoryCounts.favorites }})</option>
        <optgroup :label="t('用途', 'Usage')">
          <option v-for="fg in FUNCTION_GROUPS" :key="fg.key" :value="'fn:' + fg.key">
            {{ fg.label }} ({{ categoryCounts['fn:' + fg.key] }})
          </option>
        </optgroup>
        <optgroup :label="t('官方分类', 'Official Categories')">
          <option v-for="c in OFFICIAL_CATEGORIES" :key="c" :value="'cat:' + c">
            {{ displayCategory(c) }} ({{
              ready && categoryCounts['cat:' + c] === 0 && totalByOfficialCategory[c] > 0
                ? totalByOfficialCategory[c] + '*'
                : categoryCounts['cat:' + c]
            }})
          </option>
        </optgroup>
      </select>

      <button
        v-if="tab === 'native' && styleFilter"
        type="button"
        class="tb-pill"
        :title="t('点击清除风格筛选', 'Click to clear style filter')"
        @click="styleFilter = ''"
      >
        {{ displayStyle(styleFilter) }} <StudioIcon name="close" />
      </button>

      <button
        v-if="tab === 'native' && globalSearchCount > rows.length"
        type="button"
        class="tb-pill tb-pill-accent"
        :title="t('切换到全部模型查看所有匹配', 'Switch to All Models to view every match')"
        @click="category = 'all'; styleFilter = ''"
      >
        {{ t('全库', 'All') }} {{ globalSearchCount }}
      </button>

      <div class="tb-right">
        <label class="search tb-search">
          <span data-icon="search"><StudioIcon name="search" /></span>
          <input
            id="asset-search"
            v-model="search"
            :placeholder="t('搜索...', 'Search...')"
            autocomplete="off"
            :aria-label="t('搜索资产', 'Search assets')"
            @keydown="onSearchKeydown"
          />
          <button
            v-if="search"
            type="button"
            class="search-clear"
            :aria-label="t('清空搜索', 'Clear search')"
            :title="t('清空搜索 (Esc)', 'Clear search (Esc)')"
            @click="search = ''"
          >
            <StudioIcon name="close" />
          </button>
          <kbd v-else>/</kbd>
        </label>

        <button
          v-if="tab === 'native'"
          type="button"
          class="tb-icon-btn"
          :aria-pressed="category === 'favorites'"
          :title="category === 'favorites' ? t('返回上一分类', 'Back to previous category') : t('查看我的收藏', 'Show Favorites')"
          :aria-label="t('我的收藏', 'Favorites')"
          @click="toggleFavoritesView"
        >
          <StudioIcon :name="category === 'favorites' ? 'starFilled' : 'star'" />
        </button>

        <button
          v-if="tab === 'native'"
          ref="filterBtn"
          type="button"
          class="tb-icon-btn"
          :class="{ 'has-dot': hasExtraFilters }"
          popovertarget="toolbox-filter-menu"
          aria-haspopup="true"
          :title="t('风格、排序与导出筛选', 'Style, sort, and exportable filters')"
          :aria-label="t('筛选与排序', 'Filter and sort')"
        >
          <StudioIcon name="sliders" />
        </button>

        <span id="result-count" class="tb-count" :title="catalogTooltip">{{ rows.length.toLocaleString() }}</span>

        <div class="library-view-switch" role="group" :aria-label="t('资产显示方式', 'Asset view mode')">
          <button
            data-library-view="grid"
            :aria-pressed="layout === 'grid'"
            @click="layout = 'grid'"
            data-icon="grid"
            :aria-label="t('网格视图', 'Grid view')"
            :title="t('网格视图', 'Grid view')"
            aria-controls="asset-list"
          >
            <StudioIcon name="grid" />
          </button>
          <button
            data-library-view="list"
            :aria-pressed="layout === 'list'"
            @click="layout = 'list'"
            data-icon="list"
            :aria-label="t('列表视图', 'List view')"
            :title="t('列表视图', 'List view')"
            aria-controls="asset-list"
          >
            <StudioIcon name="list" />
          </button>
          <button
            :aria-pressed="showDetail"
            @click="showDetail = !showDetail"
            :aria-label="t('切换详情预览栏', 'Toggle detail preview')"
            :title="t('切换详情预览', 'Toggle detail preview')"
          >
            <StudioIcon name="sidebarRight" />
          </button>
          <button
            :aria-pressed="expanded"
            @click="toggleExpanded"
            :aria-label="expanded ? t('还原高度', 'Restore height') : t('展开工具箱', 'Expand toolbox')"
            :title="expanded ? t('还原高度', 'Restore height') : t('展开工具箱', 'Expand toolbox')"
          >
            <StudioIcon :name="expanded ? 'shrink' : 'expand'" />
          </button>
        </div>

        <button
          class="dock-close"
          data-close="toolbox"
          @click="toggleDock('toolbox', false)"
          data-icon="close"
          :aria-label="t('关闭工具箱', 'Close Toolbox')"
        >
          <StudioIcon name="close" />
        </button>
      </div>
    </header>

    <!-- Floating filter & sort popover (only visible on demand) -->
    <div
      id="toolbox-filter-menu"
      ref="filterPopover"
      class="studio-menu tb-filter-popover"
      popover
      :aria-label="t('筛选与排序', 'Filter and sort')"
      @beforetoggle="positionFilterPopover"
    >
      <div class="tb-pop-section" v-if="styleCounts.length">
        <div class="tb-pop-title">{{ t('风格', 'Style / Region') }}</div>
        <div class="tb-pop-chips">
          <button type="button" class="tb-chip" :class="{ active: !styleFilter }" @click="styleFilter = ''">
            {{ t('全部', 'All') }}
          </button>
          <button
            v-for="st in styleCounts"
            :key="st.name"
            type="button"
            class="tb-chip"
            :class="{ active: styleFilter === st.name }"
            @click="styleFilter = styleFilter === st.name ? '' : st.name"
          >
            {{ displayStyle(st.name) }}<small>{{ st.count }}</small>
          </button>
        </div>
      </div>

      <div class="tb-pop-section">
        <div class="tb-pop-title">{{ t('排序', 'Sort') }}</div>
        <div class="tb-pop-sort">
          <button type="button" :class="{ active: sortBy === 'default' }" @click="sortBy = 'default'">
            {{ queryTokens.length ? t('相关', 'Relevant') : t('默认', 'Default') }}
          </button>
          <button type="button" :class="{ active: sortBy === 'size-desc' }" @click="sortBy = 'size-desc'">
            {{ t('大→小', 'Large→Small') }}
          </button>
          <button type="button" :class="{ active: sortBy === 'size-asc' }" @click="sortBy = 'size-asc'">
            {{ t('小→大', 'Small→Large') }}
          </button>
          <button type="button" :class="{ active: sortBy === 'name' }" @click="sortBy = 'name'">
            {{ t('名称', 'Name') }}
          </button>
        </div>
      </div>

      <div class="tb-pop-footer">
        <label class="tb-pop-check" :title="t('仅显示已绑定游戏模板编号且可直接导出到 GIA 的模型', 'Show only models bound to verified in-game template IDs')">
          <input id="ready-only" v-model="ready" type="checkbox" />{{ t('仅可导出', 'Exportable Only') }}
        </label>
        <button v-if="hasAnyFilter" type="button" class="tb-pop-reset" @click="clearFilters">{{ t('重置', 'Reset') }}</button>
      </div>
    </div>

    <div class="tb-body">
      <!-- Pure visual-first virtualized gallery / compact list -->
      <div
        id="asset-list"
        ref="list"
        class="tb-viewport"
        :data-layout="layout"
        :aria-label="t('可用模型', 'Available models')"
        @scroll.passive="onScroll"
      >
        <div v-if="rows.length" class="asset-spacer" :style="{ height: totalHeight + 'px' }">
          <div class="tb-grid" :data-layout="layout" :style="gridStyle">
            <div
              v-for="a in visible"
              :key="a.id"
              class="asset-card tb-card"
              :class="{ selected: selectedId === a.id }"
              :data-asset-id="a.id"
              :data-has-thumb="a.thumbUrl ? '1' : undefined"
              draggable="true"
              tabindex="0"
              :title="[a.name, a.description, formatDims(a.dimensions), a.identifier, assetSource(a.id), t('双击或拖入场景', 'Double-click or drag into scene')].filter(Boolean).join('\n')"
              @click="selectedId = a.id"
              @dblclick="handlePlace(a.id)"
              @keydown.enter.prevent="handlePlace(a.id)"
              @dragstart="drag($event, a.id)"
            >
              <div class="tb-thumb">
                <img
                  v-if="a.thumbUrl || images.get(a.id)"
                  :key="thumbnailRevision"
                  :src="a.thumbUrl || images.get(a.id)"
                  :alt="a.name"
                  loading="lazy"
                  decoding="async"
                />
                <StudioIcon v-else :name="classFor(a.id)[1]" />
              </div>

              <span v-if="a.unbound" class="tb-unbound-dot" :title="t('待绑定，暂不可直接导出', 'Unbound — not directly exportable')" />

              <!-- Grid mode: ultra-minimal bottom name overlay -->
              <div v-if="layout === 'grid'" class="tb-caption">
                <span>{{ a.name }}</span>
              </div>

              <!-- List mode: clean single-row text details -->
              <div v-else class="tb-list-body">
                <span class="tb-list-name">{{ a.name }}</span>
                <span class="tb-list-desc">{{ a.description }}</span>
                <span class="tb-list-meta">
                  <span v-if="a.dimensions" class="card-size">{{ formatShortSize(a.dimensions) }}</span>
                  <span class="card-id">{{ a.identifier }}</span>
                </span>
              </div>

              <div class="card-actions" @click.stop>
                <button
                  v-if="!a.isCustom"
                  type="button"
                  class="card-act-btn"
                  :class="{ favorited: favoriteSet.has(a.id) }"
                  :title="favoriteSet.has(a.id) ? t('取消收藏', 'Unfavorite') : t('收藏', 'Favorite')"
                  :aria-label="favoriteSet.has(a.id) ? t('取消收藏', 'Unfavorite') : t('收藏', 'Favorite')"
                  @click="toggleFavorite(a.id)"
                >
                  <StudioIcon :name="favoriteSet.has(a.id) ? 'starFilled' : 'star'" />
                </button>
                <button
                  type="button"
                  class="card-act-btn add-btn"
                  :title="t('放入场景', 'Place in scene')"
                  :aria-label="t('放入场景', 'Place in scene')"
                  @click="handlePlace(a.id)"
                >
                  <StudioIcon name="plus" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <div v-else class="tb-empty">
          <p>
            {{
              tab === 'custom'
                ? t('暂无自定义组合', 'No custom groups yet')
                : category === 'favorites'
                  ? t('暂无收藏模型', 'No favorite models yet')
                  : category === 'recent'
                    ? t('暂无最近使用', 'No recent models yet')
                    : t(`在「${currentCategoryLabel}」下无匹配模型`, `No matching models in "${currentCategoryLabel}"`)
            }}
          </p>
          <div class="empty-actions">
            <button v-if="globalSearchCount > 0" class="primary" @click="category = 'all'; styleFilter = ''">
              {{ t(`全库查看 (${globalSearchCount})`, `View All (${globalSearchCount})`) }}
            </button>
            <button
              v-if="tab === 'native' && ready && (category === 'cat:地块' || category === 'cat:生物模型')"
              class="primary"
              @click="ready = false"
            >
              {{ t('显示待绑定', 'Show Unbound') }}
            </button>
            <button v-if="hasAnyFilter" @click="clearFilters">{{ t('重置筛选', 'Reset Filters') }}</button>
          </div>
        </div>
      </div>

      <!-- Optional right detail preview (OFF by default) -->
      <aside v-if="showDetail && selectedRow" class="tb-detail" :aria-label="t('选中模型详情', 'Selected model details')">
        <div class="tb-detail-top">
          <div class="tb-detail-preview">
            <img
              v-if="selectedRow.thumbUrl || images.get(selectedRow.id)"
              :key="thumbnailRevision"
              :src="selectedRow.thumbUrl || images.get(selectedRow.id)"
              :alt="selectedRow.name"
            />
            <StudioIcon v-else :name="classFor(selectedRow.id)[1]" />
            <span v-if="selectedRow.unbound" class="tb-unbound-dot" :title="t('待绑定', 'Unbound')" />
          </div>

          <div class="tb-detail-info">
            <div class="tb-detail-head">
              <h3 :title="selectedRow.name">{{ selectedRow.name }}</h3>
              <button
                v-if="!selectedRow.isCustom"
                type="button"
                class="tb-detail-fav"
                :class="{ favorited: favoriteSet.has(selectedRow.id) }"
                :title="favoriteSet.has(selectedRow.id) ? t('取消收藏', 'Unfavorite') : t('收藏', 'Favorite')"
                @click="toggleFavorite(selectedRow.id)"
              >
                <StudioIcon :name="favoriteSet.has(selectedRow.id) ? 'starFilled' : 'star'" />
              </button>
            </div>
            <div class="tb-detail-meta">
              <span v-if="selectedRow.dimensions">{{ formatDims(selectedRow.dimensions) }}</span>
              <span>{{ selectedRow.identifier }}</span>
              <span v-if="selectedRow.triangles">{{ selectedRow.triangles.toLocaleString() }} {{ t('面', 'tris') }}</span>
            </div>
            <button type="button" class="primary tb-detail-place" @click="handlePlace(selectedRow.id)">
              <StudioIcon name="plus" />{{ t('放入场景', 'Place in Scene') }}
            </button>
          </div>
        </div>

        <p class="tb-detail-desc">{{ selectedRow.description }}</p>

        <div v-if="selectedRow.tags.length" class="detail-tags tb-detail-tags">
          <button
            v-for="tag in selectedRow.tags.slice(0, 6)"
            :key="tag"
            type="button"
            class="detail-tag"
            :title="t('点击按此标签筛选', 'Click to filter by this tag')"
            @click="applyTagShortcut(tag)"
          >
            {{ displayTag(tag) }}
          </button>
        </div>
      </aside>
    </div>
  </aside>
</template>

<style scoped>
/* Unified compact top bar */
.tb-bar {
  height: 32px;
  flex: 0 0 32px;
  gap: 6px;
  padding: 0 6px 0 8px;
}

.tb-tabs button {
  padding-inline: 8px;
  font-size: 11.5px;
}

.tb-badge {
  font-size: 10px;
  padding: 0 4px;
  border-radius: 99px;
  background: var(--studio-hover);
  color: var(--studio-muted);
  font-variant-numeric: tabular-nums;
}

.tb-cat-select {
  height: 22px;
  max-width: 112px;
  padding: 0 5px;
  font-size: 11px;
  background: var(--studio-title);
  border-color: var(--studio-hover);
  color: var(--studio-secondary);
  border-radius: 4px;
}
.tb-cat-select:hover,
.tb-cat-select:focus {
  border-color: var(--studio-line);
  color: var(--studio-text);
}

.tb-pill {
  flex: none;
  height: 20px;
  padding: 0 6px;
  gap: 3px;
  border-radius: 99px;
  font-size: 10.5px;
  background: var(--studio-selected);
  border: 1px solid color-mix(in srgb, var(--studio-accent) 55%, transparent);
  color: var(--studio-accent);
}
.tb-pill svg {
  width: 10px;
  height: 10px;
}
.tb-pill-accent {
  background: transparent;
}

.tb-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.tb-search {
  height: 22px;
  width: clamp(104px, 16cqi, 180px);
  padding: 0 6px;
  gap: 4px;
  border-color: var(--studio-hover);
  transition: width 150ms var(--studio-motion-out), border-color 120ms ease;
}
.tb-search:focus-within {
  width: clamp(140px, 24cqi, 240px);
  border-color: var(--studio-accent);
}
.tb-search input {
  font-size: 11.5px;
}
.tb-search svg {
  width: 12px;
  height: 12px;
}

.tb-icon-btn {
  position: relative;
  width: 22px;
  height: 22px;
  padding: 3px;
  border-radius: 3px;
  color: var(--studio-secondary);
}
.tb-icon-btn svg {
  width: 14px;
  height: 14px;
}
.tb-icon-btn.has-dot::after {
  content: '';
  position: absolute;
  top: 2px;
  right: 2px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--studio-accent);
}

.tb-count {
  font-size: 10.5px;
  color: var(--studio-muted);
  font-variant-numeric: tabular-nums;
  padding: 0 3px;
  white-space: nowrap;
}

/* Floating filter popover */
.tb-filter-popover {
  width: 268px;
  padding: 8px 10px;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.tb-filter-popover:not(:popover-open) {
  display: none;
}
.tb-pop-section {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.tb-pop-title {
  font-size: 10px;
  font-weight: 650;
  color: var(--studio-muted);
  letter-spacing: 0.03em;
}
.tb-pop-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.tb-chip {
  width: auto;
  min-height: 22px;
  padding: 1px 7px;
  border-radius: 99px;
  font-size: 11px;
  gap: 4px;
  border: 1px solid var(--studio-hover);
  background: var(--studio-tabs);
  color: var(--studio-secondary);
}
.tb-chip small {
  font-size: 9.5px;
  color: var(--studio-muted);
  font-variant-numeric: tabular-nums;
}
.tb-chip:hover {
  border-color: var(--studio-line);
  background: var(--studio-hover);
}
.tb-chip.active {
  border-color: var(--studio-accent);
  background: var(--studio-selected);
  color: var(--studio-accent);
}
.tb-chip.active small {
  color: var(--studio-accent);
  opacity: 0.85;
}
.tb-pop-sort {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
}
.tb-pop-sort button {
  min-height: 24px;
  padding: 2px 4px;
  justify-content: center;
  font-size: 11px;
  border: 1px solid var(--studio-hover);
  background: var(--studio-tabs);
  color: var(--studio-secondary);
}
.tb-pop-sort button.active {
  border-color: var(--studio-accent);
  background: var(--studio-selected);
  color: var(--studio-accent);
}
.tb-pop-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 6px;
  border-top: 1px solid var(--studio-hover);
}
.tb-pop-check {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--studio-secondary);
  cursor: pointer;
}
.tb-pop-reset {
  width: auto;
  min-height: 22px;
  padding: 1px 8px;
  font-size: 11px;
  color: var(--studio-accent);
}

/* Main visual body */
.tb-body {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: hidden;
}

.tb-viewport {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 6px 8px;
  position: relative;
}

.tb-grid {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  display: grid;
  gap: 6px;
  will-change: transform;
}
.tb-grid[data-layout="list"] {
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
}

/* Visual-first gallery tile (Grid mode) */
.tb-card {
  position: relative;
  min-width: 0;
  height: 84px;
  padding: 0;
  border-radius: 5px;
  border: 1px solid color-mix(in srgb, var(--studio-hover) 90%, transparent);
  background: radial-gradient(circle at 50% 42%, rgba(255, 255, 255, 0.06), transparent 72%), var(--studio-title);
  overflow: hidden;
  cursor: grab;
  transition: border-color 120ms ease, box-shadow 120ms ease, background-color 120ms ease;
}
.tb-card:hover {
  border-color: var(--studio-line);
  background: radial-gradient(circle at 50% 42%, rgba(255, 255, 255, 0.1), transparent 72%), var(--studio-tabs);
}
.tb-card.selected {
  border-color: var(--studio-accent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--studio-accent) 40%, transparent);
}
.tb-card:focus-visible {
  outline: none;
  border-color: var(--studio-accent);
}

.tb-thumb {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  color: var(--studio-muted);
}
.tb-thumb img {
  display: block;
  width: 100%;
  height: 100%;
  padding: 3px 5px 17px;
  object-fit: contain;
  pointer-events: none;
  transition: transform 160ms var(--studio-motion-out);
}
.tb-card:hover .tb-thumb img {
  transform: scale(1.06);
}
.tb-thumb svg {
  width: 24px;
  height: 24px;
  margin-bottom: 10px;
}

.tb-unbound-dot {
  position: absolute;
  top: 5px;
  left: 5px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--studio-accent);
  opacity: 0.85;
  pointer-events: none;
}

.tb-caption {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 10px 6px 3px;
  background: linear-gradient(to top, rgba(20, 20, 24, 0.9) 0%, rgba(20, 20, 24, 0.45) 58%, transparent 100%);
  pointer-events: none;
}
.tb-caption span {
  display: block;
  font-size: 10px;
  line-height: 13px;
  color: var(--studio-secondary);
  opacity: 0.86;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.tb-card:hover .tb-caption span,
.tb-card.selected .tb-caption span {
  color: var(--studio-text);
  opacity: 1;
}

/* Compact List Mode overrides */
.tb-grid[data-layout="list"] .tb-card {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  height: 36px;
  padding: 3px 6px 3px 4px;
  border-radius: 4px;
  background: var(--studio-panel);
  border-color: transparent;
}
.tb-grid[data-layout="list"] .tb-card:nth-child(even) {
  background: color-mix(in srgb, var(--studio-bg) 45%, var(--studio-panel));
}
.tb-grid[data-layout="list"] .tb-card:hover {
  background: var(--studio-hover);
  border-color: var(--studio-line);
}
.tb-grid[data-layout="list"] .tb-card.selected {
  background: color-mix(in srgb, var(--studio-selected) 65%, var(--studio-panel));
  border-color: var(--studio-accent);
  box-shadow: none;
}
.tb-grid[data-layout="list"] .tb-thumb {
  width: 30px;
  height: 30px;
  border-radius: 3px;
  background: var(--studio-title);
}
.tb-grid[data-layout="list"] .tb-thumb img {
  padding: 2px;
}
.tb-grid[data-layout="list"] .tb-thumb svg {
  width: 16px;
  height: 16px;
  margin-bottom: 0;
}
.tb-grid[data-layout="list"] .tb-unbound-dot {
  top: 4px;
  left: 4px;
}
.tb-list-body {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(84px, 150px) minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}
.tb-list-name,
.tb-list-desc {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.tb-list-name {
  font-size: 11.5px;
  color: var(--studio-text);
}
.tb-list-desc {
  font-size: 10.5px;
  color: var(--studio-muted);
}
.tb-list-meta {
  display: flex;
  align-items: center;
  gap: 4px;
}
.tb-grid[data-layout="list"] .card-actions {
  position: static;
  opacity: 1;
}
.tb-grid[data-layout="list"] .card-act-btn.add-btn {
  opacity: 1;
}

/* Empty state */
.tb-empty {
  height: 100%;
  min-height: 76px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--studio-muted);
  font-size: 11.5px;
}

/* Optional right detail preview (collapsed by default) */
.tb-detail {
  flex: 0 0 264px;
  min-height: 0;
  overflow-y: auto;
  padding: 8px 9px;
  background: var(--studio-tabs);
  border-left: 1px solid var(--studio-hover);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.tb-detail-top {
  display: flex;
  gap: 8px;
  align-items: stretch;
}
.tb-detail-preview {
  position: relative;
  flex: 0 0 68px;
  height: 68px;
  border-radius: 5px;
  background: radial-gradient(circle at 50% 45%, rgba(255, 255, 255, 0.07), transparent 74%), var(--studio-title);
  border: 1px solid var(--studio-hover);
  display: grid;
  place-items: center;
  overflow: hidden;
}
.tb-detail-preview img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  padding: 3px;
}
.tb-detail-preview svg {
  width: 24px;
  height: 24px;
  color: var(--studio-muted);
}
.tb-detail-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.tb-detail-head {
  display: flex;
  align-items: center;
  gap: 4px;
}
.tb-detail-head h3 {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  line-height: 1.25;
  font-weight: 650;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.tb-detail-fav {
  flex: none;
  width: 20px;
  height: 20px;
  padding: 3px;
  color: var(--studio-muted);
}
.tb-detail-fav.favorited {
  color: var(--studio-accent);
}
.tb-detail-fav svg {
  width: 12px;
  height: 12px;
}
.tb-detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  font-size: 10px;
  color: var(--studio-muted);
  font-variant-numeric: tabular-nums;
}
.tb-detail-place {
  margin-top: auto;
  height: 22px;
  padding: 0 8px;
  font-size: 11px;
  align-self: flex-start;
}
.tb-detail-place svg {
  width: 12px;
  height: 12px;
}
.tb-detail-desc {
  font-size: 10.5px;
  line-height: 1.45;
  color: var(--studio-secondary);
}
.tb-detail-tags {
  padding-bottom: 2px;
}

@container (max-width: 660px) {
  .tb-bar h2,
  .tb-count {
    display: none;
  }
  .tb-detail {
    display: none;
  }
}
@container (max-width: 480px) {
  .tb-search kbd,
  .tb-pill {
    display: none;
  }
  .tb-list-body {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .tb-list-desc {
    display: none;
  }
}
</style>
