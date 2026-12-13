<script setup lang="ts">
import { REVISION } from 'three'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
const { dialog, closed } = useDialog('help')
</script>
<template>
  <dialog
    id="help-dialog"
    :ref="(el) => (dialog = el as HTMLDialogElement)"
    class="modal help-modal"
    @close="closed"
  >
    <form method="dialog">
      <button class="close" aria-label="关闭" data-icon="close"><StudioIcon name="close" /></button>
    </form>
    <h2 id="help-title">NahidaGIAStudio</h2>
    <div id="help-content">
      <p>0.4.0 · 本机网页场景编辑器 · GPL-3.0 开源源码</p>
      <p>
        场景预览使用本机模型库。桌面版启动时可以下载模型资源包，也可使用已有素材库。默认使用千星现成完整原生资产，固定布景导出为独立静态单位。缺少匹配模型且明确允许时，才以基元组合补充独特造型。游戏资产仍保留原有权利。
      </p>
      <p>
        Vue 3 与 Three.js r{{ REVISION }}（MIT），GIA 编码与模板来自
        Ayn1631/Miliastra-Tools（GPL-3.0）。详细来源、许可和使用方式见工具目录 README.md 与 THIRD_PARTY.md。
      </p>
      <a href="https://github.com/Ayn1631/Miliastra-Tools" target="_blank" rel="noreferrer"
        >Miliastra-Tools 上游源码 ↗</a
      >
    </div>
  </dialog>
</template>
