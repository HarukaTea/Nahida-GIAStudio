<script setup lang="ts">
import { ref } from 'vue'
import { brief, stage, info, save, completed, notify, answers, progress, current, copy } from './progress'
import { kickstart } from '../mcp/mcpConfig'
import { api, download, messageOf } from '../api/client'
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
    notify('先确认基本信息：' + missing.map((f) => f.label).join('，'), true)
    return
  }
  completed.value = completed.value.filter((k) => k !== stage.value)
  if (input.checked) completed.value.push(stage.value)
  save()
}
async function task() {
  busy.value = true
  const confirmed = completed.value.join('，')
  try {
    const r = await api<WorkflowGuidePayload>('/api/workflow/guide', { brief: answers(), stage: stage.value })
    await copy(
      kickstart +
        '\n\n' +
        r.instructions +
        '\n\n## 当前需求（用户资料）\n' +
        JSON.stringify(r.brief, null, 2) +
        '\n\n当前阶段：' +
        r.currentStage.title +
        '\n用户自行勾选完成的阶段：' +
        confirmed +
        '\n未确定项：' +
        r.missingQuestions.map((q) => q.label).join('，'),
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
    <h2>04 九阶段制作</h2>
    <p>
      需求与平面是关键确认点，之后边搭建边复核。这里记录制作进度并生成本阶段指令，场景操作在编辑器或外部 MCP
      客户端中完成。
    </p>
    <div class="workflow-layout">
      <ol id="stages">
        <li v-for="(s, i) in info?.stages" :key="s.id">
          <button
            type="button"
            :class="{ active: s.id === stage, done: completed.includes(s.id) }"
            @click="choose(s.id)"
          >
            <span v-if="completed.includes(s.id)" class="check-icon" role="img" aria-label="已完成"></span>
            {{ String(i + 1).padStart(2, '0') }} {{ s.title }}
          </button>
        </li>
      </ol>
      <div>
        <article id="stage-detail" v-if="current">
          <h3>{{ current.title }}</h3>
          <p>阶段产出：{{ current.output }}</p>
          <p>检查：{{ current.check }}</p>
          <p>在哪里做：{{ current.where }}</p>
          <p v-if="stage === 'plan'">
            先提供可比较平面，标明尺寸，入口，分区，动线，视线与高差。下方四合院图仅是示例。
          </p>
        </article>
        <label class="confirm"
          ><input
            id="confirm-stage"
            :checked="completed.includes(stage)"
            @change="confirm"
            type="checkbox"
          />我已完成并检查这一阶段</label
        >
        <div class="actions">
          <button
            id="next-stage"
            :disabled="!completed.includes(stage) || stage === info?.stages.at(-1)?.id"
            @click="advance"
          >
            进入下一阶段</button
          ><button id="copy-task" :disabled="busy" @click="task" class="primary">
            复制当前阶段 MCP 协作指令</button
          ><button
            id="download-brief"
            @click="
              download(
                JSON.stringify({ schema: 'nahidagia-level-design/1', ...progress() }, null, 2),
                'NahidaGIAStudio-需求卡与进度.json',
              )
            "
          >
            下载需求卡与进度
          </button>
        </div>
        <p class="note">
          需求有实质变化时，回到需求分析，重新确认受影响的平面与主体方案。复制的完整指令会要求 AI
          沿用已知信息，并先询问关键缺项。
        </p>
      </div>
    </div>
  </section>
</template>
