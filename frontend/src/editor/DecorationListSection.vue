<script setup lang="ts">
import { computed, ref } from 'vue'
import { childTransform } from '../three/modelLibrary'
import { messageOf } from '../api/client'
import StudioIcon from '../components/StudioIcon.vue'
import { assets, catalog, edit, MAX_DECORATIONS, MAX_NODES, notify, project, uid } from './useEditorStore'
import { t } from '../i18n'
import type { ColorBlendMode, DecorationNode, FinishApplyMode, SceneNode, Vec3 } from '../types'

const props = defineProps<{
  node: SceneNode
}>()

const expandedId = ref<string>('')
const adding = ref(false)
const pickerQuery = ref('')

const decorations = computed(() => {
  // The editor mutates raw nodes in place and triggers its shallow project ref on edit.
  project.value
  return props.node.decorations?.slice() ?? []
})

const fillMaterialOptions = [
  { value: 6710, label: t('冰材质', 'Ice') },
  { value: 6711, label: t('石化材质', 'Petrified Stone') },
]

const pickerResults = computed(() => {
  const q = pickerQuery.value.trim().toLowerCase().replace(/^#/, '')
  const list = catalog.value.filter((a) => a.exportable)
  if (!q) return list.slice(0, 24)
  return list
    .filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        a.id.toLowerCase().includes(q) ||
        String(a.templateId ?? '').includes(q) ||
        a.aliases.some((x) => x.id.toLowerCase().includes(q) || x.name.toLowerCase().includes(q)) ||
        a.internalName.toLowerCase().includes(q),
    )
    .slice(0, 30)
})

function isPrimitive(assetId: string) {
  return Boolean(assets.get(assetId)?.primitive)
}

function decHasColor(d: DecorationNode) {
  return Boolean(d.color || d.tint || (d.opacity ?? 100) !== 100)
}

function decHex(d: DecorationNode) {
  return d.color || d.tint || '#ffffff'
}

function addDecoration(assetId: string) {
  const a = assets.get(assetId)
  if (!a) return
  if (decorations.value.length >= MAX_DECORATIONS)
    return notify(t('单个实体最多挂接 999 个装饰物', 'A single entity can hold at most 999 decorations'), true)
  const id = uid('dec')
  edit(() => {
    const list = props.node.decorations ?? (props.node.decorations = [])
    const item: DecorationNode = {
      id,
      assetId: a.id,
      name: t(`装饰物_${list.length + 1}`, `Decoration_${list.length + 1}`),
      position: [0, 0, 0],
      rotation: [0, 0, 0],
      scale: [1, 1, 1],
      visible: true,
      collision: true,
      climb: false,
    }
    list.push(item)
  })
  expandedId.value = id
  adding.value = false
  pickerQuery.value = ''
}

function duplicateDecoration(d: DecorationNode) {
  if (decorations.value.length >= MAX_DECORATIONS)
    return notify(t('单个实体最多挂接 999 个装饰物', 'A single entity can hold at most 999 decorations'), true)
  const id = uid('dec')
  edit(() => {
    const list = props.node.decorations ?? (props.node.decorations = [])
    const copy: DecorationNode = structuredClone(d)
    copy.id = id
    copy.name = t(`${d.name}_复制`, `${d.name}_Copy`)
    copy.position = [d.position[0] + (d.position[0] > 1e6 - 0.5 ? -0.5 : 0.5), d.position[1], d.position[2]]
    list.push(copy)
  })
  expandedId.value = id
}

function removeDecoration(id: string) {
  edit(() => {
    if (!props.node.decorations) return
    props.node.decorations = props.node.decorations.filter((d) => d.id !== id)
    if (!props.node.decorations.length) delete props.node.decorations
  })
  if (expandedId.value === id) expandedId.value = ''
}

