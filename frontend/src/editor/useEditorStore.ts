import { computed, reactive, ref, shallowReactive, shallowRef, triggerRef } from 'vue'
import { Vector3 } from 'three'
import type { StudioViewportEngine } from '../three/StudioViewportEngine'
import { childTransform, MAX_GROUP_DEPTH, modelVisualKey } from '../three/modelLibrary'
import { api, ApiError, download, safeName, messageOf } from '../api/client'
import { t } from '../i18n'
import type {
  ProjectDocument,
  SceneNode,
  SceneTabSummary,
  WorkspacePayload,
  ProjectState,
  WorkspaceSummary,
  BootPayload,
  SyncPayload,
  CatalogAsset,
  CatalogStatus,
  SpecialSelection,
  ShadingOptions,
  ShadingMode,
  ToolMode,
  Vec3,
  McpTelemetry,
  ViewportCommand,
} from '../types'
import type { IconName } from '../icons/icons'

export const MAX_NODES = 16000
export const MAX_DECORATIONS = 999
// Match the archive reader's per-file cap and the server's JSON request limit.
const MAX_PROJECT_FILE_BYTES = 32 * 1024 ** 2
const MAX_PROJECT_REQUEST_BYTES = 12_000_000
export const defaultShading: ShadingOptions = {
  mode: 'material',
  previous: 'material',
  color: 'studio',
  xray: false,
  cavity: false,
  lookdev: 'studio',
  shadows: true,
  outline: false,
  bloom: true,
  wind: true,
}
export const shadingNames = {
  wireframe: t('线框', 'Wireframe'),
  solid: t('实体', 'Solid'),
  material: t('材质预览', 'Material'),
  rendered: t('渲染', 'Rendered'),
  toon: t('原神风格', 'Cel-Shaded'),
}
export const project = shallowRef<ProjectDocument>({
  schema: 'nahidagia/1',
  name: t('载入场景...', 'Loading scene...'),
  settings: { snap: 1, rotateSnap: 15, atmosphere: 'studio' },
  nodes: [],
  definitions: {},
})
export const engine = shallowRef<StudioViewportEngine>()
export const catalog = shallowRef<CatalogAsset[]>([]),
  assets = new Map<string, CatalogAsset>(),
  catalogStatus = shallowRef<CatalogStatus>()
export const shadingOptions = ref<ShadingOptions>({ ...defaultShading })
export const selected = shallowRef(new Set<string>())
export const nodeIndex = new Map<string, SceneNode>()
export const selectedNodes = computed(() => {
  project.value
  return [...selected.value].flatMap((id) => nodeIndex.get(id) ?? [])
})
export const ui = shallowReactive({
  activeId: '',
  studioVersion: '',
  special: null as SpecialSelection,
  tool: 'translate' as ToolMode,
  ribbon: 'home',
  moving: false,
  loadStatus: '',
  loadErrors: '',
  renderStats: '',
  cameraStatus: '',
  exportingGlb: false,
  exportingGia: false,
  loading: true,
  loadingTitle: t('正在打开本机工作室', 'Opening Local Studio'),
  loadingDetail: t('读取模型目录与上次工程', 'Loading model catalog and recent project'),
  offline: false,
  dialog: '' as '' | 'mcp' | 'export' | 'help' | 'update',
  mcpTest: 0,
  projectNameEditing: false,
})
export const toolLabel = computed(
  () =>
    ({
      select: t('选择', 'Select'),
      translate: t('移动', 'Move'),
      rotate: t('旋转', 'Rotate'),
      scale: t('缩放', 'Scale'),
    })[ui.tool] +
    ' | ' +
    (project.value.settings.snap
      ? t('吸附 ' + project.value.settings.snap + ' m', `Snap ${project.value.settings.snap} m`)
      : t('自由移动', 'Free Move')),
)
export const telemetry = shallowRef<McpTelemetry>(),
  toasts = ref<{ id: number; text: string; error: boolean }[]>([])
