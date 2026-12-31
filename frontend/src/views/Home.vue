<style scoped>
.home {
    height: 100vh;
    overflow: hidden;
    display: grid;
    --sidebar-width: clamp(190px, 18.5vw, 242px);
    grid-template-columns: var(--sidebar-width) minmax(0, 1fr);
    grid-template-rows: 66px minmax(0, 1fr) auto;
    background: var(--bg-card);
    --gutter: clamp(16px, 2vw, 32px);
}
.header {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: var(--sidebar-width) minmax(0, 1fr);
    align-items: center;
    border-bottom: 1px solid var(--divider);
    position: relative;
    z-index: 10;
}
.brand-lockup {
    display: flex;
    align-items: center;
    gap: 9px;
    padding-left: 21px;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.6px;
}
.brand-mark { width: 34px; height: 34px; }
.search-box, .header-right {
    grid-area: 1 / 2;
    display: flex;
    align-items: center;
}
.search-box {
    justify-self: start;
    margin-left: var(--gutter);
    width: min(540px, 100% - 320px);
    height: 37px;
    gap: 10px;
    padding: 0 9px 0 13px;
    color: var(--text-light);
    background: var(--bg-main);
    border: 1px solid var(--divider);
    border-radius: 9px;
}
.search-box:focus-within {
    border-color: var(--accent);
    background: var(--bg-card);
    box-shadow: 0 0 0 3px var(--focus-ring);
}
.search-box input {
    background: transparent;
    color: var(--text-main);
    min-width: 0;
    flex: 1;
    outline: none;
    border: 0;
    font-size: 13px;
}
.search-box input::placeholder { color: var(--text-light); }
kbd {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 5px;
    padding: 1px 5px;
    font: 12px "Segoe UI", sans-serif;
}
.header-right { justify-self: end; gap: 6px; margin-right: var(--gutter); }
.header :deep(.el-dropdown-menu__item i) { width: 18px; margin-right: 7px; text-align: center; }
.header button, .engine button, main button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    height: 32px;
    min-width: 32px;
    flex-shrink: 0;
    padding: 0 7px;
    border: none;
    border-radius: 7px;
    background: transparent;
    color: var(--text-secondary);
    font-size: 13px;
    white-space: nowrap;
    cursor: pointer;
}
.header-right button { width: 35px; height: 36px; font-size: 16px; }
.header button:hover, main button:hover, .engine button:hover { color: var(--text-main); background: var(--bg-hover); }
.header .create {
    width: auto;
    margin-right: 8px;
    padding: 0 16px;
    background: var(--accent);
    color: var(--accent-ink);
    border: 1px solid rgb(139 84 0 / 12%);
    font-size: 14px;
    font-weight: 600;
    box-shadow: 0 1px 2px rgb(112 65 0 / 10%);
}
.header .create:hover { background: var(--accent-hover); color: var(--accent-ink); }
.engine {
    grid-area: 3 / 1;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0 20px;
    min-height: 51px;
    font-size: 12px;
    color: var(--text-secondary);
    background: var(--bg-main);
    border-top: 1px solid var(--divider);
    border-right: 1px solid var(--divider);
}
.engine span {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #24ac7c;
    box-shadow: 0 0 0 4px rgb(36 172 124 / 12%);
}
.engine.stopped { gap: 7px; padding: 0 12px; }
.stopped span { background: var(--accent); box-shadow: 0 0 0 4px var(--focus-ring); }
.stopped button { margin-left: auto; color: var(--primary); font-weight: 600; }
.content-wrapper {
    grid-area: 2 / 2 / -1;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    padding: 0 var(--gutter);
}
.toolbar, .file-tools, .view-options { display: flex; align-items: center; gap: 9px; }
.toolbar { min-height: 68px; }
.toolbar h1 {
    font-size: 19px;
    font-weight: 600;
    white-space: nowrap;
    text-overflow: ellipsis;
    overflow: hidden;
}
.total { white-space: nowrap; color: var(--text-light); font-variant-numeric: tabular-nums; }
.toolbar .reset-filter { color: var(--primary); font-size: 12px; gap: 4px; }
.file-tools { gap: 1px; }
.view-options { margin-left: auto; }
.sort { position: relative; }
.sort i { position: absolute; top: 10px; left: 10px; pointer-events: none; color: var(--text-light); }
.toolbar select, main .icon-btn {
    height: 32px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: 7px;
    font-size: 13px;
    background: var(--bg-card);
    color: var(--text-secondary);
    cursor: pointer;
}
.toolbar .sort select { padding-left: 27px; }
.toolbar select:hover, main .icon-btn:hover { background: var(--bg-main); }
main .icon-btn[aria-pressed="true"] { background: var(--primary-light); color: var(--primary); }
.compact { display: none; }
.load-errors { max-height: 84px; overflow: auto; overflow-wrap: anywhere; color: var(--danger); }
.load-errors button { color: inherit; text-decoration: underline; }
.batch-action-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 5px;
    padding: 6px 10px;
    background: var(--primary-light);
    border-radius: 8px;
    margin-bottom: 8px;
}
.batch-action-bar strong { white-space: nowrap; color: var(--primary); margin-right: 6px; }
.batch-action-bar button:last-child { margin-left: auto; }
.batch-action-bar button:hover { background: var(--bg-card); }
.batch-action-bar .danger, main button.danger:hover { color: var(--danger); }
main button.danger:hover { background: var(--danger-light); }
.table-wrapper {
    flex: 1;
    overflow-y: auto;
    min-height: 0;
}
.table-wrapper :deep(.el-table) {
    --el-table-row-hover-bg-color: var(--bg-main);
    font-size: 13px;
}
.table-wrapper :deep(.el-table__inner-wrapper::before) { display: none; }
.table-wrapper :deep(.el-table th.el-table__cell) { padding: 8px 0; font-size: 12px; font-weight: 600; }
.table-wrapper :deep(th:first-child) { border-radius: 8px 0 0 8px; }
.table-wrapper :deep(th:last-child) { border-radius: 0 8px 8px 0; }
.table-wrapper :deep(.el-table .cell) { padding: 0 8px; overflow-wrap: anywhere; word-break: break-word; }
.table-wrapper :deep(.el-table .star-column .cell) { padding: 0; }
.table-wrapper :deep(.el-table .selected td.el-table__cell) {
    background: color-mix(in srgb, var(--primary-light) 55%, var(--bg-card));
}
.table-wrapper input { cursor: pointer; width: 15px; height: 15px; vertical-align: middle; }
.table-wrapper button { height: 30px; min-width: 30px; font-size: 14px; color: var(--text-light); }
.table-wrapper button:hover { color: var(--primary); background: var(--primary-light); }
.table-wrapper .star { color: color-mix(in srgb, var(--text-light) 62%, transparent); font-size: 15px; }
.table-wrapper .star[aria-pressed="true"], .table-wrapper .star:hover { color: #eda00d; }
.table-wrapper code {
    font: 600 14px/1.65 Consolas, "Microsoft YaHei UI", monospace;
    color: var(--primary);
    background: color-mix(in srgb, var(--primary-light) 65%, var(--bg-card));
    border-radius: 5px;
    padding: 2px 7px;
    box-decoration-break: clone;
}
.preview { display: flex; gap: 7px; align-items: center; }
.preview i { color: var(--text-light); }
.file-name, .tag {
    white-space: nowrap;
    text-overflow: ellipsis;
    overflow: hidden;
}
.preview span {
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    font-size: 14px;
    line-height: 20px;
    color: var(--text-main);
}
.file-name { display: block; color: var(--text-secondary); }
.tag {
    display: inline-block;
    vertical-align: middle;
    max-width: 100%;
    margin: 2px 4px 2px 0;
    padding: 0 8px;
    border-radius: 5px;
    font-size: 12px;
    line-height: 22px;
    background: color-mix(in srgb, var(--tag) 14%, var(--bg-card));
    color: color-mix(in srgb, var(--tag) 42%, var(--text-main));
}
.row-actions { display: flex; align-items: center; justify-content: center; gap: 4px; }
.empty { display: grid; justify-items: center; gap: 13px; padding: 26px; line-height: 1.5; }
.empty i { font-size: 30px; color: var(--text-light); }
.empty strong { font-size: 15px; color: var(--text-main); }
.content-wrapper :deep(.el-pagination) { justify-content: center; padding: 7px 0; }
@media (max-width: 989px) {
    .home { --sidebar-width: 135px; grid-template-rows: 58px auto minmax(0, 1fr); --gutter: 12px; }
    .brand-lockup { padding-left: 14px; }
    .sidebar, .toolbar h1, .engine:not(.stopped) { display: none; }
    .engine.stopped { grid-area: 2 / 1 / auto / -1; min-height: 32px; background: var(--primary-light); }
    .content-wrapper { grid-area: 3 / 1 / auto / -1; }
    .toolbar { min-height: 56px; flex-wrap: wrap; padding: 10px 0; gap: 6px; }
    .compact { display: flex; gap: 6px; align-items: center; }
    .compact select { width: clamp(140px, 19vw, 215px); }
    .compact :deep(.el-select) { width: 130px; }
    .file-tools { order: 1; width: 100%; }
    .file-tools button { height: 27px; }
}

/* 弹窗遮罩 - 仅用于 Home.vue 内联弹窗 */
.modal-overlay {
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background-color: rgba(0, 0, 0, 0.5);
    display: flex; align-items: center; justify-content: center;
    z-index: 1000;
    animation: fadeIn 0.2s ease-out;
}
.modal {
    background-color: var(--bg-card);
    border-radius: 12px;
    box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1);
    width: 100%; max-width: 496px; max-height: 90vh;
    overflow: hidden;
    animation: slideIn 0.2s ease-out;
}
.modal-header {
    padding: 0.75rem;
    border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
}
.modal-title {
    font-size: 1.25rem; font-weight: 600; color: var(--text-main);
    display: flex; align-items: center; gap: 0.5rem;
}
.modal-close {
    width: 32px; height: 32px;
    display: flex; align-items: center; justify-content: center;
    border-radius: 6px; color: var(--text-light);
    background-color: transparent; border: none; cursor: pointer;
    transition: all 0.2s;
}
.modal-close:hover { background-color: var(--danger-light); color: var(--danger); }
.modal-body { padding: 0.75rem; max-height: calc(90vh - 140px); overflow-y: auto; }
.modal-footer {
    padding: 1rem; border-top: 1px solid var(--border);
    display: flex; justify-content: flex-end; gap: 0.75rem;
    background-color: var(--bg-main);
}
.modal-footer .btn { padding: 0.5rem 1rem; font-size: 0.8rem; min-width: 80px; }
.form-group { margin-bottom: 1rem; }
.form-label { display: block; margin-bottom: 0.5rem; font-size: 0.875rem; font-weight: 500; color: var(--text-main); }
.form-control {
    width: 100%; padding: 0.6rem; border: 1px solid var(--border);
    border-radius: 8px; font-size: 0.875rem; transition: all 0.2s; background-color: var(--bg-card);
}
.form-control:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--focus-ring); }
.form-control-sm {
    padding: 0.3rem 0.5rem; border: 1px solid var(--border); border-radius: 6px;
    font-size: 0.8rem; background: var(--bg-card); outline: none; color: var(--text-main);
}
.btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 0.5rem;
    padding: 0.75rem 1.5rem; border-radius: 8px; font-size: 0.875rem; font-weight: 500;
    cursor: pointer; transition: all 0.2s; border: none; min-width: 100px;
}
.btn-primary { background-color: var(--accent); color: var(--accent-ink); }
.btn-primary:hover { background-color: var(--accent-hover); }
.btn-primary:disabled { background-color: var(--text-light); cursor: not-allowed; }
.btn-outline { background-color: transparent; border: 1px solid var(--border); color: var(--text-secondary); }
.btn-outline:hover { border-color: var(--primary); color: var(--primary); }

