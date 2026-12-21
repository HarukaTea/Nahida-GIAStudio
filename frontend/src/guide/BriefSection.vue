<script setup lang="ts">
import { ref, shallowRef, nextTick } from 'vue'
import { brief, stage, info, save, completed, notify, answers } from './progress'
import { api, messageOf } from '../api/client'
import type { WorkflowReviewPayload } from '../types'
const report = shallowRef<WorkflowReviewPayload>(),
  busy = ref(false)
function changed() {
  completed.value = []
  void nextTick(save)
}
function focus(id: string) {
  const field = document.getElementById('field-' + id) || document.getElementById('field-idea')
  field?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  field?.focus()
}
async function analyze() {
  if (busy.value) return
  busy.value = true
  save()
  notify('正在整理缺项…')
  try {
    report.value = await api('/api/workflow/review', { brief: answers(), mode: 'offline' })
    notify('问题清单已就绪。')
  } catch (e) {
    notify(messageOf(e), true)
  } finally {
    busy.value = false
  }
}
function example() {
  Object.assign(brief, {
    idea: '做一个四合院式的游览空间，先需求和二维平面，再用完整原生模型搭主体。',
    gameType: '单人游览展示，无战斗和解谜',
    camera: '第三人称自由镜头，转角需要留相机空间',
    theme: '白天、安静生活院落，围合与对称感',
    mechanics: '从东侧入口入院，绕影壁，穿过院心，到正房前，再参观两侧；不保证能进入房屋',
    scope: '单人，2–3分钟，32×40米是初始建议，待实机复核',
    references: '先参考下方平面，游戏风格按现有原生资产取舍',
    mustHave: '正房、左右厢房、入口、影壁、主路；院心保持留白',
    mood: '晴天，安静，主地标清晰',
    budget: '待定，先导出主体小样，在同一区域测计算与内存负载',
  })
  stage.value = 'brief'
  completed.value = []
  save()
  notify('已填入示例，建议修改成自己的需求后再检查缺项。')
}
</script>
<template>
  <section id="brief" class="card">
    <h2>03 关卡需求卡</h2>
    <p>
      不用一次回答所有问题。先填写已知信息，再让 AI 每轮问 2–3 个关键问题；不知道的写“待定”，让 AI
      提方案供你选择。
    </p>
    <form id="brief-form" @submit.prevent>
      <div id="fields" class="fields">
        <div v-for="f in info?.fields" :key="f.id" class="field">
          <label :for="'field-' + f.id">{{ f.label }}{{ f.required ? ' · 基本信息' : '' }}</label
          ><textarea
            :id="'field-' + f.id"
            :name="f.id"
            maxlength="3000"
            :placeholder="f.question"
            v-model="brief[f.id]"
            @input="changed"
          /><small>{{ f.question }}</small>
        </div>
      </div>
    </form>
    <p class="note">
      参考图：请发给支持看图的外部 AI，并把它的构图与风格分析填入“参考图或描述”。本页只处理文字。
    </p>
    <div class="actions">
      <button id="review-offline" :disabled="busy" @click="analyze">检查缺项与下一轮问题</button
      ><button id="load-example" @click="example">填入四合院需求示例</button>
    </div>
    <div id="review" aria-live="polite">
      <div v-if="report" class="analysis">
        <h3>需求复述</h3>
        <p>{{ report.summary }}</p>
        <p>
          {{
            report.readyForConcept
              ? '基本信息已齐，可复述并确认需求，再进行概念拆解。'
              : '还有 ' + report.missingQuestions.length + ' 项基本信息待确认；先解决最关键的几项。'
          }}
        </p>
        <template v-if="report.questions.length"
          ><h3>这一轮先回答</h3>
          <ol>
            <li v-for="q in report.questions" :key="q.field">
              <span class="question">{{ q.question }}</span
              ><small v-if="q.reason">{{ q.reason }}</small
              ><button @click="focus(q.field)">填写这项</button>
            </li>
          </ol></template
        ><template
          v-for="(items, title) in { 概念拆解方向: report.concepts, 边界与待核对: report.risks }"
          :key="title"
          ><template v-if="items.length"
            ><h3>{{ title }}</h3>
            <ul>
              <li v-for="v in items" :key="v">{{ v }}</li>
            </ul></template
          ></template
        >
      </div>
    </div>
  </section>
</template>
