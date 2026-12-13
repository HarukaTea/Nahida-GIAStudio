<script setup lang="ts">
import { ref, watch } from 'vue'
import McpHub from '../components/McpHub.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { notify, telemetry, ui } from './useEditorStore'
import { useDialog } from './useDialog'
import { guide } from './commands'
const hub = ref<InstanceType<typeof McpHub>>()
const { dialog, closed } = useDialog('mcp', () => void hub.value?.refresh())
watch(
  () => ui.mcpTest,
  () => void hub.value?.test(),
)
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
      <button class="close" aria-label="关闭" data-icon="close"><StudioIcon name="close" /></button>
    </form>
    <h2 id="mcp-title">MCP 接入与自检</h2>
    <McpHub ref="hub" :notify="notify" :telemetry="telemetry"
      ><button data-guide="mcp" @click="guide('mcp')">打开完整 MCP 接入教程 ↗</button></McpHub
    >
  </dialog>
</template>
