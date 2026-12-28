<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import StudioIcon from '../components/StudioIcon.vue'
import type { IconName } from '../icons/icons'

interface HomeStatus {
  tool: string
  displayName: string
  version: string
  catalogStatus?: {
    total: number
    ready: number
    libraryAvailable: boolean
  }
  vfxStats?: {
    totalEffects: number
    readyEffects: number
    available: boolean
  }
  vfxGameVersion?: string
}

interface HomeTool {
  href: string
  icon: IconName
  name: string
  description: string
  badge: string
  delay: number
}

const status = ref<HomeStatus | null>(null)

const tools = computed<HomeTool[]>(() => {
  const modelStatus = status.value?.catalogStatus
  const modelBadge = modelStatus
    ? modelStatus.libraryAvailable
      ? `${modelStatus.total.toLocaleString()} 个场景模型`
      : '等待安装模型库'
    : '三维搭建与导出'

  const vfxStats = status.value?.vfxStats
  const vfxBadge = vfxStats
    ? vfxStats.available
      ? `${vfxStats.readyEffects}/${vfxStats.totalEffects} 实时特效`
      : '等待安装特效库 (65.5 MB)'
    : '千星实时粒子渲染'

  return [
    {
      href: '/editor',
      icon: 'meshpart',
      name: '场景编辑器',
      description: '三维搭建、外观材质、MCP 协作与 GIA / GLB 导出',
      badge: modelBadge,
      delay: 3,
    },
    {
      href: '/vfx',
      icon: 'sparkles',
      name: 'VFX 特效预览',
      description: '千星实时特效 3D 预览、粒子材质检视与 GIA 导出',
      badge: vfxBadge,
      delay: 4,
    },
    {
      href: '/guide',
      icon: 'book',
      name: 'MCP 与地编教程',
      description: '外部 AI 接入指南、需求卡与九阶段搭建规范',
      badge: '18 项 MCP 工具',
      delay: 4,
    },
  ]
})

onMounted(async () => {
  try {
    const res = await fetch('/api/home', { headers: { 'X-NahidaGIAStudio': '1' } })
    if (res.ok) status.value = (await res.json()) as HomeStatus
  } catch {
    // 离线或服务初始化时仍允许正常展示入口卡片
  }
})
</script>

<template>
  <div class="home-container">
    <div class="home-hero">
      <div class="home-avatar-wrap home-avatar-float">
        <img src="/favicon.png" alt="NahidaGIAStudio 图标" class="home-avatar" />
      </div>
      <h1 class="home-title home-anim home-anim-delay-1">
        {{ status?.displayName || 'NahidaGIAStudio' }}
      </h1>
      <p class="home-subtitle home-anim home-anim-delay-2">选择你要进入的功能</p>
    </div>

    <div class="home-buttons">
      <a
        v-for="tool in tools"
        :key="tool.href"
        :href="tool.href"
        class="home-card home-anim"
        :class="'home-anim-delay-' + tool.delay"
      >
        <span class="card-icon"><StudioIcon :name="tool.icon" /></span>
        <span class="card-name">{{ tool.name }}</span>
        <span class="card-desc">{{ tool.description }}</span>
        <span class="card-badge">{{ tool.badge }}</span>
      </a>
    </div>

    <footer class="home-footer home-anim home-anim-delay-4">
      <span>{{ status?.displayName || 'NahidaGIAStudio' }}</span>
      <span v-if="status?.version">{{
        status.version.startsWith('v') ? status.version : 'v' + status.version
      }}</span>
      <span>千星奇域场景与特效工作台</span>
    </footer>
  </div>
</template>
