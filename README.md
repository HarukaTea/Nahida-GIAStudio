# NahidaGIAStudio

<p align="center">
  <img src="assets/nahida-chips.gif" width="200" height="200" alt="纳西妲吃薯片">
</p>

一个专门给原神千星奇域做场景的本地 3D 编辑器：直接拿游戏里现成的模型摆场景，摆好之后一键导出成千星编辑器能直接导入的 **GIA**，或者导出带材质贴图的 **GLB** 丢进 Blender 里继续精修。

> 本项目基于 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 深度魔改而来，延续原项目的 **GPL-3.0** 协议开源。

<p align="center">
  <img src="assets/mondstadt-floating-island.png" alt="NahidaGIAStudio 编辑器中的蒙德风格空岛场景，展示风车、红顶小镇和晴朗昼景光照">
</p>

## 它能帮你做什么

- **像玩积木一样摆场景**：搜模型、拖进 3D 画布，移动、旋转、缩放、多选打组、撤销重做、自动保存全都有。
- **直接导进千星编辑器**：导出 `.gia` 文件，在千星编辑器里点“加载外部资产”就能直接放进关卡。导出的每个物件都是独立摆放的静态单位，不会乱挂父子关系。
- **也能导出进 Blender**：把当前场景导出成带贴图和材质的 `.glb`，方便拿去做渲染或二次加工。
- **叫上 AI 一起搭**：支持通过 MCP 接入 Codex、Claude、Cursor、VS Code 等 AI 客户端。AI 和你在编辑器里改的是同一个工程，它放的每一个物件你都能实时看到。

> **说在前面**：软件只用游戏里本来就有的完整模型。素材库里找不到的东西会直接告诉你缺什么，绝不会偷偷塞一堆白模糊弄你。

## 我该下哪个包？

| 版本 | 包含内容 | 适合谁 |
| --- | --- | --- |
| **轻量桌面版（推荐）** `net11.0-windows.zip` | 桌面端主程序；首次打开可一键下载素材包，也能直接复用本地已有素材库 | 大多数人、日常更新 |
| 离线桌面完整版 `NahidaGIAStudio-0.4.0-desktop-full.zip` | 桌面主程序 + 3,412 个模型 + 内置 Python | 没网环境、想开箱即用 |
| 源码版 `NahidaGIAStudio-0.4.0-source.zip` | 只有源代码，不含模型和 Python | 自己已有素材库，或者想二次开发 |

## 怎么安装和启动

### 1. 轻量桌面版（推荐）

1. 先确保电脑装好了三样运行环境：**.NET 11 Desktop Runtime (x64)**、**Microsoft Edge WebView2 Runtime** 和 **Python 3.10+**。
2. 把 `net11.0-windows.zip` **完整解压**到一个文件夹里（别把里面的 `bin/` 删了或弄丢），双击 `NahidaGIAStudio.exe` 启动。
3. 首次打开时：
   - 如果电脑里已经配好了素材库，会直接进编辑器。
   - 如果还没装素材库，点 **「下载并安装」**，程序会自动拉取约 573.8 MB 的资源包，校验解压完就自动进界面。
   - 想先逛逛的话也可以点 **「暂时跳过」**，先用内置的基础几何体玩着，下次启动再下。

> 离线桌面完整版已经打包了模型库和 Python，不过依然需要装 .NET 11 Desktop Runtime (x64) 和 WebView2。


## 导出成果

### 导出 GIA（放进游戏）

点 **导出 GIA**，确认物件数量和文件名后，点 **保存 GIA** 直接保存 `.gia` 文件。需要工程备份、组件清单或检查报告时，可以在工作区的 `exports/` 目录找到同次导出的 ZIP 包。

#### 关于「拼模防闪烁」
用基础几何体精细拼模时，如果两个不同颜色的方块、三棱柱、五棱柱或棱锥贴在同一个平面上，进游戏后很容易出现画面疯狂闪烁（Z-Fighting）。

导出弹窗里勾选 **拼模防闪烁** 后，程序会自动找出这些重叠面，以 `0.01` 为步长轻轻错开有支撑的棱柱边条，或微调方块、棱柱的厚度。大场景默认不勾选，不需要的话取消勾选就会导出原版。

