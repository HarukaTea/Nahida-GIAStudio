<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import TopBar from './TopBar.vue'
import FileMenu from './FileMenu.vue'
import PartMenu from './PartMenu.vue'
import RibbonBar from './RibbonBar.vue'
import ToolboxPanel from './ToolboxPanel.vue'
import ViewportPanel from './ViewportPanel.vue'
import ExplorerPanel from './ExplorerPanel.vue'
import PropertiesPanel from './PropertiesPanel.vue'
import StatusBar from './StatusBar.vue'
import ToastStack from './ToastStack.vue'
import PaneSplitter from './PaneSplitter.vue'
import HelpDialog from './HelpDialog.vue'
import McpDialog from './McpDialog.vue'
import ExportDialog from './ExportDialog.vue'
import UpdateDialog from './UpdateDialog.vue'
import { initAutoUpdateCheck } from './useUpdater'
import {
  openFiles,
  paneSizes,
  docks,
  ui,
  engine,
  scenes,
  activateScene,
  cycleScene,
  setShading,
  shadingOptions,
  shadingNames,
  select,
  setTool,
  toggleDock,
} from './useEditorStore'
import type { ShadingMode, ToolMode } from '../types'
import { command } from './commands'
import { t } from '../i18n'
function files(e: Event) {
  const input = e.target as HTMLInputElement
  if (input.files) openFiles(input.files)
  input.value = ''
}
function drag(e: DragEvent) {
  if (e.dataTransfer?.types.includes('Files')) {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'copy'
  }
}
function drop(e: DragEvent) {
  if (e.dataTransfer?.files.length) {
    e.preventDefault()
    openFiles(e.dataTransfer.files)
  }
}
function key(e: KeyboardEvent) {
  const view = engine.value
  if (!view) return
  if (ui.moving) {
    e.preventDefault()
    if (e.key === 'Escape' || e.key === 'Enter') view.finishViewMove(e.key === 'Enter')
    return
  }
  if (view.busy()) {
    if (e.key === 'Escape') view.cancelDrag()
    return
  }
  if (
    ui.loading ||
    ui.dialog ||
    e.isComposing ||
    document.querySelector('.studio-menu:popover-open') ||
    (e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable]'))
  )
    return
  const mod = e.ctrlKey || e.metaKey,
    k = e.key.toLowerCase()
  if (e.altKey && /^[1-9]$/.test(k)) {
    const t = scenes.value[Number(k) - 1]
    if (t) void activateScene(t.id)
  } else if (!mod && (['[', ']'].includes(k) || (e.altKey && ['arrowleft', 'arrowright'].includes(k))))
    void cycleScene(k === '[' || k === 'arrowleft' ? -1 : 1)
  else if (!mod && !e.altKey && k === 'z') {
    const s = shadingOptions.value,
      keys = Object.keys(shadingNames) as ShadingMode[]
    if (!e.repeat)
      setShading(
        e.shiftKey
          ? s.mode === 'wireframe'
            ? s.previous
            : 'wireframe'
          : keys[(keys.indexOf(s.mode) + 1) % keys.length],
      )
  } else if (!mod && !e.altKey && k === 'g') {
    if (!e.repeat) view.startViewMove()
  } else if (mod && k === 'z') command(e.shiftKey ? 'redo' : 'undo')
  else if (mod && k === 'y') command('redo')
  else if (mod && k === 's') command('save-project')
  else if (mod && k === 'd') command('duplicate')
  else if (['Delete', 'Backspace'].includes(e.key)) command('delete')
  else if (k === 'f') command('focus')
  else if (!mod && ['v', 'w', 'e', 'r'].includes(k))
    setTool(({ v: 'select', w: 'translate', e: 'rotate', r: 'scale' } as Record<string, ToolMode>)[k])
  else if (k === '/') {
    toggleDock('toolbox', true)
    document.getElementById('asset-search')?.focus()
  } else if (e.key === 'Escape') select([])
  else return
  e.preventDefault()
}
onMounted(() => {
  window.addEventListener('keydown', key)
  window.addEventListener('dragover', drag)
  window.addEventListener('drop', drop)
  void initAutoUpdateCheck()
})
onUnmounted(() => {
  window.removeEventListener('keydown', key)
  window.removeEventListener('dragover', drag)
  window.removeEventListener('drop', drop)
})
</script>
<template>
  <TopBar /><FileMenu /><PartMenu /><RibbonBar />
  <main class="workspace" :style="paneSizes">
    <div class="center-column">
      <ViewportPanel />
      <PaneSplitter pane="toolbox" :label="t('调整工具箱高度', 'Resize toolbox height')" />
      <ToolboxPanel />
    </div>
    <PaneSplitter pane="scene" :label="t('调整资源与属性宽度', 'Resize explorer and properties width')" />
    <aside
      id="scene-panel"
      :hidden="!docks.explorer && !docks.properties"
      tabindex="-1"
      :aria-label="t('资源与属性', 'Explorer and Properties')"
    >
      <ExplorerPanel /><PaneSplitter pane="explorer" :label="t('调整资源管理器高度', 'Resize explorer height')" /><PropertiesPanel />
    </aside>
  </main>
  <StatusBar /><ToastStack /><input
    type="file"
    id="project-file"
    accept=".gia,.json,.nahidagia,.maplemw,.zip"
    multiple
    hidden
    @change="files"
  /><input
    type="file"
    id="gia-file"
    accept=".gia,.zip"
    multiple
    hidden
    @change="files"
  /><McpDialog /><ExportDialog /><HelpDialog /><UpdateDialog />
</template>
