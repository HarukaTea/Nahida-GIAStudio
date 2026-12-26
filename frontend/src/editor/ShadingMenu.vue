<script setup lang="ts">
import { vMenu } from './menu'
import { engine, shadingOptions, project, setAtmosphere } from './useEditorStore'
import { atmosphereNames, usesSceneLighting } from '../three/scene-effects'
import type { AtmosphereMode } from '../types'
</script>
<template>
  <div id="shading-menu" class="studio-menu" v-menu popover aria-label="视图着色选项">
    <label data-for="wireframe" :hidden="shadingOptions.mode !== 'wireframe'"
      ><input
        type="checkbox"
        data-option="xray"
        v-model="shadingOptions.xray"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      />透视线框</label
    >
    <label data-for="solid" :hidden="shadingOptions.mode !== 'solid'"
      >颜色<select
        data-option="color"
        v-model="shadingOptions.color"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      >
        <option value="studio">工作室单色</option>
        <option value="object">物件颜色</option>
      </select></label
    >
    <label data-for="solid" :hidden="shadingOptions.mode !== 'solid'"
      ><input
        type="checkbox"
        data-option="cavity"
        v-model="shadingOptions.cavity"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      />轮廓增强</label
    >
    <label data-for="material" :hidden="shadingOptions.mode !== 'material'"
      >材质预览环境<select
        data-option="lookdev"
        v-model="shadingOptions.lookdev"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      >
        <option value="studio">标准工作室</option>
        <option value="bright">明亮户外</option>
        <option value="contrast">高对比度</option>
      </select></label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="outline"
        v-model="shadingOptions.outline"
        @change="engine?.refreshShading(false)"
      />轮廓线</label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="bloom"
        :checked="shadingOptions.bloom !== false"
        @change="shadingOptions.bloom = ($event.target as HTMLInputElement).checked; engine?.refreshShading(false)"
      />泛光与光束</label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="wind"
        :checked="shadingOptions.wind !== false"
        @change="shadingOptions.wind = ($event.target as HTMLInputElement).checked; engine?.refreshShading(false)"
      />植被风动</label
    >
    <label data-for="rendered" :hidden="!usesSceneLighting(shadingOptions.mode)"
      ><input
        type="checkbox"
        data-option="shadows"
        v-model="shadingOptions.shadows"
        @change="engine?.refreshShading(false)"
      />阴影</label
    >
    <label
      >场景光照预设<select
        id="shading-atmosphere"
        :value="project.settings.atmosphere"
        @change="setAtmosphere(($event.target as HTMLSelectElement).value as AtmosphereMode)"
      >
        <option v-for="(name, k) in atmosphereNames" :key="k" :value="k">{{ name }}</option>
      </select></label
    >
  </div>
</template>
