<h1 align="center">NahidaGIAStudio</h1>

<p align="center">
  <a href="https://github.com/HarukaTea/Nahida-GIAStudio/releases"><img src="https://img.shields.io/github/v/release/HarukaTea/Nahida-GIAStudio?include_prereleases&label=Release&color=f0b949" alt="Latest Release"></a>
  <a href="https://github.com/HarukaTea/Nahida-GIAStudio/releases"><img src="https://img.shields.io/github/downloads/HarukaTea/Nahida-GIAStudio/total?label=Downloads&color=4c9aff" alt="Total Downloads"></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078d4" alt="Windows 10/11">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/HarukaTea/Nahida-GIAStudio?color=8b5cf6" alt="GPL-3.0 License"></a>
</p>

<p align="center">
  <img src="assets/nahida-chips.gif" width="200" height="200" alt="纳西妲吃薯片">
</p>

面向原神千星奇域的本地 **3D / 三维场景编辑器**。提供**三渲二风格化实时渲染**与昼夜光照预览，支持一键导入导出可直接载入千星编辑器的 **GIA** 文件，内置 **MCP Server** 接入外部 AI 实时协同搭建，也可导出带材质与贴图的 **GLB** 文件用于 Blender 等外部三维软件渲染与精修。

*Local 3D scene editor for Genshin Impact Miliastra Wonderland — cel-shaded viewport rendering, `.gia` import/export, `.glb` export for Blender, and built-in MCP Server for AI-assisted level building.*

> 本项目基于 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 深度改造而来，延续原项目的 **GPL-3.0** 开源协议。

<p align="center">
  <img src="assets/snowy-liyue-courtyard.jpg" alt="NahidaGIAStudio 3D 场景编辑器中的冬日雪景璃月院落场景，展示三渲二风格化渲染、轮廓线、泛光与晴朗昼景光照">
</p>

## 核心特性

- **所见即所得的三维搭建**：支持多标签场景工作区，平移/旋转/缩放操作轴，网格与角度吸附，多选打组与拆分，撤销重做以及本机自动保存。
- **高效模型工具箱**：内置虚拟滚动浏览全部 3,412 个模型，支持官方缩略图预览，按用途/官方分类/地区风格筛选，按名称/用途/尺寸检索，收藏夹，最近使用记录与右侧详情预览栏。
- **装饰物与外观定制**：支持为实体挂接或拆出子装饰物，支持自定义颜色，不透明度，覆盖/正片叠底混合模式，节点图颜色码一键复制，冰/石化填充材质，金属度与平滑度质感，碰撞/攀爬与模型可见性（可用于空气墙）。
- **三渲二与多模式视口着色**：提供线框，实体，材质预览，渲染以及三渲二风格化着色（含风格化天空，泛光与光束，轮廓线与植被风动），搭配工作室默认，晴朗昼景，夕照暖阳，静谧夜色四套光照预设。
- **原生静态 GIA 导出与导入**：支持导入现有 `.gia` 文件继续编辑，导出时默认将每个物件写入为独立静态单位，不额外挂接动态父实体，并提供可选的拼模防闪烁优化。
- **带贴图 GLB 导出**：将当前场景中所有可见模型，材质与地形一键打包为 `.glb`，可直接导入 Blender 进行二次渲染。
- **MCP 外部 AI 协作**：内置 18 个工具，6 项资源和 3 个提示词，支持免路径配置的本机 Streamable HTTP 与标准 stdio 接入，可连接 Codex，Claude Code，Cursor，Antigravity，Windsurf，VS Code Copilot 等客户端。AI 与你在同一工程上实时同步（保留本地 Ctrl+Z 撤销栈），并支持 AI 看图选品，自动贴地，批量阵列，快照回退以及一键取景截图。
- **应用内自动更新**：内置版本检查器，支持订阅预览版，忽略指定版本，下载并校验更新包后自动重启完成覆盖安装，且保留本机素材库与工程数据。

> **资产原则**：软件优先使用游戏内已有的完整原生模型，绝不偷偷用白模替代缺失资源，未绑定模板编号的可见物件在导出前会明确拦截并提示处理。

## 快速开始

### 运行环境要求

- **Windows 10 / 11（64 位）**
- **.NET 11 Desktop Runtime (x64)**
- **Microsoft Edge WebView2 Runtime**（Windows 11 通常已自带）

> 桌面发行包 `net11.0-windows.zip` 已默认内嵌便携版 Python 3.14.10 运行时，普通用户无需额外安装系统 Python。若使用不含运行时的源码运行方式，则需要本机安装 **Python 3.10+**。

### 安装与首次启动

