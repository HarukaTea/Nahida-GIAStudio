<script setup lang="ts">
import { computed, reactive, ref, triggerRef } from 'vue'
import { childTransform } from '../three/modelLibrary'
import StudioIcon from '../components/StudioIcon.vue'
import DecorationListSection from './DecorationListSection.vue'
import {
  project,
  MAX_DECORATIONS,
  uid,
  ui,
  assets,
  catalog,
  selectedNodes,
  classFor,
  assetSource,
  composition,
  renameProject,
  setGround,
  edit,
  select,
  groupSelection,
  docks,
  toggleDock,
  shadingOptions,
  shadingNames,
  setShading,
  setAtmosphere,
  notify,
  invalidateProject,
} from './useEditorStore'
import { atmosphereNames } from '../three/scene-effects'
import { api, messageOf } from '../api/client'
import { canonicalLayer, displayLayer, isZh, t } from '../i18n'
import type {
  CatalogAsset,
  ColorBlendMode,
  DecorationNode,
  FinishApplyMode,
  ShadingMode,
  AtmosphereMode,
} from '../types'
const search = ref(''),
  closed = ref(new Set<string>())
type Value = string | number | boolean
interface Row {
  label: string
  value: Value
  type?: 'text' | 'color' | 'number' | 'checkbox' | 'select'
  aria?: string
  axis?: string
  min?: number
  max?: number
  step?: number | 'any'
  pattern?: string
  placeholder?: string
  disabled?: boolean
  copyValue?: string
  options?: Record<string, string>
  apply?: (field: HTMLInputElement | HTMLSelectElement) => void
}
interface Section {
  id: string
  name: string
  rows: Row[]
  vectors?: { label: string; axes: Row[] }[]
  bind?: CatalogAsset
}
const info = (label: string, value: Value): Row => ({ label, value })
const field = (
  label: string,
  type: Row['type'],
  value: Value,
  apply: NonNullable<Row['apply']>,
  attrs: Partial<Row> = {},
): Row => ({ label, type, value, apply, ...attrs })
const toggle = (label: string, value: boolean, save: (b: boolean) => void): Row =>
  field(label, 'checkbox', value, (f) => edit(() => save((f as HTMLInputElement).checked)))