开启防闪烁后：
- 压缩包里的 `.nahidagia.json` 依然保留你的原始工程，不会被改动；只有导出的 GIA 和组件清单应用了防闪烁微调。
- 想知道具体改了哪几块、还有没有没修掉的重叠，可以看 `export-report.json` 里的 `antiZFight` 字段（物件序号从 1 开始）。
- 报告里的 `grid` 字段是把 XYZ 坐标按 `0.01` 取整后的模拟结果，实际导出文件仍保留原始坐标精度。
- 报告里的 `covered` 只是在重叠面中心做的近似遮挡采样，最终闪不闪还是要进游戏转几个角度实测为准。

#### 怎么导进千星编辑器
把保存的 `.gia` 文件放到以下目录：

```text
%USERPROFILE%\AppData\LocalLow\miHoYo\原神\BeyondLocal\Beyond_Local_Export
```

然后打开千星编辑器，点 **资产导入导出管理 → 加载外部资产** 就能看到它了。

#### 导出前一定要知道的限制
- **不能有“漏网”的未绑定模型**：只要场景里有任何一个**可见**物件没有绑定游戏模板编号，整个 GIA 都会拒绝导出——这是为了防止你辛辛苦苦摆的东西进游戏后凭空消失。把它隐藏、换成已绑定的模型，或者在属性面板里填上确认过的模板编号即可。
- **只拼装，不造新模板**：GIA 引用的是游戏里已有的官方模板，没法把外部自制模型塞进游戏变成新模板，也不会自动生成节点图、机关交互或运动逻辑。
- **预览仅供参考**：编辑器里的水面、树叶和光照只是大概预览，最终长啥样以游戏里为准；像深河道这种地形，还是要在千星编辑器自带的地形工具里挖。

### 导出 GLB（放进 Blender）

点 **文件 → 导出场景 GLB**，程序会把当前标签页里所有可见的模型、材质和地形打包成一个 `.glb`（如果某些物件本地没有对应模型文件，会用占位形状代替）。打开 Blender 用 **glTF 2.0** 导入就行。

## 让 AI 帮你搭场景（MCP）

如果你用 Codex、Claude、Cursor、VS Code 这类支持 MCP 的 AI 客户端，可以直接把编辑器接给 AI，让它当你的地编助手：

1. 启动编辑器，点顶栏的 **MCP 接入**。
2. 选你用的客户端，点 **复制配置**，粘贴到客户端的 MCP 配置文件里，然后重启客户端。
3. 回到编辑器点 **运行连接自检**，确认打通。
4. 在 **MCP 与教程** 里填好需求卡，把“当前阶段指令”发给 AI 就开工了。

正常流程下，AI 会先问你几个问题把需求聊清楚，画个二维平面图给你拍板，确认之后再分批往场景里摆模型，最后帮你预检和导出。整个过程你在编辑器里都能实时围观。

MCP 一共提供了 **14 个工具、6 项资源和 3 个提示词**。AI 可以切换镜头、识别画面中的物件，也可以在同一机位切换昼夜并拍摄对比图。这些视口操作不会写入工程。

**连不上怎么办？** 可以在终端跑这两条命令排查：

```sh
python backend/mcp_server.py --doctor                       # 检查本地服务和连接状态
python backend/mcp_server.py --print-config --client vscode # 打印适合当前电脑的 MCP 配置
```

> **从旧版升级的用户注意**：请重新复制一份 MCP 配置，确认客户端里的服务名已经更新为 `NahidaGIAStudio`。如果需要手动指定服务地址，环境变量名是 `NAHIDAGIASTUDIO_URL`。

## 素材库

用轻量桌面版一键下载的素材库会被自动识别，不用操心路径。这套默认素材库采用 `nahidagia-library/2` 规范（`catalog.json` + `models/<internalName>.glb`），包含 **3,412** 个独立模型，其中 **2,811** 个已经绑定了游戏模板编号，GLB 解压后大约占 **1.44 GB** 硬盘空间（同时向下兼容旧版 `inventory.json`）。

