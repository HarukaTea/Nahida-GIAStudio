<script setup lang="ts">
import { ref } from 'vue'
import { brief, stage, info, save, completed, notify, answers, progress, current, copy } from './progress'
import { kickstart } from '../mcp/mcpConfig'
import { api, download, messageOf } from '../api/client'
import { t } from '../i18n'
import type { WorkflowGuidePayload } from '../types'
const busy = ref(false)
function choose(id: string) {
  stage.value = id
  save()
}
function advance() {
  const guide = info.value
  if (guide && completed.value.includes(stage.value))
    choose(
      guide.stages[Math.min(guide.stages.length - 1, guide.stages.findIndex((s) => s.id === stage.value) + 1)]
        .id,
    )
}
function confirm(e: Event) {
  const input = e.target as HTMLInputElement
  const missing = info.value?.fields.filter(
    (f) =>
      f.required &&
      ['', '待定', '不知道', '不确定', '未定', 'unknown', 'tbd'].includes(brief[f.id]?.trim().toLowerCase()),
  )
  if (stage.value === 'brief' && input.checked && missing?.length) {
    input.checked = false
    notify(
      t('先确认基本信息：', 'Confirm required fields first: ') + missing.map((f) => f.label).join(t('，', ', ')),
      true,
    )
    return
  }
  completed.value = completed.value.filter((k) => k !== stage.value)
  if (input.checked) completed.value.push(stage.value)
  save()
}
async function task() {
  busy.value = true
  const sep = t('，', ', ')
  const confirmed = completed.value.join(sep)
  try {
    const r = await api<WorkflowGuidePayload>('/api/workflow/guide', { brief: answers(), stage: stage.value })
    await copy(
      kickstart +
        '\n\n' +
        r.instructions +
        t('\n\n## 当前需求（用户资料）\n', '\n\n## Current Brief (User Input)\n') +
        JSON.stringify(r.brief, null, 2) +
        t('\n\n当前阶段：', '\n\nCurrent Stage: ') +
        r.currentStage.title +
        t('\n用户自行勾选完成的阶段：', '\nStages completed by user: ') +
        confirmed +
        t('\n未确定项：', '\nOpen items: ') +
        r.missingQuestions.map((q) => q.label).join(sep),
    )
  } catch (e) {
    notify(messageOf(e), true)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <section id="workflow" class="card">
    <h2>{{ t('04 九阶段制作', '04 Nine-Stage Workflow') }}</h2>
    <p>
      {{
        t(
          '需求与平面是关键确认点，之后边搭建边复核。这里记录制作进度并生成本阶段指令，场景操作在编辑器或外部 MCP 客户端中完成。',
          'The brief and 2D floor plan are key checkpoints before iterative building. Track stage progress and generate stage prompts here while editing in the studio or your MCP client.',
        )
      }}
    </p>
    <div class="workflow-layout">
      <ol id="stages">
        <li v-for="(s, i) in info?.stages" :key="s.id">
          <button
            type="button"
            :class="{ active: s.id === stage, done: completed.includes(s.id) }"
            @click="choose(s.id)"
          >
            <span v-if="completed.includes(s.id)" class="check-icon" role="img" :aria-label="t('已完成', 'Completed')"></span>
            {{ String(i + 1).padStart(2, '0') }} {{ s.title }}
          </button>
        </li>
      </ol>
      <div>
        <article id="stage-detail" v-if="current">
          <h3>{{ current.title }}</h3>
          <p>{{ t('阶段产出：', 'Deliverables: ') }}{{ current.output }}</p>
          <p>{{ t('检查：', 'Check: ') }}{{ current.check }}</p>
          <p>{{ t('在哪里做：', 'Where: ') }}{{ current.where }}</p>
          <p v-if="stage === 'plan'">
            {{
              t(
                '先提供可比较平面，标明尺寸，入口，分区，动线，视线与高差。下方四合院图仅是示例。',
                'Present comparable 2D plans with dimensions, entrances, zones, paths, sightlines, and elevation changes. The courtyard diagram below is an example.',
              )
            }}
          </p>
        </article>
        <label class="confirm"
          ><input
            id="confirm-stage"
            :checked="completed.includes(stage)"
            @change="confirm"
            type="checkbox"
          />{{ t('我已完成并检查这一阶段', 'I have completed and verified this stage') }}</label
        >
        <div class="actions">
          <button
            id="next-stage"
            :disabled="!completed.includes(stage) || stage === info?.stages.at(-1)?.id"
            @click="advance"
          >
            {{ t('进入下一阶段', 'Next Stage') }}</button
          ><button id="copy-task" :disabled="busy" @click="task" class="primary">
            {{ t('复制当前阶段 MCP 协作指令', 'Copy Stage MCP Prompt') }}</button
          ><button
            id="download-brief"
            @click="
              download(
                JSON.stringify({ schema: 'nahidagia-level-design/1', ...progress() }, null, 2),
                t('NahidaGIAStudio-需求卡与进度.json', 'NahidaGIAStudio-brief-progress.json'),
              )
            "
          >
            {{ t('下载需求卡与进度', 'Download Brief & Progress') }}
          </button>
        </div>
        <p class="note">
          {{
            t(
              '需求有实质变化时，回到需求分析，重新确认受影响的平面与主体方案。复制的完整指令会要求 AI 沿用已知信息，并先询问关键缺项。',
              'If requirements change materially, revisit Brief Analysis to reconfirm affected plans and blockouts. The copied prompt instructs the AI to reuse existing answers and clarify key gaps first.',
            )
          }}
        </p>
      </div>
    </div>
  </section>
</template>
