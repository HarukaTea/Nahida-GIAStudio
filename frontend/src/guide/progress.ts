import { ref, shallowRef, reactive, computed } from 'vue'
import { api, messageOf, download } from '../api/client'
import { t } from '../i18n'
import type { WorkflowGuidePayload } from '../types'
const key = 'nahidagia.levelDesign.v1'
export const info = shallowRef<WorkflowGuidePayload>(),
  brief = reactive<Record<string, string>>({}),
  stage = ref('brief'),
  completed = ref<string[]>([])
export const current = computed(() => info.value?.stages.find((s) => s.id === stage.value))
export const status = reactive({ text: t('正在读取教程...', 'Loading guide...'), error: false })
export function notify(text: string, error = false) {
  Object.assign(status, { text, error })
}
export const answers = () => Object.fromEntries(Object.entries(brief).map(([k, v]) => [k, v.trim()]))
export const progress = () => ({ brief: answers(), stage: stage.value, completed: completed.value })
export function save() {
  try {
    localStorage.setItem(key, JSON.stringify(progress()))
  } catch {
    notify(t('浏览器未允许保存进度，可下载需求卡留存。', 'Browser storage is unavailable. Download the brief to keep your progress.'), true)
  }
}
export async function load() {
  try {
    const guide = await api<WorkflowGuidePayload>('/api/workflow')
    let stored: Partial<ReturnType<typeof progress>> = {}
    try {
      stored = JSON.parse(localStorage.getItem(key) ?? localStorage.getItem('maplemw.levelDesign.v1') ?? '{}') ?? {}
    } catch {
      /* An empty progress record can be rebuilt. */
    }
    const valid = (id: string) => guide.stages.some((s) => s.id === id)
    for (const f of guide.fields)
      brief[f.id] = typeof stored.brief?.[f.id] === 'string' ? stored.brief[f.id] : ''
    stage.value = stored.stage && valid(stored.stage) ? stored.stage : 'brief'
    completed.value = Array.isArray(stored.completed) ? stored.completed.filter(valid) : []
    info.value = guide
    notify(t('需求卡和阶段进度保存在当前浏览器。', 'Your brief and stage progress are saved locally in this browser.'))
  } catch (e) {
    notify(messageOf(e), true)
  }
}
export async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    notify(t('已复制，可粘贴给外部 AI 客户端。', 'Copied! Paste it into your external AI client.'))
  } catch {
    download(text, t('NahidaGIAStudio-AI协作指令.txt', 'NahidaGIAStudio-ai-prompt.txt'), 'text/plain;charset=utf-8')
    notify(t('未获得剪贴板权限，已下载同样的指令文件。', 'Clipboard permission denied; downloaded the prompt as a file instead.'))
  }
}
