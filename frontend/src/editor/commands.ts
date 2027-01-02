import {
  ui,
  notify,
  newScene,
  duplicate,
  removeSelection,
  project,
  select,
  groupSelection,
  ungroup,
  engine,
  inspectSpecial,
  edit,
  resetLayout,
  saveFile,
  timeTravel,
} from './useEditorStore'
import { t } from '../i18n'

export const commands = {
  'new-project': newScene,
  'open-project': () => document.getElementById('project-file')?.click(),
  'import-gia': () => document.getElementById('gia-file')?.click(),
  'save-project': () => saveFile(),
  undo: () => timeTravel(true),
  redo: () => timeTravel(false),
  duplicate,
  delete: removeSelection,
  group: groupSelection,
  ungroup,
  'select-all': () => select(project.value.nodes.filter((n) => !n.locked).map((n) => n.id)),
  'view-move': () => engine.value?.startViewMove(),
  focus: () => engine.value?.fitSelection(),
  'view-iso': () => engine.value?.fitSelection(true),
  'view-top': () => engine.value?.fitSelection(true, true),
  'grid-toggle': () => edit(() => (project.value.settings.grid = !project.value.settings.grid)),
  'scene-effects': () => inspectSpecial('lighting'),
  'reset-layout': resetLayout,
  'mcp-help': () => {
    ui.dialog = 'mcp'
  },
  'mcp-quick-test': () => {
    ui.dialog = 'mcp'
    ui.mcpTest++
  },
  export: () => {
    if (ui.exportingGia) return notify(t('上一次 GIA 导出仍在进行，请稍后重试', 'A GIA export is already in progress. Please wait.'))
    ui.dialog = 'export'
  },
  'export-glb': () => engine.value?.exportGLB(),
  about: () => {
    ui.dialog = 'help'
  },
  'check-update': () => {
    ui.dialog = 'update'
  },
}
export const command = (name: keyof typeof commands) => commands[name]()