1. 从发行页下载 `net11.0-windows.zip`，**完整解压**到本地目录（不要删除或移动其中的 `bin/` 和 `runtime/` 目录）。
2. 双击根目录下的 `NahidaGIAStudio.exe` 启动编辑器。
3. 首次进入时会自动检测素材库：
   - 如果本机已存在新版素材库，直接进入编辑器。
   - 如果尚未安装素材库，点击 **下载并安装**，程序将自动下载并校验模型资源包与官方缩略图包（合计约 719.5 MB，其中主模型包约 704.9 MB，缩略图包约 14.7 MB），解压后自动进入主界面。
   - 也可以点击 **暂时跳过**，先使用内置基础几何体体验，下次启动时再补装素材库。
   - 如果检测到旧版素材库，会自动清理旧文件并升级到 `nahidagia-library/2` 规范（工程文件与自定义模板绑定不受影响）。

## 导出成果

### 导出千星 GIA

点击顶栏 **导出 GIA**，确认可见物件与静态单位数量后，点击 **保存 GIA** 即可保存 `.gia` 文件。每次导出同时会在工作区 `exports/` 目录下生成包含 `.gia`，工程备份 `.nahidagia.json`，组件清单与检查报告的完整 ZIP 归档。

#### 拼模防闪烁

使用基础几何体精细拼模时，两个不同颜色的方块，棱柱或棱锥贴合在同一平面上容易在游戏内产生共面闪烁（Z-Fighting）。在导出弹窗中开启 **拼模防闪烁** 后，程序会自动检测共面并以 `0.01` 步长微调受影响组件。大场景默认关闭此项，开启时请注意：

- 原工程文件与 ZIP 中的 `.nahidagia.json` 保持原样，仅导出的 `.gia` 与组件清单应用微调。
- 详细调整记录与剩余共面情况可查看 `export-report.json` 中的 `antiZFight` 字段（组件序号从 1 开始）。
- 报告中的 `grid` 为坐标按 `0.01` 取整后的模拟结果，`covered` 为重叠中心近似遮挡采样，最终视觉表现以游戏内多角度实测为准。

#### 导入千星编辑器

将导出的 `.gia` 文件复制到以下目录：

```text
%USERPROFILE%\AppData\LocalLow\miHoYo\原神\BeyondLocal\Beyond_Local_Export
```

随后打开千星编辑器，点击 **资产导入导出管理 > 加载外部资产** 即可载入场景。

#### 导出限制说明

- **未绑定物件拦截**：场景中只要存在任何未绑定真实游戏模板编号的可见物件，GIA 导出就会被拒绝。请将其隐藏，替换为已绑定模型，或在右侧属性面板的千星绑定栏填入已确认的模板编号。
- **不生成新模板与逻辑**：GIA 仅引用游戏内已有官方模板，不支持将外部自制网格作为新模板上传，也不生成节点图或机关交互逻辑。
- **预览近似说明**：编辑器中的水面，植被风动与光照预览仅供参考，深河道等地形雕刻与最终光照效果需在千星编辑器中完成与验证。

### 导出场景 GLB

在左上角菜单点击 **文件 > 导出场景 GLB**，程序会将当前活动标签页中的所有可见模型，材质与地形打包为一个 `.glb` 文件（本地缺失网格的模型以占位框体代替），可在 Blender 中通过 **glTF 2.0** 直接导入。

## MCP 外部 AI 协作

支持通过标准 MCP 协议将本机编辑器接入外部 AI 编程或对话客户端：

1. 启动 NahidaGIAStudio，点击顶栏 **MCP 接入**。
2. 在弹窗中选择对应的接入方式：推荐直接使用 **Streamable HTTP**（免目录路径配置，直接指向本机 `/mcp` 端点），也可选择 stdio 模式（Codex CLI，Codex TOML，Claude Code CLI，通用 `mcpServers` JSON 或 VS Code `.vscode/mcp.json`），点击 **复制配置** 并写入客户端配置后重启客户端。
3. 点击 **运行连接自检** 确认握手与工具注册正常，弹窗下方还会实时展示最近 MCP 活动记录并支持一键定位 AI 修改的物件。
4. 可在引导页（`/guide`）填写关卡需求卡并复制当前阶段协作指令，让 AI 按需求分析，二维平面确认，增量搭建，预检与导出的流程协同作业。

MCP 共提供 **18 个工具，6 项资源与 3 个提示词**，支持工程读取与分页检索，多标签管理，带版本号原子补丁与装饰物增量编辑，自动贴地，批量变换与阵列克隆，快照回退，模型精准检索与官方缩略图直看，AABB 几何诊断与静态导出，以及合并取景的一键截图，昼夜试光和屏幕坐标拾取（视口操作不会写入工程）。

连接异常时，可在命令行使用内置诊断命令排查：

```powershell
python backend/mcp_server.py --doctor
python backend/mcp_server.py --print-config --client vscode
```