const choose = (
  label: string,
  value: string,
  options: Record<string, string>,
  save: (v: string) => void,
): Row => field(label, 'select', value, (f) => save(f.value), { options })
const panel = computed(() => {
  const doc = project.value,
    terrain = doc.terrain,
    ns = selectedNodes.value,
    sections: Section[] = []
  function section(id: string, name: string, ...rows: Row[]) {
    sections.push({ id, name, rows })
    return rows
  }
  let title = '',
    hint = ''
  if (ui.special) {
    title = ui.special === 'terrain' && terrain ? t('地形 - ', 'Terrain - ') + terrain.name : t('场景效果', 'Scene Effects')
    const rows = section(
      'effects',
      ui.special === 'lighting' ? t('场景光照', 'Scene Lighting') : t('地形设置', 'Terrain Settings'),
    )
    if (ui.special === 'lighting')
      rows.push(
        choose(t('视图着色', 'Viewport Shading'), shadingOptions.value.mode, shadingNames, (v) =>
          setShading(v as ShadingMode),
        ),
      )
    rows.push(
      choose(t('光照预设', 'Lighting Preset'), doc.settings.atmosphere, atmosphereNames, (v) =>
        setAtmosphere(v as AtmosphereMode),
      ),
      toggle(t('灯光辉光', 'Lamp Glow'), doc.settings.lampGlow !== false, (v) => (doc.settings.lampGlow = v)),
      toggle(t('网格', 'Grid'), doc.settings.grid === true, (v) => (doc.settings.grid = v)),
    )
    if (terrain)
      rows.push(
        toggle(t('显示地形', 'Show Terrain'), terrain.visible, (v) => (terrain.visible = v)),
        info(
          t('地形格', 'Terrain Tiles'),
          t(
            terrain.landCount + ' 陆地 / ' + terrain.waterCount + ' 水域',
            `${terrain.landCount} land / ${terrain.waterCount} water`,
          ),
        ),
      )
    const g = doc.giaSource
    if (g)
      section(
        'gia',
        t('GIA 导入信息', 'GIA Import Info'),
        info(t('文件', 'File'), g.filename),
        info(t('游戏版本', 'Game Version'), g.gameVersion),
        info(t('原生实体', 'Native Entities'), g.entityCount),
        info(t('预制体', 'Prefabs'), g.prefabCount),
        info(t('装饰物', 'Decorations'), g.decorationCount),
      )
  } else if (!ns.length) {
    title = t('场景工作区', 'Workspace')
    section(
      'workspace',
      t('场景设置', 'Scene Settings'),
      field(t('工程名称', 'Project Name'), 'text', doc.name, (f) => renameProject(f.value), {
        aria: t('工程名称', 'Project Name'),
      }),
      field(
        t('地面高度', 'Ground Height'),
        'number',
        doc.settings.groundHeight || 0,
        (f) => setGround(Number(f.value)),
        { aria: t('地面高度', 'Ground Height'), min: -1e6, max: 1e6 },
      ),
      info(t('物件数', 'Objects'), doc.nodes.length),
    )
    hint = t('选择物件可编辑其属性，按住 Shift 可多选。', 'Select an object to edit its properties. Hold Shift to multi-select.')
  } else if (ns.length > 1) {
    title = t(ns.length + ' 个物件', `${ns.length} Objects`)
    hint = t(
      '已选择 ' + ns.length + ' 个物件，可整体移动，复制或组合。',
      `${ns.length} objects selected. Move, duplicate, or group them together.`,
    )
  } else {
    const n = ns[0],
      a = assets.get(n.assetId),
      custom = doc.definitions[n.assetId],
      [kind] = classFor(n.assetId)
    title = n.name
    const vectors = ([
      ['position', t('位置', 'Position')],
      ['rotation', t('旋转', 'Rotation')],
      ['scale', t('缩放', 'Scale')],
    ] as const).map(([key, label]) => ({
      label,
      axes: ['X', 'Y', 'Z'].map((axis, i) =>
        field(
          label + ' ' + axis,
          'number',
          Number(n[key][i].toFixed(3)),
          (f) => edit(() => (n[key][i] = Number(f.value))),
          {
            axis,
            min: key === 'scale' ? 0.001 : -1e6,
            max: key === 'scale' ? 1e4 : 1e6,
            disabled: n.locked,
          },
        ),
      ),
    }))
    sections.push({ id: 'transform', name: t('变换', 'Transform'), rows: [], vectors })
    const data = section(
      'data',
      t('数据', 'Data'),
      field(t('名称', 'Name'), 'text', n.name, (f) => edit(() => (n.name = f.value.slice(0, 160))), {
        aria: t('物件名称', 'Object Name'),
      }),
      info(t('类型', 'Type'), kind),
      field(
        t('图层', 'Layer'),
        'text',
        displayLayer(n.layer),
        (f) => edit(() => (n.layer = canonicalLayer(f.value).slice(0, 80))),
        { aria: t('分组图层', 'Layer') },
      ),
      info(t('来源', 'Source'), assetSource(n.assetId)),
      info(t('内部名', 'Internal Name'), a?.internalName || n.assetId),
      info(
        t('模板号', 'Template ID'),
        a?.templateId
          ? String(a.templateId) + (a.userBinding ? t('（用户指定）', ' (User Bound)') : '')
          : custom
            ? t('组合展开', 'Expanded Group')
            : n.assetId.startsWith('template:')
              ? n.assetId.slice(9)
              : t('待绑定', 'Unbound'),
      ),
    )
    if (a?.desc) data.push(info(t('用途说明', 'Description'), a.desc))
    if (a?.previewNote) data.push(info(t('预览说明', 'Preview Note'), a.previewNote))
    if (custom) {
      const c = composition(n.assetId)
      data.push(
        info(
          t('展开组件', 'Expanded Parts'),
          t(
            c.native + ' 原生 / ' + c.primitive + ' 基元 / ' + c.unbound + ' 待绑定',
            `${c.native} native / ${c.primitive} primitive / ${c.unbound} unbound`,
          ),
        ),
      )
    }
    const behavior = section(
      'behavior',
      t('外观与行为', 'Behavior'),
      toggle(t('显示', 'Visible'), n.visible, (v) => (n.visible = v)),
      toggle(t('锁定', 'Locked'), n.locked, (v) => (n.locked = v)),
    )
    if (custom)
      behavior.push(
        info(
          t('组件属性', 'Part Properties'),
          t('解组后可编辑各组件的碰撞，颜色材质与装饰物。', 'Ungroup to edit per-part collision, appearance, and decorations.'),
        ),
      )
    else {
      behavior.push(
        toggle(t('碰撞', 'Collision'), n.collision !== false, (v) => (n.collision = v)),
        toggle(t('攀爬', 'Climbable'), Boolean(n.climb), (v) => (n.climb = v)),
        toggle(t('模型可见', 'Model Visible'), n.modelVisible !== false, (v) => {
          if (v) delete n.modelVisible
          else n.modelVisible = false
        }),
      )
      const isPrim = Boolean(a?.primitive)
      const colorEnabled = Boolean(n.color || n.tint || (n.opacity ?? 100) !== 100)
      const activeHex = n.color || n.tint || '#ffffff'
      const graphColorCode = parseInt(activeHex.slice(1), 16)
      const appearance = section(
        'appearance',
        t('颜色与材质', 'Color & Material'),
        toggle(t('启用自定义颜色', 'Custom Color'), colorEnabled, (on) => {
          if (on) {
            if (isPrim) n.color = n.color || '#ffeaa7'
            else n.tint = n.tint || '#ffeaa7'
            if (n.opacity === undefined) n.opacity = 100
          } else {
            delete n.color
            delete n.tint
            delete n.opacity
            delete n.colorOverrideDecorations
            delete n.colorMode
          }
        }),
      )
      if (colorEnabled) {
        appearance.push(
          toggle(t('覆盖装饰物颜色', 'Override Decoration Color'), Boolean(n.colorOverrideDecorations), (v) => {
            if (v) n.colorOverrideDecorations = true
            else delete n.colorOverrideDecorations
          }),
          field(
            t('颜色', 'Color'),
            'color',
            activeHex,
            (f) =>
              edit(() => {
                if (isPrim) n.color = f.value
                else n.tint = f.value
              }),
            { aria: t('自定义颜色', 'Custom Color') },
          ),
          field(
            t('颜色十六进制', 'Color Hex'),
            'text',
            activeHex,
            (f) =>
              edit(() => {
                if (isPrim) n.color = f.value
                else n.tint = f.value
              }),
            { pattern: '#[0-9A-Fa-f]{6}', placeholder: '#ffffff' },
          ),
          field(
            t('不透明度 (%)', 'Opacity (%)'),
            'number',
            n.opacity ?? 100,
            (f) => edit(() => (n.opacity = Math.min(100, Math.max(0, Number(f.value))))),
            { min: 0, max: 100 },
          ),
          {
            label: t('节点图颜色码', 'Node Graph Color ID'),
            value: Number.isFinite(graphColorCode) ? graphColorCode : 0,
            copyValue: String(Number.isFinite(graphColorCode) ? graphColorCode : 0),
          },
          choose(
            t('颜色叠加模式', 'Color Blend Mode'),
            n.colorMode || 'override',
            { override: t('覆盖', 'Override'), multiply: t('正片叠底', 'Multiply') },
            (v) =>
              edit(() => {
                if (v === 'override') delete n.colorMode
                else n.colorMode = v as ColorBlendMode
              }),
          ),
        )
      }
      appearance.push(
        toggle(t('启用自定义材质', 'Custom Fill Material'), Boolean(n.customMaterialEnabled), (on) => {
          if (on) {
            n.customMaterialEnabled = true
            if (!n.fillMaterial) n.fillMaterial = 6710
          } else {
            delete n.customMaterialEnabled
            delete n.materialOverrideDecorations
            delete n.fillMaterial
          }
        }),
      )
      if (n.customMaterialEnabled) {
        const fillOptions: Record<string, string> = {
          '6710': t('冰材质', 'Ice'),
          '6711': t('石化材质', 'Petrified Stone'),
        }
        const curFill = String(n.fillMaterial ?? 6710)
        if (!fillOptions[curFill]) fillOptions[curFill] = t(`材质 #${curFill}`, `Material #${curFill}`)
        appearance.push(
          toggle(t('覆盖装饰物材质', 'Override Decoration Material'), Boolean(n.materialOverrideDecorations), (v) => {
            if (v) n.materialOverrideDecorations = true
            else delete n.materialOverrideDecorations
          }),
          choose(t('填充材质', 'Fill Material'), curFill, fillOptions, (v) =>
            edit(() => {
              n.fillMaterial = Number(v)
            }),
          ),
        )
      }
      appearance.push(
        toggle(t('启用自定义材质质感', 'Custom Surface Finish'), Boolean(n.customFinishEnabled), (on) => {
          if (on) {
            n.customFinishEnabled = true
            if (n.metallic === undefined) n.metallic = 0
            if (n.smoothness === undefined) n.smoothness = 0
          } else {
            delete n.customFinishEnabled
            delete n.finishOverrideDecorations
            delete n.finishMode
            delete n.metallic
            delete n.smoothness
          }
        }),
      )
      if (n.customFinishEnabled) {
        appearance.push(
          toggle(t('覆盖装饰物材质质感', 'Override Decoration Finish'), Boolean(n.finishOverrideDecorations), (v) => {
            if (v) n.finishOverrideDecorations = true
            else delete n.finishOverrideDecorations
          }),
          choose(
            t('材质质感生效类型', 'Finish Apply Mode'),
            n.finishMode || 'override',
            { override: t('覆盖', 'Override'), add: t('叠加', 'Add') },
            (v) =>
              edit(() => {
                if (v === 'override') delete n.finishMode
                else n.finishMode = v as FinishApplyMode
              }),
          ),
          field(
            t('金属度', 'Metallic'),
            'number',
            Number(((n.metallic ?? 0) / 100).toFixed(2)),
            (f) => edit(() => (n.metallic = Math.round(Math.min(1, Math.max(0, Number(f.value))) * 10000) / 100)),
            { min: 0, max: 1, step: 0.01 },
          ),
          field(
            t('平滑度', 'Smoothness'),
            'number',
            Number(((n.smoothness ?? 0) / 100).toFixed(2)),
            (f) => edit(() => (n.smoothness = Math.round(Math.min(1, Math.max(0, Number(f.value))) * 10000) / 100)),
            { min: 0, max: 1, step: 0.01 },
          ),
        )
      }
    }
    if (a && !a.exportable) sections.push({ id: 'template', name: t('千星绑定', 'Miliastra Binding'), rows: [], bind: a })
  }
  return { title, hint, sections }
})
const bindingTarget = computed(() => panel.value.sections.find((s) => s.bind)?.bind)
const bindingDrafts = reactive(new Map<string, string | number>())
const binding = computed<string | number>({
  get: () => bindingTarget.value ? bindingDrafts.get(bindingTarget.value.id) ?? '' : '',
  set(value) {
    if (bindingTarget.value) bindingDrafts.set(bindingTarget.value.id, value)
  },
})
const query = computed(() => search.value.toLowerCase().trim())
const displayLabel = (label: string) => (isZh ? label.replace(/ [A-Za-z].*$/, '') : label)
function matches(s: Section, row?: Row) {
  return (
    !query.value ||
    s.name.toLowerCase().includes(query.value) ||
    (!!row && (row.label + ' ' + (row.type ? '' : row.value)).toLowerCase().includes(query.value))
  )
}
function visible(s: Section) {
  return (
    matches(s) ||
    s.rows.some((r) => matches(s, r)) ||
    s.vectors?.some((v) => v.axes.some((r) => matches(s, r))) ||
    (!!s.bind &&
      t(
        'gia 导出前，请填写已确认的游戏内模板编号。保存编号绑定',
        'enter a verified in-game template id before exporting gia. save binding',
      ).includes(query.value))
  )
}
const visibleSections = computed(() => panel.value.sections.filter(visible))
function update(row: Row, e: Event) {
  const f = e.target as HTMLInputElement | HTMLSelectElement
  // An empty text input passes HTML pattern validation, but an empty tint cannot be saved.
  if (!f.reportValidity() || (!f.value && (row.type === 'number' || row.pattern))) {
    f.value = String(row.value)
    return
  }
  row.apply?.(f)
}
const singleEntity = computed(() => {
  if (ui.special || selectedNodes.value.length !== 1) return null
  const n = selectedNodes.value[0]
  return project.value.definitions[n.assetId] ? null : n
})

