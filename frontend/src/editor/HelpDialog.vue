<script setup lang="ts">
import { ref } from 'vue'
import { REVISION } from 'three'
import StudioIcon from '../components/StudioIcon.vue'
import { useDialog } from './useDialog'
import { ui } from './useEditorStore'
import { t } from '../i18n'

const desktop = !!window.chrome?.webview
const upstream = 'Crazyfourrrrrrrrrrr'
const credits = [
  ['Ayn1631', 'Miliastra-Tools', 'Ayn1631/Miliastra-Tools', 'GPL-3.0'],
  ['mrdoob', 'Three.js r' + REVISION, 'mrdoob/three.js', 'MIT'],
  [t('Vue 团队', 'Vue Team'), 'Vue 3', 'vuejs/core', 'MIT'],
  ['dnSpy', 'AppHostPatcher', 'dnSpy/dnSpy/tree/master/Build/AppHostPatcher', 'GPL-3.0'],
  ['Pal3love', 'Dream Han Sans SC', 'Pal3love/dream-han-cjk', 'OFL-1.1'],
]
const tabs = [t('简介', 'Overview'), t('许可证', 'License')]
const tab = ref(0)
const copyLabel = ref(t('复制版本号', 'Copy Version'))
const { dialog, closed } = useDialog('help', () => {
  copyLabel.value = t('复制版本号', 'Copy Version')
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
    copyLabel.value = t('已复制', 'Copied')
  } catch {
    copyLabel.value = t('复制失败，请手动复制', 'Copy failed, please copy manually')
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
    <h2 id="help-title">{{ t('关于 NahidaGIAStudio', 'About NahidaGIAStudio') }}</h2>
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
    <div class="tabs" role="tablist" :aria-label="t('关于', 'About')" @keydown="navigate">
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
        <p>{{ t('用本地模型搭建原神千星奇域场景，导出 GIA 或带贴图的 GLB。', 'Build Genshin Impact Miliastra Wonderland scenes locally and export GIA or textured GLB.') }}</p>
        <h3>{{ t('版本', 'Version') }}</h3>
        <table :aria-label="t('版本', 'Version')">
          <tbody>
            <tr>
              <th scope="row">{{ t('产品名称', 'Product') }}</th>
              <td>NahidaGIAStudio</td>
              <td><a :href="'https://github.com/' + upstream + '/XingGou'" target="_blank" rel="noreferrer">{{ t('上游项目', 'Upstream') }}</a></td>
            </tr>
            <tr>
              <th scope="row">{{ t('版本', 'Version') }}</th>
              <td>{{ ui.studioVersion }}</td>
              <td>
                <button class="copy" aria-live="polite" @click="copyVersion">{{ copyLabel }}</button>
                |
                <button class="copy" @click="ui.dialog = 'update'">{{ t('检查更新', 'Check Updates') }}</button>
              </td>
            </tr>
            <tr>
              <th scope="row">{{ t('原作者', 'Original Author') }}</th>
              <td>{{ upstream }}</td>
              <td><a :href="'https://github.com/' + upstream" target="_blank" rel="noreferrer">{{ t('GitHub 个人主页', 'GitHub Profile') }}</a></td>
            </tr>
            <tr>
              <th scope="row">{{ t('分支维护', 'Fork Maintainer') }}</th>
              <td>HarukaTea</td>
              <td><a href="https://github.com/HarukaTea" target="_blank" rel="noreferrer">{{ t('GitHub 个人主页', 'GitHub Profile') }}</a></td>
            </tr>
          </tbody>
        </table>
        <h3>{{ t('特别鸣谢', 'Credits') }}</h3>
        <table :aria-label="t('特别鸣谢', 'Credits')">
          <tbody>
            <tr v-for="[author, name, repo] in credits" :key="repo">
              <th scope="row">{{ author }}</th>
              <td>{{ name }}</td>
              <td>
                <a :href="'https://github.com/' + repo" target="_blank" rel="noreferrer" :aria-label="name + t(' 项目主页', ' homepage')">
                  {{ t('项目主页', 'Homepage') }}
                </a>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="font">{{ t('界面字体：梦源黑体简体版 W17', 'UI Font: Dream Han Sans SC W17') }}</p>
        <p class="notice">{{ t('NahidaGIAStudio 是基于 XingGou 开发的非官方工具。游戏模型与贴图等素材的权利归原权利人所有。', 'NahidaGIAStudio is an unofficial tool forked from XingGou. All rights to game models, textures, and icons belong to their respective owners.') }}</p>
      </template>
      <template v-else>
        <h3>{{ t('开源许可证', 'Open Source License') }}</h3>
        <p>
          {{ t('NahidaGIAStudio 与上游项目 XingGou 均采用', 'Both NahidaGIAStudio and upstream XingGou are licensed under') }}
          <a href="https://www.gnu.org/licenses/gpl-3.0.html" target="_blank" rel="noreferrer">GNU GPL 3.0</a>{{ t('。完整协议见发行包中的 LICENSE 文件。', '. See the LICENSE file in the release package for full terms.') }}
        </p>
        <h3>{{ t('第三方组件', 'Third-Party Components') }}</h3>
        <table :aria-label="t('第三方组件与许可证', 'Third-party components and licenses')">
          <tbody>
            <tr v-for="[, name, repo, license] in credits" :key="repo">
              <th scope="row">{{ name }}</th>
              <td>{{ license }}</td>
              <td><a :href="'https://github.com/' + repo" target="_blank" rel="noreferrer" :aria-label="name + t(' 源码', ' source')">{{ t('查看源码', 'Source') }}</a></td>
            </tr>
            <tr>
              <th scope="row">WebView2 SDK</th>
              <td>{{ t('Microsoft 许可协议', 'Microsoft License') }}</td>
              <td><a href="https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4314.35" target="_blank" rel="noreferrer">{{ t('组件主页', 'Package') }}</a></td>
            </tr>
          </tbody>
        </table>
        <p class="notice">{{ t('GIA 编码与模板来自 Miliastra-Tools。第三方组件的来源，版本和许可说明详见发行包中的 THIRD_PARTY.md。', 'GIA encoding and templates come from Miliastra-Tools. See THIRD_PARTY.md in the release package for full attributions.') }}</p>
      </template>
    </section>
    <form method="dialog">
      <button class="close" :aria-label="t('关闭关于窗口', 'Close About dialog')" data-icon="close"><StudioIcon name="close" /></button>
      <button class="secondary">{{ t('关闭', 'Close') }}</button>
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
