<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { vMenu } from './menu'
import { placeAsset } from './useEditorStore'
import { t } from '../i18n'
const parts = [
  [1, t('长方体', 'Box'), 'part'],
  [2, t('球体', 'Sphere'), 'sphere'],
  [3, t('平面', 'Plane'), 'plane'],
  [8, t('圆柱', 'Cylinder'), 'cylinder'],
  [9, t('圆锥', 'Cone'), 'cone'],
  [4, t('三棱柱', 'Triangular Prism'), 'prism'],
  [5, t('五棱柱', 'Pentagonal Prism'), 'prism'],
  [6, t('三棱锥', 'Triangular Pyramid'), 'pyramid'],
  [7, t('五棱锥', 'Pentagonal Pyramid'), 'pyramid'],
  [10, t('线框长方体', 'Wireframe Box'), 'wirebox'],
  [11, t('线框圆柱', 'Wireframe Cylinder'), 'wirecylinder'],
] as const
</script>
<template>
  <div id="part-menu" class="studio-menu" v-menu popover role="menu" :aria-label="t('部件形状', 'Primitive Shapes')">
    <button
      v-for="[n, name, symbol] in parts"
      :key="n"
      role="menuitem"
      :data-part="10009000 + n"
      :data-icon="symbol"
      @click="placeAsset(String(10009000 + n))"
    >
      <StudioIcon :name="symbol" />{{ name }}
    </button>
  </div>
</template>
