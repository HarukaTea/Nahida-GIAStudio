# 贡献指南 / Contributing to NahidaGIAStudio

感谢你对 **NahidaGIAStudio** 的关注！无论是反馈 Bug、提出功能建议、完善文档，还是提交代码改进，都非常欢迎。为了节省双方时间并保持项目长期可维护，请在提交 Issue 或 Pull Request 前阅读以下说明。

## 贡献方式

- **反馈问题 / 功能建议**：请优先使用仓库内置的 Issue 模板，尽量提供软件版本、系统环境和清晰复现步骤。
- **小改动可直接提 PR**：错别字修正、文档补充、明确的小 Bug 修复可以直接发起 Pull Request。
- **大改动请先开 Issue 讨论**：新增核心功能、修改 GIA 编码/导出格式、调整 MCP 工具协议或较大范围重构，请先提 Issue 对齐方案再动手，避免返工或无法合并。

## 项目红线（请务必遵守）

1. **严禁提交游戏素材与大型二进制文件**
   请勿将游戏提取模型（`.glb`）、贴图、素材包、缓存目录或非模板 `.gia` 文件提交到仓库中。
2. **不要随意改动 `vendor/` 目录**
   `vendor/` 存放原样保留的第三方上游代码与模板，除非经过事先讨论，请勿直接修改。
3. **遵守 GPL-3.0 开源协议**
   本项目采用 **GPL-3.0** 协议开源。向本仓库提交 Pull Request 即表示你同意将贡献代码以 GPL-3.0 协议发布；请勿引入闭源、版权不明或与 GPL-3.0 不兼容的第三方代码。
4. **禁止静默遥测与多余外联**
   本项目定位为透明的本地桌面工具，不接受未经说明的统计上报、遥测采集或与核心功能无关的网络请求。
5. **AI 辅助 PR 规范**
   欢迎借助 AI 辅助编写代码，但提交者必须**亲自理解全部改动并在本机实测通过**，在 PR 描述中如实说明验证方式。未经验证的“盲提” PR 将直接关闭。

## 本地开发与验证

### 环境要求

- **Windows 10 / 11（64 位）**
- **Node.js 22.12+** 与 **pnpm**
- **Python 3.10+**
- **.NET SDK 11.0.100+**（仅修改 `desktop/` 桌面外壳或需要本地打包时必须）

### 常用检查命令

```powershell
# 1. 安装前端依赖（跳过 Playwright 浏览器下载）
$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"
pnpm.cmd --dir frontend install --frozen-lockfile

# 2. 前端类型检查与构建验证（修改 frontend/ 后必跑）
pnpm.cmd --dir frontend run typecheck
pnpm.cmd --dir frontend run build

# 3. 后端 Python 语法检查（修改 backend/ 后必跑）
python -m compileall -q backend

# 4. 桌面端构建验证（修改 desktop/ 后必跑）
.\build.ps1 -NoPythonRuntime
```

## Pull Request 规范

- **单一职责**：一个 PR 只解决一个明确的问题或实现一个独立功能，避免夹带无关格式化或大面积重排。
- **不提交构建产物**：请勿强制提交 `.gitignore` 忽略的 `web/` 构建产物、`dist/`、`library/` 或本地配置文件。
- **效果可视化**：涉及界面交互、三渲二渲染、光照或视口效果的改动，请在 PR 描述中附上修改前后的截图或录屏。
- **分支与合并**：请从 `main` 分支拉取新分支开发（例如 `fix/gia-export-scale`、`feat/mcp-camera-preset`）。仓库默认使用 **Squash and merge** 方式合并 PR，以便保持提交历史整洁。

> 为保证软件定位清晰和长期可维护性，维护者可能会在说明原因后暂缓或关闭不符合当前路线图的 PR，感谢理解。