function detachDecoration(d: DecorationNode) {
  const p = props.node
  if (p.locked) return notify(t('请先解锁父物件', 'Unlock the parent object first'), true)
  if (project.value.nodes.length >= MAX_NODES) return notify(t('已达到场景物件上限', 'Scene object limit reached'), true)
  let newNode: SceneNode
  try {
    newNode = {
      ...structuredClone(d),
      id: uid(),
      visible: p.visible && d.visible,
      layer: p.layer,
      locked: false,
      ...childTransform(p, d, 'world'),
    }
  } catch (error) {
    return notify(messageOf(error), true)
  }
  edit(() => {
    project.value.nodes.push(newNode)
    if (props.node.decorations) {
      props.node.decorations = props.node.decorations.filter((item) => item.id !== d.id)
      if (!props.node.decorations.length) delete props.node.decorations
    }
  })
  notify(t(`已将装饰物 ${d.name} 拆出为独立物件`, `Detached decoration ${d.name} into a standalone object`))
}

function readNumber(input: HTMLInputElement, previous: number) {
  const value = input.valueAsNumber
  if (Number.isFinite(value)) return value
  input.value = String(previous)
  return undefined
}

function setAxis(d: DecorationNode, key: 'position' | 'rotation' | 'scale', idx: number, input: HTMLInputElement) {
  const num = readNumber(input, Number(d[key][idx].toFixed(3)))
  if (num === undefined) return
  const clamped = key === 'scale' ? Math.min(1e4, Math.max(0.001, num)) : Math.min(1e6, Math.max(-1e6, num))
  edit(() => {
    const next = [...d[key]] as Vec3
    next[idx] = clamped
    d[key] = next
  })
}

function toggleColor(d: DecorationNode, enabled: boolean) {
  edit(() => {
    if (enabled) {
      if (isPrimitive(d.assetId)) d.color = d.color || '#ffeaa7'
      else d.tint = d.tint || '#ffeaa7'
      if (d.opacity === undefined) d.opacity = 100
    } else {
      delete d.color
      delete d.tint
      delete d.opacity
      delete d.colorMode
    }
  })
}

