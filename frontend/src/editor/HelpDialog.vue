<script setup lang="ts">
import { ref } from 'vue'
import { REVISION } from 'three'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
import { ui } from './useEditorStore'

const desktop = !!window.chrome?.webview
const upstream = 'Crazyfourrrrrrrrrrr'
const credits = [
  ['Ayn1631', 'Miliastra-Tools', 'Ayn1631/Miliastra-Tools', 'GPL-3.0'],
  ['mrdoob', 'Three.js r' + REVISION, 'mrdoob/three.js', 'MIT'],
  ['Vue 团队', 'Vue 3', 'vuejs/core', 'MIT'],
  ['dnSpy', 'AppHostPatcher', 'dnSpy/dnSpy/tree/master/Build/AppHostPatcher', 'GPL-3.0'],
  ['Pal3love', 'Dream Han Sans SC', 'Pal3love/dream-han-cjk', 'OFL-1.1'],
]
const tabs = ['简介', '许可证']
const tab = ref(0)
const copyLabel = ref('复制版本号')
const { dialog, closed } = useDialog('help', () => {
  copyLabel.value = '复制版本号'
})

function navigate(e: KeyboardEvent) {
  if (e.key === 'Home') tab.value = 0
  else if (e.key === 'End') tab.value = tabs.length - 1
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') tab.value = 1 - tab.value
  else return
  e.preventDefault()
  document.getElementById('help-tab-' + tab.value)?.focus()
}

async function copyVersion() {
  try {
    await navigator.clipboard.writeText(ui.studioVersion)
    copyLabel.value = '已复制'
  } catch {
    copyLabel.value = '复制失败，请手动复制'
  }
}
</script>
<template>
  <dialog
    id="help-dialog"
    :ref="(el) => (dialog = el as HTMLDialogElement)"
    class="modal help-modal"
    aria-labelledby="help-title"
    @close="closed(); tab = 0"
  >
    <h2 id="help-title">关于 NahidaGIAStudio</h2>
    <header class="identity">
      <span class="avatar" aria-hidden="true">
        <img src="/favicon.png" alt="" />
        <StudioIcon name="meshpart" />
      </span>
      <div>
        <strong>NahidaGIAStudio</strong>
        <div class="version">{{ ui.studioVersion }} [{{ desktop ? 'x64' : 'Web' }}]</div>
      </div>
    </header>
    <div class="tabs" role="tablist" aria-label="关于" @keydown="navigate">
      <button
        v-for="(label, index) in tabs"
        :id="'help-tab-' + index"
        :key="label"
        role="tab"
        aria-controls="help-content"
        :aria-selected="tab === index"
        :tabindex="tab === index ? 0 : -1"
        :autofocus="index === 0"
        @click="tab = index"
      >
        {{ label }}
      </button>
    </div>
    <section
      v-if="ui.dialog === 'help'"
      id="help-content"
      :key="tab"
      role="tabpanel"
      :aria-labelledby="'help-tab-' + tab"
      tabindex="0"
    >
      <template v-if="tab === 0">
        <p>用本地模型搭建《原神》千星奇域场景，导出 GIA 或带贴图的 GLB。</p>
        <h3>版本</h3>
        <table aria-label="版本">
          <tbody>
            <tr>
              <th scope="row">产品名称</th>
              <td>NahidaGIAStudio</td>
              <td><a :href="'https://github.com/' + upstream + '/XingGou'" target="_blank" rel="noreferrer">上游项目</a></td>
            </tr>
            <tr>
              <th scope="row">版本</th>
              <td>{{ ui.studioVersion }}</td>
              <td>
                <button class="copy" aria-live="polite" @click="copyVersion">{{ copyLabel }}</button>
                ·
                <button class="copy" @click="ui.dialog = 'update'">检查更新</button>
              </td>
            </tr>
            <tr>
              <th scope="row">原作者</th>
              <td>{{ upstream }}</td>
              <td><a :href="'https://github.com/' + upstream" target="_blank" rel="noreferrer">GitHub 个人主页</a></td>
            </tr>
            <tr>
              <th scope="row">分支维护</th>
              <td>HarukaTea</td>
              <td><a href="https://github.com/HarukaTea" target="_blank" rel="noreferrer">GitHub 个人主页</a></td>
            </tr>
          </tbody>
        </table>
        <h3>特别鸣谢</h3>
        <table aria-label="特别鸣谢">
          <tbody>
            <tr v-for="[author, name, repo] in credits" :key="repo">
              <th scope="row">{{ author }}</th>
              <td>{{ name }}</td>
              <td>
                <a :href="'https://github.com/' + repo" target="_blank" rel="noreferrer" :aria-label="name + ' 项目主页'">
                  项目主页
                </a>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="font">界面字体　梦源黑体简体版 W17</p>
        <p class="notice">NahidaGIAStudio 是基于 XingGou 开发的非官方工具。游戏模型、贴图等素材的权利归原权利人所有。</p>
      </template>
      <template v-else>
        <h3>开源许可证</h3>
        <p>
          NahidaGIAStudio 与上游项目 XingGou 均采用
          <a href="https://www.gnu.org/licenses/gpl-3.0.html" target="_blank" rel="noreferrer">GNU GPL 3.0</a>。
          完整协议见发行包中的 LICENSE 文件。
        </p>
        <h3>第三方组件</h3>
        <table aria-label="第三方组件与许可证">
          <tbody>
            <tr v-for="[, name, repo, license] in credits" :key="repo">
              <th scope="row">{{ name }}</th>
              <td>{{ license }}</td>
              <td><a :href="'https://github.com/' + repo" target="_blank" rel="noreferrer" :aria-label="name + ' 源码'">查看源码</a></td>
            </tr>
            <tr>
              <th scope="row">WebView2 SDK</th>
              <td>Microsoft 许可协议</td>
              <td><a href="https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4314.35" target="_blank" rel="noreferrer">组件主页</a></td>
            </tr>
          </tbody>
        </table>
        <p class="notice">GIA 编码与模板来自 Miliastra-Tools。第三方组件的来源、版本和许可说明详见发行包中的 THIRD_PARTY.md。</p>
      </template>
    </section>
    <form method="dialog">
      <button class="close" aria-label="关闭关于窗口" data-icon="close"><StudioIcon name="close" /></button>
      <button class="secondary">关闭</button>
    </form>
  </dialog>
