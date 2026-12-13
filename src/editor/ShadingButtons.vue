<script setup lang="ts">
import StudioIcon from '../components/StudioIcon.vue'
import { setShading, shadingNames, shadingOptions } from './useEditorStore'
import type { ShadingMode } from '../types'
import type { IconName } from '../icons/icons'
defineProps<{ labels?: boolean }>()
const icons = {
  wireframe: 'shadeWire',
  solid: 'shadeSolid',
  material: 'shadeMaterial',
  rendered: 'shadeRendered',
  toon: 'shadeToon',
} satisfies Record<ShadingMode, IconName>
</script>
<template>
  <button
    v-for="(icon, mode) in icons"
    :key="mode"
    :data-shading="mode"
    :data-icon="icon"
    :aria-label="shadingNames[mode]"
    :title="shadingNames[mode]"
    :aria-pressed="shadingOptions.mode === mode"
    @click="setShading(mode)"
  >
    <StudioIcon :name="icon" />{{ labels ? shadingNames[mode].split(' ')[0] : '' }}
  </button>
</template>
