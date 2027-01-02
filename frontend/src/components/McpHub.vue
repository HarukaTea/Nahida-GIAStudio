<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { api, messageOf } from '../api/client'
import { clients, copyText, kickstart } from '../mcp/mcpConfig'
import { t } from '../i18n'
import type { ConfigFormat, McpStatusPayload, McpSelftestReport } from '../types'
const props = defineProps<{
  guide?: boolean
  notify: (text: string, error?: boolean) => void
  onLocateNodes?: (ids: string[]) => void
}>()
const status = shallowRef<McpStatusPayload>(),
  report = shallowRef<McpSelftestReport>()
const client = ref<keyof typeof clients>('codex'),
  format = ref<ConfigFormat>('mcpServersHttpJson'),
  testing = ref(false),
  loadError = ref(''),
  error = ref('')
const names = {
  codex: 'Codex CLI',
  claude: 'Claude Code',
  json: 'Cursor / Claude Desktop / Antigravity / Windsurf',
  vscode: 'VS Code Copilot',
}
const formats: Record<ConfigFormat, { label: string; file: string }> = {
  mcpServersHttpJson: {
    label: t('Streamable HTTP (推荐，免路径配置) - JSON', 'Streamable HTTP (Recommended, no path) - JSON'),
    file: 'mcp-http-config.json',
  },
  vscodeHttpJson: { label: 'VS Code Streamable HTTP - .vscode/mcp.json', file: 'mcp.json' },
  codexCli: { label: 'Codex CLI (stdio)', file: 'codex-mcp.txt' },
  codexToml: { label: 'Codex - ~/.codex/config.toml (stdio)', file: 'config.toml' },
  claudeCodeCli: { label: 'Claude Code CLI (stdio)', file: 'claude-mcp.txt' },
  mcpServersJson: { label: 'Cursor / Claude / Antigravity / Windsurf - JSON (stdio)', file: 'mcp-config.json' },
  vscodeMcpJson: { label: 'VS Code - .vscode/mcp.json (stdio)', file: 'mcp.json' },
}
const snippet = computed(() => {
  const s = status.value
  if (!s) return ''
  if (format.value === 'mcpServersHttpJson') return s.httpConfig?.mcpServersHttpJson || ''
  if (format.value === 'vscodeHttpJson') return s.httpConfig?.vscodeHttpJson || ''
  return s.config[format.value] || ''
})
const info = computed(() => status.value?.telemetry)
const recentEvents = computed(() => [...(info.value?.events || [])].reverse().slice(0, 15))
const checks = computed(() => report.value?.checks.filter((c) => props.guide || !c.ok))
const facts = computed(() => {
  const d = status.value
  if (!d) return {}
  const c = d.catalogStatus
  return {
    [t('服务地址', 'Server URL')]: d.url,
    [t('HTTP端点', 'HTTP Endpoint')]: d.httpEndpoint || d.url + '/mcp',
    [t('工作区目录', 'Workspace')]: d.dataDir,
    [t('模型库', 'Model Library')]: c.libraryAvailable
      ? t(c.ready + ' / ' + c.total + ' 已绑定', c.ready + ' / ' + c.total + ' bound')
      : t('仅内置基元', 'Built-in primitives only'),
    [t('已注册', 'Registered')]: t(
      d.tools.length + ' 工具 | ' + d.resources.length + ' 资源 | ' + d.prompts.length + ' 提示词',
      d.tools.length + ' tools | ' + d.resources.length + ' resources | ' + d.prompts.length + ' prompts',
    ),
  }
})
const tables = computed(() => {
  const s = status.value
  return [
    {
      id: 'tools',
      label: t('工具', 'Tools'),
      rows: s?.tools.map((tool) => [tool.name, tool.description]),
    },
    { id: 'resources', label: t('资源', 'Resources'), rows: s?.resources.map((r) => [r.uri, r.name]) },
    { id: 'prompts', label: t('提示词', 'Prompts'), rows: s?.prompts.map((p) => [p.name, p.description]) },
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
    props.notify(
      t('MCP 自检' + (r.ok ? '通过' : '失败') + ' | ' + r.durationMs + ' ms', 'MCP self-test ' + (r.ok ? 'passed' : 'failed') + ' | ' + r.durationMs + ' ms'),
      !r.ok,
    )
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
    {{ t('最近 MCP 调用', 'Recent MCP Call') }}
    <strong data-mcp-recent>{{
      info?.callCount
        ? info.lastTool + ' | ' + t(info.callCount + ' 次', info.callCount + ' calls') + ' | ' + new Date(info.lastSeenAt!).toLocaleTimeString()
        : info
          ? t('等待首次调用', 'Waiting for first call')
          : t('读取中...', 'Loading...')
    }}</strong>
  </p>
  <h3 v-if="guide">{{ t('客户端配置', 'Client Configuration') }}</h3>
  <div v-if="guide" class="mcp-tabs" :aria-label="t('选择客户端', 'Select client')">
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
    <select v-model="format" data-mcp-format :aria-label="t('配置格式', 'Config format')">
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
      {{ t('复制配置', 'Copy Config') }}
    </button>
    <button :id="guide ? 'guide-mcp-test' : 'mcp-run-selftest'" data-mcp-test :disabled="testing" @click="test">
      {{ guide ? t('运行 MCP 握手自检', 'Run MCP Handshake Test') : t('运行连接自检', 'Run Connection Test') }}
    </button>
  </div>
  <pre class="mcp-snippet" data-mcp-snippet>{{ snippet || loadError || t('正在读取配置...', 'Loading configuration...') }}</pre>
  <ul class="mcp-results" data-mcp-results aria-live="polite">
    <li v-if="testing && !report">{{ t('正在检查连接...', 'Checking connection...') }}</li>
    <li v-else-if="error" class="error">{{ error }}</li>
    <li v-else-if="report && !guide" :class="{ error: !report.ok }">
      {{ t('自检' + (report.ok ? '通过' : '失败'), 'Self-test ' + (report.ok ? 'passed' : 'failed')) }} | {{ report.durationMs }} ms
    </li>
    <li v-for="c in checks" :key="c.name" :class="{ error: !c.ok }">
      <span v-if="c.ok" class="check-icon" role="img" :aria-label="t('通过', 'Passed')"></span>
      <template v-else>{{ t('失败 ', 'Failed ') }}</template>{{ c.name }} | {{ c.durationMs }} ms{{ c.error ? ' | ' + c.error : '' }}
    </li>
  </ul>
  <div v-if="recentEvents.length" class="mcp-activity">
    <h4>{{ t(`最近 MCP 活动记录 (${info?.callCount || recentEvents.length})`, `Recent MCP Activity (${info?.callCount || recentEvents.length})`) }}</h4>
    <ul>
      <li v-for="ev in recentEvents" :key="ev.seq" :class="{ error: ev.ok === false }">
        <span class="ev-time">{{ new Date(ev.time).toLocaleTimeString() }}</span>
        <strong class="ev-tool">{{ ev.tool }}</strong>
        <span class="ev-summary">{{ ev.summary }}</span>
        <button
          v-if="onLocateNodes && ev.nodeIds?.length"
          type="button"
          class="ev-locate"
          @click="onLocateNodes(ev.nodeIds)"
        >
          {{ t(`定位物件 (${ev.nodeIds.length})`, `Locate (${ev.nodeIds.length})`) }}
        </button>
      </li>
    </ul>
  </div>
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
    <button data-copy-prompt @click="copyText(kickstart, t('NahidaGIAStudio-开场指令.txt', 'NahidaGIAStudio-kickstart-prompt.txt'), notify)">
      {{ t('复制 AI 开场指令', 'Copy AI Kickstart Prompt') }}
    </button>
  </div>
</template>

<style scoped>
.mcp-activity {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--studio-line);
}
.mcp-activity h4 {
  margin: 0 0 6px;
  font-size: 12px;
  color: var(--studio-secondary);
}
.mcp-activity ul {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 180px;
  overflow: auto;
  display: grid;
  gap: 4px;
  font-size: 12px;
}
.mcp-activity li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 6px;
  border-radius: 4px;
  background: var(--studio-bg);
}
.mcp-activity li.error {
  color: var(--studio-error);
}
.ev-time {
  color: var(--studio-muted);
  font-variant-numeric: tabular-nums;
  flex: none;
}
.ev-tool {
  flex: none;
}
.ev-summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--studio-secondary);
}
.ev-locate {
  flex: none;
  padding: 2px 6px;
  font-size: 11px;
}
</style>
