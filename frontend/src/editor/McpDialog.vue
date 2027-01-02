<script setup lang="ts">
import { ref, watch } from 'vue'
import McpHub from '../components/McpHub.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { engine, notify, select, showInspector, ui } from './useEditorStore'
import { useDialog } from './useDialog'
import { t } from '../i18n'
const hub = ref<InstanceType<typeof McpHub>>()
const { dialog, closed } = useDialog('mcp', () => void hub.value?.refresh())
watch(
  () => ui.mcpTest,
  () => void hub.value?.test(),
)
function locateNodes(ids: string[]) {
  select(ids)
  showInspector()
  dialog.value?.close()
  engine.value?.fitSelection()
}
</script>
<template>
  <dialog
    :ref="(el) => (dialog = el as HTMLDialogElement)"
    id="mcp-dialog"
    class="modal mcp-hub"
    aria-labelledby="mcp-title"
    @close="closed"
  >
    <form method="dialog">
      <button class="close" :aria-label="t('关闭', 'Close')" data-icon="close"><StudioIcon name="close" /></button>
    </form>
    <h2 id="mcp-title">{{ t('MCP 接入与自检', 'MCP Setup & Diagnostics') }}</h2>
    <McpHub ref="hub" :notify="notify" :on-locate-nodes="locateNodes" />
  </dialog>
</template>