function setColorHex(d: DecorationNode, hex: string) {
  if (!/^#[0-9a-fA-F]{6}$/.test(hex)) return
  edit(() => {
    if (isPrimitive(d.assetId)) d.color = hex
    else d.tint = hex
  })
}

function setColorMode(d: DecorationNode, mode: ColorBlendMode) {
  edit(() => {
    if (mode === 'override') delete d.colorMode
    else d.colorMode = mode
  })
}

function setOpacity(d: DecorationNode, input: HTMLInputElement) {
  const n = readNumber(input, d.opacity ?? 100)
  if (n === undefined) return
  edit(() => {
    d.opacity = Math.min(100, Math.max(0, n))
  })
}

function toggleMaterial(d: DecorationNode, enabled: boolean) {
  edit(() => {
    if (enabled) {
      d.customMaterialEnabled = true
      if (!d.fillMaterial) d.fillMaterial = 6710
    } else {
      delete d.customMaterialEnabled
      delete d.fillMaterial
    }
  })
}

function toggleFinish(d: DecorationNode, enabled: boolean) {
  edit(() => {
    if (enabled) {
      d.customFinishEnabled = true
      if (d.metallic === undefined) d.metallic = 0
      if (d.smoothness === undefined) d.smoothness = 0
    } else {
      delete d.customFinishEnabled
      delete d.metallic
      delete d.smoothness
      delete d.finishMode
    }
  })
}

function setFinishPercent(d: DecorationNode, key: 'metallic' | 'smoothness', input: HTMLInputElement) {
  const n = readNumber(input, Number(((d[key] ?? 0) / 100).toFixed(2)))
  if (n === undefined) return
  edit(() => {
    d[key] = Math.round(Math.min(1, Math.max(0, n)) * 10000) / 100
  })
}

function setFinishMode(d: DecorationNode, mode: FinishApplyMode) {
  edit(() => {
    if (mode === 'override') delete d.finishMode
    else d.finishMode = mode
  })
}
</script>

<template>
  <details class="deco-section" data-section="decorations" open>
    <summary>
      <StudioIcon name="chevronRight" />
      <span>{{ t(`装饰物列表 (${decorations.length})`, `Decorations (${decorations.length})`) }}</span>
    </summary>

    <div class="deco-body">
      <div v-if="!decorations.length && !adding" class="deco-empty">
        {{ t('暂无挂接装饰物，可添加子装饰物或多选物件合并挂接。', 'No attached decorations. Add child decorations or multi-select objects to attach them.') }}
      </div>

      <div v-for="d in decorations" :key="d.id" class="deco-card" :class="{ open: expandedId === d.id }">
        <div class="deco-row">
          <button
            type="button"
            class="deco-toggle"
            @click="expandedId = expandedId === d.id ? '' : d.id"
          >
            <StudioIcon name="chevronRight" />
            <span class="deco-name" :title="d.name">{{ d.name }}</span>
            <small class="deco-asset">{{ assets.get(d.assetId)?.name || d.assetId }}</small>
          </button>
          <div class="deco-actions">
            <button
              type="button"
              class="mini-btn"
              :title="d.visible ? t('隐藏装饰物', 'Hide Decoration') : t('显示装饰物', 'Show Decoration')"
              @click="edit(() => (d.visible = !d.visible))"
            >
              <StudioIcon :name="d.visible ? 'eye' : 'eyeOff'" />
            </button>
            <button type="button" class="mini-btn" :title="t('复制装饰物', 'Duplicate Decoration')" @click="duplicateDecoration(d)">
              <StudioIcon name="copy" />
            </button>
            <button type="button" class="mini-btn" :title="t('拆出为独立物件', 'Detach as Object')" @click="detachDecoration(d)">
              <StudioIcon name="ungroup" />
            </button>
            <button type="button" class="mini-btn danger" :title="t('移除装饰物', 'Remove Decoration')" @click="removeDecoration(d.id)">
              <StudioIcon name="trash" />
            </button>
          </div>
        </div>

        <div v-if="expandedId === d.id" class="deco-editor">
          <label class="prop-row">
            <span class="prop-label">{{ t('名称', 'Name') }}</span>
            <span class="prop-value">
              <input
                type="text"
                :value="d.name"
                @change="edit(() => (d.name = (($event.target as HTMLInputElement).value || t('装饰物', 'Decoration')).slice(0, 160)))"
              />
            </span>
          </label>

          <div
            v-for="[key, label] in ([
              ['position', t('局部位置', 'Local Position')],
              ['rotation', t('局部旋转', 'Local Rotation')],
              ['scale', t('局部缩放', 'Local Scale')],
            ] as const)"
            :key="key"
            class="vector-row"
          >
            <span class="prop-label">{{ label }}</span>
            <div class="vector-fields">
              <label v-for="(axis, i) in ['X', 'Y', 'Z']" :key="axis" class="axis-field" :data-axis="axis">
                <span>{{ axis }}</span>
                <input
                  type="number"
                  step="any"
                  :min="key === 'scale' ? 0.001 : -1e6"
                  :max="key === 'scale' ? 1e4 : 1e6"
                  :value="Number(d[key][i].toFixed(3))"
                  @change="setAxis(d, key, i, $event.target as HTMLInputElement)"
                />
              </label>
            </div>
          </div>

          <label class="prop-row">
            <span class="prop-label">{{ t('碰撞', 'Collision') }}</span>
            <span class="prop-value">
              <input
                type="checkbox"
                :checked="d.collision !== false"
                @change="edit(() => (d.collision = ($event.target as HTMLInputElement).checked))"
              />
            </span>
          </label>
          <label class="prop-row">
            <span class="prop-label">{{ t('攀爬', 'Climbable') }}</span>
            <span class="prop-value">
              <input
                type="checkbox"
                :checked="Boolean(d.climb)"
                @change="edit(() => (d.climb = ($event.target as HTMLInputElement).checked))"
              />
            </span>
          </label>

          <label class="prop-row">
            <span class="prop-label">{{ t('自定义颜色', 'Custom Color') }}</span>
            <span class="prop-value">
              <input
                type="checkbox"
                :checked="decHasColor(d)"
                @change="toggleColor(d, ($event.target as HTMLInputElement).checked)"
              />
            </span>
          </label>
          <template v-if="decHasColor(d)">
            <label class="prop-row">
              <span class="prop-label">{{ t('颜色', 'Color') }}</span>
              <span class="prop-value">
                <input
                  type="color"
                  :value="decHex(d)"
                  @change="setColorHex(d, ($event.target as HTMLInputElement).value)"
                />
              </span>
            </label>
            <label class="prop-row">
              <span class="prop-label">{{ t('不透明度 %', 'Opacity %') }}</span>
              <span class="prop-value">
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="any"
                  :value="d.opacity ?? 100"
                  @change="setOpacity(d, $event.target as HTMLInputElement)"
                />
              </span>
            </label>
            <label class="prop-row">
              <span class="prop-label">{{ t('颜色叠加', 'Color Blend') }}</span>
              <span class="prop-value">
                <select
                  :value="d.colorMode || 'override'"
                  @change="setColorMode(d, ($event.target as HTMLSelectElement).value as ColorBlendMode)"
                >
                  <option value="override">{{ t('覆盖', 'Override') }}</option>
                  <option value="multiply">{{ t('正片叠底', 'Multiply') }}</option>
                </select>
              </span>
            </label>
          </template>

          <label class="prop-row">
            <span class="prop-label">{{ t('自定义材质', 'Custom Material') }}</span>
            <span class="prop-value">
              <input
                type="checkbox"
                :checked="Boolean(d.customMaterialEnabled)"
                @change="toggleMaterial(d, ($event.target as HTMLInputElement).checked)"
              />
            </span>
          </label>
          <label v-if="d.customMaterialEnabled" class="prop-row">
            <span class="prop-label">{{ t('填充材质', 'Fill Material') }}</span>
            <span class="prop-value">
              <select
                :value="d.fillMaterial ?? 6710"
                @change="edit(() => (d.fillMaterial = Number(($event.target as HTMLSelectElement).value)))"
              >
                <option v-for="opt in fillMaterialOptions" :key="opt.value" :value="opt.value">
                  {{ opt.label }}
                </option>
                <option
                  v-if="d.fillMaterial && !fillMaterialOptions.some((o) => o.value === d.fillMaterial)"
                  :value="d.fillMaterial"
                >
                  {{ t(`材质 #${d.fillMaterial}`, `Material #${d.fillMaterial}`) }}
                </option>
              </select>
            </span>
          </label>

          <label class="prop-row">
            <span class="prop-label">{{ t('材质质感', 'Surface Finish') }}</span>
            <span class="prop-value">
              <input
                type="checkbox"
                :checked="Boolean(d.customFinishEnabled)"
                @change="toggleFinish(d, ($event.target as HTMLInputElement).checked)"
              />
            </span>
          </label>
          <template v-if="d.customFinishEnabled">
            <label class="prop-row">
              <span class="prop-label">{{ t('生效类型', 'Apply Mode') }}</span>
              <span class="prop-value">
                <select
                  :value="d.finishMode || 'override'"
                  @change="setFinishMode(d, ($event.target as HTMLSelectElement).value as FinishApplyMode)"
                >
                  <option value="override">{{ t('覆盖', 'Override') }}</option>
                  <option value="add">{{ t('叠加', 'Add') }}</option>
                </select>
              </span>
            </label>
            <label class="prop-row">
              <span class="prop-label">{{ t('金属度', 'Metallic') }}</span>
              <span class="prop-value">
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.01"
                  :value="Number(((d.metallic ?? 0) / 100).toFixed(2))"
                  @change="setFinishPercent(d, 'metallic', $event.target as HTMLInputElement)"
                />
              </span>
            </label>
            <label class="prop-row">
              <span class="prop-label">{{ t('平滑度', 'Smoothness') }}</span>
              <span class="prop-value">
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.01"
                  :value="Number(((d.smoothness ?? 0) / 100).toFixed(2))"
                  @change="setFinishPercent(d, 'smoothness', $event.target as HTMLInputElement)"
                />
              </span>
            </label>
          </template>
        </div>
      </div>

      <div v-if="adding" class="deco-picker">
        <input
          v-model="pickerQuery"
          type="search"
          :placeholder="t('搜索可导出的模型或基元...', 'Search exportable models or primitives...')"
          :aria-label="t('搜索装饰物模型', 'Search decoration model')"
        />
        <div class="deco-picker-list">
          <button
            v-for="a in pickerResults"
            :key="a.id"
            type="button"
            class="deco-pick-item"
            @click="addDecoration(a.id)"
          >
            <span>{{ a.name }}</span>
            <small>#{{ a.templateId || a.id }}</small>
          </button>
        </div>
        <button type="button" class="secondary wide" @click="adding = false">{{ t('取消', 'Cancel') }}</button>
      </div>
      <button v-else type="button" class="secondary wide deco-add-btn" @click="adding = true">
        {{ t('+ 添加装饰物', '+ Add Decoration') }}
      </button>
    </div>
  </details>
