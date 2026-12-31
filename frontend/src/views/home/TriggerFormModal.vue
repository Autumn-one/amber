<template>
    <div class="modal-overlay" v-if="visible" @click.self="requestClose()">
        <div
            ref="modalRoot"
            class="modal"
            :class="{ 'simple-view': isSimpleMode }"
            role="dialog"
            aria-modal="true"
            aria-labelledby="trigger-title"
            tabindex="-1"
            @keydown="handleFormKeydown"
        >
            <!-- 弹窗头部 -->
            <div class="modal-header">
                <h2 id="trigger-title" class="modal-title">
                    <i class="fas fa-bolt"></i>
                    {{ isEditMode ? '编辑触发词' : '新建触发词' }}
                </h2>
                <div class="modal-header-actions">
                    <select v-if="!isEditMode" aria-label="选择触发词模板" class="template-picker" @change="applyTemplate">
                        <option value="">使用模板</option>
                        <option v-for="(item,i) in templates" :key="item.name" :value="i">{{ item.name }}</option>
                    </select>
                    <div class="form-view-toggle" role="radiogroup" aria-label="表单模式">
                        <button
                            type="button"
                            class="form-view-option"
                            :class="{ active: isSimpleMode }"
                            role="radio"
                            :aria-checked="isSimpleMode"
                            :disabled="!canUseSimpleMode"
                            :title="canUseSimpleMode ? '极简模式' : '当前配置包含完整设置'"
                            @click="selectSimpleMode"
                            @keydown.right.prevent="selectFullMode"
                        >
                            <i class="fas fa-bolt"></i> 极简
                        </button>
                        <button
                            type="button"
                            class="form-view-option"
                            :class="{ active: isFullMode }"
                            role="radio"
                            :aria-checked="isFullMode"
                            @click="selectFullMode"
                            @keydown.left.prevent="selectSimpleMode"
                        >
                            <i class="fas fa-sliders-h"></i> 完整
                        </button>
                    </div>
                    <button type="button" class="modal-close" aria-label="关闭" @click="requestClose()">
                        <i class="fas fa-times"></i>
                    </button>
                </div>
            </div>

            <!-- 弹窗内容 -->
            <div class="modal-body">
                <div v-if="draft.pending.value" class="draft-banner">
                    有未保存的本机草稿
                    <el-button link type="primary" @click="draft.restore">恢复</el-button>
                    <el-button link @click="draft.discard">丢弃</el-button>
                </div>
                <form id="triggerForm" @submit.prevent="handleSave">

                    <!-- ▸ 触发方式 -->
                    <div class="section-card" :class="{ 'simple-primary-section': isSimpleMode }">
                        <div class="section-title-row">
                            <i class="fas fa-keyboard"></i> {{ isSimpleMode ? '触发词' : '触发方式' }}
                            <template v-if="isFullMode">
                                <button type="button" class="help-toggle" :class="{active: helpVisible.trigger}" @click="helpVisible.trigger = !helpVisible.trigger"><i class="fas fa-question"></i></button>
                                <button type="button" class="help-toggle doc-toggle" @click="openDocModal('trigger')" title="查看完整文档"><i class="fas fa-book"></i></button>
                            </template>
                        </div>
                        <div class="help-panel" v-if="isFullMode && helpVisible.trigger">
                            <div class="help-title">触发方式说明</div>
                            <ul>
                                <li><b>触发词</b> — 输入特定文本后自动替换，如输入 <code>:email</code> 自动展开为邮箱地址</li>
                                <li><b>多触发词</b> — 同一个替换内容可以用多个不同的触发词，如 <code>:hi</code> 和 <code>:hello</code> 都展开为问候语</li>
                                <li><b>正则</b> — 用正则表达式匹配输入，支持命名捕获组。如 <code>:greet\((?P&lt;name&gt;.*)\)</code>，输入 <code>:greet(张三)</code> 后可在输出中用 <code v-pre>{{name}}</code> 引用</li>
                            </ul>
                            <div style="margin-top: 0.3rem; color: var(--text-secondary);">💡 建议触发词以 <code>:</code> 或 <code>;</code> 开头，避免日常输入时误触发</div>
                        </div>
                        <div class="mode-tabs" v-if="isFullMode">
                            <label :class="{active: form.triggerMode === 'single'}">
                                <input type="radio" v-model="form.triggerMode" value="single"> 触发词
                            </label>
                            <label :class="{active: form.triggerMode === 'multiple'}">
                                <input type="radio" v-model="form.triggerMode" value="multiple"> 多触发词
                            </label>
                            <label :class="{active: form.triggerMode === 'regex'}">
                                <input type="radio" v-model="form.triggerMode" value="regex"> 正则
                            </label>
                        </div>

                        <!-- 单触发词 -->
                        <div v-if="isSimpleMode || form.triggerMode === 'single'">
                            <input ref="triggerInput" v-model="form.trigger" type="text" class="form-control" aria-label="触发词" placeholder="例如 :email" @keydown="handleTriggerKeydown">
                        </div>
                        <!-- 多触发词 -->
                        <div v-else-if="form.triggerMode === 'multiple'" class="multi-trigger-list">
                            <div v-for="(t, i) in form.triggers" :key="i" class="multi-trigger-item">
                                <input v-model="form.triggers[i]" type="text" class="form-control" :placeholder="'触发词 ' + (i+1)" @keydown="handleTriggerKeydown">
                                <button type="button" class="btn-icon-remove" @click="form.triggers.splice(i, 1)">
                                    <i class="fas fa-times"></i>
                                </button>
                            </div>
                            <button type="button" class="btn-add-small" @click="form.triggers.push('')">
                                <i class="fas fa-plus"></i> 添加触发词
                            </button>
                        </div>
                        <!-- 正则 -->
                        <div v-else>
                            <input v-model="form.regex" type="text" class="form-control" placeholder="例如: :greet\\((?P<name>.*)\\)" @keydown="handleTriggerKeydown">
                            <div class="form-text"><i class="fas fa-info-circle"></i> 命名捕获组 可在输出中用双花括号引用</div>
                        </div>
                    </div>

                    <!-- ▸ 输出类型 -->
                    <div class="section-card simple-output-section" :class="{ 'simple-primary-section': isSimpleMode }">
                        <div class="section-title-row">
                            <i class="fas fa-file-alt"></i> {{ isSimpleMode ? '输出内容' : '输出类型' }}
                            <template v-if="isFullMode">
                                <button type="button" class="help-toggle" :class="{active: helpVisible.output}" @click="helpVisible.output = !helpVisible.output"><i class="fas fa-question"></i></button>
                                <button type="button" class="help-toggle doc-toggle" @click="openDocModal('output')" title="查看完整文档"><i class="fas fa-book"></i></button>
                            </template>
                        </div>
                        <div class="help-panel" v-if="isFullMode && helpVisible.output">
                            <div class="help-title">输出类型说明</div>
                            <ul>
                                <li><b>文本</b> — 纯文本替换，支持用 <code v-pre>{{变量名}}</code> 插入动态内容</li>
                                <li><b>HTML</b> — 富文本输出，会作为 HTML 粘贴到目标应用（支持加粗、颜色等）</li>
                                <li><b>Markdown</b> — Markdown 格式，espanso 会渲染后以富文本粘贴</li>
                                <li><b>表单</b> — 触发后弹出表单让你填写字段，用 <code>[[字段名]]</code> 定义输入框</li>
                                <li><b>图片</b> — 插入本地图片文件，<code>$CONFIG</code> 代表 espanso 配置目录</li>
                            </ul>
                        </div>
                        <div class="mode-tabs" v-if="isFullMode">
                            <label :class="{active: form.outputType === 'replace'}">
                                <input type="radio" v-model="form.outputType" value="replace"> 文本
                            </label>
                            <label :class="{active: form.outputType === 'html'}">
                                <input type="radio" v-model="form.outputType" value="html"> HTML
                            </label>
                            <label :class="{active: form.outputType === 'markdown'}">
                                <input type="radio" v-model="form.outputType" value="markdown"> Markdown
                            </label>
                            <label :class="{active: form.outputType === 'form'}">
                                <input type="radio" v-model="form.outputType" value="form"> 表单
                            </label>
                            <label :class="{active: form.outputType === 'image'}">
                                <input type="radio" v-model="form.outputType" value="image"> 图片
                            </label>
                        </div>

                        <!-- 文本 -->
                        <div v-if="isSimpleMode || form.outputType === 'replace'">
                            <CodeMirrorEditor
                                ref="outputEditor"
                                v-model="form.replace"
                                v-model:mode="form.mode"
                                :theme="isSimpleMode ? 'amber' : editorTheme"
                                @update:theme="$emit('update:editorTheme', $event)"
                                :emmet-config="emmetConfig"
                                :show-toolbar="isFullMode"
                                :hide-line-numbers="isSimpleMode"
                                :submit-on-ctrl-enter="isSimpleMode"
                                @submit="handleSave"
                                placeholder="输入要展开的文本内容…"
                            />
                            <template v-if="isFullMode">
                                <div class="form-text" v-pre><i class="fas fa-lightbulb"></i> 使用 {{变量名}} 引用下方定义的变量</div>
                            </template>
                        </div>
                        <!-- HTML -->
                        <div v-else-if="form.outputType === 'html'">
                            <CodeMirrorEditor
                                ref="outputEditor"
                                v-model="form.html"
                                v-model:mode="form.mode"
                                :theme="editorTheme"
                                @update:theme="$emit('update:editorTheme', $event)"
                                :emmet-config="emmetConfig"
                                placeholder="输入 HTML 内容..."
                            />
                            <div class="form-text"><i class="fas fa-info-circle"></i> 输出将作为富文本粘贴</div>
                        </div>
                        <!-- Markdown -->
                        <div v-else-if="form.outputType === 'markdown'">
                            <CodeMirrorEditor
                                ref="outputEditor"
                                v-model="form.markdown"
                                v-model:mode="form.mode"
                                :theme="editorTheme"
                                @update:theme="$emit('update:editorTheme', $event)"
                                placeholder="输入 Markdown 内容..."
                            />
                            <label class="checkbox-inline">
                                <input type="checkbox" v-model="form.paragraph"> 段落模式（避免额外换行）
                            </label>
                        </div>
                        <!-- 表单 -->
                        <div v-else-if="form.outputType === 'form'">
                            <CodeMirrorEditor
                                ref="outputEditor"
                                v-model="form.form_layout"
                                v-model:mode="form.mode"
                                :theme="editorTheme"
                                @update:theme="$emit('update:editorTheme', $event)"
                                placeholder="表单布局，使用 [[字段名]] 定义字段..."
                            />
                            <div class="form-text"><i class="fas fa-info-circle"></i> 使用 [[name]] 语法定义表单字段</div>

                            <!-- 表单字段定义 -->
                            <div v-if="extractFormFields().length > 0" style="margin-top: 0.5rem;">
                                <div style="font-size: 0.75rem; font-weight: 600; color: var(--text-secondary); margin-bottom: 0.3rem;">
                                    <i class="fas fa-list"></i> 字段定义（从布局中自动检测）
                                </div>
                                <div v-for="fieldName in extractFormFields()" :key="fieldName" class="var-card">
                                    <div class="var-card-header">
                                        <code style="font-size: 0.8rem; color: var(--primary);">[[{{ fieldName }}]]</code>
                                        <select v-model="(form.form_fields[fieldName] ??= {}).type" class="form-control-sm" style="margin-left: auto;">
                                            <option :value="undefined">文本（默认）</option>
                                            <option value="choice">下拉选择</option>
                                            <option value="list">列表</option>
                                        </select>
                                    </div>
                                    <div class="var-card-body">
                                        <div class="var-options-row">
                                            <label class="checkbox-inline" v-if="!form.form_fields[fieldName]?.type">
                                                <input type="checkbox" v-model="(form.form_fields[fieldName] ??= {}).multiline"> 多行文本
                                            </label>
                                            <input v-model="(form.form_fields[fieldName] ??= {}).default" type="text" class="form-control-sm" placeholder="默认值" style="flex: 1;">
                                        </div>
                                        <!-- choice/list 的 values -->
                                        <div v-if="form.form_fields[fieldName]?.type === 'choice' || form.form_fields[fieldName]?.type === 'list'" style="margin-top: 0.3rem;">
                                            <textarea
                                                v-model="(form.form_fields[fieldName] ??= {})._valuesText"
                                                class="form-control" rows="2" placeholder="每行一个选项"
                                                @input="form.form_fields[fieldName].values = (form.form_fields[fieldName]._valuesText || '').split('\n').filter((s: string) => s.trim())"
                                            ></textarea>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <!-- 图片 -->
                        <div v-else-if="form.outputType === 'image'">
                            <input ref="imageOutputInput" v-model="form.image_path" type="text" class="form-control" placeholder="图片文件路径，如 $CONFIG/images/cat.png">
                            <div class="form-text"><i class="fas fa-info-circle"></i> $CONFIG 会自动替换为 espanso 配置目录</div>
                        </div>

                        <div class="output-mode-row" data-testid="trigger-output-mode">
                            <span class="output-mode-label">上屏方式</span>
                            <div class="output-mode-options" role="radiogroup" aria-label="上屏方式">
                                <label class="output-mode-option" :class="{ active: form.force_mode === '' }" title="跟随 Espanso 全局设置">
                                    <input v-model="form.force_mode" type="radio" value=""> 自动
                                </label>
                                <label class="output-mode-option" :class="{ active: form.force_mode === 'clipboard' }" title="通过剪贴板粘贴">
                                    <input v-model="form.force_mode" type="radio" value="clipboard"> 剪贴板
                                </label>
                                <label class="output-mode-option" :class="{ active: form.force_mode === 'keys' }" title="模拟逐键输入">
                                    <input v-model="form.force_mode" type="radio" value="keys"> 按键输入
                                </label>
                            </div>
                        </div>
                    </div>

                    <template v-if="isFullMode">
                    <!-- ▸ 变量（可选，默认折叠） -->
                    <details class="section-card" :open="form.vars.length > 0 || undefined">
                        <summary class="section-title-row" style="cursor: pointer;">
                            <i class="fas fa-code"></i> 变量
                            <span v-if="form.vars.length" style="font-size: 0.7rem; color: var(--primary); font-weight: 400;">({{ form.vars.length }})</span>
                            <button type="button" class="help-toggle" :class="{active: helpVisible.vars}" @click.prevent="helpVisible.vars = !helpVisible.vars"><i class="fas fa-question"></i></button>
                            <button type="button" class="help-toggle doc-toggle" @click.prevent="openDocModal('vars')" title="查看完整文档"><i class="fas fa-book"></i></button>
                            <button type="button" class="btn-add-small" style="margin-left: auto;" @click.prevent="form.vars.push({name: '', type: 'echo', params: {}})">
                                <i class="fas fa-plus"></i> 添加
                            </button>
                        </summary>
                        <div class="help-panel" v-if="helpVisible.vars">
                            <div class="help-title">变量说明</div>
                            <p>变量是输出内容中的动态部分。在输出内容里用 <code v-pre>{{变量名}}</code> 引用，espanso 会在触发时自动计算变量值并替换。</p>
                            <ul>
                                <li><b>静态文本</b> — 固定值，适合存放姓名、邮箱等常用信息</li>
                                <li><b>Shell 命令</b> — 执行命令并用输出结果替换，如 <code>curl api.ipify.org</code> 获取 IP</li>
                                <li><b>日期</b> — 格式化当前日期时间，如 <code>%Y-%m-%d</code> 输出 2026-03-28</li>
                                <li><b>剪贴板</b> — 使用当前剪贴板内容</li>
                                <li><b>随机</b> — 从列表中随机选一个值</li>
                                <li><b>选择</b> — 触发时弹出选择框让你选</li>
                            </ul>
                            <div style="margin-top: 0.3rem; color: var(--text-secondary);">💡 一个触发词可以使用多个变量，变量之间还能互相引用</div>
                        </div>
                        <div v-if="form.vars.length === 0" class="empty-hint">
                            暂无变量，点击"添加"创建动态内容
                        </div>
                        <div v-for="(v, i) in form.vars" :key="i" class="var-card">
                            <div class="var-card-header">
                                <input v-model="v.name" type="text" class="form-control-sm" placeholder="变量名">
                                <select v-model="v.type" class="form-control-sm" @change="onVarTypeChange(v)">
                                    <option value="echo">静态文本</option>
                                    <option value="shell">Shell 命令</option>
                                    <option value="script">脚本</option>
                                    <option value="date">日期</option>
                                    <option value="clipboard">剪贴板</option>
                                    <option value="random">随机</option>
                                    <option value="choice">选择</option>
                                    <option value="match">嵌套匹配</option>
                                    <option value="global">引用全局变量</option>
                                </select>
                                <button type="button" class="btn-icon-remove" @click="form.vars.splice(i, 1)">
                                    <i class="fas fa-trash"></i>
                                </button>
                            </div>
                            <!-- echo -->
                            <div v-if="v.type === 'echo'" class="var-card-body">
                                <input v-model="(v.params ??= {}).echo" type="text" class="form-control" placeholder="固定文本值">
                            </div>
                            <!-- shell -->
                            <div v-else-if="v.type === 'shell'" class="var-card-body">
                                <input v-model="(v.params ??= {}).cmd" type="text" class="form-control" placeholder="Shell 命令">
                                <div class="var-options-row">
                                    <select v-model="(v.params ??= {}).shell" class="form-control-sm">
                                        <option value="">默认 Shell</option>
                                        <option value="cmd">cmd</option>
                                        <option value="powershell">PowerShell</option>
                                        <option value="pwsh">pwsh</option>
                                        <option value="wsl">WSL</option>
                                        <option value="nu">nu</option>
                                        <option value="bash">bash</option>
                                    </select>
                                    <label class="checkbox-inline"><input type="checkbox" v-model="(v.params ??= {}).trim"> 去空白</label>
                                    <label class="checkbox-inline"><input type="checkbox" v-model="(v.params ??= {}).debug"> 调试日志</label>
                                </div>
                            </div>
                            <!-- date -->
                            <div v-else-if="v.type === 'date'" class="var-card-body">
                                <div style="display: flex; gap: 0.35rem; align-items: center;">
                                    <input
                                        :value="getDateFormatDisplay(v)"
                                        @change="setDateFormat(v, ($event.target as HTMLInputElement).value)"
                                        type="text" class="form-control"
                                        placeholder="格式，如 YYYY-MM-DD HH:mm:ss"
                                    >
                                    <select class="form-control-sm" style="width: auto; min-width: 100px;"
                                        @change="setDateFormat(v, ($event.target as HTMLSelectElement).value); ($event.target as HTMLSelectElement).value = ''">
                                        <option value="">预设...</option>
                                        <option v-for="p in dateFormatPresets" :key="p.value" :value="p.value">{{ p.label }}</option>
                                    </select>
                                </div>
                                <div class="form-text" style="margin-top: 0.25rem;">
                                    <i class="fas fa-info-circle"></i>
                                    支持 YYYY MM DD HH mm ss 等格式，保存时自动转换
                                    <span v-if="(v.params ??= {}).format" style="margin-left: 0.5rem; color: var(--text-light);">
                                        → {{ (v.params ??= {}).format }}
                                    </span>
                                </div>
                                <div class="var-options-row">
                                    <input v-model="(v.params ??= {}).offset" type="text" class="form-control-sm" placeholder="偏移(秒)" style="width: 100px;">
                                    <input v-model="(v.params ??= {}).locale" type="text" class="form-control-sm" placeholder="区域，如 zh-CN" style="width: 130px;">
                                </div>
                                <div class="var-options-row">
                                    <input v-model="(v.params ??= {}).tz" type="text" class="form-control-sm" placeholder="时区，如 Asia/Shanghai（v2.3.0+）" style="flex: 1;">
                                </div>
                            </div>
                            <!-- clipboard -->
                            <div v-else-if="v.type === 'clipboard'" class="var-card-body">
                                <div class="form-text"><i class="fas fa-clipboard"></i> 将使用当前剪贴板内容</div>
                            </div>
                            <!-- random -->
                            <div v-else-if="v.type === 'random'" class="var-card-body">
                                <textarea v-model="(v.params ??= {})._choicesText" class="form-control" rows="3" placeholder="每行一个选项" @input="v.params!.choices = (v.params!._choicesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
                            </div>
                            <!-- choice -->
                            <div v-else-if="v.type === 'choice'" class="var-card-body">
                                <textarea v-model="(v.params ??= {})._valuesText" class="form-control" rows="3" placeholder="每行一个选项" @input="v.params!.values = (v.params!._valuesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
                            </div>
                            <!-- script -->
                            <div v-else-if="v.type === 'script'" class="var-card-body">
                                <textarea v-model="(v.params ??= {})._argsText" class="form-control" rows="2" placeholder="每行一个参数，如:&#10;python&#10;-c&#10;print('hello')" @input="v.params!.args = (v.params!._argsText || '').split('\n')"></textarea>
                                <div class="var-options-row">
                                    <label class="checkbox-inline"><input type="checkbox" v-model="(v.params ??= {}).trim"> 去空白</label>
                                    <label class="checkbox-inline"><input type="checkbox" v-model="(v.params ??= {}).debug"> 调试日志</label>
                                </div>
                            </div>
                            <!-- match -->
                            <div v-else-if="v.type === 'match'" class="var-card-body">
                                <input v-model="(v.params ??= {}).trigger" type="text" class="form-control" placeholder="引用的触发词，如 :other">
                            </div>
                            <!-- global -->
                            <div v-else-if="v.type === 'global'" class="var-card-body">
                                <div class="form-text"><i class="fas fa-globe"></i> 变量名需与全局变量一致：强制该全局变量在此处按局部顺序求值（用于控制变量依赖顺序）</div>
                            </div>
                            <!-- 变量级高级选项 -->
                            <details class="var-advanced">
                                <summary>变量高级</summary>
                                <div class="var-options-row" style="margin-top: 0.3rem;">
                                    <label class="checkbox-inline"><input type="checkbox" :checked="v.inject_vars === false" @change="setInjectVars(v, ($event.target as HTMLInputElement).checked)"> 禁用变量注入</label>
                                    <input v-model="v._dependsOnText" type="text" class="form-control-sm" placeholder="依赖变量，逗号分隔（depends_on）" style="flex: 1;" @input="syncDependsOn(v)">
                                </div>
                            </details>
                        </div>
                    </details>

                    <!-- ▸ 标签描述 & 标签选择 -->
                    <div class="section-card">
                        <div class="section-title-row">
                            <i class="fas fa-tag"></i> 标签
                        </div>
                        <input v-model="form.label" type="text" class="form-control" placeholder="描述（可选，显示在搜索栏）" style="margin-bottom: 0.5rem;">
                        <!-- 搜索关键词 -->
                        <div style="display: flex; flex-wrap: wrap; gap: 0.3rem; align-items: center; margin-bottom: 0.5rem;">
                            <input
                                v-model="searchTermInput"
                                type="text" class="form-control-sm"
                                style="flex: 1; min-width: 120px;"
                                placeholder="搜索关键词（回车添加，供搜索栏匹配）"
                                @keydown.enter.prevent="addSearchTerm"
                            >
                        </div>
                        <div v-if="form.search_terms && form.search_terms.length" style="display: flex; flex-wrap: wrap; gap: 0.3rem; margin-bottom: 0.5rem;">
                            <span v-for="(term, i) in form.search_terms" :key="i" class="search-term-chip">
                                {{ term }}
                                <button type="button" class="search-term-remove" @click="form.search_terms.splice(i, 1)"><i class="fas fa-times"></i></button>
                            </span>
                        </div>
                        <TagSelector
                            v-model="form.tag_ids"
                            :available-tags="tags"
                            @create-tag="$emit('create-tag', $event)"
                            @manage-tags="$router.push('/tags-manage')"
                        />
                    </div>

                    <!-- ▸ 高级选项（折叠） -->
                    <details class="section-card">
                        <summary class="section-title-row" style="cursor: pointer;">
                            <i class="fas fa-sliders-h"></i> 高级选项
                            <button type="button" class="help-toggle" :class="{active: helpVisible.advanced}" @click.prevent="helpVisible.advanced = !helpVisible.advanced"><i class="fas fa-question"></i></button>
                            <button type="button" class="help-toggle doc-toggle" @click.prevent="openDocModal('advanced')" title="查看完整文档"><i class="fas fa-book"></i></button>
                        </summary>
                        <div style="padding-top: 0.5rem;">
                            <div class="help-panel" v-if="helpVisible.advanced">
                                <div class="help-title">高级选项说明</div>
                                <ul>
                                    <li><b>仅完整单词</b> — 防止在单词中间触发，如 <code>ther</code> 不会在 <code>other</code> 中触发</li>
                                    <li><b>大小写传播</b> — 根据输入的大小写自动调整输出，如输入 <code>Alh</code> 输出 <code>Although</code></li>
                                </ul>
                            </div>
                            <div class="var-options-row">
                                <label class="checkbox-inline"><input type="checkbox" v-model="form.word"> 仅完整单词</label>
                                <label class="checkbox-inline"><input type="checkbox" v-model="form.left_word"> 仅词首匹配</label>
                                <label class="checkbox-inline"><input type="checkbox" v-model="form.right_word"> 仅词尾匹配</label>
                                <label class="checkbox-inline"><input type="checkbox" v-model="form.propagate_case"> 大小写传播</label>
                            </div>
                            <div v-if="form.propagate_case" class="var-options-row">
                                <select v-model="form.uppercase_style" class="form-control-sm">
                                    <option value="">默认（首字母大写）</option>
                                    <option value="capitalize_words">每个单词首字母大写</option>
                                    <option value="uppercase">全部大写</option>
                                </select>
                            </div>
                        </div>
                    </details>

                    <div class="help-panel">
                        <div class="help-title">按应用限制触发词</div>
                        <p>Espanso 不支持在单条触发词上设置应用过滤。请将触发词移到以 _ 开头的独立文件，再到「应用配置」设置窗口过滤并通过 extra_includes 加载该文件。</p>
                        <template v-if="form.filter_title || form.filter_exec || form.filter_class">
                            <p style="color: var(--danger)">此条目含旧版写入的无效过滤字段，当前仍可能在所有应用触发。请先记录条件并创建应用配置，再清除这些字段。</p>
                            <p>{{ form.filter_title }} {{ form.filter_exec }} {{ form.filter_class }}</p>
                            <button type="button" class="btn-add-small" @click="form.filter_title = ''; form.filter_exec = ''; form.filter_class = ''">清除无效过滤字段</button>
                        </template>
                    </div>
                    </template>

                </form>
            </div>

            <!-- YAML 预览 -->
            <div v-if="isFullMode && yamlPreviewVisible" class="yaml-preview">
                <div class="yaml-preview-head">
                    <span class="yaml-preview-title"><i class="fas fa-code"></i> YAML 预览</span>
                    <button type="button" class="yaml-copy-btn" :disabled="!previewYaml" @click="copyYamlPreview">
                        <i class="fas" :class="yamlCopied ? 'fa-check' : 'fa-copy'"></i>
                        {{ yamlCopied ? '已复制' : '复制' }}
                    </button>
                </div>
                <pre class="yaml-preview-body">{{ yamlError || previewYaml || '正在生成…' }}</pre>
            </div>

            <!-- 弹窗底部 -->
            <div class="modal-footer">
                <div class="save-target">
                    <i class="far fa-file-lines"></i>
                    <span v-if="isEditMode" :title="localSaveToFile">{{ localSaveToFile }}</span>
                    <select v-else v-model="localSaveToFile" aria-label="保存到文件" :title="localSaveToFile">
                        <option v-if="!files.includes('base.yml')" value="base.yml">base.yml</option>
                        <option v-for="file in files" :key="file" :value="file">{{ file }}</option>
                    </select>
                </div>
                <button v-if="isFullMode" type="button" class="btn btn-outline" @click="yamlPreviewVisible = !yamlPreviewVisible">
                    <i class="fas fa-eye"></i> {{ yamlPreviewVisible ? '隐藏预览' : 'YAML 预览' }}
                </button>
                <button type="button" class="btn btn-outline" @click="testing = true"><i class="fas fa-play"></i> 试运行</button>
                <button type="button" class="btn btn-outline" @click="requestClose()">取消</button>
                <button
                    type="button"
                    class="btn btn-primary"
                    @click="handleSave"
                    :disabled="saving"
                >
                    {{ saving ? '保存中…' : '保存' }}
                    <span v-if="isSimpleMode && !saving" class="shortcut">Ctrl+Enter</span>
                </button>
            </div>
        </div>
    </div>

    <TriggerSandbox v-if="testing && visible" :form="form" @close="testing = false" />
    <!-- 详细文档弹窗 -->
    <div class="doc-modal-overlay" v-if="docModal.visible" @click.self="docModal.visible = false">
        <div class="doc-modal">
            <div class="doc-modal-header">
                <span><i class="fas fa-book" style="color: var(--primary); margin-right: 0.4rem;"></i>{{ docModal.title }}</span>
                <button class="modal-close" @click="docModal.visible = false"><i class="fas fa-times"></i></button>
            </div>
            <div class="doc-modal-body" v-html="docModal.content"></div>
        </div>
    </div>
