<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { command } from './commands'
import { vMenu } from './menu'
import { closeScene, ui } from './useEditorStore'
</script>
<template>
  <div id="file-menu" class="studio-menu" v-menu popover role="menu" aria-label="文件">
    <button role="menuitem" data-command="new-project" @click="command('new-project')" data-icon="new">
      <StudioIcon name="new" />新建场景标签
    </button>
    <button
      role="menuitem"
      data-command="open-project"
      @click="command('open-project')"
      data-icon="folderOpen"
    >
      <StudioIcon name="folderOpen" />打开工程 / GIA…
    </button>
    <button role="menuitem" data-command="import-gia" @click="command('import-gia')" data-icon="import">
      <StudioIcon name="import" />导入千星 GIA…
    </button>
    <button role="menuitem" data-command="save-project" @click="command('save-project')" data-icon="save">
      <StudioIcon name="save" />保存工程文件 (Ctrl+S)
    </button>
    <button role="menuitem" id="close-scene" @click="closeScene(ui.activeId)" data-icon="close">
      <StudioIcon name="close" />关闭当前场景
    </button>
    <hr />
    <button role="menuitem" data-command="export" @click="command('export')" data-icon="download">
      <StudioIcon name="download" />导出千星 GIA…
    </button>
    <button role="menuitem" data-command="export-glb" @click="command('export-glb')" data-icon="export">
      <StudioIcon name="export" />导出场景 GLB…
    </button>
    <hr />
    <button role="menuitem" data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
      <StudioIcon name="link" />MCP 接入与自检…
    </button>
    <button role="menuitem" data-command="check-update" @click="command('check-update')" data-icon="download">
      <StudioIcon name="download" />检查更新…
    </button>
    <button role="menuitem" data-command="about" @click="command('about')" data-icon="info">
      <StudioIcon name="info" />关于 NahidaGIAStudio
    </button>
  </div>
</template>
