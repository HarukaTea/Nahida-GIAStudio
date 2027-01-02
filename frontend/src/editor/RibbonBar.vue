<script setup lang="ts">
import ShadingButtons from './ShadingButtons.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { computed, ref, watch } from 'vue'
import { command } from './commands'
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
import { t } from '../i18n'
const ribbon = ref<HTMLElement>()
watch(
  () => ui.ribbon,
  () => {
    if (ribbon.value) ribbon.value.scrollLeft = 0
  },
)
const movementStep = computed(() => {
  const { snap, moveStep = 1 } = project.value.settings
  // Imported projects can omit moveStep, or change snap independently of it.
  return snap || (Number.isFinite(moveStep) && moveStep > 0 && moveStep <= 100 ? moveStep : 1)
})
function snap(e: Event, key: string) {
  const f = e.target as HTMLInputElement,
    s = project.value.settings
  if (!f.reportValidity() || (f.type === 'number' && !f.value)) {
    f.value = String(key === 'move-step' ? movementStep.value : s.rotateSnap)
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
    if (key === 'snap-toggle') {
      s.moveStep = movementStep.value
      s.snap = f.checked ? s.moveStep : 0
    }
  })
}
</script>
<template>
  <div class="ribbon" ref="ribbon">
    <section id="ribbon-home" :hidden="ui.ribbon !== 'home'" role="tabpanel" aria-labelledby="tab-home">
      <div class="ribbon-group">
        <div class="commands">
          <button id="new-project" @click="command('new-project')" data-icon="new">
            <StudioIcon name="new" />{{ t('新建', 'New') }}
          </button>
          <button id="open-project" @click="command('open-project')" data-icon="folder">
            <StudioIcon name="folder" />{{ t('打开', 'Open') }}
          </button>
          <button id="import-gia" @click="command('import-gia')" data-icon="import">
            <StudioIcon name="import" />{{ t('导入 GIA', 'Import GIA') }}
          </button>
          <button
            id="duplicate"
            :disabled="!selectedNodes.length"
            @click="command('duplicate')"
            data-icon="copy"
          >
            <StudioIcon name="copy" />{{ t('复制', 'Duplicate') }}
          </button>
          <button
            id="delete"
            :disabled="!selectedNodes.some((n) => !n.locked)"
            @click="command('delete')"
            data-icon="trash"
          >
            <StudioIcon name="trash" />{{ t('删除', 'Delete') }}
          </button>
          <button id="select-all" @click="command('select-all')" data-icon="selectall">
            <StudioIcon name="selectall" />{{ t('全选', 'Select All') }}
          </button>
        </div>
        <span class="group-label">{{ t('场景', 'Scene') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button
            data-mode="select"
            :class="{ active: ui.tool === 'select' }"
            :aria-pressed="ui.tool === 'select'"
            @click="setTool('select')"
            data-icon="cursor"
            :title="t('选择 V', 'Select (V)')"
          >
            <StudioIcon name="cursor" />{{ t('选择', 'Select') }}
          </button>
          <button
            data-mode="translate"
            :class="{ active: ui.tool === 'translate' }"
            :aria-pressed="ui.tool === 'translate'"
            @click="setTool('translate')"
            data-icon="move"
            :title="t('移动 W', 'Move (W)')"
          >
            <StudioIcon name="move" />{{ t('移动', 'Move') }}
          </button>
          <button
            data-mode="scale"
            :class="{ active: ui.tool === 'scale' }"
            :aria-pressed="ui.tool === 'scale'"
            @click="setTool('scale')"
            data-icon="scale"
            :title="t('缩放 R', 'Scale (R)')"
          >
            <StudioIcon name="scale" />{{ t('缩放', 'Scale') }}
          </button>
          <button
            data-mode="rotate"
            :class="{ active: ui.tool === 'rotate' }"
            :aria-pressed="ui.tool === 'rotate'"
            @click="setTool('rotate')"
            data-icon="rotate"
            :title="t('旋转 E', 'Rotate (E)')"
          >
            <StudioIcon name="rotate" />{{ t('旋转', 'Rotate') }}
          </button>
          <button
            id="view-move"
            :class="{ active: ui.moving }"
            @click="command('view-move')"
            data-icon="pan"
            :title="t('视角移动 G', 'View Move (G)')"
          >
            <StudioIcon name="pan" />{{ t('视角移动', 'View Move') }}
          </button>
        </div>
        <span class="group-label">{{ t('工具', 'Tools') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <div class="split-button">
            <button data-part="10009001" @click="placeAsset('10009001')" data-icon="part" :title="t('插入长方体', 'Insert Box')">
              <StudioIcon name="part" />{{ t('部件', 'Part') }}</button
            ><button
              id="part-picker"
              popovertarget="part-menu"
              aria-haspopup="menu"
              :aria-label="t('选择部件形状', 'Choose primitive shape')"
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
            <StudioIcon name="toolbox" />{{ t('工具箱', 'Toolbox') }}
          </button>
        </div>
        <span class="group-label">{{ t('插入', 'Insert') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button
            id="group"
            :disabled="selectedNodes.length < 2 || selectedNodes.some((n) => n.locked)"
            @click="command('group')"
            data-icon="group"
          >
            <StudioIcon name="group" />{{ t('组合', 'Group') }}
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
            <StudioIcon name="ungroup" />{{ t('拆分', 'Ungroup') }}
          </button>
        </div>
        <span class="group-label">{{ t('模型组合', 'Groups') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
            <StudioIcon name="link" />{{ t('MCP 接入', 'MCP Setup') }}
          </button>
          <button
            id="export-glb"
            :disabled="ui.exportingGlb"
            @click="command('export-glb')"
            data-icon="export"
          >
            <StudioIcon name="export" />{{ t('导出 GLB', 'Export GLB') }}
          </button>
        </div>
        <span class="group-label">{{ t('协作与导出', 'Collab & Export') }}</span>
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
              />{{ t('旋转', 'Rotate') }}</label
            ><input
              id="rotate-step"
              :value="project.settings.rotateSnap"
              @change="snap($event, 'rotate-step')"
              type="number"
              min="1"
              max="180"
              :aria-label="t('旋转吸附步长', 'Rotation snap step')"
            /><small>{{ t('度', '°') }}</small
            ><label
              ><input
                id="snap-toggle"
                :checked="!!project.settings.snap"
                @change="snap($event, 'snap-toggle')"
                type="checkbox"
              />{{ t('移动', 'Move') }}</label
            ><input
              id="move-step"
              :value="movementStep"
              @change="snap($event, 'move-step')"
              type="number"
              list="snap-steps"
              step="any"
              min="0.001"
              max="100"
              :aria-label="t('移动吸附步长', 'Move snap step')"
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
        <span class="group-label">{{ t('对齐网格', 'Grid Snap') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <label class="ground-field"
            >{{ t('地面 Y', 'Ground Y') }}
            <input
              id="ground-height"
              :value="project.settings.groundHeight || 0"
              @change="setGround(($event.target as HTMLInputElement).valueAsNumber)"
              :aria-label="t('地面高度', 'Ground height')"
              type="number"
              step="any"
          /></label>
          <button data-command="focus" @click="command('focus')" data-icon="focus">
            <StudioIcon name="focus" />{{ t('聚焦所选', 'Focus') }}
          </button>
        </div>
        <span class="group-label">{{ t('基准面', 'Reference') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button data-part="10009001" @click="placeAsset('10009001')" data-icon="part">
            <StudioIcon name="part" />{{ t('长方体', 'Box') }}
          </button>
          <button data-part="10009002" @click="placeAsset('10009002')" data-icon="sphere">
            <StudioIcon name="sphere" />{{ t('球体', 'Sphere') }}
          </button>
          <button data-part="10009008" @click="placeAsset('10009008')" data-icon="cylinder">
            <StudioIcon name="cylinder" />{{ t('圆柱', 'Cylinder') }}
          </button>
          <button data-part="10009009" @click="placeAsset('10009009')" data-icon="cone">
            <StudioIcon name="cone" />{{ t('圆锥', 'Cone') }}
          </button>
          <button data-part="10009006" @click="placeAsset('10009006')" data-icon="pyramid">
            <StudioIcon name="pyramid" />{{ t('三棱锥', 'Pyramid') }}
          </button>
        </div>
        <span class="group-label">{{ t('快捷部件', 'Primitives') }}</span>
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
            <StudioIcon name="toolbox" />{{ t('工具箱', 'Toolbox') }}
          </button>
          <button
            data-dock="explorer"
            :class="{ active: docks.explorer }"
            :aria-pressed="docks.explorer"
            @click="toggleDock('explorer')"
            data-icon="explorer"
          >
            <StudioIcon name="explorer" />{{ t('资源管理器', 'Explorer') }}
          </button>
          <button
            data-dock="properties"
            :class="{ active: docks.properties }"
            :aria-pressed="docks.properties"
            @click="toggleDock('properties')"
            data-icon="sliders"
          >
            <StudioIcon name="sliders" />{{ t('属性', 'Properties') }}
          </button>
          <button id="reset-layout" @click="command('reset-layout')" data-icon="layout">
            <StudioIcon name="layout" />{{ t('重置布局', 'Reset Layout') }}
          </button>
        </div>
        <span class="group-label">{{ t('窗口', 'Panels') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button id="view-iso" @click="command('view-iso')" data-icon="cube">
            <StudioIcon name="cube" />{{ t('总览', 'Overview') }}
          </button>
          <button id="view-top" @click="command('view-top')" data-icon="layers">
            <StudioIcon name="layers" />{{ t('俯视', 'Top') }}
          </button>
          <button data-view="front" @click="engine?.snapView('front')" data-icon="front">
            <StudioIcon name="front" />{{ t('正视', 'Front') }}
          </button>
          <button data-view="right" @click="engine?.snapView('right')" data-icon="right">
            <StudioIcon name="right" />{{ t('右视', 'Right') }}
          </button>
          <button id="focus" @click="command('focus')" data-icon="focus" :title="t('聚焦所选 F', 'Focus Selection (F)')">
            <StudioIcon name="focus" />{{ t('聚焦', 'Focus') }}
          </button>
        </div>
        <span class="group-label">{{ t('视角', 'Camera') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <ShadingButtons labels />
        </div>
        <span class="group-label">{{ t('视图着色', 'Shading') }}</span>
      </div>
      <div class="ribbon-group">
        <div class="commands">
          <button id="scene-effects" @click="command('scene-effects')" data-icon="sun">
            <StudioIcon name="sun" />{{ t('场景效果', 'Scene FX') }}</button
          ><button
            id="grid-toggle"
            :class="{ active: project.settings.grid === true }"
            :aria-pressed="project.settings.grid === true"
            @click="command('grid-toggle')"
            data-icon="grid"
          >
            <StudioIcon name="grid" />{{ t('网格', 'Grid') }}
          </button>
        </div>
        <span class="group-label">{{ t('辅助', 'Guides') }}</span>
      </div>
    </section>
    <section id="ribbon-mcp" :hidden="ui.ribbon !== 'mcp'" role="tabpanel" aria-labelledby="tab-mcp">
      <div class="ribbon-group">
        <div class="commands">
          <button data-command="mcp-help" @click="command('mcp-help')" data-icon="link">
            <StudioIcon name="link" />{{ t('MCP 配置', 'MCP Config') }}
          </button>
          <button id="mcp-quick-test" @click="command('mcp-quick-test')" data-icon="terminal">
            <StudioIcon name="terminal" />{{ t('连接自检', 'Self-Test') }}
          </button>
        </div>
        <span class="group-label">{{ t('外部 AI 桥接', 'External AI Bridge') }}</span>
      </div>
    </section>
  </div>
</template>
