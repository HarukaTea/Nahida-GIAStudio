<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { computed, ref, shallowReactive, watch, onUnmounted } from 'vue'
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
} from './useEditorStore'
import { thumbnailRenderer } from '../three/thumbnails'
import { messageOf } from '../api/client'
const featured = [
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
const search = ref(''),
  category = ref('精选'),
  tab = ref('native'),
  layout = ref('grid'),
  ready = ref(true),
  limit = ref(40),
  list = ref<HTMLElement>()
watch([search, category, tab, ready], () => (limit.value = 40))
const rows = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (tab.value === 'custom')
    return Object.entries(project.value.definitions)
      .filter(([id, a]) => (a.name + ' ' + id).toLowerCase().includes(q))
      .map(([id, a]) => ({
        id,
        name: a.name,
        description: a.description || '场景资产组合',
        identifier: a.components.length + ' 直接组件',
        unbound: false,
      }))
  const matches = catalog.value.filter(
    (a) =>
      (!ready.value || a.exportable) &&
      (q
        ? [a.id, a.name, a.internalName, ...a.aliases.map((x) => x.name)].join(' ').toLowerCase().includes(q)
        : category.value === '全部' ||
          (category.value === '精选' && featured.includes(a.id)) ||
          a.category === category.value ||
          a.tags.includes(category.value)),
  )
  if (!q && category.value === '精选') matches.sort((a, b) => featured.indexOf(a.id) - featured.indexOf(b.id))
  return matches.map((a) => ({
    id: a.id,
    name: a.name,
    description: a.internalName,
    identifier: a.templateId ? '#' + a.templateId : a.id,
    unbound: !a.exportable,
  }))
})
const visible = computed(() => rows.value.slice(0, limit.value))
const images = shallowReactive(new Map<string, string>()),
  thumbs = thumbnailRenderer()
watch(
  [list, visible, layout, () => engine.value, () => project.value.definitions],
  (_, __, onCleanup) => {
    const root = list.value,
      viewport = engine.value
    images.clear()
    if (!root || !viewport || layout.value !== 'grid') return
    let current = true
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue
          const card = entry.target as HTMLElement,
            id = card.dataset.assetId!
          observer.unobserve(card)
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
      { root, rootMargin: '420px' },
    )
    for (const card of root.querySelectorAll('.asset-card')) observer.observe(card)
    onCleanup(() => {
      current = false
      observer.disconnect()
    })
  },
  { flush: 'post' },
)
onUnmounted(() => thumbs.dispose())
function drag(e: DragEvent, id: string) {
  if (e.dataTransfer) {
    e.dataTransfer.setData('text/nahidagia-asset', id)
    e.dataTransfer.effectAllowed = 'copy'
  }
}
</script>
<template>
  <aside class="library panel" id="toolbox-panel" :hidden="!docks.toolbox" aria-label="工具箱">
    <header class="dock-title">
      <span data-icon="toolbox"><StudioIcon name="toolbox" /></span>
      <h2>工具箱</h2>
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
    <div class="library-tabs">
      <button data-library="native" :class="{ active: tab === 'native' }" @click="tab = 'native'">
        模型库</button
      ><button data-library="custom" :class="{ active: tab === 'custom' }" @click="tab = 'custom'">
        我的组合 <span id="custom-count">{{ Object.keys(project.definitions).length }}</span>
      </button>
    </div>
    <div class="library-filter-header">
      <p id="library-count">
        {{
          catalogStatus
            ? catalogStatus.total.toLocaleString() +
              ' 个本机模型 · ' +
              catalogStatus.ready.toLocaleString() +
              ' 已绑定'
            : '连接本机模型库'
        }}
      </p>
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
          title="列表视图"
          aria-controls="asset-list"
        >
          <StudioIcon name="list" />
        </button>
      </div>
    </div>
    <label class="search"
      ><span data-icon="search"><StudioIcon name="search" /></span
      ><input
        id="asset-search"
        v-model="search"
        placeholder="名称、编号或内部名称"
        autocomplete="off"
        aria-label="搜索资产"
      /><kbd>/</kbd></label
    >
    <div class="category-row" id="categories" :hidden="tab === 'custom'">
      <button data-category="精选" :class="{ active: category === '精选' }" @click="category = '精选'">
        精选</button
      ><button data-category="建筑" :class="{ active: category === '建筑' }" @click="category = '建筑'">
        建筑</button
      ><button data-category="植被" :class="{ active: category === '植被' }" @click="category = '植被'">
        植被</button
      ><button data-category="岩石" :class="{ active: category === '岩石' }" @click="category = '岩石'">
        岩石</button
      ><button data-category="地块" :class="{ active: category === '地块' }" @click="category = '地块'">
        地块</button
      ><button data-category="基元" :class="{ active: category === '基元' }" @click="category = '基元'">
        基元</button
      ><button data-category="全部" :class="{ active: category === '全部' }" @click="category = '全部'">
        全部
      </button>
    </div>
    <label class="ready-filter" :hidden="tab === 'custom'"
      ><input id="ready-only" v-model="ready" type="checkbox" /><span>仅显示已绑定游戏编号</span
      ><span id="result-count">{{ rows.length }}</span></label
    >
    <div id="asset-list" class="asset-grid" :data-layout="layout" ref="list" aria-label="可用模型">
      <div
        v-for="a in visible"
        :key="a.id"
        class="asset-card"
        :data-asset-id="a.id"
        draggable="true"
        tabindex="0"
        :title="[a.name, assetSource(a.id), a.description, '双击添加到场景'].join('\n')"
        @dblclick="placeAsset(a.id)"
        @keydown.enter="placeAsset(a.id)"
        @dragstart="drag($event, a.id)"
      >
        <div class="thumb">
          <img
            v-if="layout === 'grid' && images.get(a.id)"
            :src="images.get(a.id)"
            :alt="a.name"
          /><StudioIcon v-else :name="classFor(a.id)[1]" />
        </div>
        <div class="card-name">{{ a.name }}</div>
        <div class="card-meta">
          <span class="card-id">{{ a.identifier }}</span
          ><span v-if="a.unbound" class="unbound-tag">待绑定</span>
        </div>
      </div>
      <p v-if="!rows.length" class="aside-note">
        {{
          tab === 'custom'
            ? '多选场景物件后点击“组合”，即可在这里复用。'
            : category === '地块' && ready
              ? '原始地块尚未绑定游戏编号。取消上方筛选可预览所有地块。'
              : '没有找到匹配的资产。'
        }}
      </p>
    </div>
    <button id="load-more" :hidden="rows.length <= limit" @click="limit += 40" class="load-more">
      显示更多资产
    </button>
    <div class="library-foot">
      <span data-icon="mouse"><StudioIcon name="mouse" /></span> 双击添加 · 拖入画布定位
    </div>
  </aside>
</template>
