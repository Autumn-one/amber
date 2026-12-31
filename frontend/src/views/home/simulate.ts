export const templates = [
  { name:'当前日期', trigger:':today', replace:'{{today}}', vars:[{ name:'today',type:'date',params:{format:'%Y-%m-%d'} }] },
  { name:'日期与时间', trigger:':now', replace:'{{now}}', vars:[{name:'now',type:'date',params:{format:'%Y-%m-%d %H:%M:%S'}}] },
  { name:'引用剪贴板', trigger:':quote', replace:'「{{clip}}」', vars:[{name:'clip',type:'clipboard'}] },
  { name:'邮件回复', trigger:':reply', outputType:'form', form_layout:'[[name]]，您好！\n已收到您的反馈，预计在 [[date]] 前回复您。' },
  { name:'会议记录', trigger:':meet', outputType:'form', form_layout:'会议主题：[[topic]]\n参会人：[[people]]\n下一步：[[action]]' },
  { name:'选择问候语', trigger:':hi', replace:'{{greeting}}', vars:[{name:'greeting',type:'choice',params:{values:['你好！','早上好！','下午好！']}}] },
]

export function simulate(form: any, sample: string, values: Record<string,string>, now = Date.now()) {
  const notes = new Set<string>()
  const fields = new Map<string,string>(Object.entries(values))
  let text = String(({form:form.form_layout,html:form.html,markdown:form.markdown,image:form.image_path} as Record<string,string>)[form.outputType] ?? form.replace ?? '')
  if (!text) throw new Error('请先填写输出内容')
  if (form.triggerMode === 'regex') {
    const regex = new RegExp(form.regex.replace(/\(\?P</g,'(?<'))
    const match = regex.exec(sample)
    if (!match || match.index + match[0].length !== sample.length) throw new Error('示例输入没有命中正则')
    Object.entries(match.groups || {}).forEach(([key,value]) => fields.set(key,value))
    notes.add('正则使用浏览器语法模拟，可能与引擎不同')
  } else {
    const keys = form.triggerMode === 'multiple' ? form.triggers : [form.trigger]
    if (!sample || !keys.some((key:string) => key && key === sample)) throw new Error('请输入匹配的触发词或别名')
  }
  if (form.left_word || form.right_word || form.word || form.propagate_case) notes.add('未模拟单词边界和大小写传播')
  if (form.outputType === 'image') notes.add('仅显示图片路径')
  for (const v of form.vars || []) {
    const params = v.params || {}
    if (!v.name) { notes.add('有变量缺少名称'); continue }
    if (v.type === 'date') {
      const date = new Date(now + Number(params.offset || 0) * 1000)
      const format = new Intl.DateTimeFormat('en-CA', {timeZone:params.tz || undefined,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'})
      const d = Object.fromEntries(format.formatToParts(date).map(p => [p.type,p.value]))
      const tokens:Record<string,string> = {Y:d.year,y:d.year.slice(-2),m:d.month,d:d.day,H:d.hour,M:d.minute,S:d.second,'%':'%',s:String(Math.floor(date.getTime()/1000))}
      fields.set(v.name, String(params.format || '%Y-%m-%d').replace(/%(-?)(.)/g,(all,short,key) => {
        if (!Object.hasOwn(tokens,key)) { notes.add('部分日期格式未模拟'); return all }
        return short ? tokens[key].replace(/^0(?=\d)/,'') : tokens[key]
      }))
    } else if (v.type === 'echo') fields.set(v.name,String(params.echo || ''))
    else if (v.type === 'random' || v.type === 'choice') {
      const first = (params.choices || params.values || [])[0]
      if (first !== undefined) fields.set(v.name,String(first.id ?? first))
      notes.add('随机与选择变量使用第一个候选值')
    } else {
      notes.add(v.name + ' 使用模拟值，未调用 ' + v.type)
    }
  }
  text = text.replace(/\{\{\s*([\w.]+)\s*\}\}|\[\[(\w+)\]\]/g,(all,a,b)=>{
    const name=a||b
    if (fields.has(name)) return fields.get(name)!
    notes.add('未提供变量 ' + name)
    return all
  })
  return {text,notes:[...notes]}
}