let nextToast = 0
export function notify(text: string, error = false) {
  const id = ++nextToast
  toasts.value.push({ id, text, error })
  setTimeout(
    () => {
      toasts.value = toasts.value.filter((t) => t.id !== id)
    },
    error ? 8500 : 4000,
  )
}
const mobile = matchMedia('(max-width:700px)')
export const docks = reactive({
  toolbox: !mobile.matches,
  explorer: !mobile.matches,
  properties: !mobile.matches,
})
export type Dock = keyof typeof docks
export const paneSizes = reactive<Record<string, string>>({})
export function resetLayout() {
  for (const key in paneSizes) delete paneSizes[key]
  for (const k of Object.keys(docks) as Dock[]) docks[k] = !mobile.matches
}
export function toggleDock(name: Dock, open = !docks[name]) {
  docks[name] = open
  if (open && mobile.matches) {
    if (name === 'toolbox') docks.explorer = docks.properties = false
    else docks.toolbox = false
  }
}
export function showInspector() {
  docks.explorer = true
  toggleDock('properties', true)
}
export const scenes = shallowRef<SceneTabSummary[]>([])
interface SceneTab {
  doc: ProjectDocument
  revision: number
  version: number
  dirty: boolean
  conflict: boolean
  failed: boolean
  saving: Promise<void> | null
  timer?: number
  history: string[]
  future: string[]
  selection: Set<string>
  special: SpecialSelection
  camera?: { position: Vec3; target: Vec3 }
  shading: ShadingOptions
  closedFolders: Set<string>
  rootExpanded: boolean
}
export const tabs = shallowReactive(new Map<string, SceneTab>())
const current = () => tabs.get(ui.activeId)
export const closedFolders = shallowRef(new Set<string>()),
  rootExpanded = ref(true)
