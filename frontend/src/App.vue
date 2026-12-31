<style scoped>
.devtools-btn {
    position: fixed;
    bottom: 12px;
    right: 12px;
    z-index: 9999;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--bg-card);
    color: var(--text-secondary);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: color 0.2s, border-color 0.2s, background-color 0.2s;
}

.devtools-btn:hover {
    color: var(--primary);
    border-color: var(--primary);
    background-color: var(--primary-light);
}
</style>
<template>
    <router-view></router-view>
    <button
        v-if="apiReady && isDev"
        class="devtools-btn"
        title="开发者工具"
        aria-label="开发者工具"
        @click="openDevTools"
    >
        <i class="fas fa-bug" style="font-size: 12px;"></i>
    </button>
</template>

<script lang="ts" setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { initCrossWindowSync } from './utils/editorState'
import { initTheme, watchSystemTheme } from './utils/theme'
import { api, waitForApi, type AmberUpdateStatus } from './utils/api'
import { QUICK_ADD_SHOWN_EVENT, restoreQuickAddRoute } from './utils/quickAddRoute'
import {
    releaseMessageSeenId,
    releaseMessageSeenPatch,
    requestedUpdateAction,
    shouldPromptForUpdate,
    shouldShowReleaseMessage,
    UPDATE_PROMPT_OPTIONS,
    UPDATE_RETRY_OPTIONS,
} from './utils/updateUi'

const apiReady = ref(false)
const isDev = ref(false)
const router = useRouter()
const UPDATE_PROMPT_KEY = 'amber.update-version.prompted'
const RELEASE_STATE_POLL_INTERVAL_MS = 5 * 60 * 1000
const UPDATE_PROGRESS_POLL_INTERVAL_MS = 500
const UPDATE_READY_EVENT = 'amber:update-ready'
const UPDATE_AVAILABLE_EVENT = 'amber:update-available'
let releaseTimer: number | undefined
let pollingReleaseState = false
let persistedReleaseMessageId: string | null = null
let releaseMessageStateLoaded = false
let requestedUpdateVersion: string | null = null
let updateWindowAvailable = false

async function openDevTools() {
    try {
        const result = await api.openDevTools()
        if (!result.success) {
            console.warn('打开开发者工具失败:', result.error)
        }
    } catch (e) {
        console.warn('打开开发者工具失败:', e)
    }
}

async function handleQuickAddShown() {
    try {
        await restoreQuickAddRoute(
            router.currentRoute.value.path,
            path => router.replace(path),
        )
    } catch (error) {
        console.warn('恢复快速添加页面失败:', error)
    }
}

function rememberRequestedUpdate(version: string) {
    requestedUpdateVersion = version
    sessionStorage.setItem(UPDATE_PROMPT_KEY, version)
}

function clearRequestedUpdate(version: string) {
    if (requestedUpdateVersion === version) requestedUpdateVersion = null
    if (sessionStorage.getItem(UPDATE_PROMPT_KEY) === version) {
        sessionStorage.removeItem(UPDATE_PROMPT_KEY)
    }
}

async function refreshRequestedUpdateStatus(fallback: AmberUpdateStatus) {
    try {
        const status = await api.getAppUpdateStatus()
        if (status.success) return status
    } catch {}
    return fallback
}

function waitForUpdateProgress() {
    return new Promise<void>((resolve) => {
        window.setTimeout(resolve, UPDATE_PROGRESS_POLL_INTERVAL_MS)
    })
}

async function showUpdateProgress() {
    try {
        const result = await api.showAppUpdateWindow()
        if (result.success) {
            updateWindowAvailable = true
            return
        }
        console.warn('显示更新状态窗口失败:', result.error)
    } catch (error) {
        console.warn('显示更新状态窗口失败:', error)
    }
    updateWindowAvailable = false
    await router.push({ path: '/settings', query: { section: 'about' } })
}