> 服务名已统一为 `NahidaGIAStudio`。如需手动指定服务地址，请设置环境变量 `NAHIDAGIASTUDIO_URL`。

## 素材库管理

桌面端一键安装的素材库采用 `nahidagia-library/2` 规范（`catalog.json` + `models/<internalName>.glb` + `thumbs/`），对应 7.3.0 版本资源，共收录 **3,412** 个独立模型（其中 **3,008** 个已绑定官方模板编号）与 **2,877** 张官方缩略图，解压后约占 **1.44 GB** 磁盘空间，同时向下兼容旧版 `inventory.json`。

### 素材库查找顺序

启动时按以下优先级依次查找，命中首个有效目录即停止（修改配置后需重启服务生效）：

1. 环境变量 `NAHIDAGIASTUDIO_ASSET_ROOT`
2. 工作区 `config.local.json` 中的 `assetRoot`（相对路径以该文件所在目录为基准）
3. 程序目录下的 `library/`
4. 上级目录中的 `../Miliastra-Asset-Library`

### 自定义外部素材库

如需接入自建素材库，可按兼容目录结构组织文件：

```text
MyAssetLibrary/
|-- inventory.json             # 必填：模型目录清单
|-- master-verification.json   # 可选：模型尺寸与三角面数表
`-- models/
    `-- example_house.glb
```

`inventory.json` 为 JSON 数组，每项示例如下：

```json
[
  {
    "id": "local_house",
    "name": "示例房屋",
    "group": "建筑",
    "internal_name": "example_house",
    "glb": "models/example_house.glb"
  }
]
```

- `glb`：相对于素材库根目录的 GLB 路径（需内嵌网格与贴图）。
- `internal_name`：模型固定内部名，用于别名合并与尺寸匹配。
- `id`：字符串表示仅本地预览不可导出，仅当确认其为真实游戏模板编号时才写作 JSON 整数，也可在编辑器属性面板中手动绑定。
- `master-verification.json`（可选）：格式为 `{"assets": [...]}`，记录 `internal_name`，`dimensions_in_blender: [x, y, z]` 与可选 `total_triangles`。缺失时默认按 `1x1x1` 估算尺寸。

如需从游戏解包资源自行构建 `nahidagia-library/2` 素材库，请参阅 [tools/library_pipeline/README.md](tools/library_pipeline/README.md)。

## 项目结构

```text
NahidaGIAStudio/
|-- build.ps1        Windows 桌面版编译与一键打包脚本
|-- backend/         Python 后端引擎：launch.py，server.py，mcp_server.py 与 core/ 核心模块
|-- frontend/        前端源码与构建配置（Vue 3 + TypeScript + Vite）
|-- web/             Vite 构建产物，界面字体与岩石材质贴图
|-- desktop/         Windows 桌面外壳（C# / WPF / WebView2），启动器补丁工具与冒烟测试
|-- tests/           Python 单元测试与端到端冒烟测试
|-- tools/           素材库提取，FBX 转 GLB 与打包流水线脚本（library_pipeline）
|-- vendor/          原样保留的第三方代码与 GIA 模板（Miliastra-Tools）
|-- assets/          文档展示图片
|-- library/         本机素材库目录（首次启动可自动安装到此位置）
|-- runtime/         嵌入式 Python 运行时缓存目录（打包时自动拉取）
`-- dist/            桌面发行包构建输出目录
```

## 本地开发与构建

需安装 **Node.js 22.12+**，**pnpm**，**.NET SDK 11.0.100+** 和 **Python 3.10+**。

```powershell
$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"
pnpm.cmd --dir frontend install --frozen-lockfile  # 安装前端依赖
pnpm.cmd --dir frontend run build                  # 类型检查并构建前端到 web/
.\build.ps1                                        # 打包桌面发行版到 dist/net11.0-windows/
python -m unittest discover -s tests -v            # 运行 Python 单元测试
```

如果不需要在打包产物中内嵌 Python 运行时，可执行：

```powershell
.\build.ps1 -NoPythonRuntime
```

## 开源协议与致谢

- **软件源码**：本项目基于 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 改造开发，整体代码遵循 **[GPL-3.0](LICENSE)** 协议开源。
- **第三方组件**：Three.js 与 Vue 3 遵循 MIT 协议，GIA 编码与模板源自固定提交的 Miliastra-Tools（GPL-3.0），界面字体为梦源黑体简体版 W17（SIL OFL-1.1）。
- **游戏素材**：外部素材包中的游戏模型，贴图与官方图标均归原游戏著作权人及原作者所有，不受 GPL-3.0 协议约束。

完整的上游来源，第三方组件版本号，SHA-256 校验值与许可说明请查阅 [THIRD_PARTY.md](THIRD_PARTY.md)。
