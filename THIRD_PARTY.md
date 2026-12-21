# 上游来源、第三方开源组件与许可说明

这份文档用来讲清楚 NahidaGIAStudio 是从哪里衍生出来的、用到了哪些现成的开源组件或资料，以及各自遵循什么协议。

---

## 上游原项目：XingGou

- **上游仓库**：<https://github.com/Crazyfourrrrrrrrrrr/XingGou>
- **衍生说明**：**NahidaGIAStudio** 是基于 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 深度魔改而来的衍生版本（包括品牌与工程格式重构、桌面端封装、防闪烁修复与体验调整等）。
- **许可协议**：延续上游的 **GNU General Public License v3.0（GPL-3.0）** 开源分发，完整协议文本见根目录 [LICENSE](LICENSE)。

---

## 一、前端框架与 3D 引擎

### Three.js 0.187.0
- **项目主页**：<https://github.com/mrdoob/three.js>
- [npm 发布包](https://www.npmjs.com/package/three/v/0.187.0) 的版本与完整性校验值记录在 `pnpm-lock.yaml`。
- Vite 将编辑器使用的 Three.js 核心模块和扩展打入前端，运行时从本地加载。
- MIT 许可证随构建写入 `web/assets/three-LICENSE.txt`，桌面版位于 `bin/web/assets/three-LICENSE.txt`。

### Vue 3 与前端构建工具
- **Vue 3**（MIT）：作为界面框架随前端构建产物一起发布。
- **TypeScript**（Apache-2.0）、**Vite** 及 **@vitejs/plugin-vue**（MIT）：用于前端源码编写、类型检查与打包构建。

---

## 二、Windows 桌面端相关

### Microsoft.Web.WebView2 SDK 1.0.4314.35
- **NuGet 页面**：<https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4314.35>
- **许可协议**：Microsoft WebView2 SDK 许可协议（桌面发行包中附带对应许可文本）。
- **使用方式**：桌面端引用了它的 WPF、Core 程序集以及 `win-x64` 加载器。WebView2 浏览器运行时本身不打进包里，需要用户系统单独安装。

### 启动器补丁工具（AppHostPatcher）
- **文件位置**：`desktop/NahidaGIAStudio.Patcher/Program.cs`
- **上游参考**：[dnSpy AppHostPatcher](https://github.com/dnSpy/dnSpy/tree/master/Build/AppHostPatcher)
- **改动说明**：基于 dnSpy 的 AppHostPatcher，沿用了 AnimeStudio-HarukaFork 里“允许重复执行且不会改坏文件”的幂等改法，并把目标启动器名称改成了 `NahidaGIAStudio`。
- **许可协议**：GPL-3.0。

### CPython 3.14.10 Windows 嵌入式运行时（可选内嵌）
- **项目主页**：<https://www.python.org/>
- **许可协议**：Python Software Foundation License Version 2（PSF-2.0），完整协议文本保留在发行包的 `runtime/python/LICENSE.txt`。
- **使用方式**：桌面发行包内嵌官方 64 位 Windows Embeddable Package，用于本地运行纯标准库后端，用户无需单独安装系统 Python。

---

## 三、界面字体

### Dream Han Sans SC W17
- **上游仓库**：<https://github.com/Pal3love/dream-han-cjk>
- **许可协议**：SIL Open Font License 1.1（OFL-1.1）。
- **文件位置**：字体文件与原始版权、协议全文放在一起——源码里在 `web/fonts/`，桌面发行包里在 `bin/web/fonts/`。完整协议见 [DreamHanSans-OFL.txt](web/fonts/DreamHanSans-OFL.txt)。

---

## 四、GIA 导出核心：Miliastra-Tools / GPT2Gia

- **上游仓库**：<https://github.com/Ayn1631/Miliastra-Tools>
- **锁定提交**：`44db6abd01ac80d135ad3c06b3ea388e879b5b69`
- **许可协议**：GPL-3.0（NahidaGIAStudio 整体也采用 GPL-3.0 协议）。
- **原样保留的 4 个文件**（一字未改）：
  - `vendor/miliastra_tools/miliastra_core/export/decoration.py`
    - SHA-256：`6aa18695f97ba32a9cabb23a154b2fbc251b24cd98572697e439bb9a26c96a54`
  - `vendor/miliastra_tools/miliastra_core/protobuf/wire.py`
    - SHA-256：`831f2d4924281d2185bdf45738c4d8c9b946f3bc4fcc822261c16aa76f0b9e97`
  - `vendor/miliastra_tools/Template/GPT2Gia_decorations.gia`
  - `vendor/miliastra_tools/Template/GPT2Gia_entities.gia`（自 0.1.3 起用作独立静态单位的导出模板，来自同一提交）
- **接入方式**：我们没有改上面两个 Python 源文件，只是在外面包了一层轻量级入口来加载它们，这样就能避开图像处理、GUI、protobuf 等本项目用不上的重依赖。
- **静态布景说明**：工程里打的组合在导出 GIA 时都会全部拆散，以独立静态单位写入，不挂动态父实体。静态编码封装和导出后的回读校验均由本项目独立实现。

---

## 五、外部游戏素材与目录映射

- **模型与贴图**：全部来自用户自己配置的外部素材库，NahidaGIAStudio 源码里不包含任何游戏模型或贴图文件。
- **目录与编号映射**：配套素材库的编号映射来自既有提取流程，原始目录参考了 `hang-ZYM/qianxing-format-docs`（目录数据采用 **CC BY 4.0** 协议），并对照了 `8itlab/genshin-miliastra-mcp`（代码采用 **MIT** 协议）的目录资料。更细的溯源记录保存在外部素材库的 `provenance/` 目录中。
- **权利声明**：无论本软件使用 GPL-3.0 还是目录数据使用其他开源协议，都不会改变游戏模型和贴图原本归属游戏官方或原作者的权利。

---

## 六、技术实现与工作流参考

下面几项没有直接复用第三方代码，只是在实现原理或交互流程上做过参考，这里一并说明清楚：

### 1. 坐标系换算依据（为何导出时要翻转 X 轴）
在核对 AnimeStudio 提交 `e616e3f824f47dd68cfbd44977bf8584756ac446` 时可以看到，`AnimeStudio.Utility/ModelConverter.cs` 的 `SetFrame` 方法在导出模型时把坐标翻成了 `(-x, y, z)`、把四元数翻成了 `(qx, -qy, -qz, qw)`，连网格顶点和法线也一起做了 X 轴镜像。

NahidaGIAStudio 是在标准右手坐标系里编辑这些 GLB 模型的，所以往回导出成原生 GIA 时，必须把这次镜像翻转再还原回去（2026-10-25 在游戏里的实测截图也证实了早期版本方向正好是反的）。这部分换算逻辑和测试都由本项目重新编写，没有改动 Miliastra-Tools 上游文件。如果你拿其他工具导出的、坐标系基准不一样的 GLB 来用，需要另外重新标定。

### 2. 原生 ID 号段规则
实体和装饰物的 ID 合法号段参考了 BrickForge 修正后的做法以及原生模板：
- 实体号段：`0x40400000`
- 装饰物号段：`0x40000000`
- 编号只在低 20 位里随机分配非零值。

至于场景原点、链接关系、世界变换的回读校验，全都是 NahidaGIAStudio 自己实现的，没有借用 BrickForge 的运动、指针等积木游戏组件。

---

## 七、上游自研代码、本分支魔改与免责提醒

除上面明确列出的第三方组件和资料外，编辑器界面、场景数据结构、离线布局、基础几何体配方、后端接口、MCP 桥接服务以及测试代码，均源自上游 [Crazyfourrrrrrrrrrr/XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou) 并在本分支进行了深度魔改，整体统一按 **[GPL-3.0](LICENSE)** 协议分发。

另外提醒一句：GIA 文件通过了本工具的模板和回读检查，只代表文件格式和结构没毛病，**不代表大批量放置时的游戏内渲染效果和负载上限已经全部实测通过**——实际能摆多少、好不好看，请以放进千星编辑器实测为准。
