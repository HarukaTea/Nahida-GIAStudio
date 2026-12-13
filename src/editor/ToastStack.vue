<script setup lang="ts">
import { toasts } from './useEditorStore'
</script>
<template>
  <div id="toast-stack" class="toast-stack" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast" :class="{ error: t.error }">{{ t.text }}</div>
  </div>
</template>
