import { createApp } from 'vue'
import App from './EditorApp.vue'
import ResourceSetup from './ResourceSetup.vue'
import '../styles/controls.css'
import { initDocumentLocale } from '../i18n'

initDocumentLocale('NahidaGIAStudio - 千星场景设计', 'NahidaGIAStudio - Scene Editor')
createApp(window.chrome?.webview ? ResourceSetup : App).mount('#editor-app')
