<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { api, messageOf } from '../api/client'
import { clients, copyText, kickstart } from '../mcp/mcpConfig'
import type { ConfigFormat, McpStatusPayload, McpSelftestReport } from '../types'
const props = defineProps<{
  guide?: boolean
  notify: (text: string, error?: boolean) => void
}>()
const status = shallowRef<McpStatusPayload>(),
  report = shallowRef<McpSelftestReport>()
const client = ref<keyof typeof clients>('codex'),
  format = ref<ConfigFormat>('codexCli'),
  testing = ref(false),
  loadError = ref(''),
  error = ref('')
const names = {
  codex: 'Codex CLI',
  claude: 'Claude Code',
  json: 'Cursor / Claude Desktop / Antigravity / Windsurf',
  vscode: 'VS Code Copilot',
}
const formats = {
  codexCli: { label: 'Codex CLI', file: 'codex-mcp.txt' },
  codexToml: { label: 'Codex - ~/.codex/config.toml', file: 'config.toml' },
  claudeCodeCli: { label: 'Claude Code CLI', file: 'claude-mcp.txt' },
  mcpServersJson: { label: 'Cursor / Claude / Antigravity / Windsurf - JSON', file: 'mcp-config.json' },
  vscodeMcpJson: { label: 'VS Code - .vscode/mcp.json', file: 'mcp.json' },
}
const snippet = computed(() => status.value?.config[format.value] || '')
const info = computed(() => status.value?.telemetry)
const checks = computed(() => report.value?.checks.filter((c) => props.guide || !c.ok))
const facts = computed(() => {
  const d = status.value
  if (!d) return {}
  const c = d.catalogStatus
  return {
    服务地址: d.url,
    工作区目录: d.dataDir,
    模型库: c.libraryAvailable ? c.ready + ' / ' + c.total + ' 已绑定' : '仅内置基元',
    已注册: d.tools.length + ' 工具 | ' + d.resources.length + ' 资源 | ' + d.prompts.length + ' 提示词',
  }
})
const tables = computed(() => {
  const s = status.value
  return [
    {
      id: 'tools',
      label: '工具',
      rows: s?.tools.map((t) => [t.name, t.description]),
    },
    { id: 'resources', label: '资源', rows: s?.resources.map((r) => [r.uri, r.name]) },
    { id: 'prompts', label: '提示词', rows: s?.prompts.map((p) => [p.name, p.description]) },
  ]
})
function choose(value: keyof typeof clients) {
  client.value = value
  format.value = clients[value][0][1]
}
let request = 0
async function refresh() {
  const token = ++request
  loadError.value = ''
  try {
    const data = await api<McpStatusPayload>('/api/mcp/status')
    if (token === request) status.value = data
  } catch (e) {
    if (token === request) {
      status.value = undefined
      loadError.value = messageOf(e)
      props.notify(loadError.value, true)
    }
  }
}
async function test() {
  if (testing.value) return
  testing.value = true
  error.value = ''
  report.value = undefined
  try {
    report.value = await api<McpSelftestReport>('/api/mcp/selftest', {})
    const r = report.value
    props.notify('MCP 自检' + (r.ok ? '通过' : '失败') + ' | ' + r.durationMs + ' ms', !r.ok)
    await refresh()
  } catch (e) {
    error.value = messageOf(e)
    props.notify(error.value, true)
  } finally {
    testing.value = false
  }
}
function visibility() {
  if (!document.hidden) void refresh()
}
onMounted(() => {
  if (props.guide) {
    void refresh()
    document.addEventListener('visibilitychange', visibility)
  }
})
onUnmounted(() => document.removeEventListener('visibilitychange', visibility))
defineExpose({ test, refresh })
</script>
<template>
  <dl v-if="guide" class="mcp-facts" data-mcp-facts>
    <template v-for="(v, k) in facts" :key="k"
      ><dt>{{ k }}</dt>
      <dd>{{ v }}</dd></template
    >
  </dl>
  <p v-if="guide" class="mcp-recent">
    最近 MCP 调用
    <strong data-mcp-recent>{{
      info?.callCount
        ? info.lastTool + ' | ' + info.callCount + ' 次 | ' + new Date(info.lastSeenAt!).toLocaleTimeString()
        : info
          ? '等待首次调用'
          : '读取中...'
    }}</strong>
  </p>
  <h3 v-if="guide">客户端配置</h3>
  <div v-if="guide" class="mcp-tabs" aria-label="选择客户端">
    <button
      v-for="(name, k) in names"
      :key="k"
      :data-mcp-client="k"
      :aria-pressed="client === k"
      @click="choose(k)"
    >
      {{ name }}
    </button>
  </div>
  <div class="mcp-actions">
    <select v-model="format" data-mcp-format aria-label="配置格式">
      <template v-if="guide">
        <option v-for="[label, k] in clients[client]" :key="k" :value="k">{{ label }}</option>
      </template>
      <template v-else>
        <option v-for="(item, k) in formats" :key="k" :value="k">{{ item.label }}</option>
      </template>
    </select>
    <button
      :id="guide ? 'guide-copy-config' : 'mcp-copy-config'"
      :class="{ primary: !guide }"
      data-copy-config
      :disabled="!snippet"
      @click="copyText(snippet, formats[format].file, notify)"
    >
      复制配置
    </button>
    <button :id="guide ? 'guide-mcp-test' : 'mcp-run-selftest'" data-mcp-test :disabled="testing" @click="test">
      {{ guide ? '运行 MCP 握手自检' : '运行连接自检' }}
    </button>
  </div>
  <pre class="mcp-snippet" data-mcp-snippet>{{ snippet || loadError || '正在读取配置...' }}</pre>
  <ul class="mcp-results" data-mcp-results aria-live="polite">
    <li v-if="testing && !report">正在检查连接...</li>
    <li v-else-if="error" class="error">{{ error }}</li>
    <li v-else-if="report && !guide" :class="{ error: !report.ok }">
      自检{{ report.ok ? '通过' : '失败' }} | {{ report.durationMs }} ms
    </li>
    <li v-for="c in checks" :key="c.name" :class="{ error: !c.ok }">
      <span v-if="c.ok" class="check-icon" role="img" aria-label="通过"></span>
      <template v-else>失败 </template>{{ c.name }} | {{ c.durationMs }} ms{{ c.error ? ' | ' + c.error : '' }}
    </li>
  </ul>
  <Teleport v-if="guide" defer to="#mcp-tools"
    ><template v-for="t in tables" :key="t.id"
      ><h3>{{ t.label }}</h3>
      <table class="mcp-table">
        <tbody v-bind="{ ['data-mcp-' + t.id]: '' }">
          <tr v-for="[name, description] in t.rows" :key="name">
            <th>{{ name }}</th>
            <td>{{ description }}</td>
          </tr>
        </tbody>
      </table></template
    ></Teleport
  >
  <div v-if="guide" class="mcp-actions">
    <button data-copy-prompt @click="copyText(kickstart, 'NahidaGIAStudio-开场指令.txt', notify)">
      复制 AI 开场指令
    </button>
  </div>
</template>
