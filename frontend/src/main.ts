import {createApp} from 'vue'
import 'virtual:uno.css';
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import "./style/reset.css"
import {router} from "@/router/router"
import {pinia} from "./stores/stores";
import { setupAppMessage } from './utils/message'

setupAppMessage()

const app = createApp(App)
app.use(ElementPlus)
app.use(router)
app.use(pinia)
app.mount('#app')
