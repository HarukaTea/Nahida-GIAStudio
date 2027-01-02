<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { watch, ref, onMounted, onUnmounted } from 'vue'
import { ui, project, saveText, tabs, telemetry, renameProject, registerNameCommit, notify } from './useEditorStore'
import { command } from './commands'
import { hasAvailableLibraryUpdate, hasAvailableUpdate, updateState } from './useUpdater'
import { t } from '../i18n'
const ribbons = {
  home: t('主页', 'Home'),
  model: t('模型', 'Model'),
  view: t('视图', 'View'),
  mcp: t('MCP 协作', 'MCP'),
}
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
      return notify(
        t('工程尚未保存，请处理保存错误或冲突后再返回首页', 'Project has unsaved changes. Resolve save errors or conflicts before returning home.'),
        true,
      )
  } catch {
    return notify(t('工程保存失败，请稍后重试', 'Failed to save project. Please try again.'), true)
  }
  window.location.assign('/')
}
</script>
<template>
  <header class="topbar">
    <a class="home-back-link" href="/" :title="t('返回功能选择首页', 'Back to Home')" @click="goHome">
      <StudioIcon name="home" /><span>{{ t('首页', 'Home') }}</span>
    </a>
    <button class="file-button" popovertarget="file-menu" aria-haspopup="menu">
      {{ t('文件', 'File') }}<span data-icon="chevronDown"><StudioIcon name="chevronDown" /></span>
    </button>
    <div class="quick-access">
      <button
        id="save-project"
        @click="command('save-project')"
        :aria-label="t('保存工程', 'Save project')"
        data-icon="save"
        :title="t('保存工程 Ctrl+S', 'Save Project Ctrl+S')"
      >
        <StudioIcon name="save" /></button
      ><button
        id="undo"
        :disabled="!tabs.get(ui.activeId)?.history.length"
        @click="command('undo')"
        :aria-label="t('撤销', 'Undo')"
        data-icon="undo"
        :title="t('撤销 Ctrl+Z', 'Undo Ctrl+Z')"
      >
        <StudioIcon name="undo" /></button
      ><button
        id="redo"
        :disabled="!tabs.get(ui.activeId)?.future.length"
        @click="command('redo')"
        :aria-label="t('重做', 'Redo')"
        data-icon="redo"
        :title="t('重做 Ctrl+Shift+Z', 'Redo Ctrl+Shift+Z')"
      >
        <StudioIcon name="redo" />
      </button>
    </div>
    <div role="tablist" :aria-label="t('功能区', 'Ribbon')" class="ribbon-tabs">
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
        :aria-label="t('工程名称', 'Project Name')"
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
        :title="t('查看软件或素材库更新', 'View app or library updates')"
      >
        <StudioIcon name="download" />{{
          hasAvailableUpdate
            ? t(`新版本 ${updateState?.release?.version}`, `Update ${updateState?.release?.version}`)
            : t('素材库热更新', 'Library Update')
        }}
      </button>
      <button id="mcp-help" @click="command('mcp-help')" data-icon="link">
        <StudioIcon name="link" />{{ t('MCP 接入', 'MCP') }}
        <span id="mcp-pill">{{
          ui.offline
            ? t('连接中', 'Connecting')
            : telemetry?.callCount
              ? t(telemetry.callCount + ' 次', telemetry.callCount + ' calls')
              : t('MCP 就绪', 'Ready')
        }}</span>
      </button>
      <button
        id="export"
        :disabled="ui.exportingGia"
        @click="command('export')"
        class="primary"
        data-icon="download"
      >
        <StudioIcon name="download" />{{ t('导出 GIA', 'Export GIA') }}
      </button>
    </nav>
  </header>
</template>