const canAttachAsDecorations = computed(() => {
  if (selectedNodes.value.length < 2) return false
  return selectedNodes.value.every((n) => !project.value.definitions[n.assetId])
})

function attachSelectionAsDecorations() {
  const ns = selectedNodes.value
  if (ns.length < 2) return
  const host = ns[0]
  const children = ns.slice(1)
  if (ns.some((n) => n.locked)) return notify(t('请先解锁选中的物件', 'Unlock selected objects first'), true)
  if (children.some((n) => n.decorations?.length))
    return notify(t('装饰物不能嵌套挂接，请先拆出子装饰物', 'Decorations cannot be nested. Detach child decorations first.'), true)
  if (children.some((n) => n.modelVisible === false))
    return notify(t('装饰物不支持隐藏模型，请先开启模型可见性', 'Decorations do not support hidden models. Enable Model Visible first.'), true)
  if ((host.decorations?.length ?? 0) + children.length > MAX_DECORATIONS)
    return notify(t('单个实体最多挂接 999 个装饰物', 'A single entity can hold at most 999 decorations'), true)
  const removeIds = new Set(children.map((child) => child.id))
  const additions: DecorationNode[] = []
  try {
    for (const child of children) {
      const { locked: _l, layer: _ly, decorations: _d, modelVisible: _v, ...rest } = structuredClone(child)
      additions.push({ ...rest, id: uid('dec'), ...childTransform(host, child, 'local') })
    }
  } catch (error) {
    return notify(messageOf(error), true)
  }
  edit(() => {
    host.decorations = [...(host.decorations ?? []), ...additions]
    project.value.nodes = project.value.nodes.filter((n) => !removeIds.has(n.id))
  })
  select([host.id])
  notify(
    t(
      `已将 ${additions.length} 个物件挂接为 ${host.name} 的装饰物`,
      `Attached ${additions.length} object(s) as decorations on ${host.name}`,
    ),
  )
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    notify(t(`已复制：${text}`, `Copied: ${text}`))
  } catch {
    notify(t('复制失败，请手动选中复制', 'Copy failed. Please select and copy manually.'), true)
  }
}