</template>

<style scoped>
.help-modal {
  width: min(570px, calc(100vw - 24px));
  height: min(670px, 90dvh);
  padding: 0;
  overflow: hidden;
  font-size: 13px;
}
.help-modal[open] { display: grid; grid-template-rows: auto auto auto minmax(0, 1fr) auto; }
.help-modal > h2 { margin: 0; padding-block: 6px; }
.identity { display: flex; align-items: center; gap: 13px; padding: 15px; }
.avatar { position: relative; flex: none; }
.avatar img { display: block; width: 48px; height: 48px; border-radius: 50%; border: 1px solid #77bcff; }
.avatar svg {
  position: absolute; right: 0; bottom: 0; width: 16px; height: 16px; padding: 1px;
  background: #3d4659; color: var(--studio-accent); border: 1px solid #d1e6ff; border-radius: 50%;
}
.identity strong { font-size: 18px; }
.version, .notice { color: var(--studio-muted); }
.tabs { display: flex; gap: 2px; padding-inline: 12px; }
.tabs button { padding: 4px 10px; border: 2px solid transparent; border-radius: 0; }
.tabs button[aria-selected=true] { border-color: var(--studio-accent); }
.tabs button:focus-visible { outline: 1px dotted currentColor; outline-offset: -5px; }
#help-content {
  overflow: auto; padding: 13px 14px; line-height: 1.55; overflow-wrap: anywhere;
  background: var(--studio-bg); border-block: 1px solid var(--studio-line);
}
h3 { margin: 16px 0 6px; font-size: 14px; }
h3:first-child { margin-top: 0; }
table { width: 100%; table-layout: fixed; border-collapse: collapse; text-align: left; }
th, td { padding: 2px 6px 2px 0; font-weight: inherit; }
th { width: 31%; }
td:last-child { width: 34%; }
.copy {
  border: 0; padding: 0; background: none; color: var(--studio-accent);
  text-decoration: underline; text-underline-offset: 3px; white-space: normal;
}
.font, .notice { margin-top: 16px; }
form { display: flex; justify-content: flex-end; padding: 8px 14px; }
form .secondary { min-width: 70px; }
@media (max-width: 500px) {
  tr { display: grid; grid-template-columns: minmax(0, 1fr) auto; padding-block: 4px; }
  th, td { padding-block: 0; }
  th { width: auto; color: var(--studio-secondary); font-size: 12px; }
  td:last-child { width: auto; grid-area: 1 / 2 / 3; align-self: center; text-align: right; }
}
@media (max-height: 400px) {
  .identity { padding-block: 6px; }
  .avatar img { width: 36px; height: 36px; }
  .identity strong { font-size: 15px; }
}
</style>
