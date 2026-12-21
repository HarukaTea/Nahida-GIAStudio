<script setup lang="ts">
import { computed, ref, triggerRef } from 'vue'
import * as THREE from 'three'
import StudioIcon from '../components/StudioIcon.vue'
import DecorationListSection from './DecorationListSection.vue'
import {
  project,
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
import type {
  CatalogAsset,
  ColorBlendMode,
  DecorationNode,
  FinishApplyMode,
  ShadingMode,
  AtmosphereMode,
} from '../types'
const search = ref(''),
  closed = ref(new Set<string>()),
  binding = ref('')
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
    title = ui.special === 'terrain' && terrain ? 'Terrain · ' + terrain.name : 'Lighting · 场景效果'
    const rows = section('effects', ui.special === 'lighting' ? '场景光照' : '地形设置')
    if (ui.special === 'lighting')
      rows.push(
        choose('视图着色 Viewport Shading', shadingOptions.value.mode, shadingNames, (v) =>
          setShading(v as ShadingMode),
        ),
      )
    rows.push(
      choose('光照预设 Atmosphere', doc.settings.atmosphere, atmosphereNames, (v) =>
        setAtmosphere(v as AtmosphereMode),
      ),
      toggle('灯光辉光 Lamp Glow', doc.settings.lampGlow !== false, (v) => (doc.settings.lampGlow = v)),
      toggle('网格 Grid', doc.settings.grid === true, (v) => (doc.settings.grid = v)),
    )
    if (terrain)
      rows.push(
        toggle('显示地形 Terrain', terrain.visible, (v) => (terrain.visible = v)),
        info('地形格', terrain.landCount + ' 陆地 / ' + terrain.waterCount + ' 水域'),
      )
    const g = doc.giaSource
    if (g)
      section(
        'gia',
        'GIA 导入信息',
        info('文件', g.filename),
        info('游戏版本', g.gameVersion),
        info('原生实体', g.entityCount),
        info('预制体', g.prefabCount),
        info('装饰物', g.decorationCount),
      )
  } else if (!ns.length) {
    title = 'Workspace'
    section(
      'workspace',
      '场景设置 Workspace',
      field('工程名称 Name', 'text', doc.name, (f) => renameProject(f.value), { aria: 'Workspace 工程名称' }),
      field(
        '地面高度 GroundHeight',
        'number',
        doc.settings.groundHeight || 0,
        (f) => setGround(Number(f.value)),
        { aria: 'Workspace 地面高度', min: -1e6, max: 1e6 },
      ),
      info('物件数 Objects', doc.nodes.length),
    )
    hint = '选择物件可编辑其属性，按住 Shift 可多选。'
  } else if (ns.length > 1) {
    title = ns.length + ' 个物件'
    hint = '已选择 ' + ns.length + ' 个物件，可整体移动、复制或组合。'
  } else {
    const n = ns[0],
      a = assets.get(n.assetId),
      custom = doc.definitions[n.assetId],
      [kind] = classFor(n.assetId)
    title = n.name
    const vectors = ([
      ['position', '位置'],
      ['rotation', '旋转'],
      ['scale', '缩放'],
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
    sections.push({ id: 'transform', name: '变换 Transform', rows: [], vectors })
    const data = section(
      'data',
      '数据 Data',
      field('名称 Name', 'text', n.name, (f) => edit(() => (n.name = f.value.slice(0, 160))), {
        aria: '物件名称',
      }),
      info('类型 ClassName', kind),
      field('图层 Layer', 'text', n.layer, (f) => edit(() => (n.layer = f.value.slice(0, 80) || '场景')), {
        aria: '分组图层',
      }),
      info('来源 AssetSource', assetSource(n.assetId)),
      info('内部名 InternalName', a?.internalName || n.assetId),
      info(
        '模板号 TemplateId',
        a && a.id !== n.assetId && /^\d+$/.test(n.assetId)
          ? n.assetId
          : a?.templateId
            ? String(a.templateId) + (a.userBinding ? ' · 用户指定' : '')
            : custom
              ? '组合展开'
              : n.assetId.startsWith('template:')
                ? n.assetId.slice(9)
                : '待绑定',
      ),
    )
    if (a?.desc) data.push(info('用途说明 Description', a.desc))
    if (a?.previewNote) data.push(info('预览说明', a.previewNote))
    if (custom) {
      const c = composition(n.assetId)
      data.push(info('展开组件', c.native + ' 原生 / ' + c.primitive + ' 基元 / ' + c.unbound + ' 待绑定'))
    }
    const behavior = section(
      'behavior',
      '外观与行为 Behavior',
      toggle('显示 Visible', n.visible, (v) => (n.visible = v)),
      toggle('锁定 Locked', n.locked, (v) => (n.locked = v)),
    )
    if (custom) behavior.push(info('组件属性', '解组后可编辑各组件的碰撞、颜色材质与装饰物。'))
    else {
      behavior.push(
        toggle('碰撞 Collision', n.collision !== false, (v) => (n.collision = v)),
        toggle('攀爬 Climb', Boolean(n.climb), (v) => (n.climb = v)),
        toggle('模型可见 ModelVisible', n.modelVisible !== false, (v) => {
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
        '颜色与材质 Appearance',
        toggle('启用自定义颜色 CustomColor', colorEnabled, (on) => {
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
          toggle('覆盖装饰物颜色 ColorOverrideDecorations', Boolean(n.colorOverrideDecorations), (v) => {
            if (v) n.colorOverrideDecorations = true
            else delete n.colorOverrideDecorations
          }),
          field(
            '颜色 Color',
            'color',
            activeHex,
            (f) =>
              edit(() => {
                if (isPrim) n.color = f.value
                else n.tint = f.value
              }),
            { aria: '自定义颜色' },
          ),
          field(
            '颜色十六进制 Hex',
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
            '不透明度 (%) Opacity',
            'number',
            n.opacity ?? 100,
            (f) => edit(() => (n.opacity = Math.min(100, Math.max(0, Number(f.value))))),
            { min: 0, max: 100 },
          ),
          {
            label: '节点图颜色码 ColorCode',
            value: Number.isFinite(graphColorCode) ? graphColorCode : 0,
            copyValue: String(Number.isFinite(graphColorCode) ? graphColorCode : 0),
          },
          choose(
            '颜色叠加模式 ColorMode',
            n.colorMode || 'override',
            { override: '覆盖', multiply: '正片叠底' },
            (v) =>
              edit(() => {
                if (v === 'override') delete n.colorMode
                else n.colorMode = v as ColorBlendMode
              }),
          ),
        )
      }
      appearance.push(
        toggle('启用自定义材质 CustomMaterial', Boolean(n.customMaterialEnabled), (on) => {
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
        const fillOptions: Record<string, string> = { '6710': '冰材质', '6711': '石化材质' }
        const curFill = String(n.fillMaterial ?? 6710)
        if (!fillOptions[curFill]) fillOptions[curFill] = `材质 #${curFill}`
        appearance.push(
          toggle('覆盖装饰物材质 MaterialOverrideDecorations', Boolean(n.materialOverrideDecorations), (v) => {
            if (v) n.materialOverrideDecorations = true
            else delete n.materialOverrideDecorations
          }),
          choose('填充材质 FillMaterial', curFill, fillOptions, (v) =>
            edit(() => {
              n.fillMaterial = Number(v)
            }),
          ),
        )
      }
      appearance.push(
        toggle('启用自定义材质质感 CustomFinish', Boolean(n.customFinishEnabled), (on) => {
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
          toggle('覆盖装饰物材质质感 FinishOverrideDecorations', Boolean(n.finishOverrideDecorations), (v) => {
            if (v) n.finishOverrideDecorations = true
            else delete n.finishOverrideDecorations
          }),
          choose(
            '材质质感生效类型 FinishMode',
            n.finishMode || 'override',
            { override: '覆盖', add: '叠加' },
            (v) =>
              edit(() => {
                if (v === 'override') delete n.finishMode
                else n.finishMode = v as FinishApplyMode
              }),
          ),
          field(
            '金属度 Metallic',
            'number',
            Number(((n.metallic ?? 0) / 100).toFixed(2)),
            (f) => edit(() => (n.metallic = Math.round(Math.min(1, Math.max(0, Number(f.value))) * 10000) / 100)),
            { min: 0, max: 1, step: 0.01 },
          ),
          field(
            '平滑度 Smoothness',
            'number',
            Number(((n.smoothness ?? 0) / 100).toFixed(2)),
            (f) => edit(() => (n.smoothness = Math.round(Math.min(1, Math.max(0, Number(f.value))) * 10000) / 100)),
            { min: 0, max: 1, step: 0.01 },
          ),
        )
      }
    }
    if (a && !a.exportable) sections.push({ id: 'template', name: '千星绑定 Template', rows: [], bind: a })
  }
  return { title, hint, sections }
})
const query = computed(() => search.value.toLowerCase().trim())
const displayLabel = (label: string) => label.replace(/ [A-Za-z].*$/, '')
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
    (!!s.bind && 'gia 导出前，请填写已确认的游戏内模板编号。保存编号绑定'.includes(query.value))
  )
}
const visibleSections = computed(() => panel.value.sections.filter(visible))
function update(row: Row, e: Event) {
  const f = e.target as HTMLInputElement | HTMLSelectElement
  if (!f.reportValidity() || (row.type === 'number' && !f.value)) {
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
  const hostMat = new THREE.Matrix4().compose(
    new THREE.Vector3(...host.position),
    new THREE.Quaternion().setFromEuler(
      new THREE.Euler(
        THREE.MathUtils.degToRad(host.rotation[0]),
        THREE.MathUtils.degToRad(host.rotation[1]),
        THREE.MathUtils.degToRad(host.rotation[2]),
        'ZYX',
      ),
    ),
    new THREE.Vector3(...host.scale),
  )
  const hostInv = hostMat.clone().invert()
  const removeIds = new Set<string>()
  const additions: DecorationNode[] = []
  for (const child of ns.slice(1)) {
    const cMat = new THREE.Matrix4().compose(
      new THREE.Vector3(...child.position),
      new THREE.Quaternion().setFromEuler(
        new THREE.Euler(
          THREE.MathUtils.degToRad(child.rotation[0]),
          THREE.MathUtils.degToRad(child.rotation[1]),
          THREE.MathUtils.degToRad(child.rotation[2]),
          'ZYX',
        ),
      ),
      new THREE.Vector3(...child.scale),
    )
    const local = hostInv.clone().multiply(cMat)
    const pos = new THREE.Vector3()
    const quat = new THREE.Quaternion()
    const scl = new THREE.Vector3()
    local.decompose(pos, quat, scl)
    const eul = new THREE.Euler().setFromQuaternion(quat, 'ZYX')
    const { locked: _l, layer: _ly, decorations: _d, ...rest } = structuredClone(child)
    additions.push({
      ...rest,
      id: 'dec_' + Math.random().toString(16).slice(2, 10),
      position: [pos.x, pos.y, pos.z],
      rotation: [
        THREE.MathUtils.radToDeg(eul.x),
        THREE.MathUtils.radToDeg(eul.y),
        THREE.MathUtils.radToDeg(eul.z),
      ],
      scale: [Math.max(0.001, scl.x), Math.max(0.001, scl.y), Math.max(0.001, scl.z)],
    })
    removeIds.add(child.id)
  }
  edit(() => {
    host.decorations = [...(host.decorations ?? []), ...additions]
    project.value.nodes = project.value.nodes.filter((n) => !removeIds.has(n.id))
  })
  select([host.id])
  notify(`已将 ${additions.length} 个物件挂接为「${host.name}」的装饰物`)
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    notify(`已复制：${text}`)
  } catch {
    notify('复制失败，请手动选中复制', true)
  }
}

async function bind(a: CatalogAsset) {
  try {
    Object.assign(
      a,
      await api<CatalogAsset>('/api/bindings', { assetId: a.id, templateId: Number(binding.value) }),
    )
    binding.value = ''
    triggerRef(catalog)
    invalidateProject()
    notify('编号已绑定，请在千星中确认模型对应关系')
  } catch (e) {
    notify(messageOf(e), true)
  }
}
</script>
<template>
  <section class="panel" id="properties-panel" aria-labelledby="properties-title" :hidden="!docks.properties">
    <header class="dock-title">
      <span data-icon="sliders"><StudioIcon name="sliders" /></span>
      <h2 id="properties-title">属性 <span :title="panel.title">{{ panel.title }}</span></h2>
      <button
        class="dock-close"
        data-close="properties"
        data-icon="close"
        aria-label="关闭属性"
        @click="toggleDock('properties', false)"
      >
        <StudioIcon name="close" />
      </button>
    </header>
    <label v-if="panel.sections.length" class="search"
      ><span data-icon="search"><StudioIcon name="search" /></span
      ><input id="property-search" type="search" v-model="search" placeholder="筛选属性…" aria-label="筛选属性"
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
              ><button type="button" class="copy-mini" title="复制节点图颜色码" @click="copyText(r.copyValue)">
                <StudioIcon name="copy" /></button></span
            ><template v-else>{{ r.value }}</template>
          </span>
        </component>
        <div v-if="s.bind" class="binding-box">
          GIA 导出前，请填写已确认的游戏内模板编号。<input
            v-model="binding"
            type="number"
            placeholder="游戏内模板编号"
            aria-label="游戏内模板编号"
          /><button class="secondary" @click="bind(s.bind)">保存编号绑定</button>
        </div>
      </details>
      <DecorationListSection v-if="singleEntity && !query" :node="singleEntity" />
      <p v-if="query && panel.sections.length && !visibleSections.length" class="inspector-hint" role="status">没有匹配的属性</p>
      <p v-else-if="panel.hint && (!query || !panel.sections.length)" class="inspector-hint">{{ panel.hint }}</p>
      <button v-if="selectedNodes.length > 1" class="wide secondary" @click="groupSelection">
        保存为组合资产
      </button>
      <button v-if="canAttachAsDecorations" class="wide secondary" style="margin-top: 6px" @click="attachSelectionAsDecorations">
        将其他物件挂接为首个物件的装饰物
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