</template>

<script setup lang="ts">
import TriggerSandbox from './TriggerSandbox.vue'
import { templates } from './simulate'
import { useEditorDraft } from './useEditorDraft'
import { reactive, ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { api, type Trigger, type Tag } from '../../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import CodeMirrorEditor from '../../components/CodeMirrorEditor.vue'
import TagSelector from '../../components/TagSelector.vue'
import { helpDocs } from '../../utils/helpDocs'
import { renderMarkdown } from '../../utils/markdownRenderer'
import { fromStrftime, toStrftime, dateFormatPresets } from '../../utils/dateFormat'
import { advanceTriggerToOutput } from '../../utils/triggerFocus'
import {
    hydrateFormFieldTemporaryValues,
    hydrateVariableTemporaryFields,
} from './formTemporaryFields'
import {
    isSimpleTriggerFormCompatible,
    isSimpleSaveShortcut,
    normalizeMultipleTriggers,
    resolveTriggerFormViewMode,
    StandaloneControlGesture,
    TRIGGER_FORM_VIEW_MODE_STORAGE_KEY,
    type TriggerFormViewMode,
} from './triggerFormMode'

const router = useRouter()

const props = defineProps<{
    visible: boolean
    isEditMode: boolean
    editingTriggerId: string
    files: string[]
    tags: Tag[]
    initialForm: any
    initialSaveToFile: string
    emmetConfig: Record<string, any>
    editorTheme: string
}>()

const emit = defineEmits<{
    (e: 'close'): void
    (e: 'saved'): void
    (e: 'create-tag', name: string): void
    (e: 'update:editorTheme', theme: string): void
}>()

// Local reactive form state - initialized from props
const form = reactive<any>({
    triggerMode: 'single', trigger: '', triggers: [] as string[], regex: '',
    outputType: 'replace', replace: '', html: '', markdown: '', image_path: '',
    form_layout: '', form_fields: {} as Record<string, any>, paragraph: false,
    vars: [] as any[], label: '', word: false, left_word: false, right_word: false,
    propagate_case: false, uppercase_style: '', force_mode: '',
    search_terms: [] as string[], comment: '',
    filter_title: '', filter_exec: '', filter_class: '',
    mode: 'text/plain', tag_ids: [] as string[],
})

const modalRoot = ref<HTMLElement | null>(null)
const triggerInput = ref<HTMLInputElement | null>(null)
const viewMode = ref<TriggerFormViewMode>('simple')
const controlGesture = new StandaloneControlGesture()

type OutputEditorHandle = { focus: () => void, refresh: () => void }
const outputEditor = ref<OutputEditorHandle | null>(null)
const imageOutputInput = ref<HTMLInputElement | null>(null)

const isSimpleMode = computed(() => viewMode.value === 'simple')
const isFullMode = computed(() => viewMode.value === 'full')
const canUseSimpleMode = computed(() => isSimpleTriggerFormCompatible(form))

function readPreferredViewMode(): TriggerFormViewMode {
    try {
        return localStorage.getItem(TRIGGER_FORM_VIEW_MODE_STORAGE_KEY) === 'full' ? 'full' : 'simple'
    } catch {
        return 'simple'
    }
}

function persistViewMode(mode: TriggerFormViewMode) {
    try {
        localStorage.setItem(TRIGGER_FORM_VIEW_MODE_STORAGE_KEY, mode)
    } catch {
        // The view still works when WebView storage is unavailable.
    }
}

function modalHasFocus(): boolean {
    const activeElement = document.activeElement
    return !!activeElement && !!modalRoot.value?.contains(activeElement)
}

async function setViewMode(mode: TriggerFormViewMode): Promise<boolean> {
    if (mode === 'simple' && !canUseSimpleMode.value) {
        ElMessage.info('当前配置包含完整设置')
        return false
    }
    if (viewMode.value === mode) return true

    const activeElement = document.activeElement
    const restoreTriggerFocus = activeElement === triggerInput.value
    const restoreOutputFocus = !!activeElement?.closest('.CodeMirror')
    viewMode.value = mode
    persistViewMode(mode)

    await nextTick()
    outputEditor.value?.refresh()
    if (restoreTriggerFocus) triggerInput.value?.focus()
    else if (restoreOutputFocus) outputEditor.value?.focus()
    return true
}

function selectSimpleMode() {
    void setViewMode('simple')
}

function selectFullMode() {
    void setViewMode('full')
}

function toggleViewMode() {
    void setViewMode(isSimpleMode.value ? 'full' : 'simple')
}

function handleWindowKeydown(event: KeyboardEvent) {
    controlGesture.keydown(event, props.visible && modalHasFocus())
}

function handleWindowKeyup(event: KeyboardEvent) {
    if (controlGesture.keyup(event, props.visible && modalHasFocus())) toggleViewMode()
}

function cancelControlGesture() {
    controlGesture.cancel()
}

onMounted(() => {
    window.addEventListener('keydown', handleWindowKeydown, true)
    window.addEventListener('keyup', handleWindowKeyup, true)
    window.addEventListener('pointerdown', cancelControlGesture, true)
    window.addEventListener('blur', cancelControlGesture)
})

onBeforeUnmount(() => {
    window.removeEventListener('keydown', handleWindowKeydown, true)
    window.removeEventListener('keyup', handleWindowKeyup, true)
    window.removeEventListener('pointerdown', cancelControlGesture, true)
    window.removeEventListener('blur', cancelControlGesture)
})

async function focusActiveOutput() {
    await nextTick()
    if (form.outputType === 'image') imageOutputInput.value?.focus()
    else outputEditor.value?.focus()
}

function handleTriggerKeydown(event: KeyboardEvent) {
    void advanceTriggerToOutput(event, focusActiveOutput)
}

function handleFormKeydown(event: KeyboardEvent) {
    if (!isSimpleMode.value || !isSimpleSaveShortcut(event)) return
    if ((event.target as HTMLElement).closest('.CodeMirror')) return
    event.preventDefault()
    void handleSave()
}

const localSaveToFile = ref('base.yml')
const testing = ref(false)
async function applyTemplate(e: Event) {
    const select = e.target as HTMLSelectElement
    if (!select.value) return
    const template = templates[Number(select.value)]
    select.value = ''
    if (draft.dirty() && !await ElMessageBox.confirm('将替换当前表单内容，继续吗？', '使用模板',
        {confirmButtonText:'替换', cancelButtonText:'取消'}).catch(() => false)) return
    Object.assign(form, JSON.parse(JSON.stringify({...props.initialForm, ...template})))
    hydrateVariableTemporaryFields(form.vars)
    viewMode.value = 'full'
}
const saving = ref(false)
const draft = useEditorDraft(() => ({form, file: localSaveToFile.value}), value => {
    Object.assign(form, value.form)
    localSaveToFile.value = value.file
    viewMode.value = resolveTriggerFormViewMode(readPreferredViewMode(), form)
})
async function requestClose() {
    if (testing.value) { testing.value = false; return }
    if (docModal.visible) { docModal.visible = false; return }
    if (!saving.value && await draft.allowClose()) emit('close')
}
defineExpose({requestClose})
const yamlPreviewVisible = ref(false)
const yamlCopied = ref(false)

async function copyYamlPreview() {
    const text = previewYaml.value
    if (!text || text === '(空)') return
    try {
        if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(text)
        } else {
            const textarea = document.createElement('textarea')
            textarea.value = text
            textarea.style.position = 'fixed'
            textarea.style.opacity = '0'
            document.body.appendChild(textarea)
            textarea.select()
            document.execCommand('copy')
            document.body.removeChild(textarea)
        }
        yamlCopied.value = true
        setTimeout(() => { yamlCopied.value = false }, 1600)
    } catch {
        ElMessage.warning('复制失败，请手动选择复制')
    }
}
const helpVisible = reactive({ trigger: false, output: false, vars: false, advanced: false })
const docModal = reactive({ visible: false, title: '', content: '' })
const _selectedFilterType = ref('')