@keyframes fadeIn {
    from { opacity: 0; }
    to { opacity: 1; }
}
@keyframes slideIn {
    from { opacity: 0; transform: translateY(-20px) scale(0.95); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}

</style>

<template>
    <div class="home">
        <header class="header">
            <div class="brand-lockup">
                <img class="brand-mark" src="/amber-mark.png" alt="">
                Amber
            </div>
            <div class="search-box">
                <i class="fas fa-search"></i>
                <input ref="searchInput" v-model="state.searchKeyword"
                    @keydown.esc="!$event.isComposing && clearSearch()" aria-label="搜索触发词" aria-keyshortcuts="Control+k"
                    placeholder="搜索触发词、正文、标签或文件名" type="text" />
                <button v-if="state.searchKeyword" title="清空搜索" @click="clearSearch"><i class="fas fa-circle-xmark"></i></button>
                <kbd v-else>Ctrl K</kbd>
            </div>

            <div class="header-right">
                <button class="create" @click="methods.openCreateModal"><i class="fas fa-plus"></i>新建触发词</button>
                <button title="刷新数据" @click="methods.refreshData"><i class="fas fa-sync-alt"></i></button>
                <button title="设置" @click="$router.push('/settings')"><i class="fas fa-cog"></i></button>
                <el-dropdown trigger="click" placement="bottom-end" :teleported="false" @command="methods.handleMoreMenu">
                    <button title="更多"><i class="fas fa-ellipsis"></i></button>
                    <template #dropdown>
                        <el-dropdown-menu>
                            <el-dropdown-item command="/match-config"><i class="fas fa-folder-open"></i>配置文件管理</el-dropdown-item>
                            <el-dropdown-item command="/tags-manage"><i class="fas fa-tags"></i>标签管理</el-dropdown-item>
                            <el-dropdown-item command="/packages"><i class="fas fa-box"></i>包管理</el-dropdown-item>
                            <el-dropdown-item command="emmet"><i class="fas fa-code"></i>Emmet 设置</el-dropdown-item>
                            <el-dropdown-item command="history" divided><i class="fas fa-undo"></i>撤销与回收站</el-dropdown-item>
                            <el-dropdown-item command="import"><i class="fas fa-file-import"></i>导入触发词</el-dropdown-item>
                            <el-dropdown-item command="export"><i class="fas fa-file-export"></i>导出触发词</el-dropdown-item>
                            <el-dropdown-item command="conflicts" divided><i class="fas fa-exclamation-triangle"></i>冲突检测</el-dropdown-item>
                            <el-dropdown-item command="scan_log"><i class="fas fa-chart-bar"></i>刷新使用统计</el-dropdown-item>
                            <el-dropdown-item command="about" divided><i class="fas fa-circle-info"></i>关于 Amber</el-dropdown-item>
                        </el-dropdown-menu>
                    </template>
                </el-dropdown>
            </div>
        </header>

        <LibrarySidebar :file="state.selectedFileName" :files="state.files" :tags="state.tags"
            :tag-id="state.selectedTagId" :starred="onlyStars"
            @reset="resetLibrary" @star="onlyStars = !onlyStars" @history="historyVisible = true"
            @create="methods.createConfigFile" @file="selectFile" @tag="methods.handleTagFilter" />
        <div v-if="state.engineRunning !== null" class="engine" :class="{ stopped: !state.engineRunning }" role="status">
            <span></span>Espanso {{ state.engineRunning ? '运行中' : '未运行' }}
            <button v-if="!state.engineRunning" @click="methods.startEngine" :disabled="state.engineStarting">
                {{ state.engineStarting ? '启动中' : '启动' }}
            </button>
        </div>

        <main class="content-wrapper">
            <div class="toolbar">
                <div class="file-selector-group compact">
                    <select v-model="state.selectedFileName" @change="methods.handleFileChange"
                        aria-label="配置文件" :title="state.selectedFileName || '全部文件'">
                        <option value="">全部文件</option>
                        <option v-for="file in state.files" :key="file" :value="file">
                            {{ file }}{{ file.startsWith('_') ? '（不自动加载）' : '' }}
                        </option>
                    </select>
                    <button @click="methods.createConfigFile" title="新建配置文件"><i class="fas fa-plus"></i></button>
                    <button class="icon-btn" :aria-pressed="onlyStars" @click="onlyStars = !onlyStars">
                        <i :class="[onlyStars ? 'fas' : 'far', 'fa-star']"></i>星标
                    </button>
                    <el-select v-model="state.selectedTagId" filterable clearable value-on-clear=""
                        aria-label="标签筛选" placeholder="全部标签">
                        <el-option v-for="tag in state.tags" :key="tag.id" :value="tag.id" :label="tag.name + ' (' + tag.count + ')'"/>
                    </el-select>
                </div>
                <h1 :title="listTitle">{{ listTitle }}</h1>
                <span class="total" aria-live="polite">{{ ordered.length }} 条</span>
                <button v-if="hasFilters" class="reset-filter" title="清除搜索、星标和标签筛选" @click="clearFilters">
                    <i class="fas fa-xmark"></i>清除筛选
                </button>
                <div v-if="state.selectedFileName" class="file-tools">
                    <button @click="methods.openRawFileModal(0)" title="编辑源文件"><i class="fas fa-file-code"></i></button>
                    <button @click="methods.openGlobalVarsModal" title="全局变量"><i class="fas fa-globe"></i></button>
                    <button @click="methods.openImportsModal" title="导入管理"><i class="fas fa-link"></i></button>
                    <template v-if="!/^base\.ya?ml$/i.test(state.selectedFileName)">
                        <button @click="methods.renameConfigFile" title="重命名文件"><i class="fas fa-pen"></i></button>
                        <button class="danger" @click="methods.deleteConfigFile" title="删除文件"><i class="fas fa-trash"></i></button>
                    </template>
                </div>
                <div class="view-options">
                    <label class="sort">
                        <i class="fas fa-arrow-down-wide-short"></i>
                        <select v-model="ranking" aria-label="排序">
                            <option value="">原始顺序</option><option value="usage">最常使用</option>
                            <option value="recent">最近使用</option><option value="edited">最近编辑</option>
                        </select>
                    </label>
                    <el-popover trigger="click" placement="bottom-end" width="170">
                        <template #reference><button class="icon-btn"><i class="fas fa-columns"></i>显示列</button></template>
                        <el-checkbox-group v-model="columns">
                            <el-checkbox v-for="col in optionalColumns" :key="col" :value="col" style="display:flex">{{ col }}</el-checkbox>
                        </el-checkbox-group>
                    </el-popover>
                </div>
            </div>

            <div v-if="state.loadErrors.length" role="alert" class="load-errors">
                <div v-for="issue in state.loadErrors" :key="issue.file">
                    <i class="fas fa-circle-exclamation"></i> {{ issue.file }}　{{ issue.message }}
                    <button v-if="issue.file" @click="methods.openRawFileModal(0, issue.file)">打开源码</button>
                </div>
            </div>
            <div v-if="state.selectedRows.length" class="batch-action-bar">
                <strong>已选 {{ state.selectedRows.length }} 项</strong>
                <button @click="methods.batchTag"><i class="fas fa-tags"></i>批量标签</button>
                <button @click="state.exportVisible = true"><i class="fas fa-file-export"></i>导出选中</button>
                <button @click="replaceVisible = true"><i class="fas fa-magnifying-glass"></i>查找替换</button>
                <button @click="methods.batchMove"><i class="fas fa-exchange-alt"></i>批量移动</button>
                <button class="danger" @click="methods.batchDelete"><i class="fas fa-trash"></i>批量删除</button>
                <button @click="methods.clearSelection"><i class="fas fa-times"></i>取消选择</button>
            </div>
            <div class="table-wrapper">
            <el-table ref="table" height="100%" :data="pageRows" row-key="id" @sort-change="changeSort"
                v-loading="state.loading" :row-class-name="rowClass">
                <template #empty>
                    <div v-if="!state.loading" class="empty">
                        <i :class="['fas', state.loadErrors.length ? 'fa-file-circle-exclamation' : hasFilters ? 'fa-search' : 'fa-keyboard']"></i>
                        <strong>{{ state.loadErrors.length ? '部分配置未能读取' : hasFilters ? '没有匹配的触发词' : '暂无触发词' }}</strong>
                        <button v-if="state.loadErrors.length" class="icon-btn" @click="methods.refreshData">重新加载</button>
                        <button v-else-if="hasFilters" class="icon-btn" @click="clearFilters">清除筛选</button>
                        <button v-else class="icon-btn" @click="methods.openCreateModal">新建触发词</button>
                    </div>
                </template>
                <el-table-column width="40" fixed="left" align="center">
                    <template #header>
                        <input type="checkbox" aria-label="选择全部筛选结果" :disabled="!ordered.length"
                            :checked="!!ordered.length && selectedIds.size === ordered.length"
                            :indeterminate="!!selectedIds.size && selectedIds.size < ordered.length"
                            @change="selectAll" />
                    </template>
                    <template #default="{ row }">
                        <input type="checkbox" :aria-label="'选择 ' + triggerName(row)" :checked="selectedIds.has(row.id)"
                            @click="methods.handleSelect($event, row)" />
                    </template>
                </el-table-column>
                <el-table-column label="" width="34" fixed="left" align="center" class-name="star-column">
                    <template #default="{row}">
                        <button class="star" :aria-pressed="!!row.starred" :aria-label="'星标 ' + triggerName(row)" @click="methods.toggleStar(row)">
                            <i :class="[row.starred ? 'fas' : 'far', 'fa-star']"></i>
                        </button>
                    </template>
                </el-table-column>
                <el-table-column prop="trigger" label="触发词" width="129" fixed="left">
                    <template #default="scope">
                        <code>{{ triggerName(scope.row) }}</code>
                    </template>
                </el-table-column>
                <el-table-column prop="type" v-if="columns.includes('类型')" label="类型" width="82">
                    <template #default="scope">
                        <span :style="{ display: 'inline-block', padding: '2px 8px', borderRadius: '12px', fontSize: '12px', background: methods.getTypeColor(scope.row.type).background, color: methods.getTypeColor(scope.row.type).color }">
                            {{ methods.getTypeLabel(scope.row.type) }}
                        </span>
                    </template>
                </el-table-column>
                <el-table-column prop="replace" label="内容预览" min-width="185">
                    <template #default="{ row }">
                        <div class="preview" :title="previews.get(row.id)">
                            <i v-if="previewIcons[row.outputType]" :class="previewIcons[row.outputType]" :title="methods.getTypeLabel(row.outputType)"></i>
                            <span>{{ previews.get(row.id) || '—' }}</span>
                        </div>
                    </template>
                </el-table-column>
                <el-table-column v-if="columns.includes('变量')" label="变量" width="120">
                    <template #default="scope">
                        <span v-if="scope.row.vars && scope.row.vars.length" style="font-size: 11px; color: var(--text-secondary);">
                            <span v-for="(v, i) in scope.row.vars.slice(0, 3)" :key="i" style="margin-right: 4px;">
                                {{ ({shell:'🖥',date:'📅',clipboard:'📋',random:'🎲',choice:'📌',echo:'💬',script:'⚙',form:'📝',match:'🔗'} as any)[v.type] || '📦' }}{{ v.name }}
                            </span>
                            <span v-if="scope.row.vars.length > 3">+{{ scope.row.vars.length - 3 }}</span>
                        </span>
                        <span v-else style="font-size: 11px; color: var(--text-light);">-</span>
                    </template>
                </el-table-column>
                <el-table-column prop="file_name" label="文件" width="120">
                    <template #default="scope"><span class="file-name" :title="scope.row.file_name">{{ scope.row.file_name }}</span></template>
                </el-table-column>
                <el-table-column prop="tags" v-if="columns.includes('标签')" label="标签" width="108">
                    <template #default="scope">
                        <span v-for="tag in scope.row.tags" :key="tag" class="tag" :title="tag"
                            :style="{ '--tag': tagColors.get(tag) || 'var(--primary)' }">{{ tag }}</span>
                    </template>
                </el-table-column>
                <el-table-column v-if="columns.includes('应用')" label="应用" width="60">
                    <template #default="scope">
                        <el-tooltip v-if="scope.row.filter_title || scope.row.filter_exec || scope.row.filter_class" content="旧版过滤字段无效：此触发词仍可能在所有应用生效，请改用应用配置" placement="top">
                            <i class="fas fa-window-maximize" style="color: var(--primary); font-size: 12px; cursor: help;"></i>
                        </el-tooltip>
                        <span v-else style="font-size: 11px; color: var(--text-light);">-</span>
                    </template>
                </el-table-column>
                <el-table-column prop="created_at" v-if="columns.includes('创建时间')" label="创建时间" width="160" sortable="custom">
                    <template #default="scope"><span style="font-size: 12px; color: var(--text-secondary);">{{ methods.formatDate(scope.row.created_at) }}</span></template>
                </el-table-column>
                <el-table-column prop="updated_at" v-if="columns.includes('更新时间')" label="更新时间" width="160" sortable="custom">
                    <template #default="scope"><span style="font-size: 12px; color: var(--text-secondary);">{{ methods.formatDate(scope.row.updated_at) }}</span></template>
                </el-table-column>
                <el-table-column v-if="columns.includes('统计')" label="统计" width="90" align="center">
                    <template #default="scope">
                        <div style="display: flex; align-items: center; gap: 4px; justify-content: center;">
                                                        <span style="font-size: 0.75rem; color: var(--text-secondary); min-width: 20px;" :title="triggerUsageCount(scope.row, state.triggerStats) === null ? 'Espanso 按实际输入统计，无法准确归属正则或单词边界触发词' : '所有别名的使用次数（同名触发词共享统计）'">{{ triggerUsageCount(scope.row, state.triggerStats) ?? '—' }}</span>
                        </div>
                    </template>
                </el-table-column>
                <el-table-column label="操作" width="90" fixed="right" align="center">
                    <template #default="{row}">
                        <div class="row-actions">
                            <button title="编辑" :aria-label="'编辑 ' + triggerName(row)" @click="methods.openEditModal(row)"><i class="far fa-pen-to-square"></i></button>
                            <el-dropdown trigger="click" placement="bottom-end">
                                <button :aria-label="triggerName(row) + ' 更多操作'"><i class="fas fa-ellipsis"></i></button>
                                <template #dropdown>
                                    <el-dropdown-menu>
                                        <el-dropdown-item @click="methods.moveTrigger(row)">移动</el-dropdown-item>
                                        <el-dropdown-item @click="methods.openViewSourceModal(row)">源码</el-dropdown-item>
                                        <el-dropdown-item divided @click="methods.handleDelete(row)">删除</el-dropdown-item>
                                    </el-dropdown-menu>
                                </template>
                            </el-dropdown>
                        </div>
                    </template>
                </el-table-column>
            </el-table>
            </div>
            <el-pagination v-if="ordered.length > pageSize" v-model:current-page="page" :total="ordered.length"
                :page-size="pageSize" layout="prev, pager, next" />
        </main>

        <!-- ===== Extracted Modal Components ===== -->
        <TriggerFormModal ref="formModal"
            :visible="state.vis"
            :is-edit-mode="state.isEditMode"
            :editing-trigger-id="state.editingTriggerId"
            :files="state.files"
            :tags="state.tags"
            :initial-form="state.form"
            :initial-save-to-file="state.saveToFile"
            :emmet-config="state.emmetConfig"
            :editor-theme="editorSettings.theme"
            @close="methods.closeModal"
            @saved="methods.loadData"
            @create-tag="methods.handleCreateTag"
            @update:editor-theme="methods.handleEditorThemeChange"
        />

        <RawFileModal ref="rawModal"
            :visible="state.rawFileModalVisible"
            :file-name="state.rawFileName"
            :revision="state.rawRevision"
            :content="state.rawFileContent"
            :highlight-line="state.rawFileHighlightLine"
            :editor-theme="editorSettings.theme"
            @close="methods.closeRawFileModal"
            @saved="methods.loadData"
            @update:editor-theme="methods.handleEditorThemeChange"
        />

        <EmmetSettingsModal
            :visible="state.emmetSettingsVisible"
            :emmet-config="state.emmetConfig"
            :editor-theme="editorSettings.theme"
            @close="state.emmetSettingsVisible = false"
            @saved="methods.onEmmetSaved"
            @update:editor-theme="methods.handleEditorThemeChange"
        />

        <GlobalVarsModal
            :visible="state.globalVarsModal.visible"
            :file-name="state.globalVarsModal.fileName" :revision="state.globalVarsModal.revision"
            :initial-vars="state.globalVarsModal.vars"
            @close="state.globalVarsModal.visible = false"
            @saved="methods.loadData"
        />

        <ImportsModal
            :visible="state.importsModal.visible"
            :file-name="state.importsModal.fileName" :revision="state.importsModal.revision"
            :files="state.files"
            :initial-imports="state.importsModal.imports"
            @close="state.importsModal.visible = false"
            @saved="methods.loadData"
        />

        <el-dialog v-model="replaceVisible" title="批量查找替换" width="min(660px, 90vw)" :close-on-click-modal="false">
            <p>仅替换已选规则的输出正文，区分大小写。图片、触发词及变量定义保持不变。</p>
            <el-input v-model="findText" placeholder="查找文本" style="margin:10px 0"/>
            <el-input v-model="replacement" placeholder="替换为（留空表示删除匹配文本）"/>
            <p style="margin:10px 0">将修改 {{ replacements.length }} 条</p>
            <div style="overflow:auto;max-height:38vh">
                <article v-for="change in replacements" :key="change.row.id" style="margin-bottom:10px;overflow-wrap:anywhere">
                    <strong>{{ change.row.file_name }}　{{ change.row.trigger }}</strong>
                    <div style="color:var(--danger);white-space:pre-wrap">− {{ change.before }}</div>
                    <div style="color:var(--success);white-space:pre-wrap">+ {{ change.after || '内容不能为空' }}</div>
                </article>
            </div>
            <template #footer>
                <el-button @click="replaceVisible=false">取消</el-button>
                <el-button type="primary" :loading="replacing" :disabled="!replacements.length || replacements.some(item => !item.after)" @click="replaceOutputs">应用替换</el-button>
            </template>
        </el-dialog>
        <EditHistory v-if="historyVisible" @close="historyVisible = false" @restored="methods.loadData" />
        <ConflictModal
            :visible="state.conflictsVisible"
            @close="state.conflictsVisible = false"
        />

        <ImportExportModals
            :export-visible="state.exportVisible"
            :import-visible="state.importVisible"
            :files="state.files"
            :export-revisions="revisions(state.selectedRows.length ? state.selectedRows : state.filteredTriggers)"
            :selected-row-ids="state.selectedRows.map(t => t.id)"
            :filtered-trigger-ids="state.filteredTriggers.map(t => t.id)"
            :selected-count="state.selectedRows.length"
            @close-export="state.exportVisible = false"
            @close-import="state.importVisible = false"
            @imported="methods.onImported"
        />

        <!-- ===== Inline Modals (small, kept in Home.vue) ===== -->

        <!-- 移动 trigger 弹窗 -->
        <div class="modal-overlay" v-if="state.moveModal.visible" @click.self="state.moveModal.visible = false">
            <div class="modal" style="max-width: 400px;">
                <div class="modal-header">
                    <h2 class="modal-title"><i class="fas fa-exchange-alt" style="color: var(--warning);"></i> 移动触发词</h2>
                    <button class="modal-close" @click="state.moveModal.visible = false"><i class="fas fa-times"></i></button>
                </div>
                <div class="modal-body">
                    <div class="form-group" style="margin-bottom: 0.6rem;">
                        <label style="font-size: 0.8rem; color: var(--text-secondary); display: block; margin-bottom: 0.3rem;">触发词</label>
                        <code style="font-size: 0.85rem;">{{ state.moveModal.triggerName }}</code>
                    </div>
                    <div class="form-group" style="margin-bottom: 0.6rem;">
                        <label style="font-size: 0.8rem; color: var(--text-secondary); display: block; margin-bottom: 0.3rem;">当前文件</label>
                        <span style="font-size: 0.85rem;">📄 {{ state.moveModal.sourceFile }}</span>
                    </div>
                    <div class="form-group">
                        <label style="font-size: 0.8rem; color: var(--text-secondary); display: block; margin-bottom: 0.3rem;">移动到</label>
                        <select v-model="state.moveModal.targetFile" class="form-control" style="font-size: 0.85rem;">
                            <option v-for="file in state.files.filter(f => f !== state.moveModal.sourceFile)" :key="file" :value="file">📄 {{ file }}</option>
                        </select>
                    </div>
                </div>
                <div class="modal-footer">
                    <button class="btn btn-outline" @click="state.moveModal.visible = false">取消</button>
                    <button class="btn btn-primary" @click="methods.confirmMoveTrigger" :disabled="!state.moveModal.targetFile">
                        <i class="fas fa-check"></i> 移动
                    </button>
                </div>
            </div>
        </div>

        <!-- 批量标签弹窗 -->
        <div class="modal-overlay" v-if="state.batchTagVisible" @click.self="state.batchTagVisible = false">
            <div class="modal" style="max-width: 380px;">
                <div class="modal-header">
                    <h2 class="modal-title"><i class="fas fa-tags" style="color: var(--primary);"></i> 批量标签</h2>
                    <button class="modal-close" @click="state.batchTagVisible = false"><i class="fas fa-times"></i></button>
                </div>
                <div class="modal-body">
                    <p style="margin-bottom: 0.75rem; font-size: 0.85rem; color: var(--text-secondary);">已选 {{ state.selectedRows.length }} 个触发词</p>
                    <div class="form-group">
                        <label class="form-label">操作</label>
                        <div style="display: flex; gap: 0.75rem;">
                            <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;"><input type="radio" v-model="state.batchTagAction" value="add"> 添加标签</label>
                            <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;"><input type="radio" v-model="state.batchTagAction" value="remove"> 移除标签</label>
                        </div>
                    </div>
                    <div class="form-group">
                        <label class="form-label">选择标签</label>
                        <select v-model="state.batchTagSelected" class="form-control">
                            <option value="">请选择...</option>
                            <option v-for="tag in state.tags" :key="tag.id" :value="tag.id">{{ tag.name }}</option>
                        </select>
                    </div>
                </div>
                <div class="modal-footer">
                    <button class="btn btn-outline" @click="state.batchTagVisible = false">取消</button>
                    <button class="btn btn-primary" @click="methods.doBatchTag">确定</button>
                </div>
            </div>
        </div>

        <!-- 关于弹窗 -->
        <div class="modal-overlay" v-if="state.aboutVisible" @click.self="state.aboutVisible = false">
            <div class="modal" style="max-width: 420px;">
                <div class="modal-header">
                    <h2 class="modal-title"><i class="fas fa-info-circle" style="color: var(--primary);"></i> 关于 Amber</h2>
                    <button class="modal-close" @click="state.aboutVisible = false"><i class="fas fa-times"></i></button>
                </div>
                <div class="modal-body" style="text-align: center; padding: 1.5rem;">
                    <img src="/amber-mark.png" alt="" style="display: block; width: 64px; height: 64px; margin: 0 auto 0.5rem; object-fit: contain;">
                    <h3 style="margin: 0 0 0.3rem; font-size: 1.1rem; color: var(--text-main);">Amber</h3>
                    <p style="font-size: 0.8rem; color: var(--text-secondary); margin: 0 0 0.8rem;">Espanso 图形化配置管理工具</p>
                    <p style="font-size: 0.75rem; color: var(--text-light);">版本 {{ state.appInfo.version }}</p>
                    <CommunityLinks compact />
                    <div style="margin-top: 1rem; font-size: 0.75rem; color: var(--text-light);">
                        <p>基于 pywebview + Vue 3 + Element Plus</p>
                        <a href="https://espanso.org" target="_blank" style="color: var(--primary);">Espanso 官网</a>
                    </div>
                </div>
            </div>
        </div>

    </div>
</template>

<script setup lang="ts">
import { triggerUsageCount } from '../utils/triggerUsage'
import { api, waitForApi, type Trigger, type Tag } from '../utils/api'
import { useRouter } from 'vue-router'
const router = useRouter()
import { ElMessage, ElMessageBox, type TableInstance } from 'element-plus'
import { editorSettings, loadEditorSettings as loadSharedEditorSettings } from '../utils/editorState'
import CommunityLinks from '../components/CommunityLinks.vue'

// Extracted modal components
import LibrarySidebar from './home/LibrarySidebar.vue'
import TriggerFormModal from './home/TriggerFormModal.vue'
import RawFileModal from './home/RawFileModal.vue'
import EmmetSettingsModal from './home/EmmetSettingsModal.vue'
import GlobalVarsModal from './home/GlobalVarsModal.vue'
import ImportsModal from './home/ImportsModal.vue'
import EditHistory from './home/EditHistory.vue'
import ConflictModal from './home/ConflictModal.vue'
import ImportExportModals from './home/ImportExportModals.vue'
import { filterVisibleTriggers, getVisibleRangeIndices } from './home/triggerListState'

const MAIN_WINDOW_SHOWN_EVENT = 'amber:main-window-shown'

// 模板引用
function revisions(rows: Trigger[]) {
    return Object.fromEntries(rows.map(row => [row.file_name, row.revision]))
}
const page = ref(1)
const pageSize = 60
const sortKey = ref<'created_at' | 'updated_at' | ''>('')
const descending = ref(false)
const historyVisible = ref(false)
let lastClickIndex = -1
function changeSort(sort: {prop: 'created_at' | 'updated_at'; order: string | null}) {
    sortKey.value = sort.order ? sort.prop : ''
    descending.value = sort.order === 'descending'
    methods.clearSelection()
    page.value = 1
}

const rawModal = ref<InstanceType<typeof RawFileModal>>()
const formModal = ref<InstanceType<typeof TriggerFormModal>>()
const searchInput = ref<HTMLInputElement>()
const table = ref<TableInstance>()
function handleHomeKeydown(e: KeyboardEvent) {
    if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k' && !e.isComposing && !e.defaultPrevented) {
        // Element Plus 隐藏后仍保留部分弹窗节点。
        const overlays = document.querySelectorAll('.modal-overlay, .el-overlay')
        if (Array.from(overlays).some(el => el.getClientRects().length)) return
        e.preventDefault()
        searchInput.value?.focus()
        searchInput.value?.select()
        return
    }
    if (e.key !== 'Escape' || e.isComposing || document.querySelector('.el-message-box')) return
    if (state.aboutVisible) { state.aboutVisible = false }
    else if (state.globalVarsModal.visible) { state.globalVarsModal.visible = false }
    else if (state.importsModal.visible) { state.importsModal.visible = false }
    else if (state.moveModal.visible) { state.moveModal.visible = false }
    else if (state.emmetSettingsVisible) { state.emmetSettingsVisible = false }
    else if (state.rawFileModalVisible) { void rawModal.value?.requestClose() }
    else if (state.vis) { void formModal.value?.requestClose() }
}

