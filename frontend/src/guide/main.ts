import { createApp } from 'vue'
import App from './GuideApp.vue'
import '../styles/controls.css'
import { initDocumentLocale } from '../i18n'

initDocumentLocale('NahidaGIAStudio - MCP 接入与地编教程', 'NahidaGIAStudio - MCP & Level Design Guide')
createApp(App).mount('#guide-app')
