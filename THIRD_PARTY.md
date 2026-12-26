# 第三方组件，上游来源与许可说明

本文档说明 NahidaGIAStudio 的上游来源，包含的第三方开源组件，字体与二进制运行时，外部素材库映射来源，以及相关技术参考与许可协议。

---

## 组件总览

| 组件或项目 | 版本或提交 | 许可协议 | 引入方式 |
| --- | --- | --- | --- |
| XingGou（上游原项目） | 上游衍生 | GPL-3.0 | 源码派生与重构 |
| Miliastra-Tools | `44db6abd01ac80d135ad3c06b3ea388e879b5b69` | GPL-3.0 | 源码与模板原样保留于 `vendor/` |
| Three.js | `0.187.0` | MIT | 构建打包至前端运行产物 |
| Vue 3 | `3.5.48` | MIT | 构建打包至前端运行产物 |
| Microsoft.Web.WebView2 SDK | `1.0.4314.35` | Microsoft 许可协议 | 桌面端引用程序集与加载器 |
| dnSpy AppHostPatcher | 上游参考改写 | GPL-3.0 | 改写为构建期启动器补丁工具 |
| CPython Windows 嵌入式运行时 | `3.14.10` | PSF-2.0 | 发行包可选内嵌运行时 |
| Dream Han Sans SC W17 | W17 简体版 | SIL OFL-1.1 | 随前端与发行包分发字体文件 |
| Vite / @vitejs/plugin-vue / vue-tsc | `7.3.8` / `6.1.2` / `3.4.4` | MIT | 仅用于开发与构建，不随运行产物分发 |
| TypeScript / Playwright | `5.9.3` / `1.66.1` | Apache-2.0 | 仅用于开发与测试，不随运行产物分发 |

---

## 1. 上游项目与本仓库许可

### XingGou

- **上游仓库**：<https://github.com/Crazyfourrrrrrrrrrr/XingGou>
- **项目关系**：NahidaGIAStudio 是基于 XingGou 进行深度改造与持续维护的分支版本，涵盖品牌与工程格式调整，Windows 桌面端打包封装，工具箱与视图渲染增强，材质与装饰物支持，拼模防闪烁优化，自动更新器与素材库流水线等改动。
- **许可协议**：延续上游的 **GNU General Public License v3.0（GPL-3.0）** 开源分发。完整协议文本见根目录 [LICENSE](LICENSE)。

---

## 2. GIA 编码核心与模板

### Miliastra-Tools / GPT2Gia

- **上游仓库**：<https://github.com/Ayn1631/Miliastra-Tools>
- **锁定提交**：`44db6abd01ac80d135ad3c06b3ea388e879b5b69`
- **许可协议**：GPL-3.0
- **原样保留文件与 SHA-256 校验值**（未做任何字节修改）：
  - `vendor/miliastra_tools/miliastra_core/export/decoration.py`
    - SHA-256：`6aa18695f97ba32a9cabb23a154b2fbc251b24cd98572697e439bb9a26c96a54`
  - `vendor/miliastra_tools/miliastra_core/protobuf/wire.py`
    - SHA-256：`831f2d4924281d2185bdf45738c4d8c9b946f3bc4fcc822261c16aa76f0b9e97`
  - `vendor/miliastra_tools/Template/GPT2Gia_decorations.gia`
    - SHA-256：`9a2516ec1de7135c147dd44a339c405f665148315863e2ae10d7f65d0d583b42`
  - `vendor/miliastra_tools/Template/GPT2Gia_entities.gia`
    - SHA-256：`0f16b5f34764888810ea002b5eaf4efa3be4f446308a7d6ff39e5bb4fcc6baa1`
- **使用说明**：
  - 本项目不直接修改上述源文件，而是通过外层适配模块加载，避免引入图像处理，图形界面或外部 protobuf 库等重型依赖。
  - 默认导出模式使用 `GPT2Gia_entities.gia` 作为静态单位模板，将工程内的组合节点展开为独立静态单位写入。静态编码封装与导出后回读校验均由本项目独立实现。

---

## 3. 前端运行依赖与构建工具

前端依赖的精确版本与完整性校验值均锁定在 `frontend/pnpm-lock.yaml`。

### 运行时依赖（随前端产物分发）

- **Three.js（0.187.0）**
  - 项目主页：<https://github.com/mrdoob/three.js>
  - 许可协议：MIT
  - 使用方式：由 Vite 打包进本地前端脚本实现离线三维渲染。MIT 协议全文随构建写入 [web/assets/three-LICENSE.txt](web/assets/three-LICENSE.txt)（桌面发行包位于 `bin/web/assets/three-LICENSE.txt`）。
- **Vue 3（3.5.48）**
  - 项目主页：<https://github.com/vuejs/core>
  - 许可协议：MIT
  - 使用方式：作为编辑器与引导页的前端界面框架，随构建产物一同发布。

### 开发与构建工具（仅用于本地编译与测试）

- **Vite（7.3.8）**，**@vitejs/plugin-vue（6.1.2）**，**vue-tsc（3.4.4）**：MIT 协议，用于前端构建与模板类型检查。
- **TypeScript（5.9.3）**：Apache-2.0 协议，用于前端类型系统与源码编译。
- **Playwright（1.66.1）**：Apache-2.0 协议，用于浏览器端冒烟测试。

---

