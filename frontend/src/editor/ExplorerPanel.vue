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
const search = ref(''),
  query = computed(() => search.value.trim().toLowerCase())
const groups = computed(() => {
  const rows = new Map<string, SceneNode[]>()
  if (!query.value) for (const k of ['建筑', '自然', '场景', '生成资产', '基元']) rows.set(k, [])
  for (const n of project.value.nodes) {
    const layer = n.layer || '场景'
    if (!(layer + ' ' + n.name).toLowerCase().includes(query.value)) continue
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
      <h2>资源管理器</h2>
      <span id="node-count">{{ project.nodes.length }}</span
      ><button
        class="dock-close"
        data-close="explorer"
        data-icon="close"
        aria-label="关闭资源管理器"
        @click="toggleDock('explorer', false)"
      >
        <StudioIcon name="close" />
      </button>
    </header>
    <label class="search"
      ><span data-icon="search"><StudioIcon name="search" /></span
      ><input id="outliner-search" v-model="search" placeholder="筛选 Workspace…" aria-label="筛选场景物件"
    /></label>
    <div id="outliner" class="outliner">
      <div class="tree-root">
        <button
          class="tree-arrow"
          aria-label="展开或折叠 Workspace"
          :aria-expanded="rootExpanded || !!query"
          @click="rootExpanded = !rootExpanded"
        >
          <StudioIcon :name="rootExpanded || query ? 'chevronDown' : 'chevronRight'" /></button
        ><button class="tree-branch" @click="select([])"><StudioIcon name="workspace" />Workspace</button
        ><button class="add-part" title="插入长方体" aria-label="插入长方体" @click="placeAsset('10009001')">
          <StudioIcon name="plusCircle" />
        </button>
      </div>
      <template v-if="rootExpanded || query"
        ><button
          v-if="'lighting · 场景效果'.includes(query)"
          class="tree-special"
          :class="{ selected: ui.special === 'lighting' }"
          data-special="lighting"
          @click="inspectSpecial('lighting')"
        >
          <StudioIcon name="sun" />Lighting · 场景效果
        </button>
        <button
          v-if="project.terrain && ('terrain · ' + project.terrain.name).toLowerCase().includes(query)"
          class="tree-special"
          :class="{ selected: ui.special === 'terrain' }"
          data-special="terrain"
          @click="inspectSpecial('terrain')"
        >
          <StudioIcon name="layers" />Terrain · {{ project.terrain.name }}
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
                layer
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
                :title="(n.visible ? '隐藏 ' : '显示 ') + n.name"
                :aria-label="(n.visible ? '隐藏 ' : '显示 ') + n.name"
                @click.stop="edit(() => (n.visible = !n.visible))"
              >
                <StudioIcon :name="n.visible ? 'eye' : 'eyeOff'" />
              </button></div></template></template
      ></template>
    </div>
  </section>
</template>
