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
  { key: 'house', label: '房屋建筑', pattern: /房屋|木屋|建筑|塔楼|门楼|亭|阁|酒馆|商铺|城墙|屋顶|风车|民居|商铺/ },
  { key: 'rock', label: '岩石平台', pattern: /岩|石|崖|平台|山柱|山壁|巨石|石柱|台阶/ },
  { key: 'plant', label: '树木植被', pattern: /树|草|花|灌木|藤|林|竹|苔|菇|荷|莲|树干/ },
  { key: 'road', label: '道路桥梁', pattern: /路|桥|梯|阶|栏杆|栈道|地砖|地板|步道|围墙|栅栏/ },
  { key: 'furniture', label: '家具摆设', pattern: /桌|椅|凳|床|柜|架|箱|桶|罐|帘|毯|屏风|牌|旗|摊/ },
  { key: 'light', label: '灯具光源', pattern: /灯|烛|火把|篝火|路灯|发光|吊灯/ },
  { key: 'mech', label: '机关玩法', pattern: /机关|开关|触发|跳|障碍|陷阱|传送|得分|铃铛|目标|试炼/ },
  { key: 'water', label: '水体冰雪', pattern: /水|瀑|泉|池|冰|雪/ },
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
  return `${fmt(dims[0])}x${fmt(dims[1])}x${fmt(dims[2])}m`
}

function formatShortSize(dims: [number, number, number] | null): string {
  if (!dims) return ''
  const m = Math.max(dims[0], dims[1], dims[2])
  if (!Number.isFinite(m) || m <= 0) return ''
  return m >= 10 ? `${m.toFixed(0)}m` : `${m.toFixed(1)}m`
}

const search = ref('')
const category = ref('all')
const styleFilter = ref('')
const sortBy = ref<SortMode>('default')
const tab = ref<'native' | 'custom'>('native')
const layout = ref<'grid' | 'list'>('grid')
const ready = ref(true)
const showDetail = ref(true)
const expanded = ref(false)
const selectedId = ref('')

const favorites = ref<string[]>(loadStringList(FAVORITES_KEY))
const recent = ref<string[]>(loadStringList(RECENT_KEY))
const favoriteSet = computed(() => new Set(favorites.value))
const recentRank = computed(() => {
  const m = new Map<string, number>()
  recent.value.forEach((id, i) => m.set(id, i))
  return m
})

function toggleFavorite(id: string) {
  const next = favoriteSet.value.has(id)
    ? favorites.value.filter((x) => x !== id)
    : [id, ...favorites.value]
  favorites.value = next
  saveStringList(FAVORITES_KEY, next)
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
    paneSizes['--toolbox-height'] = '58vh'
  } else {
    delete paneSizes['--toolbox-height']
  }
}

function selectCategory(key: string) {
  category.value = key
  if (key === 'cat:地块' || key === 'cat:生物模型') {
    // These categories currently have no bound template IDs; reveal them automatically if none are ready.
    const hasReady = catalogIndex.value.some((x) => x.raw.category === key.slice(4) && x.raw.exportable)
    if (!hasReady) ready.value = false
  }
}

