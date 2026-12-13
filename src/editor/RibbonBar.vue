<script setup lang="ts">
import ShadingButtons from './ShadingButtons.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { ref, watch } from 'vue'
import { command, guide } from './commands'
import {
  engine,
  ui,
  project,
  placeAsset,
  selectedNodes,
  setTool,
  docks,
  toggleDock,
  setGround,
  edit,
} from './useEditorStore'
const ribbon = ref<HTMLElement>()
watch(
  () => ui.ribbon,
  () => {
    if (ribbon.value) ribbon.value.scrollLeft = 0
  },
)
function snap(e: Event, key: string) {
  const f = e.target as HTMLInputElement,
    s = project.value.settings
  if (!f.reportValidity() || (f.type === 'number' && !f.value)) {
    f.value = String(key === 'move-step' ? s.moveStep || s.snap || 1 : s.rotateSnap)
    return
  }
  edit(() => {
    s.rotateSnapEnabled ??= !!s.snap
    if (key === 'rotate-toggle') s.rotateSnapEnabled = f.checked
    if (key === 'rotate-step') s.rotateSnap = f.valueAsNumber
    if (key === 'move-step') {
      s.moveStep = f.valueAsNumber
      if (s.snap) s.snap = s.moveStep
    }
    if (key === 'snap-toggle') s.snap = f.checked ? s.moveStep || 1 : 0
  })
}
</script>
<template>
  <div class="ribbon" ref="ribbon">
    <section id="ribbon-home" :hidden="ui.ribbon !== 'home'" role="tabpanel" aria-labelledby="tab-home">
      <div class="ribbon-group">
        <div class="commands">
          <button id="new-project" @click="command('new-project')" data-icon="new">
            <StudioIcon name="new" />新建
          </button>
          <button id="open-project" @click="command('open-project')" data-icon="folder">
            <StudioIcon name="folder" />打开
          </button>
          <button id="import-gia" @click="command('import-gia')" data-icon="import">
            <StudioIcon name="import" />导入 GIA
          </button>
          <button
            id="duplicate"
            :disabled="!selectedNodes.length"
            @click="command('duplicate')"
            data-icon="copy"
          >
            <StudioIcon name="copy" />复制
          </button>
          <button
            id="delete"
            :disabled="!selectedNodes.some((n) => !n.locked)"
            @click="command('delete')"
            data-icon="trash"
          >
            <StudioIcon name="trash" />删除
          </button>
          <button id="select-all" @click="command('select-all')" data-icon="selectall">
            <StudioIcon name="selectall" />全选
          </button>
        </div>
        <span class="group-label">场景</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button
            data-mode="select"
            :class="{ active: ui.tool === 'select' }"
            :aria-pressed="ui.tool === 'select'"
            @click="setTool('select')"
            data-icon="cursor"
            title="选择 V"
          >
            <StudioIcon name="cursor" />选择
          </button>
          <button
            data-mode="translate"
            :class="{ active: ui.tool === 'translate' }"
            :aria-pressed="ui.tool === 'translate'"
            @click="setTool('translate')"
            data-icon="move"
            title="移动 W"
          >
            <StudioIcon name="move" />移动
          </button>
          <button
            data-mode="scale"
            :class="{ active: ui.tool === 'scale' }"
            :aria-pressed="ui.tool === 'scale'"
            @click="setTool('scale')"
            data-icon="scale"
            title="缩放 R"
          >
            <StudioIcon name="scale" />缩放
          </button>
          <button
            data-mode="rotate"
            :class="{ active: ui.tool === 'rotate' }"
            :aria-pressed="ui.tool === 'rotate'"
            @click="setTool('rotate')"
            data-icon="rotate"
            title="旋转 E"
          >
            <StudioIcon name="rotate" />旋转
          </button>
          <button
            id="view-move"
            :class="{ active: ui.moving }"
            @click="command('view-move')"
            data-icon="pan"
            title="视角移动 G"
          >
            <StudioIcon name="pan" />视角移动
          </button>
        </div>
        <span class="group-label">工具</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <div class="split-button">
            <button data-part="10009001" @click="placeAsset('10009001')" data-icon="part" title="插入长方体">
              <StudioIcon name="part" />部件</button
            ><button
              id="part-picker"
              popovertarget="part-menu"
              aria-haspopup="menu"
              aria-label="选择部件形状"
              data-icon="chevronDown"
            >
              <StudioIcon name="chevronDown" />
            </button>
          </div>
          <button
            data-dock="toolbox"
            :class="{ active: docks.toolbox }"
            :aria-pressed="docks.toolbox"
            @click="toggleDock('toolbox')"
            data-icon="toolbox"
          >
            <StudioIcon name="toolbox" />工具箱
          </button>
        </div>
        <span class="group-label">插入</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button
            id="group"
            :disabled="selectedNodes.length < 2 || selectedNodes.some((n) => n.locked)"
            @click="command('group')"
            data-icon="group"
          >
            <StudioIcon name="group" />组合
          </button>
          <button
            id="ungroup"
            :disabled="
              selectedNodes.length !== 1 ||
              selectedNodes[0].locked ||
              !project.definitions[selectedNodes[0].assetId]
            "
            @click="command('ungroup')"
            data-icon="ungroup"
          >
            <StudioIcon name="ungroup" />拆分
          </button>
        </div>
        <span class="group-label">模型组合</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
            <StudioIcon name="link" />MCP 接入
          </button>
          <button
            id="export-glb"
            :disabled="ui.exportingGlb"
            @click="command('export-glb')"
            data-icon="export"
          >
            <StudioIcon name="export" />导出 GLB
          </button>
        </div>
        <span class="group-label">协作与导出</span>
      </div>
    </section>
    <section id="ribbon-model" :hidden="ui.ribbon !== 'model'" role="tabpanel" aria-labelledby="tab-model">
      <div class="ribbon-group">
        <div class="commands">
          <div class="two-rows">
            <label
              ><input
                id="rotate-toggle"
                :checked="project.settings.rotateSnapEnabled ?? !!project.settings.snap"
                @change="snap($event, 'rotate-toggle')"
                type="checkbox"
              />旋转</label
            ><input
              id="rotate-step"
              :value="project.settings.rotateSnap"
              @change="snap($event, 'rotate-step')"
              type="number"
              min="1"
              max="180"
              aria-label="旋转吸附步长"
            /><small>°</small
            ><label
              ><input
                id="snap-toggle"
                :checked="!!project.settings.snap"
                @change="snap($event, 'snap-toggle')"
                type="checkbox"
              />移动</label
            ><input
              id="move-step"
              :value="project.settings.snap || project.settings.moveStep || 1"
              @change="snap($event, 'move-step')"
              type="number"
              list="snap-steps"
              step="any"
              min="0.001"
              max="100"
              aria-label="移动吸附步长"
            /><small>m</small
            ><datalist id="snap-steps">
              <option value="0.25"></option>
              <option value="0.5"></option>
              <option value="1"></option>
              <option value="2"></option>
              <option value="4"></option>
            </datalist>
          </div>
        </div>
        <span class="group-label">对齐网格 · Snap to Grid</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <label class="ground-field"
            >地面 Y
            <input
              id="ground-height"
              :value="project.settings.groundHeight || 0"
              @change="setGround(($event.target as HTMLInputElement).valueAsNumber)"
              aria-label="地面高度"
              type="number"
              step="any"
          /></label>
          <button data-command="focus" @click="command('focus')" data-icon="focus">
            <StudioIcon name="focus" />聚焦所选
          </button>
        </div>
        <span class="group-label">基准面</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button data-part="10009001" @click="placeAsset('10009001')" data-icon="part">
            <StudioIcon name="part" />块 Part
          </button>
          <button data-part="10009002" @click="placeAsset('10009002')" data-icon="sphere">
            <StudioIcon name="sphere" />球体
          </button>
          <button data-part="10009008" @click="placeAsset('10009008')" data-icon="cylinder">
            <StudioIcon name="cylinder" />圆柱
          </button>
          <button data-part="10009009" @click="placeAsset('10009009')" data-icon="cone">
            <StudioIcon name="cone" />圆锥
          </button>
          <button data-part="10009006" @click="placeAsset('10009006')" data-icon="pyramid">
            <StudioIcon name="pyramid" />三棱锥
          </button>
        </div>
        <span class="group-label">快捷部件</span>
      </div>
    </section>
    <section id="ribbon-view" :hidden="ui.ribbon !== 'view'" role="tabpanel" aria-labelledby="tab-view">
      <div class="ribbon-group">
        <div class="commands">
          <button
            data-dock="toolbox"
            :class="{ active: docks.toolbox }"
            :aria-pressed="docks.toolbox"
            @click="toggleDock('toolbox')"
            data-icon="toolbox"
          >
            <StudioIcon name="toolbox" />工具箱
          </button>
          <button
            data-dock="explorer"
            :class="{ active: docks.explorer }"
            :aria-pressed="docks.explorer"
            @click="toggleDock('explorer')"
            data-icon="explorer"
          >
            <StudioIcon name="explorer" />资源管理器
          </button>
          <button
            data-dock="properties"
            :class="{ active: docks.properties }"
            :aria-pressed="docks.properties"
            @click="toggleDock('properties')"
            data-icon="sliders"
          >
            <StudioIcon name="sliders" />属性
          </button>
          <button id="reset-layout" @click="command('reset-layout')" data-icon="layout">
            <StudioIcon name="layout" />重置布局
          </button>
        </div>
        <span class="group-label">窗口</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button id="view-iso" @click="command('view-iso')" data-icon="cube">
            <StudioIcon name="cube" />总览
          </button>
          <button id="view-top" @click="command('view-top')" data-icon="layers">
            <StudioIcon name="layers" />俯视
          </button>
          <button data-view="front" @click="engine?.snapView('front')" data-icon="front">
            <StudioIcon name="front" />正视
          </button>
          <button data-view="right" @click="engine?.snapView('right')" data-icon="right">
            <StudioIcon name="right" />右视
          </button>
          <button id="focus" @click="command('focus')" data-icon="focus" title="聚焦所选 F">
            <StudioIcon name="focus" />聚焦
          </button>
        </div>
        <span class="group-label">视角</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <ShadingButtons labels />
        </div>
        <span class="group-label">视图着色</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button id="scene-effects" @click="command('scene-effects')" data-icon="sun">
            <StudioIcon name="sun" />场景效果</button
          ><button
            id="grid-toggle"
            :class="{ active: project.settings.grid !== false }"
            @click="command('grid-toggle')"
            data-icon="grid"
          >
            <StudioIcon name="grid" />网格
          </button>
        </div>
        <span class="group-label">辅助</span>
      </div>
    </section>
    <section id="ribbon-mcp" :hidden="ui.ribbon !== 'mcp'" role="tabpanel" aria-labelledby="tab-mcp">
      <div class="ribbon-group">
        <div class="commands">
          <button data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
            <StudioIcon name="link" />MCP 配置
          </button>
          <button id="mcp-quick-test" @click="command('mcp-quick-test')" data-icon="terminal">
            <StudioIcon name="terminal" />连接自检
          </button>
          <button id="copy-mcp-prompt" @click="command('copy-mcp-prompt')" data-icon="copy">
            <StudioIcon name="copy" />复制开场词
          </button>
        </div>
        <span class="group-label">外部 AI 桥接</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button data-guide="mcp" @click="guide('mcp')" data-icon="book">
            <StudioIcon name="book" />MCP 接入教程
          </button>
          <button data-guide="workflow" @click="guide('workflow')" data-icon="layers">
            <StudioIcon name="layers" />九阶段地编教程
          </button>
        </div>
        <span class="group-label">文档与流程</span>
      </div>
    </section>
  </div>
</template>
