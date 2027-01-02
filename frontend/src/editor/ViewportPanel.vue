<script setup lang="ts">
import ShadingButtons from './ShadingButtons.vue'
import StudioIcon from '../components/StudioIcon.vue'
import { ref, onMounted, onBeforeUnmount } from 'vue'
import DocumentBar from './DocumentBar.vue'
import ShadingMenu from './ShadingMenu.vue'
import { engine, ui, tabs, selectedNodes, reloadRemote, saveFile, boot, stop } from './useEditorStore'
import { createViewport } from '../three/StudioViewportEngine'
import { t } from '../i18n'
const container = ref<HTMLElement>(),
  selector = ref<SVGSVGElement>()
onMounted(() => {
  try {
    engine.value = createViewport(container.value!, selector.value!)
    void boot()
  } catch {
    ui.loadingTitle = t('无法启动三维预览', 'Unable to start 3D viewport')
    ui.loadingDetail = t('浏览器需要启用 WebGL 2 与硬件加速', 'WebGL 2 and hardware acceleration are required')
  }
})
onBeforeUnmount(() => {
  stop()
  engine.value?.dispose()
  engine.value = undefined
})
</script>
<template>
  <section id="viewport-wrap" class="viewport-wrap" :aria-label="t('三维场景编辑区', '3D Scene Viewport')">
    <DocumentBar />
    <div id="viewport" ref="container">
      <div id="viewport-shading" role="group" :aria-label="t('视图着色', 'Viewport shading')">
        <ShadingButtons />
        <button
          id="shading-options"
          data-icon="chevronDown"
          popovertarget="shading-menu"
          :aria-label="t('视图着色选项', 'Viewport shading options')"
          :title="t('视图着色选项', 'Viewport shading options')"
        >
          <StudioIcon name="chevronDown" />
        </button>
      </div>
      <ShadingMenu />
      <svg id="view-selector" ref="selector" viewBox="0 0 78 78" :aria-label="t('视角选择器', 'View orientation gizmo')"></svg>
      <button id="gizmo-iso" @click="engine?.snapView('iso')" :title="t('透视', 'Perspective')" :aria-label="t('透视视角', 'Perspective view')">{{ t('透视', 'Persp') }}</button>
      <div class="loading-overlay" id="loading-overlay" :hidden="!ui.loading">
        <div class="loader"></div>
        <b>{{ ui.loadingTitle }}</b
        ><span>{{ ui.loadingDetail }}</span>
      </div>
      <div id="view-move-help" role="status" :hidden="!ui.moving">
        {{ t('视角移动 | 鼠标平移 | 滚轮推拉 | 左键确认 | Esc 取消', 'View Move | Move Mouse | Wheel Depth | Left Click Confirm | Esc Cancel') }}
      </div>
      <div id="selection-toolbar" :hidden="!selectedNodes.length || ui.moving">
        <span data-icon="cursor"><StudioIcon name="cursor" /></span
        ><span id="selection-label">{{
          selectedNodes.length === 1
            ? selectedNodes[0].name
            : t('已选 ' + selectedNodes.length + ' 个物件', `${selectedNodes.length} objects selected`)
        }}</span>
      </div>
      <div id="viewport-help" :hidden="ui.moving">
        <span>{{ t('左键选择', 'LMB Select') }}</span><span>{{ t('右键旋转', 'RMB Orbit') }}</span><span>{{ t('滚轮缩放', 'Wheel Zoom') }}</span><span>{{ t('Shift 多选', 'Shift Multi-Select') }}</span
        ><span>{{ t('G 视角移动', 'G View Move') }}</span><span>{{ t('Z 渲染模式', 'Z Shading') }}</span>
      </div>
      <div id="external-update" class="update-banner" :hidden="!tabs.get(ui.activeId)?.conflict">
        <span>{{ t('另一端已更新工程，本地还有未保存的修改。', 'Project updated externally while local unsaved edits exist.') }}</span
        ><button id="reload-remote" @click="reloadRemote">{{ t('载入远端版本', 'Load Remote') }}</button
        ><button id="download-conflict" @click="saveFile()">{{ t('保存本地副本', 'Save Local Copy') }}</button>
      </div>
    </div>
  </section>
</template>