async function runRequestedUpdate(version: string, initialStatus: AmberUpdateStatus) {
    let status = initialStatus
    rememberRequestedUpdate(version)
    await showUpdateProgress()
    while (requestedUpdateVersion === version) {
        const action = requestedUpdateAction(version, status)
        if (action === 'stale') {
            clearRequestedUpdate(version)
            return
        }

        let error = ''
        try {
            if (action === 'start') {
                const result = await api.startAppUpdateDownload()
                if (!result.success) {
                    error = result.error || '无法下载更新'
                } else {
                    status = { ...status, stage: 'downloading', error: '' }
                }
            } else if (action === 'install') {
                const result = await api.installAppUpdate()
                if (result.success) return
                status = await refreshRequestedUpdateStatus(status)
                error = result.error || '无法安装更新'
            } else if (action === 'retry') {
                error = status.error || status.message || '更新未能完成'
            } else if (status.stage === 'installing') {
                return
            }
        } catch (caught) {
            error = caught instanceof Error ? caught.message : '无法继续更新'
        }

        if (error) {
            if (updateWindowAvailable && status.stage === 'error') {
                await waitForUpdateProgress()
                status = await refreshRequestedUpdateStatus(status)
                continue
            }
            clearRequestedUpdate(version)
            await ElMessageBox.alert(error, '更新失败', UPDATE_RETRY_OPTIONS)
            rememberRequestedUpdate(version)
            status = { ...status, stage: 'available', error: '', message: '' }
            continue
        }

        await waitForUpdateProgress()
        status = await refreshRequestedUpdateStatus(status)
    }
}

async function pollReleaseState() {
    if (pollingReleaseState || ['/quick-add', '/update'].includes(router.currentRoute.value.path)) return
    pollingReleaseState = true
    try {
        const status = await api.getAppUpdateStatus()
        if (!status.success || !status.configured) return

        if (!releaseMessageStateLoaded) {
            try {
                const settings = await api.getAppSettings()
                if (settings.success) {
                    persistedReleaseMessageId = releaseMessageSeenId(settings.settings)
                }
            } catch (error) {
                console.warn('读取远程消息已读状态失败:', error)
            } finally {
                releaseMessageStateLoaded = true
            }
        }

        if (shouldShowReleaseMessage(persistedReleaseMessageId, status.broadcast)) {
            const message = status.broadcast!
            persistedReleaseMessageId = message.id
            try {
                const saved = await api.updateAppSettings(releaseMessageSeenPatch(message.id))
                if (!saved.success) console.warn('保存远程消息已读状态失败:', saved.error)
            } catch (error) {
                console.warn('保存远程消息已读状态失败:', error)
            }
            await api.showMainWindowForNotification()
            await ElMessageBox.alert(message.body, message.title, {
                type: message.level,
                confirmButtonText: '知道了',
                closeOnClickModal: false,
                closeOnPressEscape: true,
            })
        }

        if (shouldPromptForUpdate(sessionStorage.getItem(UPDATE_PROMPT_KEY), status)) {
            const version = status.latest!.version
            sessionStorage.setItem(UPDATE_PROMPT_KEY, version)
            await api.showMainWindowForNotification()
            try {
                await ElMessageBox.alert(
                    `Amber ${version} 已发布。`,
                    '发现新版本',
                    UPDATE_PROMPT_OPTIONS,
                )
                await runRequestedUpdate(version, status)
            } catch (error) {
                clearRequestedUpdate(version)
                throw error
            }
        }
    } catch (error) {
        console.warn('读取更新状态失败:', error)
    } finally {
        pollingReleaseState = false
    }
}

async function handleUpdateReady() {
    try {
        await waitForApi(5000)
        await pollReleaseState()
    } catch (error) {
        console.warn('读取已就绪更新失败:', error)
    }
}

onMounted(async () => {
    initCrossWindowSync()
    watchSystemTheme()
    window.addEventListener(QUICK_ADD_SHOWN_EVENT, handleQuickAddShown)
    window.addEventListener(UPDATE_READY_EVENT, handleUpdateReady)
    window.addEventListener(UPDATE_AVAILABLE_EVENT, handleUpdateReady)
    try {
        await waitForApi(5000)
        apiReady.value = true
        await initTheme()

        // 仅开发模式显示右下角开发者工具按钮（构建后隐藏）
        try {
            const devRes = await api.isDevMode()
            isDev.value = !!devRes.dev
        } catch {
            isDev.value = false
        }

        if (!['/quick-add', '/update'].includes(router.currentRoute.value.path)) {
            await pollReleaseState()
            releaseTimer = window.setInterval(pollReleaseState, RELEASE_STATE_POLL_INTERVAL_MS)
        }
    } catch (e) {
        // pywebview 不可用时用默认浅色
        isDev.value = false
    }
})

onBeforeUnmount(() => {
    window.removeEventListener(QUICK_ADD_SHOWN_EVENT, handleQuickAddShown)
    window.removeEventListener(UPDATE_READY_EVENT, handleUpdateReady)
    window.removeEventListener(UPDATE_AVAILABLE_EVENT, handleUpdateReady)
    if (releaseTimer !== undefined) window.clearInterval(releaseTimer)
})
</script>