// Watch for visibility changes to sync form data from props
watch(() => props.visible, (newVal) => {
    if (newVal && props.initialForm) {
        testing.value = false
        Object.assign(form, JSON.parse(JSON.stringify(props.initialForm)))
        hydrateVariableTemporaryFields(form.vars)
        hydrateFormFieldTemporaryValues(form.form_fields)
        localSaveToFile.value = props.initialSaveToFile
        viewMode.value = resolveTriggerFormViewMode(readPreferredViewMode(), form)
        controlGesture.cancel()
        _selectedFilterType.value = form.filter_title ? 'filter_title' : form.filter_exec ? 'filter_exec' : form.filter_class ? 'filter_class' : ''
        // 初始化 depends_on 的文本形式（逗号分隔）
        for (const v of form.vars || []) {
            v._dependsOnText = Array.isArray(v.depends_on) ? v.depends_on.join(',') : ''
        }
        void draft.begin('form:' + (props.editingTriggerId || 'new:' + localSaveToFile.value))
        nextTick(() => {
            outputEditor.value?.refresh()
            if (!modalHasFocus()) {
                if (form.triggerMode === 'single') triggerInput.value?.focus()
                else modalRoot.value?.focus()
            }
        })
    } else if (!newVal) {
        controlGesture.cancel()
    }
})

