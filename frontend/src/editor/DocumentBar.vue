<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import {
  ui,
  project,
  scenes,
  tabs,
  activateScene,
  closeScene,
  cycleScene,
  newScene,
  toolLabel,
} from './useEditorStore'
import { vMenu } from './menu'
import { t } from '../i18n'
const strip = ref<HTMLElement>()
const rows = computed(() =>
  scenes.value.map((meta) => {
    const cached = tabs.get(meta.id),
      active = meta.id === ui.activeId
    const local = active ? project.value : cached?.dirty ? cached.doc : null
    const name = local?.name ?? meta.name,
      count = local?.nodes.length ?? meta.nodeCount,
      terrain = local ? !!local.terrain : meta.hasTerrain
    const status = cached?.conflict
      ? t('保存冲突', 'Save conflict')
      : cached?.saving
        ? t('保存中', 'Saving')
        : cached?.dirty
          ? t('待保存', 'Unsaved')
          : t('已保存本机', 'Saved locally')
    return {
      id: meta.id,
      name,
      count,
      active,
      dirty: cached?.dirty,
      status,
      title: [
        name,
        t(count + ' 个物件', `${count} object${count === 1 ? '' : 's'}`),
        terrain ? t('含地形', 'With terrain') : t('无地形', 'No terrain'),
        status,
      ].join(' | '),
    }
  }),
)
function reveal() {
  const root = strip.value,
    tab = root?.querySelector('[aria-selected=true]')
  if (!root || !tab) return
  const r = root.getBoundingClientRect(),
    b = tab.getBoundingClientRect()
  if (b.right > r.right) root.scrollLeft += b.right - r.right
  else if (b.left < r.left) root.scrollLeft += b.left - r.left
}
let resize: ResizeObserver
onMounted(() => {
  resize = new ResizeObserver(reveal)
  resize.observe(strip.value!)
})
onUnmounted(() => resize.disconnect())
watch(
  () => ui.activeId,
  async () => {
    const hadFocus = strip.value?.contains(document.activeElement),
      close = document.activeElement?.classList.contains('tab-close')
    await nextTick()
    if (hadFocus)
      strip.value
        ?.querySelector<HTMLElement>('[aria-selected=true]' + (close ? ' .tab-close' : ''))
        ?.focus({ preventScroll: true })
    reveal()
  },
)
function key(e: KeyboardEvent, id: string) {
  if (e.target !== e.currentTarget || e.altKey || e.ctrlKey || e.metaKey) return
  if (['Enter', ' '].includes(e.key)) void activateScene(id)
  else if (e.key === 'Home' || e.key === 'End')
    void activateScene((e.key === 'Home' ? rows.value[0] : rows.value.at(-1)!).id)
  else if (['ArrowRight', 'ArrowLeft'].includes(e.key)) void cycleScene(e.key === 'ArrowRight' ? 1 : -1)
  else return
  e.preventDefault()
}
</script>
<template>
  <header class="document-bar">
    <div ref="strip" class="document-tabs" role="tablist" :aria-label="t('场景窗口', 'Scene tabs')">
      <div
        v-for="tab in rows"
        :key="tab.id"
        role="tab"
        class="document-tab"
        :data-scene-id="tab.id"
        :aria-label="tab.name"
        :aria-selected="tab.active"
        :title="tab.title"
        :tabindex="tab.active ? 0 : -1"
        @click="activateScene(tab.id)"
        @mousedown.middle.prevent
        @auxclick.middle.prevent="closeScene(tab.id)"
        @keydown="key($event, tab.id)"
      >
        <StudioIcon name="place" /><span class="tab-name" :id="tab.active ? 'place-name' : undefined">{{
          tab.name
        }}</span
        ><i v-if="tab.dirty" class="tab-dirty" />
        <button
          class="tab-close"
          :aria-label="t('关闭场景 ' + tab.name, 'Close scene ' + tab.name)"
          :tabindex="tab.active ? 0 : -1"
          @click.stop="closeScene(tab.id)"
        >
          <StudioIcon name="close" />
        </button>
      </div>
    </div>
    <button
      id="new-scene-tab"
      data-icon="plus"
      :aria-label="t('新建场景标签', 'New scene tab')"
      :title="t('新建场景标签', 'New scene tab')"
      @click="newScene"
    >
      <StudioIcon name="plus" />
    </button>
    <button
      id="window-switcher"
      popovertarget="window-menu"
      aria-haspopup="menu"
      :title="t('切换场景窗口 | ' + rows.length + ' 个已打开', `Switch scene tab | ${rows.length} open`)"
      :aria-label="t('切换场景窗口 | ' + rows.length + ' 个已打开', `Switch scene tab | ${rows.length} open`)"
    >
      <span id="open-scene-count">{{ rows.length }}</span
      ><span data-icon="chevronDown"><StudioIcon name="chevronDown" /></span>
    </button>
    <div id="window-menu" class="studio-menu" role="menu" v-menu popover :aria-label="t('打开的场景', 'Open scenes')">
      <button
        v-for="tab in rows"
        :key="tab.id"
        role="menuitem"
        :title="tab.title"
        @click="activateScene(tab.id)"
      >
        {{ tab.name }} | {{ t(tab.count + ' 个物件', `${tab.count} object${tab.count === 1 ? '' : 's'}`) }}{{ tab.dirty ? ' | ' + tab.status : '' }}
      </button>
    </div>
    <span id="viewport-tool">{{ toolLabel }}</span>
  </header>
</template>
