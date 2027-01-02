<script setup lang="ts">
import { computed } from 'vue'
import { command } from './commands'
import { ui, project, selected, toolLabel, composition, telemetry } from './useEditorStore'
import { t } from '../i18n'
const port = location.port
const counts = computed(() => {
  let native = 0,
    primitive = 0,
    unbound = 0
  const memo = new Map<string, ReturnType<typeof composition>>()
  for (const n of project.value.nodes)
    if (n.visible) {
      const p = composition(n.assetId, memo)
      native += p.native
      primitive += p.primitive
      unbound += p.unbound
    }
  return t(
    '可见展开组件：' +
      native +
      ' 个完整原生模型，' +
      primitive +
      ' 个基元，' +
      unbound +
      ' 个待绑定模型。组件数不是游戏官方负载值。',
    `Visible expanded components: ${native} native models, ${primitive} primitives, ${unbound} unbound. Component count is not the official in-game load.`,
  )
})
</script>
<template>
  <footer class="statusbar">
    <div>
      <span id="tool-status">{{ toolLabel }}</span
      ><span id="object-stats" :title="counts">{{
        t(
          `${project.nodes.length} 个物件 | ${selected.size} 个已选`,
          `${project.nodes.length} objects | ${selected.size} selected`,
        )
      }}</span
      ><span id="render-stats">{{ ui.renderStats }}</span>
    </div>
    <div id="load-status" :title="ui.loadErrors">{{ ui.loadStatus }}</div>
    <button id="mcp-status" data-command="mcp-help" @click="command('mcp-help')">
      {{
        ui.offline
          ? t('MCP 等待服务', 'MCP Offline')
          : telemetry?.lastTool
            ? t('MCP 已同步 | ' + telemetry.lastTool, 'MCP Synced | ' + telemetry.lastTool)
            : t('MCP 就绪 | ' + port, 'MCP Ready | ' + port)
      }}
    </button>
    <div>
      <span id="camera-status">{{ ui.cameraStatus }}</span>
    </div>
  </footer>
</template>
