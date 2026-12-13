<script setup lang="ts">
import ShadingButtons from './ShadingButtons.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { ref, onMounted, onBeforeUnmount } from 'vue'
import DocumentBar from './DocumentBar.vue'
import ShadingMenu from './ShadingMenu.vue'
import { engine, ui, tabs, selectedNodes, reloadRemote, saveFile, boot, stop } from './useEditorStore'
import { createViewport } from '../three/StudioViewportEngine'
const container = ref<HTMLElement>(),
  selector = ref<SVGSVGElement>()
onMounted(() => {
  try {
    engine.value = createViewport(container.value!, selector.value!)
    void boot()
  } catch {
    ui.loadingTitle = '无法启动三维预览'
    ui.loadingDetail = '浏览器需要启用 WebGL 2 与硬件加速'
  }
})
onBeforeUnmount(() => {
  stop()
  engine.value?.dispose()
  engine.value = undefined
})
</script>
<template>
  <section id="viewport-wrap" class="viewport-wrap" aria-label="三维场景编辑区">
    <DocumentBar />
    <div id="viewport" ref="container">
      <div id="viewport-shading" role="group" aria-label="视图着色">
        <ShadingButtons />
        <button
          id="shading-options"
          data-icon="chevronDown"
          popovertarget="shading-menu"
          aria-label="视图着色选项"
          title="视图着色选项"
        >
          <StudioIcon name="chevronDown" />
        </button>
      </div>
      <ShadingMenu />
      <svg id="view-selector" ref="selector" viewBox="0 0 78 78" aria-label="视角选择器"></svg>
      <button id="gizmo-iso" @click="engine?.snapView('iso')" title="透视" aria-label="透视视角">透视</button>
      <button
        v-if="ui.hasCharacterPreview"
        id="character-preview"
        :aria-pressed="ui.character !== 'off'"
        :disabled="ui.moving"
        :title="ui.character === 'off' ? '在当前场景中试放人物，不保存或导出' : '退出人物预览 Esc'"
        @click="ui.character === 'off' ? engine?.startCharacter() : engine?.closeCharacter()"
      >
        <StudioIcon name="person" />人物预览
      </button>
      <div class="loading-overlay" id="loading-overlay" :hidden="!ui.loading">
        <div class="loader"></div>
        <b>{{ ui.loadingTitle }}</b
        ><span>{{ ui.loadingDetail }}</span>
      </div>
      <div id="view-move-help" role="status" :hidden="!ui.moving">
        视角移动 · 鼠标平移 · 滚轮推拉 · 左键确认 · Esc 取消
      </div>
      <div id="selection-toolbar" :hidden="!selectedNodes.length || ui.moving">
        <span data-icon="cursor"><StudioIcon name="cursor" /></span
        ><span id="selection-label">{{
          selectedNodes.length === 1 ? selectedNodes[0].name : '已选 ' + selectedNodes.length + ' 个物件'
        }}</span>
      </div>
      <div v-if="ui.character !== 'off' && !ui.moving" id="character-tools" role="group" aria-label="人物预览工具">
        <template v-if="ui.character === 'visible'">
          <span :title="ui.characterCredit">{{ ui.characterName }} · 仅预览</span>
          <button @click="engine?.startCharacter()">换位置</button>
          <button @click="engine?.turnCharacter(45)" title="向左旋转 45°">左转</button>
          <button @click="engine?.turnCharacter(-45)" title="向右旋转 45°">右转</button>
          <button @click="engine?.turnCharacter(180)">转身</button>
          <button @click="engine?.focusCharacter()"><StudioIcon name="focus" />聚焦人物</button>
        </template>
        <span v-else role="status">{{ ui.character === 'loading' ? '正在载入人物…' : '单击地面或平台放置人物' }}</span>
        <button @click="engine?.closeCharacter()" title="退出预览并恢复原视角"><StudioIcon name="close" />退出 Esc</button>
      </div>
      <div id="viewport-help" :hidden="ui.moving || ui.character !== 'off'">
        <span>左键选择</span><span>右键旋转</span><span>滚轮缩放</span><span>Shift 多选</span
        ><span>G 视角移动</span><span>Z 渲染模式</span>
      </div>
      <div id="external-update" class="update-banner" :hidden="!tabs.get(ui.activeId)?.conflict">
        <span>另一端已更新工程，本地还有未保存的修改。</span
        ><button id="reload-remote" @click="reloadRemote">载入远端版本</button
        ><button id="download-conflict" @click="saveFile()">保存本地副本</button>
      </div>
    </div>
  </section>
</template>
