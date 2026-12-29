<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { watch, ref, onMounted, onUnmounted } from 'vue'
import { ui, project, saveText, tabs, telemetry, renameProject, registerNameCommit, notify } from './useEditorStore'
import { command } from './commands'
import { hasAvailableLibraryUpdate, hasAvailableUpdate, updateState } from './useUpdater'
const ribbons = { home: '主页', model: '模型', view: '视图', mcp: 'MCP 协作' }
const nameField = ref<HTMLInputElement>()
function commit() {
  if (nameField.value) {
    renameProject(nameField.value.value)
    nameField.value.value = project.value.name
  }
}
function endEdit() {
  commit()
  ui.projectNameEditing = false
}
onMounted(() => {
  nameField.value!.value = project.value.name
  registerNameCommit(commit, () => !!nameField.value && nameField.value.value !== project.value.name)
})
onUnmounted(() => registerNameCommit())
watch(
  [() => ui.activeId, () => project.value.name],
  () => {
    if (nameField.value) nameField.value.value = project.value.name
  },
  { flush: 'sync' },
)
function navigate(e: KeyboardEvent, key: string) {
  const keys = Object.keys(ribbons),
    i = keys.indexOf(key)
  const next = { ArrowRight: keys[(i + 1) % 4], ArrowLeft: keys[(i + 3) % 4], Home: keys[0], End: keys[3] }[
    e.key
  ]
  if (next) {
    e.preventDefault()
    ui.ribbon = next
    document.getElementById('tab-' + next)?.focus()
  }
}
async function goHome(e: MouseEvent) {
  e.preventDefault()
  commit()
  try {
    if ((await window.flushStudioForClose?.()) === false)
      return notify('工程尚未保存，请处理保存错误或冲突后再返回首页', true)
  } catch {
    return notify('工程保存失败，请稍后重试', true)
  }
  window.location.assign('/')
}
</script>
<template>
  <header class="topbar">
    <a class="home-back-link" href="/" title="返回功能选择首页" @click="goHome">
      <StudioIcon name="home" /><span>首页</span>
    </a>
    <button class="file-button" popovertarget="file-menu" aria-haspopup="menu">
      文件<span data-icon="chevronDown"><StudioIcon name="chevronDown" /></span>
    </button>
    <div class="quick-access">
      <button
        id="save-project"
        @click="command('save-project')"
        aria-label="保存工程"
        data-icon="save"
        title="保存工程 Ctrl+S"
      >
        <StudioIcon name="save" /></button
      ><button
        id="undo"
        :disabled="!tabs.get(ui.activeId)?.history.length"
        @click="command('undo')"
        aria-label="撤销"
        data-icon="undo"
        title="撤销 Ctrl+Z"
      >
        <StudioIcon name="undo" /></button
      ><button
        id="redo"
        :disabled="!tabs.get(ui.activeId)?.future.length"
        @click="command('redo')"
        aria-label="重做"
        data-icon="redo"
        title="重做 Ctrl+Shift+Z"
      >
        <StudioIcon name="redo" />
      </button>
    </div>
    <div role="tablist" aria-label="功能区" class="ribbon-tabs">
      <button
        v-for="(label, key) in ribbons"
        :key="key"
        role="tab"
        :id="'tab-' + key"
        :data-tab="key"
        :aria-controls="'ribbon-' + key"
        :aria-selected="ui.ribbon === key"
        :tabindex="ui.ribbon === key ? 0 : -1"
        @click="ui.ribbon = key"
        @keydown="navigate($event, key)"
      >
        {{ label }}
      </button>
    </div>
    <div class="project-title">
      <i id="save-dot" class="dot" :class="{ dirty: tabs.get(ui.activeId)?.dirty }"></i
      ><input
        id="project-name"
        aria-label="工程名称"
        maxlength="120"
        ref="nameField"
        @focus="ui.projectNameEditing = true"
        @change="commit"
        @blur="endEdit"
      /><span id="save-state">{{ saveText }}</span>
    </div>
    <nav>
      <button
        v-if="hasAvailableUpdate || hasAvailableLibraryUpdate"
        id="update-available"
        @click="command('check-update')"
        data-icon="download"
        title="查看软件或素材库更新"
      >
        <StudioIcon name="download" />{{
          hasAvailableUpdate ? `新版本 ${updateState?.release?.version}` : '素材库热更新'
        }}
      </button>
      <button id="mcp-help" @click="command('mcp-help')" data-icon="link">
        <StudioIcon name="link" />MCP 接入
        <span id="mcp-pill">{{
          ui.offline ? '连接中' : telemetry?.callCount ? telemetry.callCount + ' 次' : 'MCP 就绪'
        }}</span>
      </button>
      <button
        id="export"
        :disabled="ui.exportingGia"
        @click="command('export')"
        class="primary"
        data-icon="download"
      >
        <StudioIcon name="download" />导出 GIA
      </button>
    </nav>
  </header>
</template>