</template>

<style scoped>
.deco-body {
  display: grid;
  gap: 6px;
  padding: 6px 8px 10px;
}
.deco-empty {
  color: var(--studio-muted);
  font-size: 11px;
  line-height: 1.5;
  padding: 2px 4px;
}
.deco-card {
  border: 1px solid var(--studio-line);
  border-radius: 5px;
  background: var(--studio-surface-2, rgba(255, 255, 255, 0.02));
  overflow: hidden;
}
.deco-row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px;
}
.deco-toggle {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 5px;
  background: transparent;
  border: 0;
  padding: 2px 0;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.deco-toggle :deep(svg) {
  width: 12px;
  height: 12px;
  flex: none;
  transition: transform 0.14s ease;
}
.deco-card.open .deco-toggle :deep(svg) {
  transform: rotate(90deg);
}
.deco-name {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.deco-asset {
  color: var(--studio-muted);
  font-size: 10px;
  margin-left: auto;
  flex-shrink: 0;
}
.deco-actions {
  display: flex;
  gap: 2px;
}
.mini-btn {
  width: 22px;
  height: 22px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  border: 0;
  background: transparent;
  color: var(--studio-secondary);
  cursor: pointer;
}
.mini-btn:hover {
  background: var(--studio-hover, rgba(255, 255, 255, 0.08));
  color: var(--studio-text);
}
.mini-btn.danger:hover {
  color: #f07b72;
}
.mini-btn :deep(svg) {
  width: 13px;
  height: 13px;
}
.deco-editor {
  border-top: 1px solid var(--studio-line);
  padding: 4px 2px 6px;
}
.deco-picker {
  display: grid;
  gap: 6px;
  padding: 6px;
  border: 1px solid var(--studio-line);
  border-radius: 5px;
}
.deco-picker input {
  width: 100%;
  box-sizing: border-box;
}
.deco-picker-list {
  max-height: 180px;
  overflow: auto;
  display: grid;
  gap: 2px;
}
.deco-pick-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 4px 6px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.deco-pick-item:hover {
  background: var(--studio-hover, rgba(255, 255, 255, 0.08));
}
.deco-pick-item small {
  color: var(--studio-muted);
  font-size: 10px;
}
.deco-add-btn {
  min-height: 28px;
  font-size: 12px;
}
</style>