export const saveText = computed(() => {
  const t_ = current()
  return !t_
    ? t('正在连接', 'Connecting')
    : t_.failed
      ? t('保存失败', 'Save failed')
      : t_.conflict
        ? t('保存冲突', 'Conflict')
        : t_.dirty
          ? t('待保存', 'Unsaved')
          : t('已保存本机', 'Saved')
})
export function invalidateProject() {
  triggerRef(project)
}
function indexNodes() {
  nodeIndex.clear()
  for (const n of project.value.nodes) nodeIndex.set(n.id, n)
}
export function select(ids: string[], add = false, special: SpecialSelection = null) {
  engine.value?.finishViewMove(false)
  ui.special = special === 'terrain' && !project.value.terrain ? null : special
  const next = add ? new Set(selected.value) : new Set<string>()
  for (const id of ids)
    if (nodeIndex.has(id)) {
      if (add && next.has(id)) next.delete(id)
      else next.add(id)
    }
  selected.value = next
  engine.value?.updateGizmo()
  engine.value?.selectionBoxes()
}
export function inspectSpecial(s: SpecialSelection) {
  select([], false, s)
  showInspector()
}
export function remember(snapshot = project.value) {
  const tab = current()
  if (!tab) return
  tab.history = [...tab.history.slice(-59), JSON.stringify(snapshot)]
  tab.future = []
}
export function markDirty() {
  const tab = current()
  if (!tab) return
  tab.dirty = true
  tab.failed = false
  tab.version++
  invalidateProject()
  clearTimeout(tab.timer)
  const id = ui.activeId
  tab.timer = window.setTimeout(() => void saveTab(id), 700)
}
export function edit(change: () => void) {
  if (!current()) return
  engine.value?.finishViewMove(false)
  remember()
  change()
  indexNodes()
  engine.value?.syncWorld()
  engine.value?.setSnap()
  select([...selected.value], false, ui.special)
  markDirty()
}
export function renameProject(value: string) {
  const name = value.trim().slice(0, 120) || t('未命名场景', 'Untitled Scene')
  if (name !== project.value.name && current()) {
    remember()
    project.value.name = name
    markDirty()
  }
}
export function setGround(value: number) {
  if (Number.isFinite(value) && Math.abs(value) <= 1e6)
    edit(() => {
      project.value.settings.groundHeight = value
    })
  else notify(t('地面高度超出允许范围', 'Ground height is out of range'), true)
}
export function setTool(mode: ToolMode) {
  if (selected.value.size > 1 && (mode === 'rotate' || mode === 'scale'))
    return notify(t('先保存为组合，再整体旋转或缩放', 'Group the selection first to rotate or scale together'))
  ui.tool = mode
  engine.value?.updateGizmo()
}
export function setShading(mode: ShadingMode) {
  const s = shadingOptions.value
  if (s.mode === mode) return
  if (mode === 'wireframe') s.previous = s.mode
  const materials = [s.mode, mode].some((m) => m !== 'material' && m !== 'rendered')
  s.mode = mode
  engine.value?.refreshShading(materials)
}
export function setAtmosphere(mode: ProjectDocument['settings']['atmosphere']) {
  if (shadingOptions.value.mode !== 'toon') setShading('rendered')
  edit(() => {
    project.value.settings.atmosphere = mode
  })
}
function replaceDocument(doc: ProjectDocument) {
  project.value = doc
  current()!.doc = doc
  indexNodes()
  engine.value?.syncWorld(true)
  engine.value?.setSnap()
}
export function timeTravel(back: boolean) {
  const tab = current()
  if (!tab) return
  const from = back ? 'history' : 'future',
    to = back ? 'future' : 'history'
  const snapshot = tab[from].at(-1)
  if (!snapshot) return
  engine.value?.finishViewMove(false)
  tab[to] = [...tab[to], JSON.stringify(project.value)]
  tab[from] = tab[from].slice(0, -1)
  replaceDocument(JSON.parse(snapshot))
  select([...selected.value], false, ui.special)
  markDirty()
}
export const uid = (prefix = 'n') => prefix + '_' + crypto.randomUUID().slice(0, 12)
export async function placeAsset(
  id: string,
  position = new Vector3(0, project.value.settings.groundHeight || 0, 0),
) {
  const doc = project.value,
    a = assets.get(id),
    custom = doc.definitions[id]
  if (!a && !custom) return
  if (doc.nodes.length >= MAX_NODES) return notify(t('已达到场景物件上限', 'Scene object limit reached'), true)
  const snap = doc.settings.snap,
    target: Vec3 = [position.x, position.y, position.z]
  if (snap) {
    target[0] = Math.round(target[0] / snap) * snap
    target[2] = Math.round(target[2] / snap) * snap
  }
  if (!target.every((v) => Math.abs(v) <= 1_000_000)) return notify(t('位置超出允许范围', 'Position is out of bounds'), true)
  const n: SceneNode = {
    id: uid(),
    assetId: id,
    name: custom?.name ?? a!.name,
    position: target,
    rotation: [0, 0, 0],
    scale: [1, 1, 1],
    visible: true,
    locked: false,
    layer: custom
      ? '生成资产'
      : a?.tags.includes('植被')
        ? '自然'
        : a?.primitive
          ? '基元'
          : a?.tags.includes('建筑')
            ? '建筑'
            : '场景',
  }
  edit(() => {
    doc.nodes.push(n)
    selected.value = new Set([n.id])
    ui.special = null
  })
  showInspector()
  await engine.value?.alignFoot(n)
}
export function duplicate() {
  const doc = project.value,
    ns = selectedNodes.value
  if (!ns.length || doc.nodes.length + ns.length > MAX_NODES) return
  const offset = doc.settings.snap || 2
  if (ns.some((n) => n.position[0] + offset > 1e6 || n.position[2] + offset > 1e6))
    return notify(t('复制后的位置超出允许范围，请先移动选中的物件', 'Duplicated position would exceed bounds. Move selected objects first.'), true)
  edit(() => {
    const ids = new Set<string>()
    for (const n of ns) {
      const copy = structuredClone(n)
      copy.id = uid()
      copy.name += t(' 副本', ' Copy')
      copy.position[0] += offset
      copy.position[2] += offset
      copy.locked = false
      doc.nodes.push(copy)
      ids.add(copy.id)
    }
    selected.value = ids
  })
}
export function removeSelection() {
  if (!selectedNodes.value.some((n) => !n.locked)) return
  edit(() => {
    project.value.nodes = project.value.nodes.filter((n) => !selected.value.has(n.id) || n.locked)
    selected.value = new Set()
  })
}
export function groupSelection() {
  const ns = selectedNodes.value,
    doc = project.value
  if (ns.length < 2 || ns.some((n) => n.locked)) return
  if (ns.length > 999) return notify(t('单个组合最多 999 个直接组件', 'A group can contain at most 999 direct components'), true)
  if (Object.keys(doc.definitions).length >= 300)
    return notify(t('自定义资产已达到 300 个上限', 'Custom asset limit (300) reached'), true)
  // Project validation counts all nested definitions, including hidden branches.
  const depths = new Map<string, number>()
  function groupDepth(id: string): number {
    const def = doc.definitions[id]
    if (!def) return 0
    const cached = depths.get(id)
    if (cached !== undefined) return cached
    const depth = 1 + Math.max(...def.components.map((c) => groupDepth(c.assetId)))
    depths.set(id, depth)
    return depth
  }
  if (ns.some((n) => groupDepth(n.assetId) >= MAX_GROUP_DEPTH))
    return notify(
      t(
        `组合最多嵌套 ${MAX_GROUP_DEPTH} 层，请先拆分已有组合`,
        `Groups can be nested up to ${MAX_GROUP_DEPTH} levels. Ungroup existing groups first.`,
      ),
      true,
    )
  const center = new Vector3()
  ns.forEach((n) => center.add(new Vector3(...n.position)))
  center.divideScalar(ns.length)
  const positions = ns.map((n) => new Vector3(...n.position).sub(center).toArray())
  if (positions.some((p) => p.some((v) => Math.abs(v) > 1e6)))
    return notify(t('组合后的局部位置超出允许范围，请缩小物件间距', 'Grouped local positions exceed bounds. Move objects closer together.'), true)
  edit(() => {
    const id = uid('custom'),
      name = t('自建组合 ', 'Custom Group ') + (Object.keys(doc.definitions).length + 1)
    doc.definitions[id] = {
      id,
      name,
      origin: 'manual',
      components: ns.map((n, i) => ({
        ...structuredClone(n),
        id: uid(),
        position: positions[i],
      })),
    }
    doc.nodes = doc.nodes.filter((n) => !selected.value.has(n.id))
    const node: SceneNode = {
      id: uid(),
      assetId: id,
      name,
      position: center.toArray(),
      rotation: [0, 0, 0],
      scale: [1, 1, 1],
      visible: true,
      locked: false,
      layer: '生成资产',
    }
    doc.nodes.push(node)
    selected.value = new Set([node.id])
  })
}
export function ungroup() {
  const [n] = selectedNodes.value,
    doc = project.value,
    def = n && doc.definitions[n.assetId]
  if (!def || n.locked) return
  if (doc.nodes.length + def.components.length - 1 > MAX_NODES)
    return notify(t('拆分后将超过场景物件上限', 'Ungrouping would exceed the scene object limit'), true)
  if (n.decorations?.length)
    return notify(t('请先移除直接挂接在组合上的装饰物', 'Remove decorations attached directly to the group first'), true)
  const parts: SceneNode[] = []
  try {
    for (const c of def.components)
      parts.push({
        ...structuredClone(c),
        id: uid(),
        ...childTransform(n, c, 'world'),
        visible: n.visible && c.visible,
        layer: c.layer ?? n.layer,
      })
  } catch (error) {
    return notify(messageOf(error), true)
  }
  edit(() => {
    doc.nodes = doc.nodes.filter((node) => node !== n).concat(parts)
    selected.value = new Set(parts.map((p) => p.id))
  })
}
const primitives: Record<string, IconName> = {
  box: 'part',
  sphere: 'sphere',
  plane: 'plane',
  cylinder: 'cylinder',
  cone: 'cone',
  prism3: 'prism',
  prism5: 'prism',
  pyramid3: 'pyramid',
  pyramid5: 'pyramid',
  wirebox: 'wirebox',
  wirecylinder: 'wirecylinder',
}
export function classFor(id: string): [string, IconName] {
  if (project.value.definitions[id]) return [t('组合模型', 'Group'), 'model']
  const p = assets.get(id)?.primitive
  return p
    ? [p.startsWith('pyramid') ? t('棱锥部件', 'Pyramid') : t('基础部件', 'Primitive'), primitives[p] || 'part']
    : [t('网格模型', 'Mesh'), 'meshpart']
}
type Counts = { native: number; primitive: number; unbound: number }
export function composition(id: string, memo = new Map<string, Counts>()): Counts {
  const cached = memo.get(id)
  if (cached) return cached
  const result = { native: 0, primitive: 0, unbound: 0 },
    def = project.value.definitions[id],
    a = assets.get(id)
  if (def) {
    for (const c of def.components)
      if (c.visible) {
        const p = composition(c.assetId, memo)
        result.native += p.native
        result.primitive += p.primitive
        result.unbound += p.unbound
      }
  } else
    result[a?.primitive ? 'primitive' : a?.exportable || id.startsWith('template:') ? 'native' : 'unbound'] =
      1
  memo.set(id, result)
  return result
}
export function assetSource(id: string) {
  if (id === 'template:10005018') return t('原生空模型', 'Native Empty Entity')
  if (id.startsWith('template:')) return t('原生模板（代理预览）', 'Native Template (Proxy)')
  if (!project.value.definitions[id]) {
    const a = assets.get(id)
    return a?.primitive
      ? t('原生基元', 'Native Primitive')
      : a?.exportable
        ? t('原生模型', 'Native Model')
        : t('待绑定模型', 'Unbound Model')
  }
  const c = composition(id)
  return c.primitive
    ? c.native || c.unbound
      ? t('混合组合', 'Mixed Group')
      : t('基元组合', 'Primitive Group')
    : c.unbound
      ? t('模型组合', 'Model Group')
      : t('原生资产组合', 'Native Asset Group')
}
function projectFileData(doc: ProjectDocument) {
  const pretty = new Blob([JSON.stringify(doc, null, 2)])
  return pretty.size <= MAX_PROJECT_FILE_BYTES ? pretty : JSON.stringify(doc)
}
export function saveFile(doc = project.value) {
  download(projectFileData(doc), safeName(doc.name) + '.nahidagia.json')
  notify(t('工程文件已保存', 'Project file saved'))
}
let workspaceSeq = -1,
  pending = 0,
  queue = Promise.resolve(),
  pollTimer: number | undefined,
  syncStopped = false