### 程序怎么找素材库

启动时会按下面这个顺序找，找到第一个能用的就停：

1. 环境变量 `NAHIDAGIASTUDIO_ASSET_ROOT`
2. 当前工作区 `config.local.json` 里写的 `assetRoot`（写相对路径时，按这个文件所在目录算）
3. 程序目录下的 `library/`
4. 同级目录里的 `../Miliastra-Asset-Library`

改完路径配置记得重启服务才能生效。

### 自己整理一套素材库

如果你想用自己的素材库，按下面的结构放好就行：

```text
MyAssetLibrary/
├─ inventory.json             # 必填：模型目录清单
├─ master-verification.json   # 可选：模型尺寸和面数统计
└─ models/
   └─ example_house.glb
```

`inventory.json` 是一个 JSON 数组，每个模型写一条：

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

字段意思很简单：
- `glb`：模型文件相对于素材库根目录的路径，需要是浏览器能正常加载的 GLB（自带网格和材质）。
- `internal_name`：模型的固定内部名，用来合并同名别名，也用来和尺寸表对号入座。
- `id`：**写成字符串**表示这只是个本地编号，能看不能导 GIA；**只有确认它就是游戏里真实的模板编号时，才写成 JSON 整数**。当然，也可以先进编辑器，后面在属性面板里手动绑定真实编号。
- `master-verification.json`（可选）：格式为 `{"assets": [...]}`，每条记录写 `internal_name`、`dimensions_in_blender: [x, y, z]`，可选填 `total_triangles`。尺寸按 Blender 的 Z 轴朝上记录就行，程序会自动换算坐标系。没有这份文件也能用，只是所有模型都会默认按 `1×1×1` 算大小，自动排布时的间距可能不准。

## 仓库目录一览

```text
NahidaGIAStudio/
├─ build.ps1        一键编译打包 Windows 桌面版
├─ backend/         Python 后端引擎：launch.py、server.py、mcp_server.py 与 core/ 核心模块
├─ frontend/        前端源码与构建配置（Vue 3 + TypeScript + Vite）
├─ web/             Vite 构建产物、字体与贴图（后端直接提供这里的文件）
├─ desktop/         Windows 桌面外壳（C# / WPF / WebView2 / global.json）与冒烟测试
├─ tests/           Python 单元测试和浏览器冒烟测试
├─ tools/           素材库提取、转换与打包工具脚本（library_pipeline）
├─ vendor/          固定版本的第三方代码（Miliastra-Tools 的 GIA 编码模块）
├─ assets/          文档展示图片
├─ library/         本地素材库（桌面版首次启动可自动装到这里）
└─ dist/            构建输出目录
```

## 本地开发与构建

Three.js 由 pnpm 从 npm 安装，Vite 把编辑器用到的模块打进前端。桌面版可离线渲染，使用时无需安装 Node.js。

先装好 **Node.js 22.12+**、**pnpm**、**.NET SDK 11.0.100+** 和 **Python 3.10+**，然后跑下面几条命令：

```powershell
$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"
pnpm.cmd --dir frontend install --frozen-lockfile  # 安装前端依赖
pnpm.cmd --dir frontend run build                  # 编译前端到 web/
.\build.ps1                                        # 构建桌面版到 dist/net11.0-windows/
python -m unittest discover -s tests -v            # 运行 Python 单元测试
```

## 开源协议与版权说明

- **上游与本工具代码**：本项目基于 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 深度魔改而来，整体代码遵循 **[GPL-3.0](LICENSE)** 开源协议（完整条款见根目录 [LICENSE](LICENSE)）。
- **第三方库与上游代码**：Three.js、Vue 3 使用 MIT 协议；GIA 编码逻辑与模板取自固定版本的 Miliastra-Tools（GPL-3.0）。
- **游戏素材**：素材包里的模型和贴图归原游戏及原作者所有，不受 GPL 协议约束。

完整的上游说明、第三方组件清单、版本号、校验值和协议出处见 [THIRD_PARTY.md](THIRD_PARTY.md)。
