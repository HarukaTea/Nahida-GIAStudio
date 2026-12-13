import {
  ui,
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
  notify,
} from './useEditorStore'
import { copyText, kickstart } from '../mcp/mcpConfig'
export const guide = (hash = '') => window.open('/guide' + (hash ? '#' + hash : ''), '_blank', 'noopener')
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
  'grid-toggle': () => edit(() => (project.value.settings.grid = project.value.settings.grid === false)),
  'scene-effects': () => inspectSpecial('lighting'),
  'reset-layout': resetLayout,
  'level-guide': () => guide(),
  'mcp-help': () => {
    ui.dialog = 'mcp'
  },
  'mcp-quick-test': () => {
    ui.dialog = 'mcp'
    ui.mcpTest++
  },
  'copy-mcp-prompt': () => copyText(kickstart, 'NahidaGIAStudio-开场指令.txt', notify),
  export: () => {
    ui.dialog = 'export'
  },
  'export-glb': () => engine.value?.exportGLB(),
  about: () => {
    ui.dialog = 'help'
  },
}
export const command = (name: keyof typeof commands) => commands[name]()
