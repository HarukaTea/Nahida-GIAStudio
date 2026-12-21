<script setup lang="ts">
import { strokes, type IconName } from '../icons/icons'
defineProps<{ name: IconName }>()
</script>
<template>
  <svg
    viewBox="0 0 16 16"
    fill="none"
    stroke="currentColor"
    stroke-width="1.3"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path
      :d="strokes[name]"
      :fill="
        name === 'starFilled' || name === 'folder' || name === 'folderOpen' ? 'currentColor' : undefined
      "
      :fill-opacity="
        name === 'starFilled' ? 0.9 : name === 'folder' || name === 'folderOpen' ? 0.14 : undefined
      "
    />
  </svg>
</template>
