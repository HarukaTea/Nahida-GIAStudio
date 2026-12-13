import { createApp } from 'vue'
import App from './EditorApp.vue'
import ResourceSetup from './ResourceSetup.vue'

createApp(window.chrome?.webview ? ResourceSetup : App).mount('#editor-app')