// 状态管理
const state = reactive({
    vis: false,
    loading: true,
    loadErrors: [] as {file: string; message: string}[],
    triggers: [] as Trigger[],
    tags: [] as Tag[],
    engineRunning: null as boolean | null,
    engineStarting: false,
    appInfo: { version: 'unknown' },
    files: [] as string[],
    filteredTriggers: [] as Trigger[],
    selectedRows: [] as Trigger[],
    searchKeyword: '',
    selectedTagId: '',
    selectedFileName: '',
    isEditMode: false,
    editingTriggerId: '',
    saveToFile: 'base.yml',

    // Move modal
    moveModal: { visible: false, triggerId: '', triggerName: '', sourceFile: '', targetFile: '', revision: '' },

    // Raw file modal
    rawFileModalVisible: false,
    rawFileContent: '',
    rawFileName: '', rawRevision: '',
    rawFileHighlightLine: 0,

    triggerStats: {} as Record<string, { count: number; last_used: string | null; starred: boolean }>,

    // Batch tag
    batchTagVisible: false,
    batchTagAction: 'add' as 'add' | 'remove',
    batchTagSelected: '' as string,

    // Conflict detection
    conflictsVisible: false,

    // Import/Export
    exportVisible: false,
    importVisible: false,

    // Emmet
    emmetConfig: {} as Record<string, any>,
    emmetSettingsVisible: false,

    // About
    aboutVisible: false,

    // Global vars modal
    globalVarsModal: { visible: false, revision: '', fileName: '', vars: [] as Array<{name: string, type: string, params?: Record<string, any>}> },

    // Imports modal
    importsModal: { visible: false, revision: '', fileName: '', imports: [] as string[] },

    // Form data (passed to TriggerFormModal)
    form: {
        revision: '', triggerMode: 'single' as 'single' | 'multiple' | 'regex',
        trigger: '', triggers: [] as string[], regex: '',
        outputType: 'replace' as 'replace' | 'html' | 'markdown' | 'form' | 'image',
        replace: '', html: '', markdown: '', image_path: '',
        form_layout: '', form_fields: {} as Record<string, any>, paragraph: false,
        vars: [] as Array<{name: string, type: string, params?: Record<string, any>, inject_vars?: boolean, depends_on?: string[]}>,
        label: '', word: false, left_word: false, right_word: false,
        propagate_case: false, uppercase_style: '', force_mode: '' as '' | 'clipboard' | 'keys',
        search_terms: [] as string[], comment: '',
        filter_title: '', filter_exec: '', filter_class: '',
        mode: 'text/plain', tag_ids: [] as string[],
    }
})

