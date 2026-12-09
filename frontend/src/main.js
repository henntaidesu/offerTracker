import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { i18n } from './i18n'
import { loadSetup } from './setup'
import './styles.css'

createApp(App).use(router).use(i18n).mount('#app')
loadSetup() // applies the fixed language, or opens the first-run screen

