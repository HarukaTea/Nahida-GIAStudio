import { t } from '../i18n'

export const clients = {
  codex: [
    ['Codex CLI', 'codexCli'],
    ['~/.codex/config.toml', 'codexToml'],
  ],
  claude: [
    ['Claude Code CLI', 'claudeCodeCli'],
    ['.mcp.json', 'mcpServersJson'],
  ],
  json: [
    [t('Streamable HTTP (推荐，不依赖路径)', 'Streamable HTTP (Recommended, no path setup)'), 'mcpServersHttpJson'],
    ['stdio mcpServers JSON', 'mcpServersJson'],
  ],
  vscode: [
    [t('Streamable HTTP .vscode/mcp.json (推荐)', 'Streamable HTTP .vscode/mcp.json (Recommended)'), 'vscodeHttpJson'],
    ['stdio .vscode/mcp.json', 'vscodeMcpJson'],
  ],
} as const
export const kickstart = t(
  '先调用 editor_status 和 level_design_guide，沿用我的需求，每轮补齐两三个关键问题。给出带尺寸，分区和动线的二维平面，待我确认后搭建。用 catalog_search 和 catalog_inspect 核实完整原生模型与尺寸，scene_get 读取 revision，再分区用 scene_patch 增量提交。发生 409 时重读并合并。用 scene_validate 检查重叠，剪切和未绑定物件，确认可导出后再调用 scene_export。',
  'Start by calling editor_status and level_design_guide. Reuse what I have already provided and ask only 2-3 key follow-up questions per turn. Present a 2D floor plan with dimensions, zones, and flow lines for confirmation before building. Verify native models and dimensions via catalog_search and catalog_inspect, read the current revision with scene_get, and apply incremental zone updates via scene_patch. On 409 conflicts, re-read and merge. Run scene_validate to check overlaps, shear, and unbound objects before calling scene_export.',
)

export async function copyText(
  text: string,
  filename: string,
  notify: (text: string, error?: boolean) => void,
) {
  try {
    await navigator.clipboard.writeText(text)
    notify(t('已复制到剪贴板', 'Copied to clipboard'))
  } catch {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
    a.download = filename
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 2000)
    notify(t('剪贴板不可用，已下载 ' + filename, 'Clipboard unavailable; downloaded ' + filename))
  }
}
