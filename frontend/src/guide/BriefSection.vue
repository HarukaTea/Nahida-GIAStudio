<script setup lang="ts">
import { ref, shallowRef, nextTick } from 'vue'
import { brief, stage, info, save, completed, notify, answers } from './progress'
import { api, messageOf } from '../api/client'
import { t } from '../i18n'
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
  notify(t('正在整理缺项...', 'Checking missing details...'))
  try {
    report.value = await api('/api/workflow/review', { brief: answers(), mode: 'offline' })
    notify(t('问题清单已就绪。', 'Follow-up checklist ready.'))
  } catch (e) {
    notify(messageOf(e), true)
  } finally {
    busy.value = false
  }
}
function example() {
  Object.assign(brief, {
    idea: t(
      '做一个四合院式的游览空间，先需求和二维平面，再用完整原生模型搭主体。',
      'Build a courtyard sightseeing space: confirm the brief and 2D floor plan first, then block out the main structure with native models.',
    ),
    gameType: t('单人游览展示，无战斗和解谜', 'Solo showcase exploration, no combat or puzzles'),
    camera: t('第三人称自由镜头，转角需要留相机空间', 'Free third-person camera with clearance at corners'),
    theme: t('白天，安静生活院落，围合与对称感', 'Daytime, quiet residential courtyard with enclosure and symmetry'),
    mechanics: t(
      '从东侧入口入院，绕影壁，穿过院心，到正房前，再参观两侧，不保证能进入房屋',
      'Enter from the east gate, walk around the screen wall, cross the central yard to the main hall, then explore both wings (interiors optional)',
    ),
    scope: t('单人，2-3分钟，32x40米是初始建议，待实机复核', 'Solo, 2-3 minutes, ~32x40m initial footprint to verify in-game'),
    references: t('先参考下方平面，游戏风格按现有原生资产取舍', 'Follow the floor plan below; adapt visual style to available native assets'),
    mustHave: t('正房，左右厢房，入口，影壁，主路，院心保持留白', 'Main hall, east/west wings, gatehouse, screen wall, main path, open courtyard center'),
    mood: t('晴天，安静，主地标清晰', 'Sunny, tranquil, clear focal landmark'),
    budget: t('待定，先导出主体小样，在同一区域测计算与内存负载', 'TBD — export a main-structure sample first to test load and memory in-game'),
  })
  stage.value = 'brief'
  completed.value = []
  save()
  notify(t('已填入示例，建议修改成自己的需求后再检查缺项。', 'Loaded example brief. Customize it for your level before checking missing items.'))
}
</script>
<template>
  <section id="brief" class="card">
    <h2>{{ t('03 关卡需求卡', '03 Level Brief') }}</h2>
    <p>
      {{
        t(
          '不用一次回答所有问题。先填写已知信息，再让 AI 每轮问 2-3 个关键问题，不知道的写待定，让 AI 提方案供你选择。',
          'You do not need to answer everything at once. Fill in what you know, mark unknowns as TBD, and let the AI ask 2-3 focused questions per turn.',
        )
      }}
    </p>
    <form id="brief-form" @submit.prevent>
      <div id="fields" class="fields">
        <div v-for="f in info?.fields" :key="f.id" class="field">
          <label :for="'field-' + f.id">{{ f.label }}{{ f.required ? t('（基本信息）', ' (Required)') : '' }}</label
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
      {{
        t(
          '参考图：请发给支持看图的外部 AI，并把它的构图与风格分析填入参考图或描述。本页只处理文字。',
          'Reference images: share them with a vision-capable external AI and paste its layout/style notes into References. This page handles text only.',
        )
      }}
    </p>
    <div class="actions">
      <button id="review-offline" :disabled="busy" @click="analyze">{{ t('检查缺项与下一轮问题', 'Check Missing Items') }}</button
      ><button id="load-example" @click="example">{{ t('填入四合院需求示例', 'Load Courtyard Example') }}</button>
    </div>
    <div id="review" aria-live="polite">
      <div v-if="report" class="analysis">
        <h3>{{ t('需求复述', 'Brief Summary') }}</h3>
        <p>{{ report.summary }}</p>
        <p>
          {{
            report.readyForConcept
              ? t('基本信息已齐，可复述并确认需求，再进行概念拆解。', 'Core brief details are complete. Confirm the summary before moving to Concept Breakdown.')
              : t(
                  '还有 ' + report.missingQuestions.length + ' 项基本信息待确认，先解决最关键的几项。',
                  `${report.missingQuestions.length} required item(s) still need clarification. Tackle the top priorities first.`,
                )
          }}
        </p>
        <template v-if="report.questions.length"
          ><h3>{{ t('这一轮先回答', 'Questions for This Turn') }}</h3>
          <ol>
            <li v-for="q in report.questions" :key="q.field">
              <span class="question">{{ q.question }}</span
              ><small v-if="q.reason">{{ q.reason }}</small
              ><button @click="focus(q.field)">{{ t('填写这项', 'Fill In') }}</button>
            </li>
          </ol></template
        ><template
          v-for="(items, title) in {
            [t('概念拆解方向', 'Concept Directions')]: report.concepts,
            [t('边界与待核对', 'Boundaries & Risks')]: report.risks,
          }"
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
