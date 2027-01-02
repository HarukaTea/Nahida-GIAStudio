<script setup lang="ts">
import { ref, computed, triggerRef } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import {
  project,
  docks,
  toggleDock,
  closedFolders,
  rootExpanded,
  ui,
  select,
  selected,
  classFor,
  placeAsset,
  inspectSpecial,
  engine,
  edit,
} from './useEditorStore'
import type { SceneNode } from '../types'
import { displayLayer, t } from '../i18n'
const search = ref(''),
  query = computed(() => search.value.trim().toLowerCase())
const groups = computed(() => {
  const rows = new Map<string, SceneNode[]>()
  if (!query.value) for (const k of ['建筑', '自然', '场景', '生成资产', '基元']) rows.set(k, [])
  for (const n of project.value.nodes) {
    const layer = n.layer || '场景'
    if (!(layer + ' ' + displayLayer(layer) + ' ' + n.name).toLowerCase().includes(query.value)) continue
    if (!rows.has(layer)) rows.set(layer, [])
    rows.get(layer)!.push(n)
  }
  return rows
})
function toggle(layer: string) {
  const set = closedFolders.value
  if (set.has(layer)) set.delete(layer)
  else set.add(layer)
  triggerRef(closedFolders)
}
</script>
<template>
  <section class="panel" id="explorer-panel" :hidden="!docks.explorer">
    <header class="dock-title">
      <span data-icon="explorer"><StudioIcon name="explorer" /></span>
      <h2>{{ t('资源管理器', 'Explorer') }}</h2>
      <span id="node-count">{{ project.nodes.length }}</span
      ><button
        class="dock-close"
        data-close="explorer"
        data-icon="close"
        :aria-label="t('关闭资源管理器', 'Close Explorer')"
        @click="toggleDock('explorer', false)"
      >
        <StudioIcon name="close" />
      </button>
    </header>
    <label class="search"
      ><span data-icon="search"><StudioIcon name="search" /></span
      ><input
        id="outliner-search"
        v-model="search"
        :placeholder="t('筛选场景物件...', 'Filter scene objects...')"
        :aria-label="t('筛选场景物件', 'Filter scene objects')"
    /></label>
    <div id="outliner" class="outliner">
      <div class="tree-root">
        <button
          class="tree-arrow"
          :aria-label="t('展开或折叠场景工作区', 'Expand or collapse workspace')"
          :aria-expanded="rootExpanded || !!query"
          @click="rootExpanded = !rootExpanded"
        >
          <StudioIcon :name="rootExpanded || query ? 'chevronDown' : 'chevronRight'" /></button
        ><button class="tree-branch" @click="select([])"><StudioIcon name="workspace" />{{ t('场景工作区', 'Workspace') }}</button
        ><button
          class="add-part"
          :title="t('插入长方体', 'Insert Box')"
          :aria-label="t('插入长方体', 'Insert Box')"
          @click="placeAsset('10009001')"
        >
          <StudioIcon name="plusCircle" />
        </button>
      </div>
      <template v-if="rootExpanded || query"
        ><button
          v-if="'场景效果 scene effects lighting'.includes(query)"
          class="tree-special"
          :class="{ selected: ui.special === 'lighting' }"
          data-special="lighting"
          @click="inspectSpecial('lighting')"
        >
          <StudioIcon name="sun" />{{ t('场景效果', 'Scene Effects') }}
        </button>
        <button
          v-if="project.terrain && ('地形 ' + project.terrain.name + ' terrain').toLowerCase().includes(query)"
          class="tree-special"
          :class="{ selected: ui.special === 'terrain' }"
          data-special="terrain"
          @click="inspectSpecial('terrain')"
        >
          <StudioIcon name="layers" />{{ t('地形', 'Terrain') }} - {{ project.terrain.name }}
        </button>
        <template v-for="[layer, nodes] in groups" :key="layer"
          ><div class="tree-folder">
            <button
              class="tree-branch"
              :aria-expanded="!!query || !closedFolders.has(layer)"
              @click="toggle(layer)"
            >
              <span class="tree-arrow"
                ><StudioIcon
                  :name="query || !closedFolders.has(layer) ? 'chevronDown' : 'chevronRight'" /></span
              ><StudioIcon :name="query || !closedFolders.has(layer) ? 'folderOpen' : 'folder'" />{{
                displayLayer(layer)
              }}</button
            ><span class="tree-count">{{ nodes.length }}</span>
          </div>
          <template v-if="query || !closedFolders.has(layer)"
            ><div
              v-for="n in nodes"
              :key="n.id"
              v-memo="[n, n.name, n.visible, n.locked, n.assetId, selected.has(n.id)]"
              class="outliner-row"
              :class="{ 'hidden-row': !n.visible, selected: selected.has(n.id) }"
              :data-node-id="n.id"
              tabindex="0"
              @click="select([n.id], $event.shiftKey)"
              @keydown.enter.self.prevent="select([n.id], $event.shiftKey)"
              @keydown.space.self.prevent="select([n.id], $event.shiftKey)"
              @dblclick="engine?.fitSelection()"
            >
              <StudioIcon :name="classFor(n.assetId)[1]" /><span class="row-label">{{ n.name }}</span
              ><span v-if="n.locked" class="row-lock"><StudioIcon name="lock" /></span
              ><button
                :title="(n.visible ? t('隐藏 ', 'Hide ') : t('显示 ', 'Show ')) + n.name"
                :aria-label="(n.visible ? t('隐藏 ', 'Hide ') : t('显示 ', 'Show ')) + n.name"
                @click.stop="edit(() => (n.visible = !n.visible))"
              >
                <StudioIcon :name="n.visible ? 'eye' : 'eyeOff'" />
              </button></div></template></template
      ></template>
    </div>
  </section>
</template>
