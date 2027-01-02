import { createApp } from 'vue'
import './home.css'
import HomeApp from './HomeApp.vue'
import { initDocumentLocale } from '../i18n'

initDocumentLocale('NahidaGIAStudio - 首页', 'NahidaGIAStudio - Home')
createApp(HomeApp).mount('#home-app')