let hasNameDraft: (() => boolean) | undefined
let commitField: (() => void) | undefined
export function registerNameCommit(commit?: () => void, hasDraft?: () => boolean) {
  hasNameDraft = hasDraft
  commitField = commit
}
export function finishActiveEdit() {
  commitField?.()
  if (
    document.activeElement instanceof HTMLElement &&
    document.activeElement.matches('input,textarea,select')
  )
    document.activeElement.blur()
  engine.value?.finishDrag()
}
async function saveTab(id: string, leaving = false): Promise<void> {
  const tab = tabs.get(id)
  if (!tab || !tab.dirty || tab.conflict) return
  if (tab.saving) return tab.saving
  clearTimeout(tab.timer)
  const version = tab.version
  tab.saving = (async () => {
    try {
      const state = await api<ProjectState>(
        '/api/project',
        { sceneId: id, project: tab.doc, revision: tab.revision, source: 'web' },
        leaving,
      )
      if (tabs.get(id) !== tab) return
      tab.revision = state.revision
      tab.conflict = false
      tab.failed = false
      scenes.value = scenes.value.map((t) =>
        t.id === id
          ? {
              ...t,
              revision: state.revision,
              name: state.project.name,
              nodeCount: state.project.nodes.length,
              hasTerrain: !!state.project.terrain,
            }
          : t,
      )
      if (tab.version === version) tab.dirty = false
      else {
        clearTimeout(tab.timer)
        tab.timer = window.setTimeout(() => void saveTab(id), 100)
      }
    } catch (e) {
      if (tabs.get(id) === tab) {
        tab.conflict = e instanceof ApiError && e.status === 409
        tab.failed = !tab.conflict
        notify(t('自动保存：', 'Auto-save: ') + messageOf(e), true)
      }
    } finally {
      tab.saving = null
    }
  })()
  return tab.saving
}
async function flushTabs(leaving = false) {
  const saved = await Promise.all(
    [...tabs].map(async ([id, t]) => {
      if (t.saving) await t.saving
      while (tabs.get(id) === t && t.dirty && !t.conflict) {
        const v = t.version
        await saveTab(id, leaving)
        if (t.version === v) break
      }
      return !t.dirty || tabs.get(id) !== t
    }),
  )
  return saved.every(Boolean)
}
function showDocument(id: string, state?: WorkspacePayload, initial = false) {
  const old = current()
  if (old) {
    if (ui.activeId !== id) finishActiveEdit()
    engine.value?.finishViewMove(false)
    old.camera = engine.value?.cameraState()
    old.selection = selected.value
    old.special = ui.special
    old.closedFolders = closedFolders.value
    old.rootExpanded = rootExpanded.value
  }
  let t = tabs.get(id)
  if (!t) {
    if (!state) return
    t = shallowReactive<SceneTab>({
      doc: state.project,
      revision: state.revision,
      history: [],
      future: [],
      selection: new Set(),
      special: null,
      shading: { ...defaultShading },
      dirty: false,
      conflict: false,
      failed: false,
      version: 0,
      saving: null,
      closedFolders: new Set(),
      rootExpanded: true,
    })
    tabs.set(id, t)
  } else if (state && state.revision > t.revision) {
    if (t.dirty) t.conflict = true
    else {
      t.history = [...t.history.slice(-59), JSON.stringify(t.doc)]
      t.future = []
      t.doc = state.project
      t.revision = state.revision
    }
  }
  ui.activeId = id
  shadingOptions.value = t.shading
  closedFolders.value = t.closedFolders
  rootExpanded.value = t.rootExpanded
  replaceDocument(t.doc)
  engine.value?.restoreCamera(t.camera, initial)
  select([...t.selection], false, t.special)
}
function receive(state: WorkspacePayload, initial = false) {
  if (state.workspaceSeq < workspaceSeq) return
  if (ui.activeId !== state.activeSceneId || current()?.revision !== state.revision)
    showDocument(state.activeSceneId, state, initial)
  syncTabList(state)
}
function syncTabList(state: WorkspaceSummary) {
  workspaceSeq = state.workspaceSeq
  scenes.value = state.scenes
  const open = new Set(state.scenes.map((t) => t.id))
  for (const [id, t_] of tabs)
    if (!open.has(id)) {
      clearTimeout(t_.timer)
      if (t_.dirty) {
        download(projectFileData(t_.doc), safeName(t_.doc.name) + t('-恢复.nahidagia.json', '-recovered.nahidagia.json'))
        notify(t('场景已被另一端关闭，未保存的修改已送至浏览器下载', 'Scene was closed externally; unsaved edits have been downloaded.'))
      }
      tabs.delete(id)
    }
}
function enqueue(work: () => Promise<void>) {
  pending++
  queue = queue
    .then(work)
    .catch((e) => notify(messageOf(e), true))
    .finally(() => {
      pending--
    })
  return queue
}
async function activate(id: string) {
  if (!id || id === ui.activeId) return
  const old = ui.activeId
  if (tabs.has(id)) showDocument(id)
  try {
    receive(await api('/api/scenes/activate', { sceneId: id }))
  } catch (e) {
    if (tabs.has(old)) showDocument(old)
    throw e
  }
}
export const activateScene = (id: string) => enqueue(() => activate(id))
export function cycleScene(step: number) {
  return enqueue(() => {
    const rows = scenes.value
    return activate(rows[(rows.findIndex((t) => t.id === ui.activeId) + step + rows.length) % rows.length].id)
  })
}
export const newScene = () => enqueue(async () => receive(await api('/api/scenes/open', {})))
export const closeScene = (id: string) =>
  enqueue(async () => {
    if (id === ui.activeId) finishActiveEdit()
    const t_ = tabs.get(id)
    if (t_?.saving) await t_.saving
    if (t_?.dirty) {
      await saveTab(id)
      if (t_.dirty) throw Error(t('请先保存或处理场景的修改', 'Save or resolve pending scene edits first'))
    }
    receive(await api('/api/scenes/close', { sceneId: id }))
  })