// App filter computed helpers
const appFilterType = computed({
    get() {
        if (form.filter_title) return 'filter_title'
        if (form.filter_exec) return 'filter_exec'
        if (form.filter_class) return 'filter_class'
        return _selectedFilterType.value
    },
    set(val: string) {
        const currentVal = appFilterValue.value
        form.filter_title = ''
        form.filter_exec = ''
        form.filter_class = ''
        _selectedFilterType.value = val
        if (val && currentVal) {
            if (val === 'filter_title') form.filter_title = currentVal
            else if (val === 'filter_exec') form.filter_exec = currentVal
            else if (val === 'filter_class') form.filter_class = currentVal
        }
    }
})

const appFilterValue = computed({
    get() {
        const t = appFilterType.value
        if (t === 'filter_title') return form.filter_title
        if (t === 'filter_exec') return form.filter_exec
        if (t === 'filter_class') return form.filter_class
        return ''
    },
    set(val: string) {
        const t = appFilterType.value
        if (t === 'filter_title') form.filter_title = val
        else if (t === 'filter_exec') form.filter_exec = val
        else if (t === 'filter_class') form.filter_class = val
    }
})

function extractFormFields(): string[] {
    const layout = form.form_layout || ''
    const matches = layout.match(/\[\[(\w+)\]\]/g)
    if (!matches) return []
    return [...new Set(matches.map((m: string) => m.replace(/\[\[|\]\]/g, '')))] as string[]
}