const replaceVisible = ref(false)
const findText = ref('')
const replacement = ref('')
const replacing = ref(false)
const replacements = computed(() => {
    if (!replaceVisible.value || !findText.value || findText.value === replacement.value) return []
    return state.selectedRows.flatMap(row => {
        const before = row.outputType === 'form' ? row.form_layout : row.outputType === 'image' ? '' : row[row.outputType]
        if (!before?.includes(findText.value)) return []
        return [{row, before, after:before.split(findText.value).join(replacement.value)}]
    })
})
async function replaceOutputs() {
    const rows = replacements.value.map(item => item.row)
    replacing.value = true
    try {
        const result = await api.replaceOutputs(rows.map(r => r.id), findText.value, replacement.value, revisions(rows))
        if (!result.success) return ElMessage.error(result.error || '替换失败')
        replaceVisible.value = false
        ElMessage.success('已替换 ' + result.count + ' 条，可在操作历史撤销')
        await methods.loadData()
    } catch { ElMessage.error('替换失败') }
    finally { replacing.value = false }
}

const onlyStars = ref(false)
const hasFilters = computed(() => !!(state.searchKeyword || state.selectedTagId || onlyStars.value))
const tagColors = computed(() => new Map(state.tags.map(tag => [tag.name, tag.color])))
const listTitle = computed(() => {
    const tag = state.tags.find(item => item.id === state.selectedTagId)
    const parts = [state.selectedFileName, onlyStars.value ? '星标' : '', tag?.name].filter(Boolean)
    return parts.join(' · ') || (state.searchKeyword.trim() ? '搜索结果' : '全部触发词')
})

