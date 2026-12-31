// Optional production UI check. Build frontend first, then run node tests/desktop.smoke.mjs
// with playwright-core + Chromium installed or PLAYWRIGHT_CORE_PATH set to the package.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE_PATH || 'playwright-core')
const root = fileURLToPath(new URL('../dist/', import.meta.url))
const browser = await chromium.launch({headless:true})
try {
  const page = await browser.newPage({viewport:{width:800,height:600},locale:'zh-CN'})
  page.setDefaultTimeout(5000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()) })
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    const file = path.resolve(root, '.' + (url.pathname === '/' ? '/index.html' : url.pathname))
    if (url.origin !== 'https://amber.test' || !file.startsWith(root)) return route.abort()
    return route.fulfill({path:file})
  })
  await page.addInitScript(() => {
    const files = ['base.yml', 'work.yml']
    const tags = Array.from({length:80}, (_,i)=>({name:'测试标签'+i,id:'tag'+i,color:'#5544ee',count:1}))
    const triggers = Array.from({length:1000}, (_,i)=>({
      trigger:':t'+i, id:'row'+i, file_name:files[i%2], revision:'rev', starred:i===1,
      tag_ids:i===1?['tag1']:[], tags:i===1?['测试标签1']:[],
      type:i ? 'text' : 'markdown', triggerMode:'single', outputType:i ? 'replace' : 'markdown',
      replace:i ? '普通正文' : '', markdown:i ? '' : '上海市',
      created_at:new Date(1000 * ((i*13)%1000)).toISOString(),
    }))
    const drafts = new Map()
    window.pywebview = {api:{
      get_app_info:async()=>({success:true,version:'sample'}),
      get_files:async()=>files,
      get_tags:async()=>tags,
      create_trigger:async(data,file)=>{
        window.created = [data.trigger,data.replace,file]
        return {success:true}
      },
      close_quick_add_window:async()=>{window.quickClosed=true},
      get_app_settings:async()=>({success:true,settings:{}}),
      get_announcement:async()=>({has_new:false}),
      get_autostart_status:async()=>({success:true,enabled:false}),
      get_show_on_startup:async()=>({success:true,show_on_startup:true}),
      update_app_settings:async patch=>{
        if (patch.theme==='auto') return {success:false,error:'主题保存失败'}
        window.savedTheme = patch.theme
        return {success:true}
      },
      get_app_update_status:async()=>({success:false}),
      get_emmet_config:async()=>({success:false}),
      get_editor_settings:async()=>({success:false}),
      get_trigger_stats:async()=>({success:false}),
      is_dev_mode:async()=>({success:true,dev:false}),
      check_core_engine:async()=>({success:true,installed:true,running:true}),
      get_workspace:async file=>({triggers:triggers.filter(t=>!file||t.file_name===file),tags,files,errors:[]}),
      batch_mutate_triggers:async ids=>{
        window.submitted = ids
        return {success:true,count:ids.length}
      },
      toggle_trigger_star:async(...args)=>{window.starArgs=args; return {success:true,starred:false}},
      add_trigger_tag:async(...args)=>{window.tagArgs=args; return {success:true}},
      refresh_data:async()=>({success:true}),
      export_triggers:async data=>{window.exportArgs=data; return {success:true,content:'{}'}},
      save_export_file:async()=>({success:true}),
      get_match_file_list:async()=>({success:true,files:[{file_name:'work.yml',auto_loaded:true}]}),
      get_app_configs:async()=>({success:true,configs:['first.yml','second.yml'].map(file_name=>({file_name}))}),
      get_app_config:async file=>{
        if (window.delayFirst && file==='first.yml') await new Promise(resolve=>{window.releaseFirst=resolve})
        return {success:true,config:{file_name:file,revision:'version-'+file,filter_type:'title',filter_value:file,
          extra_includes:[],extra_excludes:[],enable:true}}
      },
      save_app_config:async (file,data)=>{
        window.appSave=[file,data]
        return {success:false,error:'应用配置已更改'}
      },
      get_file_content:async file=>{
        if (file==='base.yml') await new Promise(resolve=>{window.finishRead=resolve})
        return {success:true,revision:'rev',content:'# '+file}
      },
      detect_trigger_conflicts:async()=>({success:false,error:'读取失败'}),
      editor_draft:async(key,action,text)=>{
        if(action==='write') drafts.set(key,text)
        if(action==='remove') drafts.delete(key)
        return {success:true,text:drafts.get(key)}
      }
    }}
  })
  await page.goto('https://amber.test/')
  const rows=page.locator('.el-table__row')
  await rows.first().waitFor()
  assert.equal(await rows.count(),60)
  assert.ok((await page.locator('.table-wrapper').boundingBox()).height>250)
  const search = page.locator('.search-box input')
  assert.equal(await page.locator('.sidebar').isVisible(),false)
  await page.setViewportSize({width:1100,height:750})
  await page.locator('.sidebar').waitFor()
  const scroll = page.locator('.table-wrapper .el-table__body-wrapper .el-scrollbar__wrap')
  const header = page.locator('.el-table__header-wrapper')
  const headerY = (await header.boundingBox()).y
  await scroll.evaluate(el=>{el.scrollTop=450})
  assert.equal((await header.boundingBox()).y,headerY)
  await page.keyboard.press('Control+k')
  assert.ok(await search.evaluate(el=>el===document.activeElement))
  await search.fill('普通正文')
  await page.waitForFunction(()=>document.querySelector('.total').textContent.includes('999'))
  assert.equal(await scroll.evaluate(el=>el.scrollTop),0)
  await search.press('Escape')
  await page.locator('.sidebar').getByTitle('work.yml').click()
  await page.getByLabel('查找标签').fill('测试标签1')
  await page.locator('.sidebar').getByTitle('测试标签1',{exact:true}).click()
  await page.locator('.shortcuts').getByText('星标').click()
  assert.equal(await rows.count(),1)
  assert.equal(await rows.first().locator('code').innerText(),':t1')
  await search.fill('没有结果')
  await page.locator('.empty').getByText('清除筛选').click()
  await page.getByText('500 条',{exact:true}).waitFor()
  await page.locator('.shortcuts').getByText('全部触发词').click()
  await page.getByText('1000 条',{exact:true}).waitFor()
  await page.setViewportSize({width:800,height:600})
  await search.fill('上海市')
  await page.waitForFunction(()=>document.querySelectorAll('.el-table__row').length===1)
  assert.equal(await rows.first().locator('code').innerText(),':t0')
  await search.fill('')
  await page.getByLabel('选择全部筛选结果').click()
  await page.getByText('已选 1000 项').waitFor()
  await page.getByText('取消选择').click()
  await page.locator('.icon-btn').filter({hasText:'列'}).click()
  await page.getByText('创建时间',{exact:true}).click()
  await page.locator('.brand-mark').click()
  await page.locator('th').filter({hasText:'创建时间'}).click()
  const sorted = await rows.locator('code').allTextContents()
  assert.notEqual(sorted[1],':t1')
  await rows.nth(4).locator('input').click()
  await rows.first().locator('input').click({modifiers:['Shift']})
  assert.equal(await rows.locator('input:checked').count(),5)
  await page.getByText('已选 5 项').waitFor()
  await page.getByText('批量删除',{exact:true}).click()
  await page.locator('.el-message-box').getByText('删除',{exact:true}).click()
  await page.waitForFunction(()=>window.submitted)
  assert.deepEqual(await page.evaluate(()=>window.submitted), sorted.slice(0,5).map(t=>t.replace(':t','row')))
  const select = page.locator('.file-selector-group select')
  await select.selectOption('base.yml')
  await page.getByTitle('编辑源文件').click()
  await page.waitForFunction(()=>window.finishRead)
  await select.selectOption('work.yml')
  await page.evaluate(()=>window.finishRead())
  await page.getByTitle('编辑源文件').click()
  await page.locator('.CodeMirror-code').getByText('# work.yml').first().waitFor()
  await page.keyboard.press('Escape')
  await page.locator('.create').click()
  await page.keyboard.press('Control+k')
  assert.ok(!(await search.evaluate(el=>el===document.activeElement)))
  await page.getByLabel('选择触发词模板').selectOption('0')
  await page.getByText('试运行',{exact:true}).click()
  await page.locator('.sandbox pre').waitFor()
  assert.match(await page.locator('.sandbox pre').innerText(),/^\d{4}-\d{2}-\d{2}$/)
  await page.locator('.sandbox .modal-close').click()
  await page.keyboard.press('Escape')
  await page.getByText('保留草稿并关闭').click()
  await page.locator('.create').click()
  await page.getByText('恢复',{exact:true}).click()
  assert.equal(await page.locator('.modal input[placeholder*="email"]').inputValue(),':today')
  await page.keyboard.press('Escape')
  await page.getByText('放弃修改').click()
  await page.locator('.create').click()
  const destination = page.getByLabel('保存到文件')
  assert.equal(await destination.inputValue(),'work.yml')
  await destination.selectOption('base.yml')
  await page.getByRole('radio',{name:'完整'}).click()
  await page.locator('.cm-s-monokai').waitFor()
  await page.getByRole('radio',{name:'极简'}).click()
  await page.locator('.cm-s-amber').waitFor()
  const trigger = page.getByLabel('触发词',{exact:true})
  await trigger.fill(':hello')
  await trigger.press('Enter')
  await page.keyboard.insertText('你好，世界')
  await page.keyboard.press('Control+Enter')
  await page.waitForFunction(()=>window.created)
  assert.deepEqual(await page.evaluate(()=>window.created),[':hello','你好，世界','base.yml'])
  await page.locator('[title="更多"]').click()
  await page.getByText('冲突检测',{exact:true}).click()
  await page.getByText('重试',{exact:true}).waitFor()
  assert.equal(await page.getByText('没有发现冲突').count(),0)
  await page.setViewportSize({width:500,height:600})
  await page.goto('https://amber.test/#/quick-add')
  await page.locator('.quick-add-body .cm-s-amber').waitFor()
  await destination.selectOption('work.yml')
  await trigger.fill(':quick')
  await trigger.press('Tab')
  await page.keyboard.insertText('快速添加')
  await page.keyboard.press('Control+Enter')
  await page.waitForFunction(()=>window.quickClosed)
  assert.deepEqual(await page.evaluate(()=>window.created),[':quick','快速添加','work.yml'])
  await page.setViewportSize({width:800,height:600})
  await page.goto('https://amber.test/#/settings')
  await page.getByText('深色',{exact:true}).click()
  await page.waitForFunction(()=>window.savedTheme==='dark')
  await page.getByText('跟随系统',{exact:true}).click()
  await page.getByText('主题保存失败').waitFor()
  assert.equal(await page.locator('html').getAttribute('data-theme'),'dark')
  assert.ok(await page.getByRole('radio',{name:'深色'}).isChecked())
  assert.ok(await page.locator('.settings-content').evaluate(el=>el.scrollWidth<=el.clientWidth))
  await page.getByRole('button',{name:'编辑器',exact:true}).press('Enter')
  await page.getByLabel('编辑器主题').waitFor()
  await page.getByTitle('返回触发词列表').click()
  await rows.first().waitFor()
  const tagSelect = page.locator('.file-selector-group .el-select')
  const tagInput = tagSelect.locator('input')
  assert.equal(await tagInput.evaluate(el=>getComputedStyle(el).backgroundColor),'rgba(0, 0, 0, 0)')
  await tagSelect.click()
  await tagInput.fill('测试标签1')
  await page.getByRole('option',{name:'测试标签1 (1)',exact:true}).click()
  assert.equal(await rows.count(),1)
  assert.equal(await tagSelect.locator('.el-select__placeholder').innerText(),'测试标签1 (1)')
  await rows.first().locator('.star').click()
  assert.deepEqual(await page.evaluate(()=>window.starArgs), ['row1','rev'])
  await rows.first().locator('input').click()
  await page.getByText('导出选中',{exact:true}).click()
  await page.locator('.modal-footer').getByText('导出',{exact:true}).click()
  await page.waitForFunction(()=>window.exportArgs)
  assert.deepEqual(await page.evaluate(()=>window.exportArgs),
    {trigger_ids:['row1'],format:'json',revisions:{'work.yml':'rev'}})
  await page.getByText('批量标签',{exact:true}).click()
  await page.locator('.modal select').selectOption('tag3')
  await page.locator('.modal-footer').getByText('确定',{exact:true}).click()
  assert.deepEqual(await page.evaluate(()=>window.tagArgs), ['row1','tag3','rev'])

  await page.goto('https://amber.test/#/match-config')
  await page.locator('.mc-file-card').waitFor()
  await page.getByText('已有应用配置',{exact:false}).first().click()
  await page.evaluate(()=>{window.delayFirst=true})
  const edit = page.locator('.mc-app-row [title="编辑"]')
  await edit.first().click()
  await page.waitForFunction(()=>window.releaseFirst)
  await edit.nth(1).click()
  await page.locator('.mc-modal-head').getByText(/second/).waitFor()
  await page.evaluate(()=>window.releaseFirst())
  await page.locator('.mc-modal').getByText('保存',{exact:true}).click()
  await page.getByText('应用配置已更改',{exact:true}).waitFor()
  const [file,values] = await page.evaluate(()=>window.appSave)
  assert.equal(file,'second.yml')
  assert.equal(values.revision,'version-second.yml')
  assert.equal(values.filter_value,'second.yml')
  await page.locator('.mc-modal').getByText('取消',{exact:true}).click()
  await page.evaluate(()=>{window.appSave=null})
  await page.getByText('添加应用绑定',{exact:true}).click()
  await page.locator('.mc-modal select').selectOption('second.yml')
  await page.locator('.mc-modal').getByText('添加',{exact:true}).click()
  await page.waitForFunction(()=>window.appSave)
  assert.deepEqual(await page.evaluate(()=>window.appSave),
    ['second.yml',{revision:'version-second.yml',extra_includes:['../match/work.yml'],extra_excludes:[]}])
  assert.deepEqual(errors,[])
  console.log('首页、选择、异步切换、试运行、草稿、快捷保存、快速添加、主题设置、星标、导出、标签与应用配置版本保护通过')
} finally {
  await browser.close()
}