const searchTermInput = ref('')

function addSearchTerm() {
    const term = searchTermInput.value.trim()
    if (!term) return
    if (!form.search_terms) form.search_terms = []
    if (!form.search_terms.includes(term)) form.search_terms.push(term)
    searchTermInput.value = ''
}

function setInjectVars(v: any, disable: boolean) {
    // espanso 默认 inject_vars: true，仅在显式禁用时写入 false
    if (disable) v.inject_vars = false
    else delete v.inject_vars
}

function onVarTypeChange(v: any) {
    // espanso 中 shell/script 的 trim 默认为 true，切换类型时让复选框反映真实默认值
    if ((v.type === 'shell' || v.type === 'script') && (v.params || {}).trim === undefined) {
        (v.params ??= {}).trim = true
    }
}

const capturedWindowInfo = ref('')

function escapeRegexValue(value: string): string {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

async function captureFilterWindow() {
    try {
        const info = await api.detectPreviousWindow()
        if (!info.success) {
            ElMessage.error(info.error || '窗口检测失败')
            return
        }
        const filterType = appFilterType.value
        let value = ''
        if (filterType === 'filter_title') value = escapeRegexValue(info.title || '')
        else if (filterType === 'filter_exec') value = escapeRegexValue(info.exe_name || '')
        else value = escapeRegexValue(info.class || '')
        appFilterValue.value = value
        capturedWindowInfo.value = `已捕获「${info.title || info.exe_name || info.class || '未知窗口'}」，可按需修改匹配值`
    } catch (e: any) {
        ElMessage.error('窗口检测失败: ' + (e.message || e))
    }
}

function syncDependsOn(v: any) {
    const names = (v._dependsOnText || '').split(',').map((s: string) => s.trim()).filter(Boolean)
    if (names.length) v.depends_on = names
    else delete v.depends_on
}

function getDateFormatDisplay(v: any): string {
    const format = (v.params || {}).format || ''
    if (!format) return ''
    if (format.includes('%')) return fromStrftime(format)
    return format
}

function setDateFormat(v: any, friendly: string) {
    if (!v.params) v.params = {}
    if (!friendly) { v.params.format = ''; return }
    v.params.format = toStrftime(friendly)
}

function openDocModal(topic: string) {
    const doc = helpDocs[topic]
    if (doc) {
        docModal.title = doc.title
        docModal.content = renderMarkdown(doc.content)
        docModal.visible = true
    }
}

const previewYaml = ref('')
const yamlError = ref('')
watch(() => yamlPreviewVisible.value && props.visible ? JSON.stringify(form) : '', (value, _, cleanup) => {
    previewYaml.value = ''
    yamlError.value = ''
    if (!value) return
    let active = true
    const timer = setTimeout(async () => {
        try {
            const data = JSON.parse(value)
            data.triggers = normalizeMultipleTriggers(data.triggers)
            const result = await api.previewYaml(data, props.editingTriggerId)
            if (!active) return
            if (result.success) previewYaml.value = result.yaml || ''
            else yamlError.value = result.error || '无法生成预览'
        } catch { if (active) yamlError.value = '无法生成预览' }
    }, 160)
    cleanup(() => { active = false; clearTimeout(timer) })
})

async function handleSave() {
    if (saving.value) return
    const f = form
    const multipleTriggers = normalizeMultipleTriggers(f.triggers)
    if (f.triggerMode === 'single' && !f.trigger) { ElMessage.warning('请输入触发关键字'); return }
    if (f.triggerMode === 'multiple' && multipleTriggers.length === 0) { ElMessage.warning('请至少添加一个触发词'); return }
    if (f.triggerMode === 'regex' && !f.regex) { ElMessage.warning('请输入正则表达式'); return }
    const hasContent = f.outputType === 'replace' ? f.replace : f.outputType === 'html' ? f.html : f.outputType === 'markdown' ? f.markdown : f.outputType === 'form' ? f.form_layout : f.outputType === 'image' ? f.image_path : false
    if (!hasContent) { ElMessage.warning('请输入输出内容'); return }

    saving.value = true
    try {
        const triggerData: any = {
            ...f,
            triggers: f.triggerMode === 'multiple' ? multipleTriggers : f.triggers,
            tag_ids: f.tag_ids,
            editor_mode: f.mode,
        }
        let result
        if (props.isEditMode && props.editingTriggerId) {
            result = await api.updateTrigger(props.editingTriggerId, triggerData)
        } else {
            result = await api.createTrigger(triggerData, localSaveToFile.value || 'base.yml')
        }
        if (result.success) {
            ElMessage.success(result.message || '保存成功')
            await draft.saved()
            emit('close')
            emit('saved')
        } else {
            ElMessage.error(result.error || '保存失败')
        }
    } catch (error) {
        console.error('保存失败:', error)
        ElMessage.error('保存失败，请重试')
    } finally {
        saving.value = false
    }
}
</script>

<style scoped>
@import './home-shared.css';

@import './trigger-form.css';

.modal {
    --output-height: clamp(155px, 88vh - 324px, 300px);
    max-width: 648px;
    background: var(--bg-main);
    border-radius: 16px;
}
.simple-view { background: var(--bg-card); }
.modal-header {
    background: var(--bg-card);
    padding: 15px 16px 15px 22px;
    border-color: var(--divider);
    gap: 12px;
}
.modal-title { flex-shrink: 0; font-size: 18px; gap: 10px; }
.modal-title i { color: var(--accent-hover); }
.modal-header-actions {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
}
.template-picker, .save-target select {
    font-size: 13px;
    border-radius: 7px;
    border: 1px solid var(--border);
    color: var(--text-secondary);
    background: var(--bg-card);
    padding: 6px 8px;
    height: 34px;
    min-width: 0;
    cursor: pointer;
}
.template-picker { width: 112px; }
.modal-body { padding: 16px; }
.simple-view .modal-body { padding: 18px 22px; }
.save-target {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    margin-right: auto;
    color: var(--text-secondary);
}
.save-target span { text-overflow: ellipsis; overflow: hidden; white-space: nowrap; }
.save-target select { max-width: 188px; }
.modal-footer {
    background: var(--bg-card);
    border-color: var(--divider);
    padding: 14px 22px;
    gap: 9px;
}
.modal-footer .btn { height: 36px; min-width: 0; white-space: nowrap; padding: 0 14px; font-size: 13px; }
.modal-footer .btn-primary { font-weight: 600; }
.shortcut { font: 12px "Segoe UI", sans-serif; }
.modal-footer .btn-outline:hover { background: var(--bg-main); border-color: var(--border); color: var(--text-main); }

.help-toggle {
    margin-left: auto;
    width: 18px; height: 18px;
    display: inline-flex; align-items: center; justify-content: center;
    border-radius: 50%;
    border: 1px solid var(--border);
    background: transparent;
    color: var(--text-light);
    font-size: 0.65rem;
    cursor: pointer;
    transition: all 0.15s;
    flex-shrink: 0;
}
.help-toggle:hover { background: var(--primary-light); color: var(--primary); border-color: var(--primary); }
.help-toggle.active { background: transparent; color: var(--primary); border-color: var(--primary); }
.help-toggle.doc-toggle { margin-left: 0; }
.help-toggle.doc-toggle:hover { background: var(--info-light); color: var(--info); border-color: var(--info); }

.help-panel {
    background: var(--primary-light);
    border: 1px solid var(--focus-ring);
    border-radius: 6px;
    padding: 0.5rem 0.6rem;
    margin-bottom: 0.5rem;
    font-size: 0.75rem;
    line-height: 1.6;
    color: var(--text-main);
}
.help-panel code {
    background: var(--focus-ring);
    padding: 0.1rem 0.3rem;
    border-radius: 3px;
    font-size: 0.7rem;
    font-family: Consolas, monospace;
}
.help-panel .help-title {
    font-weight: 600;
    color: var(--primary);
    margin-bottom: 0.25rem;
}
.help-panel ul { margin: 0.25rem 0 0 1rem; padding: 0; }
.help-panel li { margin-bottom: 0.15rem; }

.multi-trigger-list { display: flex; flex-direction: column; gap: 0.35rem; }
.multi-trigger-item { display: flex; gap: 0.35rem; align-items: center; }

.var-advanced {
    margin-top: 0.35rem;
    border-top: 1px dashed var(--border);
    padding-top: 0.25rem;
}
.var-advanced summary {
    font-size: 0.7rem;
    color: var(--text-light);
    cursor: pointer;
    user-select: none;
}
.var-advanced summary:hover { color: var(--primary); }

@media (max-width: 440px) {
    .modal-header { flex-wrap: wrap; }
    .modal-header-actions { width: 100%; }
    .form-view-toggle { flex: 1; }
    .modal-close { flex-shrink: 0; }
}

/* YAML 预览卡片：与表单和底栏保持明显分隔 */
.yaml-preview {
    margin: 0.65rem 0.75rem 0.35rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--bg-main);
    overflow: hidden;
    flex-shrink: 0;
}
.yaml-preview-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.35rem 0.6rem;
    background: var(--bg-card);
    border-bottom: 1px solid var(--border);
}
.yaml-preview-title {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--text-secondary);
}
.yaml-preview-title i { color: var(--primary); font-size: 0.68rem; }
.yaml-copy-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.15rem 0.5rem;
    border: 1px solid var(--border);
    border-radius: 5px;
    background: transparent;
    color: var(--text-light);
    font-size: 0.68rem;
    cursor: pointer;
    transition: all 0.15s;
}
.yaml-copy-btn:hover { border-color: var(--primary); color: var(--primary); }
.yaml-preview-body {
    margin: 0;
    padding: 0.5rem 0.65rem;
    max-height: 180px;
    overflow: auto;
    background: #1e1e2e;
    color: #cdd6f4;
    font-size: 0.72rem;
    line-height: 1.55;
    font-family: Consolas, 'Courier New', monospace;
    white-space: pre-wrap;
    word-break: break-all;
    border-left: 3px solid var(--primary);
}