function triggerName(row: Trigger) {
    return row.triggers?.length ? row.triggers.join(' / ') : row.trigger || row.regex
}

const previewIcons: Record<string, string> = {
    html: 'fas fa-code', markdown: 'fab fa-markdown', form: 'far fa-rectangle-list', image: 'far fa-image',
}
function previewText(row: Trigger) {
    switch (row.outputType) {
        case 'html': return row.html?.replace(/<[^>]*>/g, '')
        case 'markdown': return row.markdown
        case 'form': return row.form_layout?.replace(/\[\[(\w+)\]\]/g, '[$1]')
        case 'image': return row.image_path?.split(/[\\/]/).pop()
        default: return row.replace
    }
}

function clearSearch() {
    state.searchKeyword = ''
    searchInput.value?.focus()
}

function clearFilters() {
    state.searchKeyword = ''
    state.selectedTagId = ''
    onlyStars.value = false
}

function selectFile(file: string) {
    state.selectedFileName = file
    void methods.handleFileChange()
}

function resetLibrary() {
    clearFilters()
    if (state.selectedFileName) selectFile('')
}

const ranking = ref('')
const optionalColumns = ['类型','标签','变量','应用','统计','创建时间','更新时间']
const columns = ref(['标签'])
try {
    const saved = JSON.parse(localStorage.getItem('amber.columns') || 'null')
    if (Array.isArray(saved)) columns.value = saved.filter(col => optionalColumns.includes(col))
} catch {}
watch(columns, value => { try { localStorage.setItem('amber.columns', JSON.stringify(value)) } catch {} }, {deep:true})
watch([onlyStars, () => state.searchKeyword, () => state.selectedTagId], applyTriggerFilters)
watch(ranking, () => {
    sortKey.value = ''
    methods.clearSelection()
    page.value = 1
})
function score(t: Trigger) {
    if (ranking.value === 'usage') return triggerUsageCount(t, state.triggerStats) ?? -1
    if (ranking.value === 'edited') return Date.parse(t.updated_at || '') || 0
    return Math.max(0, ...(t.triggers?.length ? t.triggers : [t.trigger]).map(alias => {
        const date = state.triggerStats[alias]?.last_used
        return date ? Number(date) || Date.parse(date) || 0 : 0
    }))
}
const ordered = computed(() => {
    const key = sortKey.value
    if (!key && ranking.value) return [...state.filteredTriggers].sort((a,b) => score(b) - score(a))
    if (!key) return state.filteredTriggers
    return [...state.filteredTriggers].sort((a, b) =>
        (a[key] || '').localeCompare(b[key] || '') * (descending.value ? -1 : 1))
})
const pageRows = computed(() => ordered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const previews = computed(() => new Map(pageRows.value.map(row => {
    const text = previewText(row) || ''
    return [row.id, text.length > 500 ? text.slice(0, 500) + '…' : text]
})))
const selectedIds = computed(() => new Set(state.selectedRows.map(row => row.id)))
function rowClass({ row }: { row: Trigger }) {
    return selectedIds.value.has(row.id) ? 'selected' : ''
}
function selectAll(event: Event) {
    state.selectedRows = (event.target as HTMLInputElement).checked ? [...ordered.value] : []
    lastClickIndex = -1
}
watch([page, ranking, sortKey, descending, () => state.filteredTriggers], () => table.value?.setScrollTop(0), { flush: 'post' })

function applyTriggerFilters() {
    state.selectedRows = []
    page.value = 1
    state.filteredTriggers = filterVisibleTriggers(
        state.triggers,
        state.searchKeyword,
        state.selectedTagId,
    )
    if (onlyStars.value) state.filteredTriggers = state.filteredTriggers.filter(row => row.starred)
    lastClickIndex = -1
}

function refreshAfterMainWindowShown() {
    void methods.loadData()
}

onMounted(async () => {
    window.addEventListener(MAIN_WINDOW_SHOWN_EVENT, refreshAfterMainWindowShown)
    try { await waitForApi() } catch (e) { console.warn('等待 pywebview API 超时，可能在浏览器中运行') }

    try {
        const appInfo = await api.getAppInfo()
        if (appInfo.success && appInfo.version) state.appInfo.version = appInfo.version
    } catch {}

    try {
        const engineCheck = await api.checkCoreEngine()
        const isInstalled = engineCheck.installed || engineCheck.installed_str === 'yes'
        if (!engineCheck.success || !isInstalled) { router.push('/setup'); return }
        let isRunning = engineCheck.running || engineCheck.running_str === 'yes'
        if (!isRunning) {
            await new Promise(r => setTimeout(r, 3000))
            try { const recheck = await api.checkCoreEngine(); isRunning = recheck.running || recheck.running_str === 'yes' } catch {}
        }
        state.engineRunning = isRunning
    } catch {}

    await methods.loadData()
    await methods.loadTriggerStats()
    await methods.loadEmmetConfig()
    await loadSharedEditorSettings()

    window.addEventListener('keydown', handleHomeKeydown)
})

onBeforeUnmount(() => {
    window.removeEventListener(MAIN_WINDOW_SHOWN_EVENT, refreshAfterMainWindowShown)
    window.removeEventListener('keydown', handleHomeKeydown)
})

let loadGeneration = 0
let fileRequest = 0
const methods = {
    async loadData() {
        const generation = ++loadGeneration
        const selectedFile = state.selectedFileName
        state.loading = true
        try {
            const { triggers, tags, files, errors } = await api.getWorkspace(selectedFile || undefined)
            if (generation !== loadGeneration) return
            if (selectedFile && !files.includes(selectedFile)) state.selectedFileName = ''
            if (!tags.some(tag => tag.id === state.selectedTagId)) state.selectedTagId = ''
            state.loadErrors = errors
            state.triggers = triggers
            state.tags = tags
            state.files = files
            applyTriggerFilters()
        } catch (error) {
            if (generation !== loadGeneration) return
            console.error('加载数据失败:', error)
            ElMessage.error('加载数据失败，请检查Espanso配置目录')
            state.loadErrors = [{file: '', message: '加载失败，请检查配置目录后刷新'}]
        } finally { if (generation === loadGeneration) state.loading = false }
    },

    async handleFileChange() { fileRequest++; await methods.loadData() },
    async refreshData() {
        await api.refreshData()
        await methods.loadData()
        try {
            const check = await api.checkCoreEngine()
            if (check.success) state.engineRunning = !!(check.running || check.running_str === 'yes')
        } catch { state.engineRunning = null }
    },

    async createConfigFile() {
        try {
            const { value: name } = await ElMessageBox.prompt('请输入新配置文件名', '新建配置文件', {
                confirmButtonText: '创建', cancelButtonText: '取消', inputPlaceholder: '例如: emails',
                inputValidator: (v: string) => v && v.trim() ? true : '文件名不能为空',
            })
            if (!name || !name.trim()) return
            const result = await api.createConfigFile(name.trim())
            if (result.success) {
                ElMessage.success(result.message || '创建成功')
                if (result.file_name) state.selectedFileName = result.file_name
                await methods.loadData()
            }
            else { ElMessage.error(result.error || '创建失败') }
        } catch (e) { /* 用户取消 */ }
    },

    async deleteConfigFile() {
        if (!state.selectedFileName || /^base\.ya?ml$/i.test(state.selectedFileName)) return
        try {
            await ElMessageBox.confirm(`确定要删除 "${state.selectedFileName}" 吗？其中所有触发词将被删除。`, '确认删除', { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' })
            const result = await api.deleteConfigFile(state.selectedFileName)
            if (result.success) { ElMessage.success(result.message || '删除成功'); state.selectedFileName = ''; await methods.loadData() }
            else { ElMessage.error(result.error || '删除失败') }
        } catch (e) { /* 用户取消 */ }
    },

    async renameConfigFile() {
        if (!state.selectedFileName || /^base\.ya?ml$/i.test(state.selectedFileName)) return
        try {
            const { value: newName } = await ElMessageBox.prompt('请输入新文件名', '重命名配置文件', {
                confirmButtonText: '确定', cancelButtonText: '取消',
                inputValue: state.selectedFileName.replace(/\.ya?ml$/, ''),
                inputValidator: (v: string) => v && v.trim() ? true : '文件名不能为空',
            })
            if (!newName || !newName.trim()) return
            const result = await api.renameConfigFile(state.selectedFileName, newName.trim())
            if (result.success) { ElMessage.success(result.message || '重命名成功'); state.selectedFileName = ''; await methods.loadData() }
            else { ElMessage.error(result.error || '重命名失败') }
        } catch (e) { /* 用户取消 */ }
    },

    async openGlobalVarsModal() {
        if (!state.selectedFileName) return
        try {
            const file = state.selectedFileName
            const request = ++fileRequest
            const result = await api.getGlobalVars(file)
            if (request !== fileRequest || state.selectedFileName !== file) return
            if (result.success) {
                state.globalVarsModal = { visible: true, fileName: file, revision: result.revision || '', vars: result.global_vars || [] }
            } else { ElMessage.error(result.error || '加载失败') }
        } catch (e) { ElMessage.error('加载全局变量失败') }
    },

    async openImportsModal() {
        if (!state.selectedFileName) return
        try {
            const file = state.selectedFileName
            const request = ++fileRequest
            const result = await api.getFileImports(file)
            if (request !== fileRequest || state.selectedFileName !== file) return
            if (result.success) {
                state.importsModal = { visible: true, fileName: file, revision: result.revision || '', imports: result.imports || [] }
            } else { ElMessage.error(result.error || '加载失败') }
        } catch (e) { ElMessage.error('加载导入配置失败') }
    },

    async openRawFileModal(highlightLine: number = 0, file = state.selectedFileName) {
        if (!file) return
        const request = ++fileRequest
        try {
            const result = await api.getFileContent(file)
            if (request !== fileRequest) return
            if (result.success && result.content !== undefined) {
                state.rawFileName = file
                state.rawRevision = result.revision || ''
                state.rawFileContent = result.content
                state.rawFileHighlightLine = highlightLine
                state.rawFileModalVisible = true
            } else { ElMessage.error(result.error || '读取文件失败') }
        } catch (error) { console.error('读取文件失败:', error); ElMessage.error('读取文件失败') }
    },

    closeRawFileModal() {
        state.rawFileModalVisible = false
        state.rawFileContent = ''
        state.rawFileHighlightLine = 0
    },

    async openViewSourceModal(trigger: Trigger) {
        if (!trigger.file_name) return
        await methods.openRawFileModal(trigger.line_number || 0, trigger.file_name)
    },

    async loadEmmetConfig() {
        try {
            const result = await api.getEmmetConfig()
            if (result.success && result.config) state.emmetConfig = result.config
        } catch (error) { console.error('加载 Emmet 配置失败:', error) }
    },

    onEmmetSaved(config: Record<string, any>) {
        state.emmetConfig = config
    },

    async handleEditorThemeChange(newTheme: string) {
        editorSettings.theme = newTheme
        try {
            const result = await api.saveEditorSettings(editorSettings)
            if (!result.success) console.error('保存主题设置失败:', result.error)
        } catch (error) { console.error('保存主题设置失败:', error) }
    },

    handleTagFilter(tagId: string) {
        state.selectedTagId = state.selectedTagId === tagId ? '' : tagId
    },

    openCreateModal() {
        state.isEditMode = false
        state.editingTriggerId = ''
        state.saveToFile = state.selectedFileName || 'base.yml'
        state.form = {
            revision: '', triggerMode: 'single', trigger: '', triggers: [], regex: '',
            outputType: 'replace', replace: '', html: '', markdown: '', image_path: '',
            form_layout: '', form_fields: {}, paragraph: false, vars: [],
            label: '', word: false, left_word: false, right_word: false,
            propagate_case: false, uppercase_style: '', force_mode: '',
            search_terms: [], comment: '', filter_title: '', filter_exec: '', filter_class: '',
            mode: 'text/plain', tag_ids: [],
        }
        state.vis = true
    },

    openEditModal(trigger: Trigger) {
        state.isEditMode = true
        state.editingTriggerId = trigger.id
        state.saveToFile = trigger.file_name
        state.form = {
            revision: trigger.revision || '', triggerMode: trigger.triggerMode || 'single',
            trigger: trigger.trigger || '', triggers: trigger.triggers || [],
            regex: trigger.regex || '', outputType: trigger.outputType || 'replace',
            replace: trigger.replace || '', html: trigger.html || '',
            markdown: trigger.markdown || '', image_path: trigger.image_path || '',
            form_layout: trigger.form_layout || '', form_fields: trigger.form_fields || {},
            paragraph: trigger.paragraph || false,
            vars: trigger.vars ? JSON.parse(JSON.stringify(trigger.vars)) : [],
            label: trigger.label || '', word: trigger.word || false,
            left_word: trigger.left_word || false, right_word: trigger.right_word || false,
            propagate_case: trigger.propagate_case || false,
            uppercase_style: trigger.uppercase_style || '',
            force_mode: (trigger.force_mode || '') as any,
            search_terms: trigger.search_terms || [], comment: trigger.comment || '',
            filter_title: trigger.filter_title || '',
            filter_exec: trigger.filter_exec || '',
            filter_class: trigger.filter_class || '',
            mode: trigger.editor_mode || 'text/plain', tag_ids: trigger.tag_ids || [],
        }
        state.vis = true
    },

    closeModal() { state.vis = false; state.isEditMode = false; state.editingTriggerId = '' },

    async handleDelete(trigger: Trigger) {
        try {
            await ElMessageBox.confirm(`确定要删除触发词 "${trigger.trigger}" 吗？`, '确认删除', { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' })
            const result = await api.deleteTrigger(trigger.id, trigger.revision)
            if (result.success) { ElMessage.success(result.message || '删除成功'); await methods.loadData() }
            else { ElMessage.error(result.error || '删除失败') }
        } catch (error) { if (error !== 'cancel') { console.error('删除失败:', error); ElMessage.error('删除失败，请重试') } }
    },

    async moveTrigger(trigger: Trigger) {
        const otherFiles = state.files.filter(f => f !== trigger.file_name)
        if (otherFiles.length === 0) { ElMessage.warning('没有其他配置文件可以移动到，请先新建一个'); return }
        state.moveModal = { visible: true, triggerId: trigger.id, triggerName: trigger.trigger || trigger.regex || '(未命名)', sourceFile: trigger.file_name, targetFile: otherFiles[0], revision: trigger.revision || '' }
    },

    batchTag() {
        if (state.selectedRows.length === 0) return
        state.batchTagVisible = true; state.batchTagAction = 'add'; state.batchTagSelected = ''
    },

    async doBatchTag() {
        if (!state.batchTagSelected) { ElMessage.warning('请选择标签'); return }
        let success = 0
        for (const row of state.selectedRows) {
            try {
                let result
                if (state.batchTagAction === 'add') result = await api.addTriggerTag(row.id, state.batchTagSelected, row.revision)
                else result = await api.removeTriggerTag(row.id, state.batchTagSelected, row.revision)
                if (result.success) success++
            } catch { /* skip */ }
        }
        const failed = state.selectedRows.length - success
        if (failed) ElMessage.warning('已处理 ' + success + ' 条，失败 ' + failed + ' 条，请刷新后重试')
        else ElMessage.success('已处理 ' + success + ' 条')
        state.batchTagVisible = false
        methods.refreshData()
    },

    async batchDelete() {
        if (state.selectedRows.length === 0) return
        try {
            const rows = [...state.selectedRows]
            const preview = rows.map(t => t.file_name + '　' + (t.triggers?.join(' / ') || t.trigger)).join('\n')
            await ElMessageBox.confirm(h('pre', {style: 'max-height:40vh;overflow:auto;white-space:pre-wrap'}, preview),
                '删除选中的 ' + rows.length + ' 条触发词？', {confirmButtonText:'删除', cancelButtonText:'取消', type:'warning'})
            const result = await api.batchMutateTriggers(rows.map(row => row.id), null, revisions(rows))
            if (result.success) ElMessage.success(`成功删除 ${result.count} 个触发词`)
            else ElMessage.error(`已删除 ${result.count} 个；${result.error}`)
            methods.clearSelection()
            await methods.loadData()
        } catch (e) { if (e !== 'cancel' && e !== 'close') ElMessage.error('批量删除失败') }
    },

    async batchMove() {
        if (state.selectedRows.length === 0) return
        const otherFiles = state.files.filter(f => !state.selectedRows.every(r => r.file_name === f))
        if (otherFiles.length === 0) { ElMessage.warning('没有可移动到的文件'); return }
        state.moveModal = { visible: true, triggerId: '__batch__', triggerName: `${state.selectedRows.length} 个触发词`, sourceFile: '(多个文件)', targetFile: otherFiles[0], revision: '' }
    },

    async confirmMoveTrigger() {
        const m = state.moveModal
        if (!m.targetFile) return
        try {
            if (m.triggerId === '__batch__') {
                const result = await api.batchMutateTriggers(state.selectedRows.map(row => row.id), m.targetFile, revisions(state.selectedRows))
                if (result.success) ElMessage.success(`成功移动 ${result.count} 个触发词`)
                else ElMessage.error(`已移动 ${result.count} 个；${result.error}`)
                methods.clearSelection()
            } else {
                const result = await api.moveTrigger(m.triggerId, m.targetFile, m.revision)
                if (result.success) { ElMessage.success(result.message || '移动成功') }
                else { ElMessage.error(result.error || '移动失败'); return }
            }
            m.visible = false
            await methods.loadData()
        } catch (e) { ElMessage.error('移动失败') }
    },

    async handleCreateTag(name: string) {
        try {
            const result = await api.createTag(name)
            if (result.success && result.tag) {
                ElMessage.success(`成功创建标签: ${name}`)
                if (!state.tags.some(tag => tag.id === result.tag!.id)) state.tags.push(result.tag)
                if (!state.form.tag_ids.includes(result.tag.id)) state.form.tag_ids.push(result.tag.id)
            } else { ElMessage.error(result.error || '创建标签失败') }
        } catch (error) { console.error('创建标签失败:', error); ElMessage.error('创建标签失败，请重试') }
    },

    getTypeLabel(type: string): string {
        const map: Record<string, string> = { text: '文本', shell: '脚本', form: '表单', dynamic: '动态', regex: '正则', html: 'HTML', markdown: 'MD', image: '图片' }
        return map[type] || type
    },

    getTypeColor(type: string): { background: string; color: string } {
        const map: Record<string, { background: string; color: string }> = {
            text: { background: 'var(--primary-light)', color: 'var(--primary)' },
            shell: { background: 'var(--success-light)', color: 'var(--success)' },
            form: { background: 'var(--warning-light)', color: 'var(--warning)' },
            dynamic: { background: 'var(--purple-light)', color: 'var(--purple)' },
            regex: { background: 'var(--danger-light)', color: 'var(--danger)' },
            html: { background: 'var(--purple-light)', color: 'var(--purple)' },
            markdown: { background: 'var(--info-light)', color: 'var(--info)' },
            image: { background: 'var(--pink-light)', color: 'var(--pink)' },
        }
        return map[type] || { background: 'var(--info-light)', color: 'var(--info)' }
    },

    formatDate(dateStr?: string): string {
        if (!dateStr) return '-'
        try { return new Date(dateStr).toLocaleString() } catch (e) { return dateStr }
    },

    clearSelection() {
        state.selectedRows = []
        lastClickIndex = -1
    },

    handleSelect(event: MouseEvent, row: Trigger) {
        const data = ordered.value
        const currentIndex = data.findIndex(t => t.id === row.id)
        const range = event.shiftKey ? getVisibleRangeIndices(lastClickIndex, currentIndex, data.length) : []
        if (range.length) {
            state.selectedRows = range.map(i => data[i])
        } else {
            state.selectedRows = selectedIds.value.has(row.id)
                ? state.selectedRows.filter(t => t.id !== row.id)
                : [...state.selectedRows, row]
        }
        lastClickIndex = currentIndex
    },

    async loadTriggerStats() {
        try {
            const result = await api.getTriggerStats()
            if (result.success && result.stats) state.triggerStats = result.stats
        } catch { /* ignore */ }
    },

    async toggleStar(row: any) {
        try {
            const result = await api.toggleTriggerStar(row.id, row.revision)
            if (result.success) {
                row.starred = !!result.starred
                if (onlyStars.value) applyTriggerFilters()
            } else ElMessage.error(result.error || '星标保存失败')
        } catch { ElMessage.error('星标保存失败') }
    },

    handleMoreMenu(command: string) {
        if (command.startsWith('/')) void router.push(command)
        else if (command === 'emmet') state.emmetSettingsVisible = true
        else if (command === 'about') state.aboutVisible = true
        else if (command === 'history') historyVisible.value = true
        else if (command === 'import') state.importVisible = true
        else if (command === 'export') state.exportVisible = true
        else if (command === 'conflicts') state.conflictsVisible = true
        else if (command === 'scan_log') methods.loadTriggerStats()
    },

    async startEngine() {
        state.engineStarting = true
        try {
            await api.startCoreEngine()
            for (let i = 0; i < 6; i++) {
                await new Promise(r => setTimeout(r, 2000))
                const check = await api.checkCoreEngine()
                const running = check.running || check.running_str === 'yes'
                if (running) { state.engineRunning = true; ElMessage.success('服务已启动'); return }
            }
            ElMessage.warning('启动较慢，请稍候重试')
        } catch { ElMessage.error('启动失败') }
        finally { state.engineStarting = false }
    },

    onImported() {
        methods.refreshData()
        methods.loadTriggerStats()
    },
}

</script>