## 4. Windows 桌面端组件与运行时

### Microsoft.Web.WebView2 SDK（1.0.4314.35）

- **组件页面**：<https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4314.35>
- **许可协议**：Microsoft WebView2 SDK 许可协议
- **使用方式**：桌面外壳引用其 Core 与 WPF 程序集以及 `win-x64` 平台 `WebView2Loader.dll`（已剔除未使用的 WinForms 程序集）。WebView2 浏览器运行时本身不打入发行包，由目标 Windows 系统提供。

### 启动器补丁工具（AppHostPatcher）

- **文件位置**：`desktop/NahidaGIAStudio.Patcher/Program.cs`
- **上游来源**：<https://github.com/dnSpy/dnSpy/tree/master/Build/AppHostPatcher>
- **许可协议**：GPL-3.0
- **改动说明**：基于 dnSpy 的 AppHostPatcher 改写，用于将 .NET 启动器指向 `bin/` 子目录中的主程序集。参考了 AnimeStudio-HarukaFork 中允许重复执行且不破坏可执行文件的幂等修补思路，并将默认目标入口名调整为 `NahidaGIAStudio.Desktop.dll`。该工具仅在打包阶段运行，不随发行包分发。

### CPython Windows 嵌入式运行时（3.14.10，可选内嵌）

- **项目主页**：<https://www.python.org/>
- **许可协议**：Python Software Foundation License Version 2（PSF-2.0）
- **发行校验**：构建脚本 `build.ps1` 默认拉取官方 64 位 `python-3.14.10-embed-amd64.zip`（SHA-256：`90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159`）。
- **使用方式**：默认随桌面发行包放置于 `runtime/python/`，供纯标准库 Python 后端离线运行，并原样保留 `runtime/python/LICENSE.txt`。构建时可通过 `-NoPythonRuntime` 参数关闭内嵌。

---

## 5. 界面字体

### Dream Han Sans SC W17（梦源黑体简体版）

- **上游仓库**：<https://github.com/Pal3love/dream-han-cjk>（衍生自 Adobe 思源黑体 Source Han Sans）
- **许可协议**：SIL Open Font License 1.1（OFL-1.1）
- **文件位置与校验**：
  - 字体文件：`web/fonts/DreamHanSansSC-W17.ttf`（桌面发行包位于 `bin/web/fonts/`）
  - SHA-256：`540092c967adeb9c4d78b8cb5286baed3cc85fd098436b867b54256b8ae927be`
  - 完整协议与版权声明见 [web/fonts/DreamHanSans-OFL.txt](web/fonts/DreamHanSans-OFL.txt)

---

## 6. 外部素材库与编号映射来源

- **游戏素材不随源码分发**：本仓库不包含任何游戏模型，贴图或缩略图文件。运行时所需素材库由用户自行准备或通过首次启动引导下载独立的版本化资源包。
- **目录与模板编号映射参考**：
  - `hang-ZYM/qianxing-format-docs`（目录与格式资料采用 **CC BY 4.0** 协议）
  - `8itlab/genshin-miliastra-mcp`（代码采用 **MIT** 协议，用于对照模板目录资料）
  - 更详细的单资产溯源信息随外部素材包保存在其 `provenance/` 目录中。
- **权利声明**：本软件的 GPL-3.0 协议与目录映射的开源协议均不改变游戏模型，贴图及官方图标的既有知识产权归属，相关权利仍归原游戏著作权人与原作者所有。

---

## 7. 技术实现参考（未直接复用代码）

以下项目仅在数据结构约定，坐标推导或交互设计上提供参考，对应功能均由本项目独立编写：

1. **坐标系 X 轴镜像换算**：对照 AnimeStudio 提交 `e616e3f824f47dd68cfbd44977bf8584756ac446` 中 `AnimeStudio.Utility/ModelConverter.cs` 的 `SetFrame` 实现（导出时将位置转为 `(-x, y, z)`，四元数转为 `(qx, -qy, -qz, qw)` 并镜像顶点与法线），本项目在导出原生 GIA 时执行对称的坐标系逆变换以还原游戏左手系方向。若使用其他坐标系约定的自定义 GLB 模型，需另行校准。
2. **原生 ID 号段约定**：实体号段 `0x40400000` 与装饰物号段 `0x40000000`（低 20 位分配非零值）参考了 BrickForge 社区修正结论及官方模板结构。场景原点，父子引用与世界变换校验逻辑均为本项目独立实现。
3. **自动更新流程设计**：应用内版本检查，预发布通道切换与原子覆盖重启的交互设计参考了 Starward 的更新体验，具体实现由本项目使用 Python 标准库独立完成。

---

## 8. 自研代码归属与免责声明

除上述明确列出的第三方组件，模板，字体与参考资料外，本仓库中的编辑器前端，三维视口与风格化着色，后端服务，MCP 桥接，素材库构建脚本，桌面外壳及测试代码均源自上游 XingGou 及本分支的独立开发，统一依据根目录 [LICENSE](LICENSE) 中的 **GPL-3.0** 协议开源。

需要特别说明：GIA 文件通过本工具的模板校验与回读检查，仅表示文件结构与变换数据符合本工具预期，不代表大批量放置时的游戏内渲染表现，碰撞行为或官方负载上限均已通过实机验证。实际可用规模与最终视觉效果请以导入千星编辑器后的实测结果为准。
