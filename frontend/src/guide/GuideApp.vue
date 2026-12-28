<script setup lang="ts">
import { onMounted } from 'vue'
import McpHub from '../components/McpHub.vue'
import BriefSection from './BriefSection.vue'
import WorkflowSection from './WorkflowSection.vue'
import ManualSection from './ManualSection.vue'
import { load, notify, status } from './progress'
onMounted(load)
</script>
<template>
  <header>
    <a class="brand" href="/"><img src="/favicon.png" alt="" />NahidaGIAStudio</a>
    <span style="display: inline-flex; align-items: center; gap: 14px">
      <a href="/">返回首页</a>
      <a href="/editor">场景编辑器</a>
      <a href="/vfx">VFX 特效预览</a>
    </span>
  </header>
  <main>
    <section class="hero">
      <div>
        <h1>MCP 接入与地编教程</h1>
        <p>
          用地编流程把一句想法，变成能规划，能搭建，能验收的关卡。先确认需求和二维平面，再制作主体与细节。
        </p>
      </div>
    </section>
    <nav class="quick">
      <a href="#mcp">01 MCP 快速接入</a><a href="#mcp-tools">02 工具与增量协议</a
      ><a href="#brief">03 关卡需求卡</a><a href="#workflow">04 九阶段制作</a
      ><a href="#courtyard">05 四合院示例</a><a href="#manual">06 完整文档</a>
    </nav>
    <div id="status" role="status" class="status" :class="{ error: status.error }">{{ status.text }}</div>
    <section class="card" id="mcp">
      <h2>01 MCP 快速接入</h2>
      <ol>
        <li>启动 NahidaGIAStudio 并保持运行，核对下方工作区。</li>
        <li>选择客户端和配置格式，复制到对应终端或配置文件。</li>
        <li>运行握手自检，在外部客户端重新加载并确认 NahidaGIAStudio 工具可用。</li>
        <li>发送开场指令，从需求，平面和增量搭建推进到静态校验导出。</li>
      </ol>
      <McpHub guide :notify="notify" />
      <details>
        <summary>连接与导出故障排查</summary>
        <ul>
          <li>桌面发行版的脚本在 bin/mcp_server.py，源码版在 backend/mcp_server.py。检查配置中 Python 与脚本的绝对路径。</li>
          <li>多工作区启动时，保留配置中的 --data-dir。editor_status 的 dataDir 应与此处相同。</li>
          <li>遇到 409，重新 scene_get，将原意合并到最新节点，再用新 revision 提交。</li>
          <li>遇到 422，查看 blocked 中的资产。核实真实模板编号，隐藏该对象或换用已绑定模型。</li>
          <li>
            旋转子物件叠加非等比父缩放可能产生剪切。恢复父组等比缩放或拆分后调整，再执行 scene_validate。
          </li>
        </ul>
      </details>
    </section>
    <section class="card" id="mcp-tools">
      <h2>02 工具与增量协议</h2>
      <p>
        用 catalog_inspect 核对占地，再让 scene_patch 只提交这次修改的节点。其他人的编辑受 revision
        保护。工程采用右手 Y-UP，X/Z 为水平面，Y 为高度。工具箱放置会对齐模型脚点，补丁坐标指定模型原点，GIA
        导出自动转换到游戏左手系。
      </p>
      <h3>打开和切换场景</h3>
      <p>
        在文件 > 打开工程 / GIA 中多选文件，或将多个文件拖入视口。每个工程，GIA 或导出 ZIP
        都在单独的文档标签中打开。点标签，窗口切换器或按 Alt+1 至 Alt+9 切换。MCP 默认跟随活动标签，请用
        scene_get 核对 activeSceneId 和 revision。
      </p>
      <p>
        GIA 导入会解析实体，自定义预制体和装饰物。在右侧资源管理器选择地形可查看地形和池塘水面。选择
        场景效果，在属性中切换工作室默认，晴朗昼景，夕照暖阳，静谧夜色，或调整灯光辉光与网格。
      </p>
    </section>
    <BriefSection /><WorkflowSection />
    <section id="courtyard" class="card">
      <h2>05 四合院示例</h2>
      <p>
        先确认是展示还是解谜，玩家镜头，规模与参考，再拆成围合，轴线，正房，两翼，入院转折和院心留白。先验证空间关系，再选真实资产。
      </p>
      <img
        class="plan"
        src="/tutorial/images/courtyard-plan.svg"
        alt="32乘40米的四合院二维占地与游览动线示例"
      />
      <p class="note">
        规划符号不是最终模型，尺寸只是起点，门洞，朝向，相机和碰撞需在千星实机复核。内置离线村庄规则不会自动生成这张院落平面。
      </p>
      <a href="/tutorial/四合院示例.md" target="_blank" rel="noreferrer">查看完整四合院案例</a>
    </section>
    <ManualSection />
    <footer>原生完整资产优先 | 固定布景静态导出 | 地形，游戏灯光，交互和官方负载在千星内落实与验证</footer>
  </main>
</template>
