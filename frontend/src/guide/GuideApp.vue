<script setup lang="ts">
import { onMounted } from 'vue'
import McpHub from '../components/McpHub.vue'
import BriefSection from './BriefSection.vue'
import WorkflowSection from './WorkflowSection.vue'
import ManualSection from './ManualSection.vue'
import { load, notify, status } from './progress'
import { t } from '../i18n'
onMounted(load)
</script>
<template>
  <header>
    <a class="brand" href="/"><img src="/favicon.png" alt="" />NahidaGIAStudio</a>
    <span style="display: inline-flex; align-items: center; gap: 14px">
      <a href="/">{{ t('返回首页', 'Home') }}</a>
      <a href="/editor">{{ t('场景编辑器', 'Scene Editor') }}</a>
      <a href="/vfx">{{ t('VFX 特效预览', 'VFX Preview') }}</a>
    </span>
  </header>
  <main>
    <section class="hero">
      <div>
        <h1>{{ t('MCP 接入与地编教程', 'MCP Setup & Level Design Guide') }}</h1>
        <p>
          {{
            t(
              '用地编流程把一句想法，变成能规划，能搭建，能验收的关卡。先确认需求和二维平面，再制作主体与细节。',
              'Turn a one-line concept into a planned, built, and verified level. Confirm the brief and 2D floor plan first, then build the main structure and details.',
            )
          }}
        </p>
      </div>
    </section>
    <nav class="quick">
      <a href="#mcp">{{ t('01 MCP 快速接入', '01 MCP Quick Start') }}</a>
      <a href="#mcp-tools">{{ t('02 工具与增量协议', '02 Tools & Patch Protocol') }}</a>
      <a href="#brief">{{ t('03 关卡需求卡', '03 Level Brief') }}</a>
      <a href="#workflow">{{ t('04 九阶段制作', '04 Nine-Stage Workflow') }}</a>
      <a href="#courtyard">{{ t('05 四合院示例', '05 Courtyard Example') }}</a>
      <a href="#manual">{{ t('06 完整文档', '06 Documentation') }}</a>
    </nav>
    <div id="status" role="status" class="status" :class="{ error: status.error }">{{ status.text }}</div>
    <section class="card" id="mcp">
      <h2>{{ t('01 MCP 快速接入', '01 MCP Quick Start') }}</h2>
      <ol>
        <li>{{ t('启动 NahidaGIAStudio 并保持运行，核对下方工作区。', 'Launch NahidaGIAStudio, keep it running, and verify the workspace details below.') }}</li>
        <li>{{ t('选择客户端和配置格式，复制到对应终端或配置文件。', 'Select your client and config format, then copy it to your terminal or config file.') }}</li>
        <li>{{ t('运行握手自检，在外部客户端重新加载并确认 NahidaGIAStudio 工具可用。', 'Run the handshake self-test, reload your external client, and confirm NahidaGIAStudio tools appear.') }}</li>
        <li>{{ t('发送开场指令，从需求，平面和增量搭建推进到静态校验导出。', 'Send the kickstart prompt to go from brief and floor plan to incremental building, validation, and export.') }}</li>
      </ol>
      <McpHub guide :notify="notify" />
      <details>
        <summary>{{ t('连接与导出故障排查', 'Connection & Export Troubleshooting') }}</summary>
        <ul>
          <li>{{ t('桌面发行版的脚本在 bin/mcp_server.py，源码版在 backend/mcp_server.py。检查配置中 Python 与脚本的绝对路径。', 'The desktop package uses bin/mcp_server.py while source builds use backend/mcp_server.py. Verify absolute paths to Python and the script.') }}</li>
          <li>{{ t('多工作区启动时，保留配置中的 --data-dir。editor_status 的 dataDir 应与此处相同。', 'When running multiple workspaces, keep --data-dir in your config. editor_status dataDir should match the path shown above.') }}</li>
          <li>{{ t('遇到 409，重新 scene_get，将原意合并到最新节点，再用新 revision 提交。', 'On 409 conflicts, call scene_get again, merge your edits onto the latest nodes, and resubmit with the new revision.') }}</li>
          <li>{{ t('遇到 422，查看 blocked 中的资产。核实真实模板编号，隐藏该对象或换用已绑定模型。', 'On 422 export errors, inspect the blocked list: bind a verified template ID, hide the object, or swap to a bound model.') }}</li>
          <li>{{ t('旋转子物件叠加非等比父缩放可能产生剪切。恢复父组等比缩放或拆分后调整，再执行 scene_validate。', 'Rotated children under non-uniform parent scale can cause shear. Restore uniform parent scale or ungroup before running scene_validate.') }}</li>
        </ul>
      </details>
    </section>
    <section class="card" id="mcp-tools">
      <h2>{{ t('02 工具与增量协议', '02 Tools & Patch Protocol') }}</h2>
      <p>
        {{
          t(
            '用 catalog_inspect 核对占地，再让 scene_patch 只提交这次修改的节点。其他人的编辑受 revision 保护。工程采用右手 Y-UP，X/Z 为水平面，Y 为高度。工具箱放置会对齐模型脚点，补丁坐标指定模型原点，GIA 导出自动转换到游戏左手系。',
            'Use catalog_inspect to check footprints, then submit only modified nodes with scene_patch. Concurrent edits are protected by revision numbers. Projects use right-handed Y-up coordinates (X/Z horizontal, Y height); toolbox placement aligns the model base, patch coordinates specify the origin, and GIA export converts to the game left-handed system automatically.',
          )
        }}
      </p>
      <h3>{{ t('打开和切换场景', 'Opening & Switching Scenes') }}</h3>
      <p>
        {{
          t(
            '在文件 > 打开工程 / GIA 中多选文件，或将多个文件拖入视口。每个工程，GIA 或导出 ZIP 都在单独的文档标签中打开。点标签，窗口切换器或按 Alt+1 至 Alt+9 切换。MCP 默认跟随活动标签，请用 scene_get 核对 activeSceneId 和 revision。',
            'Select multiple files in File > Open Project / GIA or drag them onto the viewport. Each project, GIA, or export ZIP opens in its own tab. Switch tabs via the tab bar, switcher menu, or Alt+1 through Alt+9. MCP targets the active tab by default — check activeSceneId and revision via scene_get.',
          )
        }}
      </p>
      <p>
        {{
          t(
            'GIA 导入会解析实体，自定义预制体和装饰物。在右侧资源管理器选择地形可查看地形和池塘水面。选择 场景效果，在属性中切换工作室默认，晴朗昼景，夕照暖阳，静谧夜色，或调整灯光辉光与网格。',
            'GIA import parses entities, custom prefabs, and decorations. Select Terrain in Explorer to inspect terrain and water surfaces. Select Scene Effects to switch between Studio Default, Clear Daylight, Warm Sunset, and Quiet Night presets, or toggle lamp glow and grid.',
          )
        }}
      </p>
    </section>
    <BriefSection /><WorkflowSection />
    <section id="courtyard" class="card">
      <h2>{{ t('05 四合院示例', '05 Courtyard Example') }}</h2>
      <p>
        {{
          t(
            '先确认是展示还是解谜，玩家镜头，规模与参考，再拆成围合，轴线，正房，两翼，入院转折和院心留白。先验证空间关系，再选真实资产。',
            'Confirm whether the level is showcase or puzzle, camera type, scale, and references first, then break it into enclosure, axis, main hall, side wings, entry screen, and central open space before picking native assets.',
          )
        }}
      </p>
      <img
        class="plan"
        src="/tutorial/images/courtyard-plan.svg"
        :alt="t('32乘40米的四合院二维占地与游览动线示例', '32x40m courtyard 2D footprint and sightseeing path diagram')"
      />
      <p class="note">
        {{
          t(
            '规划符号不是最终模型，尺寸只是起点，门洞，朝向，相机和碰撞需在千星实机复核。内置离线村庄规则不会自动生成这张院落平面。',
            'Diagram symbols are placeholders and dimensions are starting points — verify doorways, orientation, camera clearance, and collision in Miliastra.',
          )
        }}
      </p>
      <a href="/tutorial/四合院示例.md" target="_blank" rel="noreferrer">{{ t('查看完整四合院案例', 'View Full Courtyard Case Study') }}</a>
    </section>
    <ManualSection />
    <footer>
      {{
        t(
          '原生完整资产优先 | 固定布景静态导出 | 地形，游戏灯光，交互和官方负载在千星内落实与验证',
          'Native full assets first | Static export for fixed scenery | Verify terrain, in-game lighting, interactions, and official load in Miliastra',
        )
      }}
    </footer>
  </main>
</template>
