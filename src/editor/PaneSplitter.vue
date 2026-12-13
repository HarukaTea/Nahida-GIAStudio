<script setup lang="ts">
import { ref, computed } from 'vue'
import { paneSizes, docks } from './useEditorStore'
const props = defineProps<{ pane: 'explorer' | 'toolbox' | 'scene'; label: string }>()
const splitter = ref<HTMLElement>(),
  dragging = ref(false)
const horizontal = computed(() => props.pane === 'explorer')
const visible = computed(() =>
  props.pane === 'toolbox'
    ? docks.toolbox
    : props.pane === 'scene'
      ? docks.explorer || docks.properties
      : docks.explorer && docks.properties,
)
let start = 0,
  size = 0
function target() {
  return document.getElementById(props.pane + '-panel')!
}
function measure() {
  return horizontal.value ? target().clientHeight : target().clientWidth
}
function resize(delta: number) {
  const min = horizontal.value ? 48 : 160,
    max = horizontal.value
      ? document.getElementById('scene-panel')!.clientHeight - 85
      : target().clientWidth + document.querySelector('.center-column')!.clientWidth - 180
  paneSizes['--' + props.pane + (horizontal.value ? '-height' : '-width')] =
    Math.max(min, Math.min(max, size + delta * (props.pane === 'scene' ? -1 : 1))) + 'px'
}
function down(e: PointerEvent) {
  if (e.button) return
  start = horizontal.value ? e.clientY : e.clientX
  size = measure()
  splitter.value!.setPointerCapture(e.pointerId)
  dragging.value = true
}
function key(e: KeyboardEvent) {
  const keys = horizontal.value ? ['ArrowUp', 'ArrowDown'] : ['ArrowLeft', 'ArrowRight']
  if (keys.includes(e.key)) {
    e.preventDefault()
    size = measure()
    resize(e.key === keys[0] ? -12 : 12)
  }
}
</script>
<template>
  <div
    ref="splitter"
    class="pane-splitter"
    :class="[{ dragging }, horizontal ? 'horizontal' : 'vertical']"
    :data-split="pane"
    role="separator"
    :hidden="!visible"
    :aria-label="label"
    :aria-orientation="horizontal ? 'horizontal' : 'vertical'"
    tabindex="0"
    @pointerdown="down"
    @pointermove="dragging && resize((horizontal ? $event.clientY : $event.clientX) - start)"
    @lostpointercapture="dragging = false"
    @keydown="key"
  />
</template>
