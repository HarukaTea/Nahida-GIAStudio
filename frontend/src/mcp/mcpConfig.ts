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
    ['Streamable HTTP (推荐，不依赖路径)', 'mcpServersHttpJson'],
    ['stdio mcpServers JSON', 'mcpServersJson'],
  ],
  vscode: [
    ['Streamable HTTP .vscode/mcp.json (推荐)', 'vscodeHttpJson'],
    ['stdio .vscode/mcp.json', 'vscodeMcpJson'],
  ],
} as const
export const kickstart =
  '先调用 editor_status 和 level_design_guide，沿用我的需求，每轮补齐两三个关键问题。给出带尺寸，分区和动线的二维平面，待我确认后搭建。用 catalog_search 和 catalog_inspect 核实完整原生模型与尺寸，scene_get 读取 revision，再分区用 scene_patch 增量提交。发生 409 时重读并合并。用 scene_validate 检查重叠，剪切和未绑定物件，确认可导出后再调用 scene_export。'

export async function copyText(
  text: string,
  filename: string,
  notify: (text: string, error?: boolean) => void,
) {
  try {
    await navigator.clipboard.writeText(text)
    notify('已复制到剪贴板')
  } catch {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
    a.download = filename
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 2000)
    notify('剪贴板不可用，已下载 ' + filename)
  }
}
