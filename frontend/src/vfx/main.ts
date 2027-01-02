import { createApp } from 'vue'
import '../styles/controls.css'
import './vfx.css'
import VfxResourceSetup from './VfxResourceSetup.vue'
import { initDocumentLocale } from '../i18n'

initDocumentLocale('NahidaGIAStudio - 千星 VFX 特效预览', 'NahidaGIAStudio - VFX Preview')
createApp(VfxResourceSetup).mount('#editor-app')