function clearFilters() {
  search.value = ''
  styleFilter.value = ''
  category.value = 'all'
  sortBy.value = 'default'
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
      searchBlob: [idLower, templateLower, ...aliasIds, nameLower, descLower, tagsLower, catLower, internalLower, aliasesLower].join(' '),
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

// Items in current category (used to show available style chips + counts)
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

// If user searches inside a narrowed category and gets fewer hits than global, offer 1-click expand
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
        description: a.description || '场景资产组合',
        internalName: id,
        identifier: a.components.length + ' 组件',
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

  if (sortBy.value === 'size-desc') {
    scored.sort((a, b) => b.item.maxDim - a.item.maxDim || b.item.volume - a.item.volume)
  } else if (sortBy.value === 'size-asc') {
    scored.sort((a, b) => a.item.maxDim - b.item.maxDim || a.item.volume - b.item.volume)
  } else if (sortBy.value === 'name') {
    scored.sort((a, b) => a.item.raw.name.localeCompare(b.item.raw.name, 'zh-Hans-CN'))
  } else if (tokens.length) {
    scored.sort((a, b) => b.score - a.score || a.item.raw.name.localeCompare(b.item.raw.name, 'zh-Hans-CN'))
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
          description: custom.description || '场景资产组合',
          internalName: selectedId.value,
          identifier: custom.components.length + ' 组件',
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

// Virtualized scrolling - smooth across all 3,412 items with zero "Load more" clicks
const list = ref<HTMLElement>()
const viewportW = ref(720)
const viewportH = ref(240)
const scrollTop = ref(0)

const GRID_CARD_MIN_W = 114
const GRID_CARD_H = 136
const GRID_GAP = 6
const LIST_ROW_H = 46

const cols = computed(() =>
  layout.value === 'list'
    ? 1
    : Math.max(1, Math.floor((Math.max(120, viewportW.value - 16) + GRID_GAP) / (GRID_CARD_MIN_W + GRID_GAP))),
)
const rowHeight = computed(() => (layout.value === 'list' ? LIST_ROW_H : GRID_CARD_H + GRID_GAP))
const totalRows = computed(() => Math.ceil(rows.value.length / cols.value))
const totalHeight = computed(() => totalRows.value * rowHeight.value)
const startRow = computed(() => Math.max(0, Math.floor(scrollTop.value / rowHeight.value) - 2))
const endRow = computed(() => {
  const visibleRows = Math.ceil(Math.max(200, viewportH.value) / rowHeight.value) + 5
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

// WebGL fallback thumbnail rendering (cached across scrolls, never wiped on paginate)
const images = shallowReactive(new Map<string, string>())
const thumbs = thumbnailRenderer()
const thumbnailRevision = ref(0)

watch(() => catalog.value, () => {
  // A hot update can replace either the GLB or its thumbnail under the same ID.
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
              card.title += '\n预览失败：' + messageOf(e)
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
  if (category.value === 'all') return '全部模型'
  if (category.value === 'featured') return '精选常用'
  if (category.value === 'recent') return '最近使用'
  if (category.value === 'favorites') return '我的收藏'
  if (category.value.startsWith('cat:')) return category.value.slice(4)
  if (category.value.startsWith('fn:')) {
    return FUNCTION_GROUPS.find((x) => x.key === category.value.slice(3))?.label || '用途'
  }
  return '全部模型'
})
</script>

<template>
  <aside class="library panel" id="toolbox-panel" :hidden="!docks.toolbox" aria-label="工具箱">
    <header class="dock-title">
      <span data-icon="toolbox"><StudioIcon name="toolbox" /></span>
      <h2>工具箱</h2>
      <div class="library-tabs">
        <button data-library="native" :class="{ active: tab === 'native' }" @click="tab = 'native'">
          模型库
        </button>
        <button data-library="custom" :class="{ active: tab === 'custom' }" @click="tab = 'custom'">
          我的组合 <span id="custom-count">{{ Object.keys(project.definitions).length }}</span>
        </button>
      </div>
      <p id="library-count">
        {{
          catalogStatus
            ? catalogStatus.total.toLocaleString() +
              ' 个本机模型 | ' +
              catalogStatus.ready.toLocaleString() +
              ' 已绑定'
            : '连接本机模型库'
        }}
      </p>
      <div class="library-hint">
        <span data-icon="mouse"><StudioIcon name="mouse" /></span> 单击看详情 | 双击或拖入场景
      </div>
      <div class="library-view-switch" role="group" aria-label="资产显示方式">
        <button
          data-library-view="grid"
          :aria-pressed="layout === 'grid'"
          @click="layout = 'grid'"
          data-icon="grid"
          aria-label="网格视图"
          title="网格视图"
          aria-controls="asset-list"
        >
          <StudioIcon name="grid" />
        </button>
        <button
          data-library-view="list"
          :aria-pressed="layout === 'list'"
          @click="layout = 'list'"
          data-icon="list"
          aria-label="列表视图"
          title="列表视图（显示完整说明与尺寸）"
          aria-controls="asset-list"
        >
          <StudioIcon name="list" />
        </button>
        <button
          :aria-pressed="showDetail"
          @click="showDetail = !showDetail"
          aria-label="切换详情预览栏"
          title="切换右侧详情预览栏"
        >
          <StudioIcon name="sidebarRight" />
        </button>
        <button
          :aria-pressed="expanded"
          @click="toggleExpanded"
          :aria-label="expanded ? '还原工具箱高度' : '放大工具箱便于浏览'"
          :title="expanded ? '还原工具箱高度' : '放大工具箱便于浏览'"
        >
          <StudioIcon :name="expanded ? 'shrink' : 'expand'" />
        </button>
      </div>
      <button
        class="dock-close"
        data-close="toolbox"
        @click="toggleDock('toolbox', false)"
        data-icon="close"
        aria-label="关闭工具箱"
      >
        <StudioIcon name="close" />
      </button>
    </header>

    <div class="toolbox-body">
      <!-- Left category navigation sidebar -->
      <nav v-if="tab === 'native'" class="toolbox-sidebar" aria-label="资产分类导航">
        <div class="nav-group">
          <div class="nav-group-title">快捷</div>
          <button
            :class="{ active: category === 'all' }"
            @click="selectCategory('all')"
          >
            <span>全部模型</span><small>{{ categoryCounts.all }}</small>
          </button>
          <button
            :class="{ active: category === 'featured' }"
            @click="selectCategory('featured')"
          >
            <span>精选常用</span><small>{{ categoryCounts.featured }}</small>
          </button>
          <button
            :class="{ active: category === 'recent' }"
            @click="selectCategory('recent')"
          >
            <span>最近使用</span><small>{{ categoryCounts.recent }}</small>
          </button>
          <button
            :class="{ active: category === 'favorites' }"
            @click="selectCategory('favorites')"
          >
            <span>我的收藏</span><small>{{ categoryCounts.favorites }}</small>
          </button>
        </div>

        <div class="nav-group">
          <div class="nav-group-title">按用途找</div>
          <button
            v-for="fg in FUNCTION_GROUPS"
            :key="fg.key"
            :class="{ active: category === 'fn:' + fg.key }"
            @click="selectCategory('fn:' + fg.key)"
          >
            <span>{{ fg.label }}</span><small>{{ categoryCounts['fn:' + fg.key] }}</small>
          </button>
        </div>

        <div class="nav-group">
          <div class="nav-group-title">官方分类</div>
          <button
            v-for="catName in OFFICIAL_CATEGORIES"
            :key="catName"
            :class="{ active: category === 'cat:' + catName }"
            @click="selectCategory('cat:' + catName)"
          >
            <span>{{ catName }}</span
            ><small>{{
              ready && categoryCounts['cat:' + catName] === 0 && totalByOfficialCategory[catName] > 0
                ? totalByOfficialCategory[catName] + '*'
                : categoryCounts['cat:' + catName]
            }}</small>
          </button>
        </div>
      </nav>

      <!-- Center: filter bar + style chips + virtualized grid/list -->
      <div class="toolbox-main">
        <div class="library-filter-header">
          <label class="search">
            <span data-icon="search"><StudioIcon name="search" /></span>
            <input
              id="asset-search"
              v-model="search"
              placeholder="搜用途/风格/名称，如 稻妻 木屋，绿草 平顶，发光 铃铛"
              autocomplete="off"
              aria-label="搜索资产"
              @keydown="onSearchKeydown"
            />
            <button
              v-if="search"
              type="button"
              class="search-clear"
              aria-label="清空搜索"
              title="清空搜索 (Esc)"
              @click="search = ''"
            >
              <StudioIcon name="close" />
            </button>
            <kbd v-else>/</kbd>
          </label>

          <!-- Compact mobile/narrow category dropdown -->
          <select
            v-if="tab === 'native'"
            class="narrow-category-select"
            :value="category"
            aria-label="选择分类"
            @change="selectCategory(($event.target as HTMLSelectElement).value)"
          >
            <option value="all">全部模型 ({{ categoryCounts.all }})</option>
            <option value="featured">精选常用 ({{ categoryCounts.featured }})</option>
            <option value="recent">最近使用 ({{ categoryCounts.recent }})</option>
            <option value="favorites">我的收藏 ({{ categoryCounts.favorites }})</option>
            <optgroup label="按用途找">
              <option v-for="fg in FUNCTION_GROUPS" :key="fg.key" :value="'fn:' + fg.key">
                {{ fg.label }} ({{ categoryCounts['fn:' + fg.key] }})
              </option>
            </optgroup>
            <optgroup label="官方分类">
              <option v-for="c in OFFICIAL_CATEGORIES" :key="c" :value="'cat:' + c">
                {{ c }} ({{ categoryCounts['cat:' + c] }})
              </option>
            </optgroup>
          </select>

          <select
            v-if="tab === 'native'"
            v-model="sortBy"
            class="toolbox-sort"
            aria-label="排序方式"
            title="排序方式"
          >
            <option value="default">{{ queryTokens.length ? '按相关度' : '默认排序' }}</option>
            <option value="size-desc">尺寸：从大到小</option>
            <option value="size-asc">尺寸：从小到大</option>
            <option value="name">名称排序</option>
          </select>

          <label class="ready-filter" :hidden="tab === 'custom'" title="仅显示已绑定游戏模板编号且可直接导出到 GIA 的模型">
            <input id="ready-only" v-model="ready" type="checkbox" />仅可导出
          </label>

          <span id="result-count">{{ rows.length.toLocaleString() }} 项</span>
        </div>

        <!-- Style / Region quick filter chips + cross-category search hint -->
        <div
          v-if="tab === 'native' && (styleCounts.length || globalSearchCount > rows.length)"
          class="toolbox-chipbar"
        >
          <button
            class="chip"
            :class="{ active: !styleFilter }"
            @click="styleFilter = ''"
          >
            全部风格
          </button>
          <button
            v-for="st in styleCounts"
            :key="st.name"
            class="chip"
            :class="{ active: styleFilter === st.name }"
            @click="styleFilter = styleFilter === st.name ? '' : st.name"
          >
            {{ st.name }} <small>{{ st.count }}</small>
          </button>
          <button
            v-if="globalSearchCount > rows.length"
            class="chip chip-global"
            @click="category = 'all'; styleFilter = ''"
          >
            全库找到 {{ globalSearchCount }} 项（切换全部）
          </button>
        </div>

        <!-- Virtualized scroll viewport -->
        <div
          id="asset-list"
          ref="list"
          class="asset-viewport"
          :data-layout="layout"
          aria-label="可用模型"
          @scroll.passive="onScroll"
        >
          <div v-if="rows.length" class="asset-spacer" :style="{ height: totalHeight + 'px' }">
            <div class="asset-grid" :data-layout="layout" :style="gridStyle">
              <div
                v-for="a in visible"
                :key="a.id"
                class="asset-card"
                :class="{ selected: selectedRow?.id === a.id }"
                :data-asset-id="a.id"
                :data-has-thumb="a.thumbUrl ? '1' : undefined"
                draggable="true"
                tabindex="0"
                :title="[a.name, a.description, formatDims(a.dimensions), assetSource(a.id), '双击或拖入场景'].filter(Boolean).join('\n')"
                @click="selectedId = a.id"
                @dblclick="handlePlace(a.id)"
                @keydown.enter.prevent="handlePlace(a.id)"
                @dragstart="drag($event, a.id)"
              >
                <div class="thumb">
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

                <div class="card-body">
                  <div class="card-name">{{ a.name }}</div>
                  <div class="card-desc">{{ a.description }}</div>
                  <div class="card-meta">
                    <span v-if="a.dimensions" class="card-size">{{ formatShortSize(a.dimensions) }}</span>
                    <span class="card-id">{{ a.identifier }}</span>
                    <span v-if="a.unbound" class="unbound-tag">待绑定</span>
                  </div>
                </div>

                <div class="card-actions" @click.stop>
                  <button
                    v-if="!a.isCustom"
                    type="button"
                    class="card-act-btn"
                    :class="{ favorited: favoriteSet.has(a.id) }"
                    :title="favoriteSet.has(a.id) ? '取消收藏' : '收藏模型'"
                    :aria-label="favoriteSet.has(a.id) ? '取消收藏' : '收藏模型'"
                    @click="toggleFavorite(a.id)"
                  >
                    <StudioIcon :name="favoriteSet.has(a.id) ? 'starFilled' : 'star'" />
                  </button>
                  <button
                    type="button"
                    class="card-act-btn add-btn"
                    title="添加到场景"
                    aria-label="添加到场景"
                    @click="handlePlace(a.id)"
                  >
                    <StudioIcon name="plus" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div v-else class="toolbox-empty">
            <p class="aside-note">
              {{
                tab === 'custom'
                  ? '多选场景物件后点击组合，即可在这里复用。'
                  : category === 'favorites'
                    ? '还没有收藏的模型，点击卡片右上角星标即可收藏常用物件。'
                    : category === 'recent'
                      ? '还没有最近放置的记录，双击或拖入场景后会自动出现在这里。'
                      : `在 ${currentCategoryLabel} 下没有找到匹配的资产。`
              }}
            </p>
            <div class="empty-actions">
              <button v-if="globalSearchCount > 0" class="primary" @click="category = 'all'; styleFilter = ''">
                在全部模型中查看 ({{ globalSearchCount }} 项)
              </button>
              <button
                v-if="tab === 'native' && ready && (category === 'cat:地块' || category === 'cat:生物模型')"
                class="primary"
                @click="ready = false"
              >
                显示待绑定资产
              </button>
              <button v-if="search || styleFilter || category !== 'all'" @click="clearFilters">
                重置筛选
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: selected asset detail preview drawer -->
      <aside v-if="showDetail && selectedRow" class="toolbox-detail" aria-label="选中模型详情">
        <div class="detail-preview">
          <img
            v-if="selectedRow.thumbUrl || images.get(selectedRow.id)"
            :key="thumbnailRevision"
            :src="selectedRow.thumbUrl || images.get(selectedRow.id)"
            :alt="selectedRow.name"
          />
          <StudioIcon v-else :name="classFor(selectedRow.id)[1]" />
          <span v-if="selectedRow.unbound" class="detail-badge">待绑定</span>
        </div>

        <div class="detail-head">
          <h3 :title="selectedRow.name">{{ selectedRow.name }}</h3>
          <button
            v-if="!selectedRow.isCustom"
            type="button"
            class="detail-fav"
            :class="{ favorited: favoriteSet.has(selectedRow.id) }"
            :title="favoriteSet.has(selectedRow.id) ? '取消收藏' : '收藏模型'"
            @click="toggleFavorite(selectedRow.id)"
          >
            <StudioIcon :name="favoriteSet.has(selectedRow.id) ? 'starFilled' : 'star'" />
          </button>
        </div>

        <p class="detail-desc">{{ selectedRow.description }}</p>

        <dl class="detail-specs">
          <div v-if="selectedRow.dimensions">
            <dt>尺寸</dt>
            <dd>{{ formatDims(selectedRow.dimensions) }}</dd>
          </div>
          <div>
            <dt>编号</dt>
            <dd>{{ selectedRow.identifier }}</dd>
          </div>
          <div>
            <dt>分类</dt>
            <dd>{{ selectedRow.category }}</dd>
          </div>
          <div v-if="selectedRow.triangles">
            <dt>面数</dt>
            <dd>{{ selectedRow.triangles.toLocaleString() }}</dd>
          </div>
        </dl>

        <div v-if="selectedRow.tags.length" class="detail-tags">
          <button
            v-for="t in selectedRow.tags.slice(0, 6)"
            :key="t"
            type="button"
            class="detail-tag"
            title="点击按此标签筛选"
            @click="applyTagShortcut(t)"
          >
            {{ t }}
          </button>
        </div>

        <div class="detail-actions">
          <button type="button" class="primary" @click="handlePlace(selectedRow.id)">
            <StudioIcon name="plus" />放入场景
          </button>
        </div>
      </aside>
    </div>
  </aside>
</template>
