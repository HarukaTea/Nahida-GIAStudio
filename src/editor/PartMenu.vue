<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { vMenu } from './menu'
import { placeAsset } from './useEditorStore'
const parts = [
  [1, '长方体', 'part'],
  [2, '球体', 'sphere'],
  [3, '平面', 'plane'],
  [8, '圆柱', 'cylinder'],
  [9, '圆锥', 'cone'],
  [4, '三棱柱', 'prism'],
  [5, '五棱柱', 'prism'],
  [6, '三棱锥', 'pyramid'],
  [7, '五棱锥', 'pyramid'],
  [10, '线框长方体', 'wirebox'],
  [11, '线框圆柱', 'wirecylinder'],
] as const
</script>
<template>
  <div id="part-menu" class="studio-menu" v-menu popover role="menu" aria-label="部件形状">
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
