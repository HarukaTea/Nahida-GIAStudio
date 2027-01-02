<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { command } from './commands'
import { vMenu } from './menu'
import { closeScene, ui } from './useEditorStore'
import { t } from '../i18n'
</script>
<template>
  <div id="file-menu" class="studio-menu" v-menu popover role="menu" :aria-label="t('文件', 'File')">
    <button role="menuitem" data-command="new-project" @click="command('new-project')" data-icon="new">
      <StudioIcon name="new" />{{ t('新建场景标签', 'New Scene Tab') }}
    </button>
    <button
      role="menuitem"
      data-command="open-project"
      @click="command('open-project')"
      data-icon="folderOpen"
    >
      <StudioIcon name="folderOpen" />{{ t('打开工程 / GIA', 'Open Project / GIA') }}
    </button>
    <button role="menuitem" data-command="import-gia" @click="command('import-gia')" data-icon="import">
      <StudioIcon name="import" />{{ t('导入千星 GIA', 'Import Miliastra GIA') }}
    </button>
    <button role="menuitem" data-command="save-project" @click="command('save-project')" data-icon="save">
      <StudioIcon name="save" />{{ t('保存工程文件 (Ctrl+S)', 'Save Project File (Ctrl+S)') }}
    </button>
    <button role="menuitem" id="close-scene" @click="closeScene(ui.activeId)" data-icon="close">
      <StudioIcon name="close" />{{ t('关闭当前场景', 'Close Current Scene') }}
    </button>
    <hr />
    <button role="menuitem" data-command="export" @click="command('export')" data-icon="download">
      <StudioIcon name="download" />{{ t('导出千星 GIA', 'Export Miliastra GIA') }}
    </button>
    <button role="menuitem" data-command="export-glb" @click="command('export-glb')" data-icon="export">
      <StudioIcon name="export" />{{ t('导出场景 GLB', 'Export Scene GLB') }}
    </button>
    <hr />
    <button role="menuitem" data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
      <StudioIcon name="link" />{{ t('MCP 接入与自检', 'MCP Setup & Diagnostics') }}
    </button>
    <button role="menuitem" data-command="check-update" @click="command('check-update')" data-icon="download">
      <StudioIcon name="download" />{{ t('检查更新', 'Check for Updates') }}
    </button>
    <button role="menuitem" data-command="about" @click="command('about')" data-icon="info">
      <StudioIcon name="info" />{{ t('关于 NahidaGIAStudio', 'About NahidaGIAStudio') }}
    </button>
  </div>
</template>
