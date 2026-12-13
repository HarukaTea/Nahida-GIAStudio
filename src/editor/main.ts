import { createApp } from 'vue'
import App from './EditorApp.vue'
import ResourceSetup from './ResourceSetup.vue'
import '../styles/controls.css'

createApp(window.chrome?.webview ? ResourceSetup : App).mount('#editor-app')
