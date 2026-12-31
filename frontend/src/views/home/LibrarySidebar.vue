<template>
    <aside class="sidebar" aria-label="触发词筛选">
        <div class="shortcuts">
            <button :aria-pressed="!file && !starred && !tagId" @click="$emit('reset')">
                <i class="fas fa-layer-group"></i>全部触发词
            </button>
            <button :aria-pressed="starred" @click="$emit('star')">
                <i :class="[starred ? 'fas' : 'far', 'fa-star']"></i>星标
            </button>
            <button @click="$emit('history')"><i class="fas fa-clock-rotate-left"></i>撤销与回收站</button>
        </div>

        <section class="files">
            <h2>
                配置文件
                <button title="新建配置文件" @click="$emit('create')"><i class="fas fa-plus"></i></button>
            </h2>
            <div class="items">
                <button v-for="name in files" :key="name" :aria-pressed="file === name"
                    :title="name.startsWith('_') ? name + '（不自动加载）' : name"
                    @click="$emit('file', name === file ? '' : name)">
                    <i :class="name.startsWith('_') ? 'fas fa-lock' : 'far fa-file-lines'"></i>
                    <span>{{ name }}</span>
                </button>
                <button v-if="!files.length" @click="$emit('create')">新建配置文件</button>
            </div>
        </section>

        <section class="tags">
            <h2>
                标签
                <button title="标签管理" @click="$router.push('/tags-manage')"><i class="fas fa-sliders"></i></button>
            </h2>
            <input v-if="tags.length > 8" v-model="query" type="search" aria-label="查找标签" placeholder="查找标签" />
            <div class="items">
                <button v-for="tag in visibleTags" :key="tag.id" :aria-pressed="tag.id === tagId"
                    :title="tag.name" @click="$emit('tag', tag.id)">
                    <span class="dot" :style="{ backgroundColor: tag.color }"></span>
                    <span>{{ tag.name }}</span>
                    <small title="全部文件中的触发词数">{{ tag.count }}</small>
                </button>
                <button v-if="!tags.length" @click="$router.push('/tags-manage')"><i class="fas fa-plus"></i>添加标签</button>
                <p v-else-if="!visibleTags.length">没有匹配的标签</p>
            </div>
        </section>
    </aside>
</template>

<script lang="ts" setup>
import { computed, ref } from 'vue'
import type { Tag } from '../../utils/api'

const props = defineProps<{
    file: string
    files: string[]
    tags: Tag[]
    tagId: string
    starred: boolean
}>()
defineEmits<{
    reset: []
    star: []
    history: []
    create: []
    file: [name: string]
    tag: [id: string]
}>()
const query = ref('')
const visibleTags = computed(() => {
    const keyword = query.value.trim().toLowerCase()
    return props.tags.length > 8 && keyword
        ? props.tags.filter(tag => tag.name.toLowerCase().includes(keyword))
        : props.tags
})
</script>

<style scoped>
.sidebar {
    display: flex;
    flex-direction: column;
    min-height: 0;
    background: var(--bg-main);
    border-right: 1px solid var(--divider);
    padding: 16px 12px 0;
}
.shortcuts, .items { display: grid; gap: 3px; grid-template-columns: minmax(0, 1fr); }
button {
    display: flex;
    align-items: center;
    gap: 11px;
    min-width: 0;
    padding: 0 12px;
    height: 35px;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
    font-size: 13px;
}
button i { width: 16px; font-size: 14px; color: var(--text-light); }
button span { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
button:hover { background: var(--bg-hover); color: var(--text-main); }
button:focus-visible { outline-offset: -2px; }
button[aria-pressed="true"] { background: var(--primary-light); color: var(--primary); font-weight: 600; }
button[aria-pressed="true"] i { color: inherit; }
.shortcuts button { height: 38px; font-size: 14px; }
section {
    display: flex;
    flex-direction: column;
    border-top: 1px solid var(--divider);
    margin-top: 16px;
    padding-top: 12px;
    min-height: 0;
}
.files { max-height: 34%; flex-shrink: 0; }
.tags { flex: 1; padding-bottom: 12px; }
h2 {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 4px 5px 12px;
    color: var(--text-light);
    font-size: 12px;
    font-weight: 600;
}
h2 button { width: 28px; height: 28px; padding: 0; justify-content: center; }
h2 i { font-size: 13px; }
.items { overflow-y: auto; scrollbar-width: thin; }
input {
    width: calc(100% - 12px);
    margin: 0 6px 6px;
    padding: 6px 8px;
    border-radius: 6px;
    border: 1px solid var(--border);
    color: var(--text-main);
    background: var(--bg-card);
    font-size: 12px;
}
input:focus { outline: 1px solid var(--primary); }
.dot {
    flex: 0 0 9px;
    height: 9px;
    border-radius: 50%;
    margin: 0 3.5px;
    box-shadow: inset 0 0 0 1px rgb(0 0 0 / 8%);
}
small, p { color: var(--text-light); font-size: 12px; }
small { margin-left: auto; font-variant-numeric: tabular-nums; }
p { padding: 6px 12px; }
</style>