async function bind(a: CatalogAsset) {
  if (bindingTarget.value !== a || !binding.value)
    return notify(t('请先填写当前模型的模板编号', 'Enter a template ID for this model first'), true)
  try {
    Object.assign(
      a,
      await api<CatalogAsset>('/api/bindings', { assetId: a.id, templateId: Number(binding.value) }),
    )
    bindingDrafts.delete(a.id)
    triggerRef(catalog)
    invalidateProject()
    notify(t('编号已绑定，请在千星中确认模型对应关系', 'Template ID bound. Verify the model mapping in Miliastra.'))
  } catch (e) {
    notify(messageOf(e), true)
  }
}
</script>
<template>
  <section class="panel" id="properties-panel" aria-labelledby="properties-title" :hidden="!docks.properties">
    <header class="dock-title">
      <span data-icon="sliders"><StudioIcon name="sliders" /></span>
      <h2 id="properties-title">{{ t('属性', 'Properties') }} <span :title="panel.title">{{ panel.title }}</span></h2>
      <button
        class="dock-close"
        data-close="properties"
        data-icon="close"
        :aria-label="t('关闭属性', 'Close Properties')"
        @click="toggleDock('properties', false)"
      >
        <StudioIcon name="close" />
      </button>
    </header>
    <label v-if="panel.sections.length" class="search"
      ><span data-icon="search"><StudioIcon name="search" /></span
      ><input
        id="property-search"
        type="search"
        v-model="search"
        :placeholder="t('筛选属性...', 'Filter properties...')"
        :aria-label="t('筛选属性', 'Filter properties')"
    /></label>
    <div id="object-inspector" class="object-inspector">
      <details
        v-for="s in visibleSections"
        :key="s.id"
        :data-section="s.id"
        :open="!!query || !closed.has(s.id)"
      >
        <summary @click.prevent="closed.has(s.id) ? closed.delete(s.id) : closed.add(s.id)">
          <StudioIcon name="chevronRight" />{{ displayLabel(s.name) }}
        </summary>
        <template v-for="v in s.vectors" :key="v.label">
          <div v-if="v.axes.some((r) => matches(s, r))" class="vector-row" role="group" :aria-label="v.label">
            <span class="prop-label">{{ v.label }}</span>
            <div class="vector-fields">
              <label
                v-for="r in v.axes"
                :key="r.axis"
                class="axis-field"
                :data-axis="r.axis"
                :hidden="!matches(s, r)"
              >
                <span>{{ r.axis }}</span>
                <input
                  type="number"
                  step="any"
                  :aria-label="r.label"
                  :min="r.min"
                  :max="r.max"
                  :value="r.value"
                  :disabled="r.disabled"
                  @change="update(r, $event)"
                />
              </label>
            </div>
          </div>
        </template>
        <component :is="r.type ? 'label' : 'div'" v-for="r in s.rows" :key="r.label" class="prop-row" :hidden="!matches(s, r)">
          <span class="prop-label" :title="r.label">{{ displayLabel(r.label) }}</span>
          <span class="prop-value" :title="r.type ? undefined : String(r.value)">
            <select
              v-if="r.type === 'select'"
              :aria-label="r.aria || r.label"
              :value="r.value"
              @change="update(r, $event)"
            >
              <option v-for="(name, k) in r.options" :key="k" :value="k">{{ name }}</option>
            </select>
            <input
              v-else-if="r.type"
              :type="r.type"
              :aria-label="r.aria || r.label"
              :step="r.type === 'number' ? (r.step ?? 'any') : undefined"
              :min="r.min"
              :max="r.max"
              :pattern="r.pattern"
              :placeholder="r.placeholder"
              :disabled="r.disabled"
              :value="r.value"
              :checked="r.type === 'checkbox' && !!r.value"
              @change="update(r, $event)"
            /><span v-else-if="r.copyValue" class="copy-row"
              ><span>{{ r.value }}</span
              ><button type="button" class="copy-mini" :title="t('复制节点图颜色码', 'Copy Node Graph Color ID')" @click="copyText(r.copyValue)">
                <StudioIcon name="copy" /></button></span
            ><template v-else>{{ r.value }}</template>
          </span>
        </component>
        <div v-if="s.bind" class="binding-box">
          {{ t('GIA 导出前，请填写已确认的游戏内模板编号。', 'Enter a verified in-game template ID before exporting GIA.') }}<input
            v-model="binding"
            type="number"
            :placeholder="t('游戏内模板编号', 'In-game Template ID')"
            :aria-label="t('游戏内模板编号', 'In-game Template ID')"
          /><button class="secondary" @click="bind(s.bind)">{{ t('保存编号绑定', 'Save Binding') }}</button>
        </div>
      </details>
      <DecorationListSection v-if="singleEntity && !query" :key="singleEntity.id" :node="singleEntity" />
      <p v-if="query && panel.sections.length && !visibleSections.length" class="inspector-hint" role="status">{{ t('没有匹配的属性', 'No matching properties') }}</p>
      <p v-else-if="panel.hint && (!query || !panel.sections.length)" class="inspector-hint">{{ panel.hint }}</p>
      <button v-if="selectedNodes.length > 1" class="wide secondary" @click="groupSelection">
        {{ t('保存为组合资产', 'Save as Group Asset') }}
      </button>
      <button v-if="canAttachAsDecorations" class="wide secondary" style="margin-top: 6px" @click="attachSelectionAsDecorations">
        {{ t('将其他物件挂接为首个物件的装饰物', 'Attach Others as Decorations on First Object') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.copy-row {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.copy-mini {
  width: 20px;
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--studio-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.copy-mini:hover {
  background: var(--studio-hover, rgba(255, 255, 255, 0.08));
  color: var(--studio-text);
}
.copy-mini :deep(svg) {
  width: 12px;
  height: 12px;
}
</style>