.search-term-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.12rem 0.45rem;
    background: var(--primary-light);
    border: 1px solid var(--focus-ring);
    border-radius: 50px;
    font-size: 0.72rem;
    color: var(--primary);
}
.search-term-remove {
    background: none; border: none; padding: 0;
    color: var(--text-light); font-size: 0.6rem; cursor: pointer;
}
.search-term-remove:hover { color: var(--danger); }

/* 详细文档弹窗 */
.doc-modal-overlay {
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background: rgba(0,0,0,0.5);
    display: flex; align-items: center; justify-content: center;
    z-index: 2000;
    animation: fadeIn 0.15s ease-out;
}
.doc-modal {
    background: var(--bg-card);
    border-radius: 12px;
    width: 90%; max-width: 640px; max-height: 80vh;
    display: flex; flex-direction: column;
    box-shadow: 0 25px 50px rgba(0,0,0,0.2);
    animation: slideIn 0.2s ease-out;
}
.doc-modal-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 0.75rem 1rem;
    border-bottom: 2px solid var(--primary);
    font-size: 0.95rem; font-weight: 600;
    color: var(--text-main);
    background: linear-gradient(135deg, var(--primary-light) 0%, transparent 100%);
    border-radius: 12px 12px 0 0;
}
.doc-modal-body {
    flex: 1; overflow-y: auto;
    padding: 1rem 1.2rem;
    font-size: 0.82rem; line-height: 1.8;
    color: var(--text-main);
}
.doc-modal-body :deep(h3) {
    font-size: 0.9rem; font-weight: 700;
    color: var(--primary);
    margin: 1.2rem 0 0.4rem;
    padding-bottom: 0.3rem;
    border-bottom: 1px solid var(--border);
}
.doc-modal-body :deep(h3:first-child) { margin-top: 0; }
.doc-modal-body :deep(h4) {
    font-size: 0.84rem; font-weight: 600;
    color: var(--text-main);
    margin: 0.8rem 0 0.3rem;
}
.doc-modal-body :deep(p) { margin: 0.4rem 0; }
.doc-modal-body :deep(pre) {
    background: #1e1e2e;
    color: #cdd6f4;
    border-radius: 8px;
    padding: 0.7rem 0.9rem;
    overflow-x: auto;
    font-size: 0.78rem;
    line-height: 1.6;
    margin: 0.5rem 0;
    border-left: 3px solid var(--primary);
}
.doc-modal-body :deep(code) {
    background: var(--focus-ring);
    color: var(--primary);
    padding: 0.15rem 0.4rem;
    border-radius: 4px;
    font-size: 0.78rem;
    font-family: 'Consolas', 'Monaco', monospace;
}
.doc-modal-body :deep(pre code) {
    background: none; color: inherit; padding: 0; border-radius: 0;
}
.doc-modal-body :deep(ul), .doc-modal-body :deep(ol) {
    margin: 0.4rem 0 0.4rem 1.4rem;
    padding: 0;
}
.doc-modal-body :deep(li) { margin-bottom: 0.25rem; line-height: 1.7; }
.doc-modal-body :deep(table) {
    width: 100%; border-collapse: collapse; margin: 0.6rem 0; font-size: 0.78rem; border-radius: 6px; overflow: hidden;
}
.doc-modal-body :deep(th) {
    background: var(--accent); color: var(--accent-ink); padding: 0.4rem 0.6rem; text-align: left; font-weight: 600;
}
.doc-modal-body :deep(td) { border-bottom: 1px solid var(--border); padding: 0.35rem 0.6rem; }
.doc-modal-body :deep(tr:nth-child(even) td) { background: var(--bg-main); }
.doc-modal-body :deep(tr:hover td) { background: var(--primary-light); }
.doc-modal-body::-webkit-scrollbar { width: 6px; }
.doc-modal-body::-webkit-scrollbar-track { background: transparent; }
.doc-modal-body::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
.doc-modal-body::-webkit-scrollbar-thumb:hover { background: var(--text-light); }
</style>
