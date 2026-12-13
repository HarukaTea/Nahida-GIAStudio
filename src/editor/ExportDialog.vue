<script setup lang="ts">
import { ref, shallowRef, computed, triggerRef } from 'vue'
import { api, ApiError, messageOf } from '../api/client'
import { ui, project, assets, catalog, notify, select, showInspector } from './useEditorStore'
import type { BootPayload, ExportBlockedItem, GiaExportPayload, SceneNode } from '../types'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
const result = shallowRef<GiaExportPayload>(),
  optimized = shallowRef<GiaExportPayload>(),
  antiZFight = ref(false),
  blocked = shallowRef<ExportBlockedItem[]>([]),
  error = ref(''),
  terrain = ref(false)
let snapshot: typeof project.value
const download = computed(() => (antiZFight.value ? optimized.value : result.value))
const risk = computed(() => download.value?.report.antiZFight)
const isStatic = computed(() => result.value?.report.exportMode === 'static_entities')
const counts = computed(() => {
  const r = result.value?.report
  if (!r) return []
  return [
    [r.visibleObjects, '可见场景物件'],
    [
      isStatic.value ? (r.staticEntities ?? r.checks.entities ?? r.expandedComponents) : r.expandedComponents,
      isStatic.value ? '独立静态单位' : '原生装饰组件',
    ],
    [r.checks.parents || 0, isStatic.value ? '动态父实体' : '场景分组'],
  ]
})
async function run() {
  if (ui.exportingGia) return
  ui.exportingGia = true
  blocked.value = []
  error.value = ''
  result.value = undefined
  optimized.value = undefined
  antiZFight.value = false
  try {
    snapshot = structuredClone(project.value)
    terrain.value = !!snapshot.terrain
    const missing: ExportBlockedItem[] = []
    let visited = 0
    function visit(n: SceneNode, id: string, parent: string) {
      if (!n.visible || ++visited > 40000) return
      const name = parent + n.name,
        d = snapshot.definitions[n.assetId]
      if (d) for (const child of d.components) visit(child, id, name + ' / ')
      else if (!n.assetId.startsWith('template:') && !assets.get(n.assetId)?.exportable)
        missing.push({ id, name, assetId: n.assetId })
    }
    for (const n of snapshot.nodes) visit(n, n.id, '')
    if (missing.length && visited <= 40000) {
      const live = await api<BootPayload>('/api/boot')
      for (const a of live.catalog) {
        const local = assets.get(a.id)
        if (local && !local.exportable && a.exportable) Object.assign(local, a)
      }
      triggerRef(catalog)
      const items = missing.filter((n) => !assets.get(n.assetId)?.exportable)
      if (items.length)
        throw new ApiError(422, {
          error: '可见物件缺少游戏内模板编号，请先在属性中保存编号绑定。',
          blocked: items,
        })
    }
    result.value = await api<GiaExportPayload>('/api/export', { project: snapshot })
    notify('GIA 文件回读检查通过 · ' + counts.value.map(([v, t]) => v + ' ' + t).join(' / '))
  } catch (e) {
    error.value = messageOf(e)
    if (e instanceof ApiError) blocked.value = e.data.blocked || []
  } finally {
    ui.exportingGia = false
  }
}
async function optimize() {
  if (!antiZFight.value || optimized.value || ui.exportingGia) return
  ui.exportingGia = true
  error.value = ''
  try {
    const payload = await api<GiaExportPayload>('/api/export', { project: snapshot, antiZFight: true })
    if (!payload.report.antiZFight) throw new Error('当前服务不支持拼模防闪烁，请重启新版编辑器。')
    optimized.value = payload
  } catch (e) {
    antiZFight.value = false
    error.value = messageOf(e)
  } finally {
    ui.exportingGia = false
  }
}
const { dialog, closed } = useDialog('export', () => void run())
function inspect() {
  select([...new Set(blocked.value.map((b) => b.id))])
  showInspector()
  dialog.value?.close()
}
</script>
<template>
  <dialog
    :ref="(el) => (dialog = el as HTMLDialogElement)"
    id="export-dialog"
    class="modal export-modal"
    @close="closed"
  >
    <form method="dialog">
      <button class="close" aria-label="关闭" data-icon="close"><StudioIcon name="close" /></button>
    </form>
    <h2>导出千星场景</h2>
    <div id="export-content">
      <p v-if="!result" class="modal-lead">{{ error || '正在展开组合、写入静态单位 GIA 并回读检查…' }}</p>
      <template v-if="blocked.length"
        ><div class="blocked-list">
          <div v-for="(b, i) in blocked.slice(0, 60)" :key="i">{{ b.name }} · {{ b.assetId }}</div>
        </div>
        <button class="secondary wide" @click="inspect">在场景中选择待绑定物件</button></template
      >
      <template v-if="result"
        ><div class="export-counts">
          <div v-for="[v, t] in counts" :key="t">
            <b>{{ v }}</b
            ><span>{{ t }}</span>
          </div>
        </div>
        <div
          v-for="label in [
            '文件头尾与长度',
            isStatic ? '原生编号与静态单位配置' : '原生编号与父子引用',
            '模板编号、颜色与世界变换回读',
          ]"
          :key="label"
          class="check-result"
        >
          {{ label }} · 通过
        </div>
        <div class="pending-note">
          文件检查已通过。千星原生编辑器实际导入、碰撞和负载仍需复验。{{
            isStatic ? ' 固定布景使用独立静态单位，不创建动态父实体。' : ''
          }}{{
            result.report.userBindings.length ? ' 此场景含用户指定的编号绑定，请同时确认模型对应关系。' : ''
          }}
        </div>
        <p v-if="terrain" class="pending-note">{{ result.report.notes.at(-1) }}</p>
        <div class="pending-note">
          <label>
            <input v-model="antiZFight" type="checkbox" :disabled="ui.exportingGia" @change="optimize" />
            <b>拼模防闪烁</b>
          </label>
          <div aria-live="polite">
            <template v-if="ui.exportingGia">正在检查共面并生成防闪烁版…</template>
            <template v-else-if="error">防闪烁版生成失败，仍可下载普通版。{{ error }}</template>
            <template v-else-if="risk">
              调整 {{ risk.adjusted }} 个组件，共面 {{ risk.before }} → {{ risk.after }} 对。
              <div>中心采样未遮挡 {{ risk.exposedBefore }} → {{ risk.exposedAfter }} 对。</div>
              <div v-if="risk.grid">
                XYZ 取整到 0.01 时，模拟未遮挡 {{ risk.grid.exposedBefore }} → {{ risk.grid.exposedAfter }} 对。
              </div>
              详见包内 export-report.json。
            </template>
            <template v-else>检查异色基元的重叠面，仅微调导出副本的长方体和棱柱。大场景可保持关闭。</template>
          </div>
        </div>
        <a v-if="download" class="download-button" :href="download.url" :download="download.filename">{{
          antiZFight ? '下载防闪烁版 .zip' : '下载场景包 .zip'
        }}</a>
        <details>
          <summary>如何导入千星奇域</summary>
          <p>
            解压后，将 .gia 放入 Beyond_Local_Export 文件夹，在千星编辑器的“资产导入导出管理 →
            加载外部资产”中载入。
            {{
              isStatic
                ? '导入独立静态单位，保留文件中各物件的位置、旋转和原缩放；没有父级，不需要改为 0.01。工程中的组合已展开。'
                : '这是旧版动态装饰物格式；按包内说明保留父级变换。'
            }}
            ZIP 内含工程、组件清单、检查报告与完整操作说明。
          </p>
        </details></template
      >
    </div>
  </dialog>
</template>
