import Home from "@/views/Home.vue"
const TagsManage = () => import("@/views/TagsManage.vue")
const Settings = () => import("@/views/Settings.vue")
import QuickAdd from "@/views/QuickAdd.vue";
import EspansoSetup from "@/views/EspansoSetup.vue";
const MatchConfig = () => import("@/views/MatchConfig.vue")
const Packages = () => import("@/views/Packages.vue")
import UpdateStatus from "@/views/UpdateStatus.vue";
import {api, waitForApi} from "@/utils/api";
import {createRouter, createWebHashHistory} from "vue-router";

const routes = [
    {path: "/", component: Home},
    {path: "/tags-manage", component: TagsManage},
    {path: "/settings", component: Settings},
    {path: "/quick-add", component: QuickAdd},
    {path: "/setup", component: EspansoSetup},
    {path: "/match-config", component: MatchConfig},
    {path: "/packages", component: Packages},
    {path: "/update", component: UpdateStatus},
]

const router = createRouter({
    history: createWebHashHistory(),
    routes
})

// Dedicated quick-add and update WebViews must mount before onboarding finishes.
const engineOptionalPaths = new Set(['/setup', '/settings', '/quick-add', '/update'])

router.beforeEach(async (to) => {
    if (engineOptionalPaths.has(to.path)) return true

    try {
        await waitForApi(5000)
        const result = await api.checkCoreEngine()
        const installed = result.success && (result.installed || result.installed_str === 'yes')
        return installed ? true : { path: '/setup', replace: true }
    } catch {
        return { path: '/setup', replace: true }
    }
})

export {
    router
}
