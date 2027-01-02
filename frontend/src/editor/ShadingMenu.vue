<script setup lang="ts">
import { vMenu } from './menu'
import { engine, shadingOptions, project, setAtmosphere } from './useEditorStore'
import { atmosphereNames, usesSceneLighting } from '../three/scene-effects'
import { t } from '../i18n'
import type { AtmosphereMode } from '../types'
</script>
<template>
  <div id="shading-menu" class="studio-menu" v-menu popover :aria-label="t('视图着色选项', 'Viewport shading options')">
    <label data-for="wireframe" :hidden="shadingOptions.mode !== 'wireframe'"
      ><input
        type="checkbox"
        data-option="xray"
        v-model="shadingOptions.xray"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      />{{ t('透视线框', 'X-Ray Wireframe') }}</label
    >
    <label data-for="solid" :hidden="shadingOptions.mode !== 'solid'"
      >{{ t('颜色', 'Color') }}<select
        data-option="color"
        v-model="shadingOptions.color"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      >
        <option value="studio">{{ t('工作室单色', 'Studio Clay') }}</option>
        <option value="object">{{ t('物件颜色', 'Object Color') }}</option>
      </select></label
    >
    <label data-for="solid" :hidden="shadingOptions.mode !== 'solid'"
      ><input
        type="checkbox"
        data-option="cavity"
        v-model="shadingOptions.cavity"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      />{{ t('轮廓增强', 'Cavity') }}</label
    >
    <label data-for="material" :hidden="shadingOptions.mode !== 'material'"
      >{{ t('材质预览环境', 'LookDev Environment') }}<select
        data-option="lookdev"
        v-model="shadingOptions.lookdev"
        @change="engine?.refreshShading(['solid', 'wireframe'].includes(shadingOptions.mode))"
      >
        <option value="studio">{{ t('标准工作室', 'Standard Studio') }}</option>
        <option value="bright">{{ t('明亮户外', 'Bright Outdoor') }}</option>
        <option value="contrast">{{ t('高对比度', 'High Contrast') }}</option>
      </select></label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="outline"
        v-model="shadingOptions.outline"
        @change="engine?.refreshShading(false)"
      />{{ t('轮廓线', 'Outlines') }}</label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="bloom"
        :checked="shadingOptions.bloom !== false"
        @change="shadingOptions.bloom = ($event.target as HTMLInputElement).checked; engine?.refreshShading(false)"
      />{{ t('泛光与光束', 'Bloom & Rays') }}</label
    >
    <label data-for="toon" :hidden="shadingOptions.mode !== 'toon'"
      ><input
        type="checkbox"
        data-option="wind"
        :checked="shadingOptions.wind !== false"
        @change="shadingOptions.wind = ($event.target as HTMLInputElement).checked; engine?.refreshShading(false)"
      />{{ t('植被风动', 'Foliage Wind') }}</label
    >
    <label data-for="rendered" :hidden="!usesSceneLighting(shadingOptions.mode)"
      ><input
        type="checkbox"
        data-option="shadows"
        v-model="shadingOptions.shadows"
        @change="engine?.refreshShading(false)"
      />{{ t('阴影', 'Shadows') }}</label
    >
    <label
      >{{ t('场景光照预设', 'Lighting Preset') }}<select
        id="shading-atmosphere"
        :value="project.settings.atmosphere"
        @change="setAtmosphere(($event.target as HTMLSelectElement).value as AtmosphereMode)"
      >
        <option v-for="(name, k) in atmosphereNames" :key="k" :value="k">{{ name }}</option>
      </select></label
    >
  </div>
</template>