export function openFiles(files: Iterable<File>) {
  for (const file of files)
    enqueue(async () => {
      if (/\.(gia|zip)$/i.test(file.name)) {
        if (file.size > 24 * 1024 ** 2 - 256) throw Error(t('GIA 导入请求超过 32 MB', 'GIA import request exceeds 32 MB'))
        const dataBase64 = await new Promise<string>((resolve, reject) => {
          const r = new FileReader()
          r.onload = () => resolve(String(r.result).split(',')[1])
          r.onerror = () => reject(r.error)
          r.readAsDataURL(file)
        })
        receive(await api('/api/import/gia', { filename: file.name, dataBase64 }))
      } else if (/\.(json|nahidagia|maplemw)$/i.test(file.name)) {
        if (file.size > MAX_PROJECT_FILE_BYTES) throw Error(t('工程文件超过 32 MiB', 'Project file exceeds 32 MiB'))
        const payload = { project: JSON.parse(await file.text()), source: 'web-open' }
        if (new Blob([JSON.stringify(payload)]).size > MAX_PROJECT_REQUEST_BYTES)
          throw Error(t('去除缩进后，打开工程的请求仍超过 12 MB', 'Project payload exceeds 12 MB even after minification'))
        receive(await api('/api/scenes/open', payload))
      } else throw Error(t('不支持的场景文件：', 'Unsupported scene file: ') + file.name)
    })
}
export function reloadRemote() {
  // The click applies to this conflict, even if another tab operation is ahead of it.
  const id = ui.activeId,
    tab = current()
  if (!tab?.conflict) return Promise.resolve()
  const { version, revision } = tab
  const checkTarget = (remoteId: string) => {
    if (
      remoteId !== id || ui.activeId !== id || current() !== tab || !tab.conflict ||
      tab.version !== version || tab.revision !== revision || tab.saving ||
      engine.value?.busy() || ui.projectNameEditing || hasNameDraft?.() ||
      document.activeElement?.matches('#object-inspector :is(input,textarea,select)')
    )
      throw Error(t('场景或本地编辑状态已变化，已取消载入远端版本，请重新确认', 'Scene or edit state changed; loading remote version was cancelled. Please confirm again.'))
  }
  return enqueue(async () => {
    checkTarget(id)
    const state = await api<WorkspacePayload>('/api/project')
    checkTarget(state.activeSceneId)
    remember()
    tab.dirty = tab.conflict = tab.failed = false
    tab.revision = state.revision
    replaceDocument(state.project)
    select([])
  })
}
const flushLeave = () => {
  finishActiveEdit()
  void flushTabs(true)
}
const visibility = () => {
  if (document.hidden) flushLeave()
}
const beforeUnload = (e: BeforeUnloadEvent) => {
  finishActiveEdit()
  if ([...tabs.values()].some((t) => t.dirty)) {
    e.preventDefault()
    e.returnValue = ''
  }
}
export async function reloadCatalog() {
  const data = await api<{ catalog: BootPayload['catalog']; catalogStatus: BootPayload['catalogStatus'] }>('/api/catalog/full')
  if (!Array.isArray(data?.catalog) || !data.catalog.length || !Number.isInteger(data.catalogStatus?.ready))
    throw Error(t('素材索引数据不完整', 'Catalog index data is incomplete'))
  const next = new Map<string, CatalogAsset>()
  for (const a of data.catalog) {
    if (!a?.id || !Array.isArray(a.aliases)) throw Error(t('素材条目不完整', 'Catalog entry is incomplete'))
    next.set(a.id, a)
    for (const alias of a.aliases) next.set(alias.id, a)
  }
  const changed = new Set<string>()
  for (const [key, asset] of next) {
    const old = assets.get(key)
    if (!old || modelVisualKey(old) !== modelVisualKey(asset)) changed.add(key)
  }
  for (const key of assets.keys()) if (!next.has(key)) changed.add(key)
  assets.clear()
  for (const [key, asset] of next) assets.set(key, asset)
  catalog.value = data.catalog
  catalogStatus.value = data.catalogStatus
  invalidateProject()
  if (changed.size) engine.value?.refreshCatalog(changed)
  return data.catalogStatus
}

