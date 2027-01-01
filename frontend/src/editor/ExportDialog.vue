<script setup lang="ts">
import { ref, shallowRef, computed, triggerRef } from 'vue'
import { api, ApiError, messageOf } from '../api/client'
import { ui, project, assets, catalog, select, showInspector } from './useEditorStore'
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
const giaFile = computed(() => {
  const path = download.value?.giaUrl
  if (!path) return
  if (download.value?.giaFile) return { name: download.value.giaFile, href: path }
  // Earlier servers returned the unescaped filename in giaUrl.
  const start = path.lastIndexOf('/') + 1
  const name = path.slice(start)
  return { name, href: path.slice(0, start) + encodeURIComponent(name) }
})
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
    isStatic.value && r.decorationComponents
      ? [r.decorationComponents, '挂接装饰物']
      : [isStatic.value ? r.dynamicEntities : r.checks.parents, isStatic.value ? '动态父实体' : '场景分组'],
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
    aria-labelledby="export-title"
    @close="closed"
  >
    <form method="dialog">
      <button class="close" aria-label="关闭" data-icon="close"><StudioIcon name="close" /></button>
    </form>
    <h2 id="export-title">导出 GIA</h2>
    <div id="export-content" :aria-busy="ui.exportingGia">
      <template v-if="result">
        <dl class="export-counts">
          <div v-for="[value, label] in counts" :key="label">
            <dt>{{ label }}</dt>
            <dd>{{ value }}</dd>
          </div>
        </dl>
        <label class="export-option">
          <span>
            <b>拼模防闪烁</b>
            <small aria-live="polite">
              <template v-if="ui.exportingGia">正在生成防闪烁版...</template>
              <template v-else-if="risk?.adjusted === 0">未调整组件，检测到 {{ risk.after }} 对共面。</template>
              <template v-else-if="risk">
                已调整 {{ risk.adjusted }} 个组件，共面数由 {{ risk.before }} 变为 {{ risk.after }} 对。
              </template>
              <template v-else>微调共面且外观不同的基元，仅影响导出文件。</template>
            </small>
          </span>
          <input
            v-model="antiZFight"
            type="checkbox"
            role="switch"
            aria-label="拼模防闪烁"
            :disabled="ui.exportingGia"
            @change="optimize"
          />
        </label>
        <p v-if="error" class="export-warning" role="alert">防闪烁版生成失败，已切回普通版。{{ error }}</p>
        <p v-if="terrain" class="export-warning">GIA 不包含地形。要保留地形，请另存工程。</p>
        <div class="export-file">
          <span data-icon="meshpart"><StudioIcon name="meshpart" /></span>
          <span class="export-name">{{ giaFile?.name || '正在生成文件...' }}</span>
          <a v-if="giaFile" class="download-button" :href="giaFile.href" :download="giaFile.name" data-icon="download">
            <StudioIcon name="download" />保存 GIA
          </a>
          <button v-else class="primary" disabled>生成中...</button>
        </div>
      </template>
      <template v-else-if="error">
        <p class="export-warning" role="alert">{{ error }}</p>
        <template v-if="blocked.length">
          <div class="blocked-list">
            <div v-for="(b, i) in blocked.slice(0, 60)" :key="i">{{ b.name }} - {{ b.assetId }}</div>
          </div>
          <div class="modal-actions">
            <button class="primary" @click="inspect">在场景中选择待绑定物件</button>
          </div>
        </template>
      </template>
      <p v-else role="status">正在生成 GIA...</p>
    </div>
  </dialog>
</template>
