<script setup lang="ts">
import { ref, shallowRef, type VNode } from 'vue'
import { markdown } from './markdown'
import { copy, notify } from './progress'
import { messageOf } from '../api/client'
import { locale, t } from '../i18n'
const blocks = shallowRef<VNode[]>([]),
  hidden = ref(true)
const Content = () => blocks.value
let current = '',
  request = 0
async function show(name: string) {
  const token = ++request
  if (name === current) {
    hidden.value = !hidden.value
    return
  }
  try {
    const r = await fetch('/tutorial/' + name, { headers: { 'X-NahidaGIAStudio-Lang': locale } })
    if (!r.ok) throw Error(t('教程读取失败', 'Failed to load tutorial'))
    const text = await r.text()
    if (token !== request) return
    blocks.value = markdown(text)
    current = name
    hidden.value = false
  } catch (e) {
    if (token === request) notify(messageOf(e), true)
  }
}
async function rules() {
  try {
    const r = await fetch('/tutorial/AI地编协作规范.md', { headers: { 'X-NahidaGIAStudio-Lang': locale } })
    if (!r.ok) throw Error(t('协作规范读取失败', 'Failed to load AI guidelines'))
    await copy(await r.text())
  } catch (e) {
    notify(messageOf(e), true)
  }
}
</script>
<template>
  <section id="manual" class="card">
    <h2>{{ t('06 完整文档', '06 Documentation') }}</h2>
    <div class="actions">
      <button id="show-mcp-manual" @click="show('MCP接入教程.md')">{{ t('阅读 MCP 接入教程', 'Read MCP Guide') }}</button
      ><button id="show-manual" @click="show('使用教程.md')">{{ t('阅读使用教程', 'Read User Guide') }}</button
      ><button id="copy-rules" @click="rules">{{ t('复制 AI 地编协作规范', 'Copy AI Collaboration Spec') }}</button
      ><a href="/tutorial/MCP接入教程.md" target="_blank" rel="noreferrer">{{ t('MCP 教程文件', 'MCP Guide File') }}</a
      ><a href="/tutorial/使用教程.md" target="_blank" rel="noreferrer">{{ t('教程文件', 'User Guide File') }}</a
      ><a href="/tutorial/AI地编协作规范.md" target="_blank" rel="noreferrer">{{ t('AI 规范文件', 'AI Spec File') }}</a>
    </div>
    <article id="manual-content" :hidden="hidden"><Content /></article>
  </section>
</template>