export async function boot() {
  try {
    const data = await api<BootPayload>('/api/boot')
    ui.studioVersion = data.version
    catalog.value = data.catalog
    catalogStatus.value = data.catalogStatus
    for (const a of catalog.value) {
      assets.set(a.id, a)
      for (const alias of a.aliases) assets.set(alias.id, a)
    }
    receive(data, true)
    ui.loading = false
    if (data.catalogStatus.bindingWarning) notify(data.catalogStatus.bindingWarning, true)
    if (!data.catalogStatus.libraryAvailable)
      notify(
        window.chrome?.webview
          ? t(
              '当前可使用内置基元。下次启动时可选择下载并安装获取模型资源包。',
              'Built-in primitives are available. You can download and install the model library on next launch.',
            )
          : t('未找到素材库，请检查素材库目录 ', 'Asset library not found. Check library directory: ') +
              data.catalogStatus.assetRoot,
        true,
      )
    let eventSeq = 0,
      polling = false
    syncStopped = false
    async function sync(waitSec = 0) {
      if (polling || syncStopped) return
      polling = true
      const id = ui.activeId,
        revision = current()?.revision
      const busy = () =>
        pending ||
        id !== ui.activeId ||
        revision !== current()?.revision ||
        engine.value?.busy() ||
        ui.projectNameEditing ||
        hasNameDraft?.()
      try {
        const qs = new URLSearchParams({
          since: String(eventSeq),
          wait: String(waitSec),
          workspaceSeq: String(workspaceSeq),
          revision: String(revision ?? -1),
        })
        const state = await api<SyncPayload>('/api/sync?' + qs.toString())
        if (syncStopped) return
        telemetry.value = state.mcp
        eventSeq = state.mcp.lastEventSeq
        ui.offline = false
        if (busy() || state.workspaceSeq < workspaceSeq) return
        if (id === state.activeSceneId && state.revision === revision) {
          if (state.workspaceSeq !== workspaceSeq) syncTabList(state)
          const request = state.viewportPending
          const view = engine.value
          if (request && view) {
            if (document.hidden) {
              await api('/api/viewport/reject', {
                id: request,
                error: t(
                  '编辑器窗口当前处于隐藏或最小化状态，请切回前台后重试',
                  'Editor window is hidden or minimized. Bring it to the foreground and retry.',
                ),
              })
              return
            }
            if (current()?.dirty || current()?.saving) {
              await saveTab(id)
              if (current()?.dirty || current()?.conflict) {
                await api('/api/viewport/reject', {
                  id: request,
                  error: t(
                    '编辑器存在未保存的本地修改，请等待保存完成后重试',
                    'Editor has unsaved local changes. Wait for save to finish and retry.',
                  ),
                })
                return
              }
            }
            const blocker = view.viewportBlocker()
            if (blocker) {
              await api('/api/viewport/reject', { id: request, error: blocker })
              return
            }
            const ready = () =>
              !document.hidden &&
              !busy() &&
              !current()?.dirty &&
              !current()?.saving &&
              !current()?.conflict &&
              view.viewportReady()
            if (ready()) {
              const { command } = await api<{ command?: ViewportCommand }>('/api/viewport/claim', {
                id: request,
                sceneId: id,
                revision: current()?.revision ?? revision,
              })
              if (command) {
                let result
                try {
                  if (!ready() || Date.now() >= command.expiresAt) throw new Error(t('视口已变化，请重试', 'Viewport changed, please retry'))
                  result = view.viewportCommand(command)
                  if (busy() || current()?.dirty) throw new Error(t('视口已变化，请重试', 'Viewport changed, please retry'))
                } catch (e) {
                  result = { error: messageOf(e) }
                }
                await api('/api/viewport/result', { id: request, result })
              }
            }
          }
          return
        }
        if (id === state.activeSceneId && (current()?.dirty || current()?.saving || current()?.conflict))
          return
        const r = await api<WorkspacePayload>('/api/project')
        if (!busy()) {
          receive(r)
          if (r.source === 'mcp')
            notify(t('外部 MCP 的工程修改已同步（可 Ctrl+Z 撤销）', 'External MCP edits synced (Ctrl+Z to undo)'))
        }
      } catch {
        ui.offline = true
      } finally {
        polling = false
      }
    }
    async function syncLoop() {
      await sync(0)
      while (!syncStopped) {
        if (ui.offline) {
          await new Promise((r) => (pollTimer = window.setTimeout(r, 1200)))
        } else {
          await sync(document.hidden ? 1 : 5)
          if (!syncStopped) await new Promise((r) => (pollTimer = window.setTimeout(r, 40)))
        }
      }
    }
    void syncLoop()
    document.addEventListener('visibilitychange', visibility)
    window.addEventListener('beforeunload', beforeUnload)
    window.addEventListener('pagehide', flushLeave)
    mobile.addEventListener('change', resetLayout)
    window.flushStudioForClose = async () => {
      finishActiveEdit()
      do {
        await queue
        if (!(await flushTabs())) return false
        // A previously clean tab or input may have changed while another tab was saving.
        finishActiveEdit()
      } while (pending || [...tabs.values()].some((t) => t.dirty || t.saving))
      return true
    }
  } catch (e) {
    ui.loadingTitle = t('本机服务连接失败', 'Local Server Connection Failed')
    ui.loadingDetail = messageOf(e)
    notify(ui.loadingDetail, true)
  }
}
export function stop() {
  syncStopped = true
  clearTimeout(pollTimer)
  document.removeEventListener('visibilitychange', visibility)
  window.removeEventListener('beforeunload', beforeUnload)
  window.removeEventListener('pagehide', flushLeave)
  mobile.removeEventListener('change', resetLayout)
  delete window.flushStudioForClose
}
