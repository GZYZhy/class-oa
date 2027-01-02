// 前端渲染回归：用 vite 自己的 SSR 管道真渲染 SFC，断言用户看得见的文案。
//
//     cd frontend && npm test
//
// 几条 SSR 语义必须先知道，否则会白写一堆断言：
//   - onMounted 不执行（组件自己那次请求不会发生，所以下面用「灌数据」的办法）；
//   - el-dialog 的正文不渲染（弹窗里的文案断不到，只能断源码）；
//   - el-table 的数据行和表头都不渲染（行补了桩，表头没有 —— 见下面的 ElTableStub）；
//   - 没有 window、也没有 vue-router（两边都给了最小的桩，见下面）。
import { existsSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { createServer } from 'vite'
import { createSSRApp, h, inject } from 'vue'
import { renderToString } from 'vue/server-renderer'
import ElementPlus, { ID_INJECTION_KEY, ZINDEX_INJECTION_KEY } from 'element-plus'
import * as Icons from '@element-plus/icons-vue'
import { createPinia } from 'pinia'
import { routeLocationKey, routerKey } from 'vue-router'
import { registerHooks } from 'node:module'

// Node 原生不认 .css 这个扩展名。Vite 的 SSR 会把 node_modules 里的依赖「外部化」，
// 交回给 Node 自己 import —— 而 element-plus 的按需样式入口
// （element-plus/es/components/*/style/css.mjs，由 vite.config.js 的按需插件注入）
// 正是一串 import '...css'，于是整条管道在这里断掉：
//   TypeError [ERR_UNKNOWN_FILE_EXTENSION]: Unknown file extension ".css"
// 样式在 SSR 里本来就没用（产出的是字符串，不带 <style>），统一吞掉即可。
// 用同步的 registerHooks（Node 22.15+）而不是异步的 register：不引入额外线程，
// 也不用额外写一个 loader 文件。
registerHooks({
  load(url, context, nextLoad) {
    if (/\.css(\?|$)/.test(url)) return { format: 'module', source: '', shortCircuit: true }
    return nextLoad(url, context)
  }
})

const ROOT = new URL('..', import.meta.url).pathname
let failed = 0

function check(cond, msg) {
  console.log(`  ${cond ? '✓' : '✗'} ${msg}`)
  if (!cond) failed++
}

/**
 * 掐掉模板注释。SSR 是带注释输出的（Vue 的 dev 编译保留了它们），而注释里常写着
 * 「签字图按钮」这类词 —— 裸 includes 会被注释命中，不管元素渲没渲都是真。
 * 通知公告那节的 `<!-- RSS 订阅弹窗 -->` 踩过一次，这里统一走这个函数。
 */
function stripComments(html) {
  return html.replace(/<!--[\s\S]*?-->/g, '')
}

// SSR 里没有 window，可 useIsMobile 这类 composable 在 setup 阶段就摸它
// （matchMedia 是同步调的，不像 onMounted 那样能躲过去），所以得补个最小桩。
// 只满足「读到不是窄屏」这一个判断：matches 恒 false，监听器空实现
globalThis.window = {
  matchMedia: () => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {}
  })
}

const server = await createServer({
  root: ROOT,
  // mode: 'test' 让 vite.config.js 跳过 Element Plus 按需插件 —— 这个测试靠全局
  // 注册的桩组件让表格出内容，按需插件会让 SFC 直接 import 真组件、绕过全局注册。
  // 详见 vite.config.js 里 Components 那段注释。
  mode: 'test',
  server: { middlewareMode: true },
  appType: 'custom',
  logLevel: 'silent'
})

/**
 * el-table 在 SSR 下**一个数据行都不渲染**：行要等客户端算完布局才建，SSR 里只有
 * hidden-columns 里的一串空 div（表头同理）。所以「成绩格里学生能看见什么」这类
 * 断言必须给它写桩 —— ElTable 把 data 放进 provide，ElTableColumn 拿它对每一行
 * 渲染一次自己的 default 插槽。**表头不在覆盖范围内**，要验列标题请断源码。
 *
 * 桩挂在 ElementPlus 之后注册，所以会盖掉真的实现。装在这里而不是只给某一节用：
 * 真表在 SSR 下本来就不出内容，有桩只会多内容不会少。
 */
const TABLE_DATA = Symbol('render-test-table-data')

const ElTableStub = {
  name: 'ElTableStub',
  props: { data: { type: Array, default: () => [] } },
  provide() {
    return { [TABLE_DATA]: this.data }
  },
  setup(props, { slots }) {
    return () => slots.default?.() ?? null
  }
}

const ElTableColumnStub = {
  name: 'ElTableColumnStub',
  props: { prop: String },
  setup(props, { slots }) {
    const rows = inject(TABLE_DATA, [])
    return () =>
      rows.map((row) =>
        // 只写了 prop 的列（如 prop="subject"）没有 default 插槽，回落到这个值
        h('div', slots.default ? slots.default({ row }) : String(row[props.prop] ?? ''))
      )
  }
}

/**
 * 会渲染正文的 el-dialog。SSR 下弹窗正文本来是不渲染的（见文件头），要断里面的
 * 表单项就只能盖掉它。**按 modelValue 决定渲不渲染**：无条件渲染的话，页面里
 * 其它没打开的弹窗内容会一起混进断言（踩过一次）。
 * 只给需要的那一节传（render 的第二个参数），不进全局 —— 免得别的节跟着变。
 */
const ElDialogStub = {
  name: 'ElDialogStub',
  props: { modelValue: Boolean, title: String },
  setup(props, { slots }) {
    return () => (props.modelValue
      ? h('div', [
        slots.header?.({ titleId: 'stub-title', titleClass: 'el-dialog__title' }),
        slots.default?.(),
        slots.footer?.()
      ])
      : null)
  }
}

async function render(path, extraComponents = {}, props = {}) {
  // props 给根组件用（如 AccountEventTag 的 event）；页面级调用不传，仍是空对象
  const app = createSSRApp((await server.ssrLoadModule(path)).default, props)
  app.use(ElementPlus)
  app.use(createPinia()) // 组件里那句 useUserStore() 得有活的 pinia
  app.provide(ID_INJECTION_KEY, { prefix: 1000, current: 0 })
  app.provide(ZINDEX_INJECTION_KEY, { current: 0 })
  // 模板里写的是 <Upload /> <Plus /> 这类裸图标，真实应用靠 main.js 全局注册。
  // 桩环境不照做就会渲染成空标签，且只在警告里体现 —— 很容易漏过去
  for (const [name, icon] of Object.entries(Icons)) app.component(name, icon)
  // 直接写 components 表，不走 app.component()：Element Plus 已经注册过这两个名字，
  // 再注册一次 Vue 会打一条 "already been registered" 的 warn，而那条 warn 走的是
  // 全局 console（不受 config.warnHandler 管），只能从注册这一步本身绕开
  Object.assign(app._context.components, {
    ElTable: ElTableStub,
    ElTableColumn: ElTableColumnStub,
    ...extraComponents
  })
  // 页面组件会 useRoute() / useRouter()，而这里没装 vue-router。给两个够用的替身，
  // 省得为了"渲染一个页面"去搭一整套路由。真跨页跳转的逻辑本来也不该在这儿验
  app.provide(routeLocationKey, { path: '/', fullPath: '/', hash: '', query: {}, params: {}, meta: {} })
  app.provide(routerKey, { push() {}, replace() {}, back() {}, resolve: () => ({ href: '/' }) })
  const warns = []
  app.config.warnHandler = (msg) => warns.push(msg)
  return { html: await renderToString(app), warns }
}

/**
 * 把某个 SFC 源码里的一段换成别的，再真渲染一遍。
 *
 * 换掉 onMounted 那一句是为了「灌数据」：onMounted 在 SSR 里不执行，组件自己那次
 * load() 永远不发生。所以要做的是**把 onMounted(reload) 整个换成直接赋值** ——
 * 赋值语句在 setup 作用域里生效，不依赖挂载。
 *
 * 每次都得换一个新文件名：vite 的模块图按路径缓存，同名文件复用同一个模块，
 * 第二次灌的数据根本不会生效 —— 渲染出来的还是上一次的样子。
 * 临时文件写在**原组件同一个目录**，它里面的 `@/` 别名和相对导入才照旧解析。
 */
let seq = 0
async function renderPatched(relPath, marker, replacement, extraComponents = {}, props = {}) {
  return renderPatchedMany(relPath, [[marker, replacement]], extraComponents, props)
}

/**
 * 一次换好几处的 renderPatched。分两次调 renderPatched 是不行的：第二次又从原文件
 * 重读，第一处替换就丢了。要同时改「身份」和「弹窗初始状态」时用这个。
 *
 * 每处都必须是唯一的（String.replace 只换第一处），找不到就抛 —— 源码改了这段，
 * 报错是提醒，不是故障。
 */
async function renderPatchedMany(relPath, patches, extraComponents = {}, props = {}) {
  let src = readFileSync(`${ROOT}${relPath}`, 'utf8')
  for (const [marker, replacement] of patches) {
    if (!src.includes(marker)) throw new Error(`${relPath} 里找不到要替换的那段：${marker}`)
    src = src.replace(marker, replacement)
  }
  const dir = relPath.slice(0, relPath.lastIndexOf('/'))
  const file = `__render_test_${++seq}.vue`
  const tmp = `${ROOT}${dir}/${file}`
  writeFileSync(tmp, src, 'utf8')
  try {
    return await render(`${dir}/${file}`, extraComponents, props)
  } finally {
    unlinkSync(tmp)
  }
}

/** SetupWizard 专用：把 onMounted(refresh) 换成灌状态 */
async function renderWith(stateCode) {
  return renderPatched('/src/components/SetupWizard.vue', 'onMounted(refresh)', stateCode)
}

/**
 * MyInfo 的 onMounted 整段。
 *
 * 里面又 fetchMe 又探 PWA（要 window），SSR 下本来就不跑，整段换成灌数据最省事。
 * 源码改了这段就跑不起来 —— renderPatched 里的 throw 是提醒，不是故障。
 */
const MYINFO_LOAD = `onMounted(async () => {
  // 确保登录状态已解析（路由守卫通常已经做了，但以防万一）
  if (!userStore.resolved) await userStore.fetchMe()

  // 安装 PWA 提示
  standalone.value = checkIsStandalone()
  canInstall.value = checkCanInstall()

  await fetchData()
})`

/**
 * 「完成初始化」按钮此刻是不是禁用的
 *
 * 必须严格匹配布尔属性：el-button 无论禁用与否都会渲染 aria-disabled="false"，
 * 用 includes('disabled') 去判会一路为真 —— 断言看着在跑，其实什么都没测。
 */
function submitDisabled(html) {
  const tag = html.match(/<button[^>]*setup-submit[^>]*>/)?.[0] ?? ''
  return /\sdisabled(?![\w-])/.test(tag)
}

console.log('\n▶ 初始化浮层：还没有学生')
{
  const { html, warns } = await render('/src/components/SetupWizard.vue')
  check(html.includes('首次初始化'), '标题在')
  check(html.includes('你现在用的是初始化临时账号'), '警示语在')
  check(html.includes('导入 Excel 名单'), '导入按钮在')
  check(html.includes('手工新增一名学生'), '手工新增按钮在')
  check(html.includes('先把上面那步做完'), '没学生时不让选人，并说清原因')
  check(submitDisabled(html), '提交按钮是禁用的')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 初始化浮层：已有学生')
{
  const hasStudents = `Object.assign(state, { has_students: true,
      students: [{ student_no: '26990000001', name: '张三' }] })`
  const { html } = await renderWith(hasStudents)
  check(html.includes('已有 1 名学生'), '第一步显示已有几名')
  check(!html.includes('先把上面那步做完'), '有学生后不再拦着选人')
  check(html.includes('输入姓名或学号搜索'), '选人的下拉出来了')
  check(submitDisabled(html), '还没选人 → 提交仍然禁用')

  const { html: picked } = await renderWith(`${hasStudents}\n    adminStudentNo.value = '26990000001'`)
  check(!submitDisabled(picked), '选好人之后提交可点')
}

console.log('\n▶ 初始化浮层必须整屏换掉外壳（不是盖一层弹窗）')
{
  const src = readFileSync(`${ROOT}/src/App.vue`, 'utf8')
  check(/<SetupWizard v-if="userStore\.isBootstrap" \/>/.test(src), '浮层挂在 isBootstrap 上')
  check(/<template v-else>[\s\S]{0,200}?<router-view v-if="route\.meta\.bare" \/>/.test(src),
    '正常布局退到 v-else，两者不会同时渲染')
  check(src.includes('if (userStore.isBootstrap) return'), '登录态变化时的红点/推送刷新有守卫')
}

console.log('\n▶ 多端布局与弱网反馈')
{
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(layout.includes("matchMedia('(min-width: 768px) and (max-width: 1100px)')"),
    '平板单独一档：iPad 竖屏/横屏用图标栏，不再被迫用手机抽屉')
  check(layout.includes(':collapse="compact"') && layout.includes(':width="compact ?'),
    '图标栏由 el-menu 的 collapse 驱动，侧栏宽度一起收')
  check(layout.includes("window.addEventListener('offline'") &&
    layout.includes("window.addEventListener('online'"),
  '断网有提示、恢复后自动消失（弱网下先告诉用户网断了）')
  check(layout.includes('env(safe-area-inset-top)'),
    '刘海屏顶栏让进安全区，标题不和状态栏叠在一起')

  const app = readFileSync(`${ROOT}/src/App.vue`, 'utf8')
  check(app.includes('class="route-progress"') && app.includes('useRouteProgress'),
    '路由切换有顶部进度条：懒加载 chunk 的那几秒看得见在动')
  const progress = readFileSync(`${ROOT}/src/composables/useRouteProgress.js`, 'utf8')
  check(progress.includes('router.beforeEach') && progress.includes('router.afterEach'),
    '进度条跟着真实路由钩子走，不是定时假动画')

  const css = readFileSync(`${ROOT}/src/styles/main.css`, 'utf8')
  check(css.includes('@media (max-width: 640px)') &&
    /\.el-overlay-dialog\s*\{[^}]*align-items:\s*flex-end/.test(css),
  '手机上弹窗变成贴底大卡片，键盘弹起时正文也有地方站')
  check(css.includes('focus-visible') && css.includes('::selection'),
    '键盘焦点环与文字选中色都有，键盘和鼠标用户都不吃亏')

  const dash = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')
  check(dash.includes('noticesLoading') && dash.includes('notice-skeleton-row'),
    '通知加载中占住三行骨架，避免先塌一块再弹出来')
  check(dash.includes('noticesError') && dash.includes('loadNotices'),
    '通知失败可以单独重试')
  check(readFileSync(`${ROOT}/src/utils/markdown.js`, 'utf8').includes('loading="lazy"'),
    '正文图片懒加载，不为了下面一张图堵住整篇')

  const md = await server.ssrLoadModule('/src/utils/markdown.js')
  const stem = md.renderQuestionStem(
    '第一行\n[官网](https://example.com)\n![示例](https://example.com/a.png)\n<script>alert(1)</script>'
  )
  check(stem.includes('<br>') && stem.includes('target="_blank"') &&
    stem.includes('<img') && !stem.includes('<script>'),
  '题干支持多行、链接和图片，同时转义 HTML')
  check(md.renderQuestionStem('[bbb](baidu.com)').includes('href="https://baidu.com"'),
    '题干里不带协议的域名会补成 https 链接')
  check(!md.renderQuestionStem('[坏链接](javascript:alert(1))').includes('href='),
    '题干里的 javascript: 链接不会生成 href')
  check(md.renderMarkdown('[官网](https://example.com)').includes('target="_blank"'),
    '所有 Markdown 链接都新标签打开')
  check(/\.question-stem img\s*\{[^}]*max-height:\s*200px/.test(css),
    '题干图片限高，不能把卡片撑破')
  const pollCreate = readFileSync(`${ROOT}/src/components/PollCreateDialog.vue`, 'utf8')
  const collectCreate = readFileSync(`${ROOT}/src/components/CollectionCreateDialog.vue`, 'utf8')
  check(/type="textarea"[\s\S]{0,120}?maxlength="500"/.test(pollCreate) &&
    /type="textarea"[\s\S]{0,120}?maxlength="500"/.test(collectCreate),
  '题干输入框支持多行文本')
}

console.log('\n▶ 按名单勾选人员')
{
  const { parseStudentInput } = await server.ssrLoadModule('/src/utils/studentInput.js')
  const rows = [
    { id: 1, student_no: '2024000001', name: '张三' },
    { id: 2, student_no: '2024000002', name: '李四' },
    { id: 3, student_no: '2024000003', name: '王五' }
  ]
  const byNo = parseStudentInput('2024000001\n李四\n2024000003 王五\n查无此人', rows, 'id')
  check(byNo.values.join() === '1,2,3', '学号、姓名、学号+姓名混排都能解析')
  check(byNo.unknown.join() === '查无此人', '未匹配的行单独返回，不静默丢掉')
  check(parseStudentInput('2024000001\n2024000001', rows).values.join() === '2024000001',
    '重复输入不会重复勾选')

  const pickerFiles = [
    '/src/components/PollCreateDialog.vue',
    '/src/components/CollectionCreateDialog.vue',
    '/src/components/CheckinCreateDialog.vue',
    '/src/views/Schedule.vue'
  ]
  for (const file of pickerFiles) {
    const source = readFileSync(`${ROOT}${file}`, 'utf8')
    check(source.includes('<StudentBatchInput') && source.includes('StudentBatchInput.vue'),
      `${file} 接入按名单勾选`)
  }
  const scheduleSource = readFileSync(`${ROOT}/src/views/Schedule.vue`, 'utf8')
  check((scheduleSource.match(/value-key="id"/g) || []).length === 2,
    '日程两个选人弹窗都按学生 id 勾选')
  const inputSrc = readFileSync(`${ROOT}/src/components/StudentBatchInput.vue`, 'utf8')
  check(inputSrc.includes('每行一个学号') && inputSrc.includes('会替换当前勾选'),
    '输入组件说明了格式和替换行为')
}

console.log('\n▶ 签到页首屏不下载整站布局（弱网也要快）')
{
  const app = readFileSync(`${ROOT}/src/App.vue`, 'utf8')
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(/import\('@\/components\/AppLayout\.vue'\)/.test(app), '整站布局拆出去按需加载')
  check(!app.includes('<el-container'), '入口外壳里不再有菜单、对话框这一整套')
  check(layout.includes('<el-container') && layout.includes('MENU_GROUPS'),
    '布局内容完整搬到了 AppLayout')
  check(layout.includes('userStore.refreshTotal()') && layout.includes('if (!userStore.resolved)'),
    '登录态与班级人数改由布局挂载时拉取')
  // 公开页不再多问一次登录态：需要的 is_login / is_target 由公开接口一并返回
  const checkin = readFileSync(`${ROOT}/src/views/share/ShareCheckin.vue`, 'utf8')
  check(!checkin.includes('fetchMe'), '签到页只发一个信息请求，弱网少一个来回')
  check(!/from '@\/store\/user'/.test(checkin), '公开页不依赖用户 store')
}

console.log('\n▶ 身份只认 is_bootstrap 列，不认登录名')
{
  const src = readFileSync(`${ROOT}/src/store/user.js`, 'utf8')
  check(/isBootstrap: \(state\) => !!state\.info\?\.is_bootstrap/.test(src), 'isBootstrap 取的是 info.is_bootstrap')
  check(!/isBootstrap[\s\S]{0,120}student_no === 'admin'/.test(src), '没有「登录名是不是 admin」这种判断')
}

console.log('\n▶ 学生名单页的导入弹窗已抽成公共组件')
{
  const list = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')
  // @done 上挂的必须是个真存在的函数：这条断言以前写的是 fetchList，
  // 而组件里只有 fetchData —— 测试等于把错字本身钉成了正确答案。
  check(list.includes('<StudentImportDialog ref="importDialogRef" @done="fetchData" />'), '模板里挂的是公共组件，导入完叫得应刷新')
  check(list.includes('importDialogRef.value?.open()'), '「更多 → 导入 Excel」走组件的 open()')
  check(!/importPreview|importConfirm/.test(list), '旧的 api 直接调用已清干净')

  const dialog = readFileSync(`${ROOT}/src/components/StudentImportDialog.vue`, 'utf8')
  check(/defineExpose\(\{ open \}\)/.test(dialog), '组件对外暴露 open()')
  check(/emit\('done'\)/.test(dialog), '导入成功后 emit done（调用方据此刷新）')
}

console.log('\n▶ 我的成绩：位次、通过制、标记词、未录入')
{
  // 形状照抄后端 MyGradeEntry（backend/app/schemas/grade.py）。顺手埋两个陷阱：
  // scored_count 是后端**刻意不再返回**的分母，位次给通过制科目也没意义 ——
  // 就算接口哪天漏回来，界面上也不该出现
  const grades = [
    {
      test_id: 1, name: '高数期中考', tested_at: '2026-04-01', remark: '',
      scores: [
        { subject: '数学', value: '120', mode: 'score', rank_percent: 25, scored_count: 40 },
        { subject: '体育', value: '通过', mode: 'pass_fail', rank_percent: 12 },
        { subject: '英语', value: '缺考', mode: 'score', rank_percent: null },
        { subject: '物理', value: '', mode: 'score', rank_percent: null }
      ]
    },
    {
      test_id: 2, name: '补考', tested_at: '2026-05-01', remark: '',
      scores: [
        { subject: '数学', value: '0', mode: 'score', rank_percent: 88.9 },
        { subject: '体育', value: '不通过', mode: 'pass_fail', rank_percent: null }
      ]
    }
  ]
  const { html, warns } = await renderPatched(
    '/src/views/MyInfo.vue',
    MYINFO_LOAD,
    `gradesList.value = ${JSON.stringify(grades)}`
  )
  const count = (s) => html.split(s).length - 1

  check(html.includes('搜索考试名称'), '我的成绩顶上有考试名称搜索框')
  check(html.includes('排在前 25%'), '计分科目带位次小字')
  check(html.includes('排在前 88.9%'), '第二张测试卡片各渲染各的')
  check(!html.includes('排在前 12%'), '通过制科目不给位次（后端漏了也不显示）')
  check(count('grade-rank') === 2, '位次小字正好两处')

  check(count('grade-pass') === 1, '「通过」是绿的那个')
  check(count('grade-fail') === 1, '「不通过」是红的那个')
  check(count('grade-mark') === 1, '缺考走橙色标记，没落进通过/不通过')

  check(count('grade-none') === 1 && count('未录入') === 1, '只有空着的那格写「未录入」')
  check(!html.includes('人有成绩'), '不显示「N 人有成绩」——分母不返回给学生')
  check(!/排在前[^<]*人/.test(html), '位次小字里也不跟着人数')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 考勤情况：我的信息页新增 tab，只列自己的考勤')
{
  const my = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  check(my.includes('label="考勤情况"') && my.includes('name="attendance"'),
    '我的信息页有「考勤情况」tab')
  check(my.includes("const known = ['info', 'grades', 'attendance', 'account', 'workspace']"),
    'URL 参数认识 attendance')
  check(my.includes("if (val === 'attendance') fetchMyAttendance()"),
    '切到这个 tab 才拉数据')
  check(my.includes('getMyAttendance') && my.includes('attendanceLoading'),
    '接上了自己的考勤接口与加载状态')
  check(/label="考勤情况"[\s\S]{0,600}<Watermark :text="watermarkText"/.test(my),
    '考勤情况页盖水印')
  check(my.includes('label="考勤时间"') && my.includes('label="考勤标题"') &&
    my.includes('label="考勤类型"') && my.includes('label="参与范围"') &&
    my.includes('label="我的出勤"'), '五个字段都在表里')
  check(my.includes('attendanceTag(row.status)'), '出勤状态按颜色区分')
  const api = readFileSync(`${ROOT}/src/api/attendance.js`, 'utf8')
  check(api.includes("url: '/attendance/mine'"), '走自己的考勤接口')
}

console.log('\n▶ 我的档案：三张照片，自备证件照在里面')
{
  // records 留空 → pending 为空 → 「申请修改」那一格渲染表单而不是「有待审」的提示
  // remark 故意给一个有值的：档案页不该把它印出来，哪怕后端还是返回了
  const me = {
    id: 1, student_no: '2024000002', name: '乙', dormitory: '3 号楼 502',
    gaokao_photo: 'gk.png', on_site_photo: '', id_photo: 'id.png',
    remark: '班委内部评价：工作积极', school_status: '休学', class_position: '学习委员'
  }
  const { html, warns } = await renderPatched(
    '/src/views/MyInfo.vue',
    MYINFO_LOAD,
    `me.value = ${JSON.stringify(me)}`
  )
  const count = (s) => html.split(s).length - 1

  // 标签和成分之间还夹着 scoped 的 data-v 属性，别把整个开标签写死
  const label = (text) => new RegExp(`<div class="photo-label"[^>]*>${text}</div>`).test(html)
  check(label('高考照片'), '高考照片那一格还在')
  check(label('实地采集'), '实地采集那一格还在')
  check(label('自备证件照'), '自备证件照这一格补上了（原先漏的就是它）')
  check(count('photo-label') === 3, '照片位正好三个，没有多也没有少')
  check(count('暂无照片') === 1, '只有没照片的那一格写「暂无照片」')
  // 取图要带鉴权（学生只能取自己的），所以断的是接口地址而不是文件名
  check(html.includes('/api/students/1/photo?type=id'), '自备证件照走带鉴权的接口取，不是裸文件名')

  // 备注是班委内部记录：本人页不展示，班委及以上到「学生信息」里查
  check(!html.includes('班委内部评价') && !html.includes('>备注<'),
    '我的档案不显示备注（本人不该读到别人对自己的评价）')
  check(html.includes('在校状态') && html.includes('休学'),
    '在校状态进了我的档案，且按实际值显示')
  check(html.includes('班委职务') && html.includes('学习委员'),
    '班委职务进了我的档案')
  // 这一条看源码：渲染出来的是具体值，兜底文案在模板表达式里
  check(/label="班委职务">\{\{ me\.class_position \|\| '无' \}\}/.test(
    readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')),
  '没职务时显示「无」，不是空白')
  const mySrc = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  check(!/label="备注"/.test(mySrc.split('<el-tab-pane label="申请修改"')[0]),
    '档案那一段源码里也没有备注这一格（不是靠数据为空碰巧不显示）')

  // 身份证号只补不改：这份档案没有 id_card，补充入口要出现
  check(html.includes('身份证号') && html.includes('18 位身份证号'),
    '没身份证号的学生能看到补充入口')
  check(html.includes('补充生效后就不能再自行修改'), '写明了只是一次性补充')

  // 有值之后整格消失，不给「改一下试试」的机会
  const { html: hasIdCardHtml } = await renderPatched(
    '/src/views/MyInfo.vue',
    MYINFO_LOAD,
    `me.value = ${JSON.stringify({ ...me, id_card: '11010120000101001X' })}`
  )
  check(!hasIdCardHtml.includes('补充生效后就不能再自行修改'),
    '已有身份证号的学生看不到补充入口')

  // 「申请修改」的表单和档案在同一个 html 里（el-tab-pane 默认全渲染）
  check(html.includes('选择照片'), '申请表里有换照片的按钮')
  check(html.includes('不选就是不改'), '写明了只换照片也算一次申请')
  check(
    html.includes('accept=".jpg,.jpeg,.png,.gif,.bmp,.webp"'),
    '只收图片格式，和后面的后缀白名单对齐'
  )

  // 签字图：学生本人可以上传，但看不到、下不了、删不掉
  check(html.includes('签字图') && html.includes('上传签字图'), '「申请修改」里有签字图上传入口')
  check(html.includes('未上传'), '没传过时显示「未上传」')
  check(html.includes('上传即生效，无需审核'), '写明签字图不走审批，和上面的资料修改区分开')
  check(html.includes('文件不超过 10MB') && html.includes('1200×400'),
    '页面上写明了文件大小和尺寸建议')
  check(!html.includes('管理员会收到一条提醒') && !html.includes('不能查看、下载或删除'),
    '签字图说明不再写管理员提醒与本人不能查看 / 下载 / 删除')
  check(!html.includes('/api/sign-photos/image'),
    '学生页不出现取图地址 —— 上传接口同路径，但只该由 api 模块拼，不该出现在模板里')

  // 手写签名：和上传并列的第二个入口。弹窗正文在 SSR 下不渲染，所以这里断
  // 「入口按钮」和「确认后确实走上传那套 API」，画布本身靠真机验
  check(html.includes('手写签名'), '「申请修改」里有手写签名入口')
  check(html.includes('自动裁边') && html.includes('透明背景的 PNG'),
    '写明了手写签名的产出（自动裁边、透明底 PNG）')
  const myInfoSrc = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  const applyAt = myInfoSrc.indexOf('label="申请修改"')
  const cardAt = myInfoSrc.indexOf('class="sign-card"')
  const recordsAt = myInfoSrc.indexOf('label="申请记录"')
  check(applyAt > -1 && applyAt < cardAt && cardAt < recordsAt,
    '签字图卡片确实放在「申请修改」这一页，不在档案页')
  check(myInfoSrc.includes('<SignaturePadDialog') &&
    myInfoSrc.includes('@confirm="handleHandSignConfirm"'),
  '手写弹窗挂在页面上，并通过同一个上传接口保存')

  // 有申请在排队时上面的表单会收起来，但换签字图是当场生效的事，不该被挡住
  const { html: pendingHtml } = await renderPatched(
    '/src/views/MyInfo.vue',
    MYINFO_LOAD,
    `me.value = ${JSON.stringify(me)};
     records.value = [{ id: 1, status: 'pending', created_at: '2026-10-01T10:00:00', changes: {} }]`
  )
  check(!pendingHtml.includes('改动提交后需班委审核') && pendingHtml.includes('上传签字图'),
    '待审期间表单收起，签字图照常能换')
  check(/function handleHandSignConfirm\(blob\)[\s\S]{0,400}uploadSignImage\(me\.value\.id/.test(myInfoSrc),
    '手写签名的 Blob 复用 uploadSignImage，不另开接口')

  // 传过之后按钮变成「重新上传」，状态变「已上传」
  const { html: uploadedHtml } = await renderPatched(
    '/src/views/MyInfo.vue',
    MYINFO_LOAD,
    `me.value = ${JSON.stringify(me)}; mySign.uploaded = true`
  )
  check(uploadedHtml.includes('已上传') && uploadedHtml.includes('重新上传'),
    '已上传后按钮提示可以重新上传（替换原图）')

  const signApi = readFileSync(`${ROOT}/src/api/signPhoto.js`, 'utf8')
  check(signApi.includes("url: '/sign-photos/my-status'"),
    '学生状态走 /sign-photos/my-status，不复用班委那条带文件名的状态接口')
  check(readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
    .includes("import { getMySignStatus, uploadSignImage } from '@/api/signPhoto'"),
    '档案页复用签字图那套 API（学生传、管理员传同一接口）')

  // 照片交的是文件，混进 CHANGE_FIELDS 就会被 resetForm / buildChanges / el-input
  // 当成文本框消费（界面上会多出一个要人填文件名的输入框）
  const src = readFileSync(`${ROOT}/src/utils/changeFields.js`, 'utf8')
  const list = (src.match(/CHANGE_FIELDS = \[([\s\S]*?)\]/) || [])[1] || ''
  check(!list.includes('id_photo'), '照片没有混进 CHANGE_FIELDS')
  check(!list.includes('id_card'), '身份证号也没有混进 CHANGE_FIELDS（要按当前值决定显不显示）')
  check(list.includes("prop: 'dormitory'"), '宿舍进了 CHANGE_FIELDS')
  check(/PHOTO_FIELD = \{ prop: 'id_photo'/.test(src), '它单独是 PHOTO_FIELD')
  check(/ID_CARD_FIELD = \{/.test(src), '身份证号单独是 ID_CARD_FIELD')
  check(readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
    .includes('if (needsIdCard.value)'),
  '提交时再挡一次：已有身份证号就不带这一项')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 审核页：照片给班委看新旧两张，不给文件名')
{
  // 形状照抄后端 ChangeRequestResponse。pending 那条有照片，approved 那条也留一个 ——
  // 处理完之后旧图已经删了、新图归到学生名下，那两个地址取到的已不是当时那两张，
  // 所以只有待审的才画图
  const rows = [
    {
      id: 7, student_no: '2024000002', student_name: '乙', status: 'pending',
      created_at: '2026-10-07T10:00:00',
      changes: { phone: '13900139000', id_photo: 'a1b2c3d4-新.png' },
      current: { phone: '13800138000', id_photo: 'e5f6a7b8-旧.png' }
    },
    {
      id: 8, student_no: '2024000003', student_name: '丙', status: 'approved',
      created_at: '2026-10-06T10:00:00',
      changes: { id_photo: 'c9d0e1f2-已过.png' },
      current: { id_photo: 'a3b4c5d6-更旧.png' }
    }
  ]
  const { html } = await renderPatched(
    '/src/views/Review.vue',
    'onMounted(handleTabChange)',
    `changeList.value = ${JSON.stringify(rows)}`
  )
  const count = (s) => html.split(s).length - 1

  check(html.includes('/api/change-requests/7/photo?side=old'), '左边那张取学生当前档案里的')
  check(html.includes('/api/change-requests/7/photo?side=new'), '右边那张取这条申请里传的')
  check((html.match(/<img[^>]*diff-photo/g) || []).length === 2, '待审那条正好两张缩略图')
  check(count('diff-photo-click') === 2 && count('title="点击放大预览"') === 2,
    '两张缩略图都提示可以点开预览')
  check(!/change-requests\/8\/photo/.test(html), '已处理那条一个图地址都不给')

  for (const name of ['a1b2c3d4-新.png', 'e5f6a7b8-旧.png', 'c9d0e1f2-已过.png', 'a3b4c5d6-更旧.png']) {
    check(!html.includes(name), `文件名 ${name} 没露出来`)
  }
  check(html.includes('已上传新照片'), '已处理那条给一句话，而不是空着')
  check(html.includes('自备证件照'), '这一行的字段名念得出来（FIELD_LABELS 认得它）')

  // 点击与弹框都只在源码里：SSR 不渲染事件监听，el-dialog 正文也不渲染
  const reviewSrc = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  check(/@click="openChangePhoto\(row, 'old'\)"/.test(reviewSrc)
    && /@click="openChangePhoto\(row, 'new'\)"/.test(reviewSrc),
  '两张缩略图点开都走同一个预览入口')
  check(reviewSrc.includes(':file-url="changePhotoUrl"')
    && reviewSrc.includes('v-model="changePhotoViewerVisible"'),
  '预览用的是通用 FileViewer，而不是另写一个弹窗')
  check(reviewSrc.includes('${row.student_name}_自备证件照_${sideLabel}${ext}'),
    '下载名换成姓名 + 原/新照片，不落 uuid 文件名')
  check(reviewSrc.includes(".match(/\\.[^.]+$/)"),
    '文件后缀从 current / changes 里的真实文件名取，FileViewer 才判得出图片类型')

  // 文本字段照旧并排原值 → 新值，别被照片的特判带歪
  check(html.includes('13800138000') && html.includes('13900139000'), '手机号仍然是原值 → 新值')
}

console.log('\n▶ 编辑学生信息：实地采集那一格能调摄像头拍照')
{
  // 弹窗正文 SSR 下不渲染（见文件头），所以这一节只断源码。
  // 两个 input 都是静态属性：capture 得出现在初始 HTML 里，
  // 而且 photoPicking 是普通 let，动态改属性根本不参与渲染
  const list = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')
  const photoInputs = (list.match(/<input\b[^>]*>/g) || []).filter((t) =>
    t.includes('handlePhotoPicked')
  )

  check(photoInputs.length === 2, '两个隐藏 input 都交给同一个 handlePhotoPicked')
  check(photoInputs.every((t) => t.includes('accept="image/*"')), '两个都还限制 image/*（收窄会关掉安卓的相机入口）')
  check(photoInputs.filter((t) => t.includes('capture')).length === 1, '只有拍照那个带 capture，选文件那个照旧')
  check(list.includes('capture="environment"'), '拍的是后置摄像头（管理员持机对着学生拍）')
  check(/const cameraInput = ref\(null\)/.test(list), '第二个 input 的 ref 声明了（漏了点「拍照」会直接抛错）')

  // 按钮：只有实地采集那一格多一个「拍照」，且上传中不可点
  const camBtn = list.match(/<el-button\b[^>]*pickPhoto\(p\.type, true\)[^>]*>[\s\S]{0,80}拍照/) || ['']
  check(camBtn[0] !== '', '「拍照」按钮：点的是 pickPhoto(p.type, true)，文案是「拍照」')
  check(camBtn[0].includes(':disabled'), '上传中拍照按钮禁用 —— 否则开相机会把页面切后台、挂起正在传的那张')
  check(/v-if="p\.camera"[\s\S]{0,300}pickPhoto\(p\.type, true\)/.test(list), '「拍照」只挂在实地采集那一项上（p.camera）')
  check((list.match(/pickPhoto\(p\.type, true\)/g) || []).length === 1, '「拍照」按钮只有一个')
  check(/label: '实地采集', camera: true/.test(list), '实地采集那一项标了 camera: true，模板里没新写 type === 字面量')

  // 原有链路一个字没动
  check(/function pickPhoto\(type,\s*useCamera = false\)/.test(list), 'pickPhoto 多一个开关，默认仍走文件框')
  check(list.includes('navigator.mediaDevices.getUserMedia') &&
    list.includes('captureCameraPhoto') && list.includes('canvas.toBlob') &&
    list.includes('改用选择图片'),
  '电脑端拍照优先打开摄像头预览，失败时可退回选择图片')
  check(/pickPhoto\(p\.type\)/.test(list), '原来的「选择图片」还是不带第二个参数')
  check(/photoUploading === p\.type/.test(list), '上传进度/loading 还挂在「选择图片」上')
}

console.log('\n▶ 我的日程：按类型涂色，全天事件排一行按格子铺开')
{
  // 整段 onMounted 换成灌数据（onMounted 在 SSR 里不跑，见文件头）。
  // 同时钉住 currentMonday，周次才是可复现的：2026-10-05 那周，基准 09-14
  // → 第 4 周。用户报的就是这一条（表名「第4周」的课，页面显示成第 6 周）
  // [标题, 类型, 该落到的主题]。最后两行是「认不出来的类型」：手填的、
  // 老数据没填的 —— 都该走默认灰，而不是没颜色
  const CASES = [
    ['数学分析', '课程', 'theme-primary'],
    ['篮球', '体育', 'theme-success'],
    ['网课', '网络课', 'theme-warning'],
    ['班会', '会议', 'theme-danger'],
    ['迎新', '活动', 'theme-yellow'],
    ['值班', '工作', 'theme-purple'],
    ['社团', '社团', 'theme-info'],
    ['没类型', '', 'theme-info']
  ]
  const rows = CASES.map(([title, event_type], i) => ({
    id: i + 1, title, event_type, location: '', all_day: false,
    instance_date: '2026-10-08',
    start_time: `2026-10-08T${String(8 + i).padStart(2, '0')}:00:00`,
    end_time: `2026-10-08T${String(8 + i).padStart(2, '0')}:30:00`
  }))
  // 全天事件：一条单天的；再一条跨周四、周五 —— 导入的表里跨天会摊成
  // 一天一条（两条独立记录、同一个标题），页面得把它连回一条
  rows.push(
    { id: 99, title: '全天课', event_type: '课程', location: '', all_day: true,
      instance_date: '2026-10-08', start_time: '2026-10-08T00:00:00', end_time: '2026-10-08T23:59:00' },
    { id: 100, title: '国庆放假', event_type: '', location: '', all_day: true,
      instance_date: '2026-10-08', start_time: '2026-10-08T00:00:00', end_time: '2026-10-08T23:59:00' },
    { id: 101, title: '国庆放假', event_type: '', location: '', all_day: true,
      instance_date: '2026-10-09', start_time: '2026-10-09T00:00:00', end_time: '2026-10-09T23:59:00' }
  )
  const { html, warns } = await renderPatched(
    '/src/views/Schedule.vue',
    `onMounted(() => {
  loadSchedules()
  loadSemesterInfo()
  if (userStore.isCommittee) {
    loadStudents()
  }
  clockTimer = setInterval(() => { now.value = new Date() }, 30000)
})`,
    `schedules.value = ${JSON.stringify(rows)}
    currentMonday.value = new Date(2026, 9, 5)
    semesterPeriods.value = [{
      base: new Date(2026, 8, 14), first: new Date(2026, 8, 14), last: new Date(2027, 0, 3)
    }]`
  )
  // 按类名分词数，别拿全串 count()：all-day-date 里含 day-date、
  // cal-events-overlay 里含 cal-event，都会多算（踩过）。
  // 另外 :class 渲染在静态 class **前面**（class="theme-primary cal-event"），
  // 所以是按「同时含这几个类」找，不指望顺序
  const cls = (...names) =>
    (html.match(/class="([^"]*)"/g) || [])
      .map((a) => a.slice(7, -1).split(/\s+/))
      .filter((list) => names.every((n) => list.includes(n))).length

  // 数各主题各几个，和 CASES 里的分配比：映射改错（比如会议挪去 info）
  // 就会一边多一个一边少一个，跑不过
  const want = {}
  for (const [, , theme] of CASES) want[theme] = (want[theme] || 0) + 1
  for (const [theme, n] of Object.entries(want)) {
    check(cls('cal-event', theme) === n, `${theme} 正好 ${n} 个（${CASES.filter(c => c[2] === theme).map(c => c[1] || '没类型').join('、')}）`)
  }
  check(cls('cal-event') === CASES.length, `${CASES.length} 个定时事件都渲染了`)

  check(cls('all-day-item', 'theme-primary') === 1, '全天事件那块也跟着类型上色')

  // 「今天」「前往」必须包在同一个容器里：各自是独立项的话，窄屏换行时
  // 「今天」留在上一行、「前往」掉到下一行，两个同类操作就被拆散了
  check(cls('quick-jump') === 1, '「今天」「前往」包在同一个容器里')

  // 紫和黄是手写的色值（Element 的调色板里没有），深色模式得各写一份 ——
  // 只写浅色那份的话，深色下这两类会跟别的事件一样是浅底，字直接糊掉
  const schedSrc = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(/\.theme-purple\s*\{/.test(schedSrc) && /\.dark \.theme-purple\s*\{/.test(schedSrc),
    '紫色有浅色和深色两份色值')

  // 日程搜索：同名日程可能很多，结果得在弹窗里一条条列出来让用户按日期挑。
  // 渲染时把弹窗打开、塞两条同名的进去，断言两个日期都出现在结果列表里
  check(schedSrc.includes('title="搜索日程"')
    && schedSrc.includes('v-for="item in searchDialog.results"'),
    '搜索结果在弹窗里以列表展示')
  const scheduleApi = readFileSync(`${ROOT}src/api/schedule.js`, 'utf8')
  check(/url: '\/schedules\/search'/.test(scheduleApi), '前端走 /schedules/search')
  const scheduleService = readFileSync(
    `${ROOT}../backend/app/services/schedule_service.py`, 'utf8')
  check(/keyword_like\(keyword, Schedule\.title\)/.test(scheduleService),
    '后端按日程标题模糊匹配')

  const searchRows = [
    {
      template_id: 1, title: '晚自习', instance_date: '2026-10-12', all_day: false,
      start_time: '2026-10-12T19:00:00', end_time: '2026-10-12T21:00:00',
      location: '教学楼D 301', repeat_type: 'weekly'
    },
    {
      template_id: 2, title: '晚自习', instance_date: '2026-10-13', all_day: false,
      start_time: '2026-10-13T19:00:00', end_time: '2026-10-13T21:00:00',
      location: '', repeat_type: 'none'
    }
  ]
  const searchHtml = (await renderPatched(
    '/src/views/Schedule.vue',
    "const searchDialog = ref({ open: false, keyword: '', loading: false, results: [] })",
    `const searchDialog = ref({ open: true, keyword: '晚自习', loading: false, results: ${JSON.stringify(searchRows)} })`,
    { ElDialog: ElDialogStub }
  )).html
  check(searchHtml.includes('2026-10-12') && searchHtml.includes('2026-10-13'),
    '两条同名日程在弹窗里各占一行，靠日期区分')
  check(/\.theme-yellow\s*\{/.test(schedSrc) && /\.dark \.theme-yellow\s*\{/.test(schedSrc),
    '黄色有浅色和深色两份色值')

  // 全天事件排在表头正下方那一行（在时间行之前），按格子跨列铺开
  check(html.indexOf('cal-allday') < html.indexOf('cal-body'), '全天行在时间行前面 —— 就是表头下面第一行')
  check(cls('all-day-item') === 2, '三条一天一条的合成两条：跨天的连回一条')

  // 把 style 里的 left/width 百分比换算回「第几列 / 跨几列」。周三=2、周四=3
  const bars = [...html.matchAll(/class="[^"]*all-day-item[^"]*"[^>]*style="([^"]*)"/g)].map((m) => ({
    col: Math.round((parseFloat(/left:calc\(([\d.]+)%/.exec(m[1])[1]) / 100) * 7),
    span: Math.round((parseFloat(/width:calc\(([\d.]+)%/.exec(m[1])[1]) / 100) * 7),
    top: parseInt(/top:(\d+)px/.exec(m[1])[1], 10)
  }))
  const spanning = bars.find((b) => b.span === 2)
  check(spanning && spanning.col === 3, '「国庆放假」从周四那格起，横跨周四+周五两格')
  const onThu = bars.filter((b) => b.col === 3)
  check(onThu.length === 2, '周四那格上正好两条')
  check(onThu[0].top !== onThu[1].top, '撞在同一格的两条分行摆，不叠在一起')

  // 表头：mm.dd 而不是拼出来的怪串
  check(cls('day-date') === 7, '表头七天都在')
  check(html.includes('>10.05<') && html.includes('>10.11<'), '表头日期是 mm.dd（10.05 / 10.11）')
  check(!html.includes('/2026-'), '没有「10/2026-10-08」那种拼接')

  // 周次跟后端给的区间走
  check(html.includes('10月5日 - 11日'), '本周区间念得出来')
  check(html.includes('（第4周）'), '这一周是第 4 周 —— 跟表名走，不是前端按 9 月估的')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')

  // 区间外不编号。课表只覆盖到 2027-01-03（16 周），翻到次年 5 月还按
  // 「距基准几周」算就会冒出「第 35 周」—— 用户报的就是这一条。
  // 负对照的另一半：区间**内**必须照常有（上面那条「（第4周）」）
  const far = await renderPatched(
    '/src/views/Schedule.vue',
    `onMounted(() => {
  loadSchedules()
  loadSemesterInfo()
  if (userStore.isCommittee) {
    loadStudents()
  }
  clockTimer = setInterval(() => { now.value = new Date() }, 30000)
})`,
    `schedules.value = []
    currentMonday.value = new Date(2027, 4, 3)
    semesterPeriods.value = [{
      base: new Date(2026, 8, 14), first: new Date(2026, 8, 14), last: new Date(2027, 0, 3)
    }]`
  )
  check(far.html.includes('5月3日 - 9日'), '翻到次年 5 月，日期区间照常念')
  check(!far.html.includes('（第'), '课表覆盖不到的周不编号（不再冒出「第 35 周」）')
}


console.log('\n▶ 我的日程：全天事件给「起止日期」，不给时刻')
{
  // 单测那段纯日期展开（跨月、含首尾最容易写错）
  const { daysInRange } = await server.ssrLoadModule('/src/utils/schedule.js')
  check(
    daysInRange('2026-10-05', '2026-10-07').join(' ') === '2026-10-05 2026-10-06 2026-10-07',
    '跨三天：首尾都算上，中间不落'
  )
  check(daysInRange('2026-10-30', '2026-11-02').join(' ') === '2026-10-30 2026-10-31 2026-11-01 2026-11-02',
    '跨月不差一天')
  check(daysInRange('2026-10-05').join(' ') === '2026-10-05', '只有开始日期时按单天算')
  check(daysInRange('2026-10-07', '2026-10-05').length === 0, '结束早于开始 → 空（提示交给调用方）')

  // 弹窗正文在 SSR 里本来不渲染（见文件头），这里配一个会渲染正文的桩。
  // 又因为 onMounted 不跑，「打开弹窗」得在 setup 里直接调 openEdit —— 替换点
  // 选在 editForm 声明那一行之后，放到 onMounted 的位置会撞上 const 的暂时性死区
  const MARKER = 'const editForm = ref(defaultForm())'
  const EVT = (o) => ({
    repeat_type: 'none', repeat_end_date: null, notify_enabled: false, notify_minutes_before: 10,
    location: '', description: '', event_type: '', ...o
  })
  // 一根条压着三天：库里是一天一条（导入摊的、自己建跨天的都是），点这根条要拿到整条
  const run = ['2026-10-05', '2026-10-06', '2026-10-07'].map((d, i) => EVT({
    id: i + 1, title: '国庆放假', all_day: true, instance_date: d,
    start_time: `${d}T00:00:00`, end_time: `${d}T23:59:00`
  }))
  const { html, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    schedules.value = ${JSON.stringify(run)}
    currentMonday.value = new Date(2026, 9, 5)
    openEdit(schedules.value[0], schedules.value)`, { ElDialog: ElDialogStub })

  // 取表单项的标签。别拿 includes('结束日期') 去断 —— 模板里的 HTML 注释也是 SSR
  // 输出的一部分，源码注释里就有这几个字，会假通过（踩过）
  const labels = (h) => [...h.matchAll(/class="el-form-item__label"[^>]*>(?:<!--\[-->)?([^<]+)/g)].map(m => m[1])
  check(labels(html).includes('结束日期'), '全天事件能设结束日期（跨天就是日历上连着的一条）')
  check(labels(html).includes('开始日期'), '日期那一栏改叫开始日期')
  check(!labels(html).includes('时间'), '全天事件没有「时间」那一栏')
  // 开关确实开着 —— 不然上面那条「没有时间」是假通过
  check(/全天(?:<!--\]-->)<\/div>[\s\S]{0,600}?role="switch" aria-checked="true"/.test(html),
    '「全天」开关是打开的')

  // 对照组：普通日程仍然要时间、不要结束日期。没这条的话，上面那句
  // 「没有时间」也可能是因为弹窗压根没渲染出来
  const timed = await renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    schedules.value = ${JSON.stringify([EVT({
      id: 9, title: '数学分析', all_day: false, instance_date: '2026-10-08',
      start_time: '2026-10-08T08:00:00', end_time: '2026-10-08T09:00:00',
      repeat_type: 'weekly', repeat_end_date: '2026-11-02'
    })])}
    currentMonday.value = new Date(2026, 9, 5)
    openEdit(schedules.value[0])`, { ElDialog: ElDialogStub })
  check(labels(timed.html).includes('时间'), '普通日程照旧有「时间」那一栏')
  check(!labels(timed.html).includes('结束日期'), '普通日程没有结束日期')
  // 重复那一栏本来也叫「结束日期」，会和全天这栏撞名 —— 现在叫「重复到」
  check(labels(timed.html).includes('重复到'), '重复到哪天那栏叫「重复到」，不会和全天的结束日期分不清')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 我的日程：分配出去的日程能选改谁的表')
{
  const MARKER = 'const editForm = ref(defaultForm())'
  const EVT = (o) => ({
    repeat_type: 'none', repeat_end_date: null, notify_enabled: false, notify_minutes_before: 10,
    location: '', description: '', event_type: '', ...o
  })
  const labels = (h) => [...h.matchAll(/class="el-form-item__label"[^>]*>(?:<!--\[-->)?([^<]+)/g)].map(m => m[1])
  // 甲给三个人建的一条：三个人各有一行，share_count 记着「这条在几个人的表里」
  const shared = EVT({
    id: 1, title: '班会', all_day: false, instance_date: '2026-10-08',
    start_time: '2026-10-08T08:00:00', end_time: '2026-10-08T09:00:00',
    source_batch_id: 7, share_count: 3
  })
  const editWith = (evt) => `${MARKER}
    userStore.info = { role: 'committee' }
    schedules.value = ${JSON.stringify([evt])}
    currentMonday.value = new Date(2026, 9, 5)
    openEdit(schedules.value[0])`

  const { html, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    editWith(shared), { ElDialog: ElDialogStub })

  check(labels(html).includes('改谁的表'), '自己分配出去的日程，编辑时有「改谁的表」')
  check(html.includes('所有人的（3 人）'), '人数按实际分享范围算（3 人）')
  check(html.includes('仅我自己的'), '另一档是「仅我自己的」')
  // 默认是「所有人的」。只认那一档自己的 input 上有没有 checked 属性：一开始写成
  // 「出现过 is-checked 类」是假的 —— 默认换成「仅我自己的」时，第二档自己会带上
  // 这个类，断言照样绿（试过）。value="true" 也就是「所有人的」这一档
  const shareBlock = html.slice(html.indexOf('改谁的表'), html.indexOf('改谁的表') + 600)
  check(/value="true"[^>]*\schecked[\s>]/.test(shareBlock), '默认选中「所有人的」')

  // 对照组：个人日程（share_count 缺省为 1）没有这一栏 —— 没有它的话上面那几条
  // 也可能只是「弹窗渲染出来了」而已
  const alone = EVT({
    id: 2, title: '自习', all_day: false, instance_date: '2026-10-08',
    start_time: '2026-10-08T19:00:00', end_time: '2026-10-08T21:00:00'
  })
  const { html: own } = await renderPatched('/src/views/Schedule.vue', MARKER,
    editWith(alone), { ElDialog: ElDialogStub })
  // 钉一个编辑态里必定存在的表单项：没有它，下面那条「没有改谁的表」也可能只是
  // 弹窗压根没渲染出来（「修改范围」只对重复日程才出，当锚点会不稳）
  check(labels(own).includes('开启通知'), '对照组确实渲染出了编辑弹窗')
  check(!labels(own).includes('改谁的表'), '个人日程没有「改谁的表」')

  // 地点后面那个小箭头：默认收起，展开后才是地图选点。本来就有坐标的直接展开，
  // 不然编辑一条带坐标的日程时，用户根本不知道下面还藏着东西
  check(!labels(own).includes('坐标'), '没坐标时坐标区收着，不占版面')
  const geoEvt = EVT({
    id: 6, title: '图书馆', all_day: false, instance_date: '2026-10-08',
    start_time: '2026-10-08T08:00:00', end_time: '2026-10-08T09:00:00',
    lat: 39.907501, lng: 116.397232
  })
  const { html: geo } = await renderPatched('/src/views/Schedule.vue', MARKER,
    editWith(geoEvt), { ElDialog: ElDialogStub })
  check(labels(geo).includes('坐标'), '有坐标的日程展开坐标区')
  // 测试环境没有高德 Key，MapPicker 按设计降级成手填经纬度 —— 正好验到回落这一路
  check(geo.includes('placeholder="纬度"') && geo.includes('placeholder="经度"'),
    '没配高德时坐标区退化成纬度 / 经度两格')
  const geoSource = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(geoSource.includes("import MapPicker from '@/components/MapPicker.vue'") &&
    geoSource.includes('<MapPicker'),
  '配了高德就用地图选点，和签到、天气共用同一个组件')
  const geoOpenSrc = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(/@click="geoOpen = !geoOpen"/.test(geoOpenSrc), '地点那一行的箭头能展开/收起')

  // 编辑时不能留两个「谁」的控制项：影响范围是新建时的概念
  check(!labels(html).includes('影响范围'), '编辑态不再显示「影响范围」')
  const { html: creating } = await renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    userStore.info = { role: 'committee' }
    currentMonday.value = new Date(2026, 9, 5)
    openCreate()`, { ElDialog: ElDialogStub })
  check(labels(creating).includes('影响范围'), '新建时照旧有「影响范围」')
  check(!labels(creating).includes('改谁的表'), '新建时没有「改谁的表」（还没分配出去）')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 域外账号：我的信息与共享日程（只读 / 分配）')
{
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(!/path: '\/my-info'[^\n]*studentOnly/.test(layout) &&
    !/path: '\/schedule'[^\n]*studentOnly/.test(layout),
  '域外账号侧栏也有「我的信息」「我的日程」')

  // 点头像和点菜单是同一个去处：/my-info?tab=account；路由 meta 不能再拦域外
  const routerSrc = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  const myInfoAt = routerSrc.indexOf("path: '/my-info'")
  const scheduleAt = routerSrc.indexOf("path: '/schedule'")
  check(!/studentOnly/.test(routerSrc.slice(myInfoAt, myInfoAt + 220)),
    '「我的信息」不再只限学生（域外进去只有账户设置）')
  check(!/studentOnly/.test(routerSrc.slice(scheduleAt, scheduleAt + 260)),
    '「我的日程」不再只限学生')

  const { canSee } = await server.ssrLoadModule('/src/utils/roles.js')
  const external = { isLogin: true, isExternal: true, info: { role: 'student' } }
  check(canSee({ path: '/my-info' }, external) && canSee({ path: '/schedule' }, external),
    '域外账号的 canSee 也放行这两项')

  const scheduleSrc = readFileSync(`${ROOT}/src/views/Schedule.vue`, 'utf8')
  const scheduleApi = readFileSync(`${ROOT}/src/api/schedule.js`, 'utf8')
  check(scheduleApi.includes("url: '/schedules/external'") &&
    scheduleApi.includes("url: '/schedules/external/search'") &&
    scheduleApi.includes("url: '/schedules/external/semester'"),
  '域外日程走独立接口：列表 / 搜索 / 周次')
  check(scheduleSrc.includes('listExternalSchedules') &&
    scheduleSrc.includes('createExternalSchedule') &&
    /listExternalSchedules\(start, end\)/.test(scheduleSrc),
  '域外账号加载和分配走 external 接口，不再查个人课表')
  check(/v-if="\(!isExternal \|\| userStore\.isCommittee\) && !viewAs"/.test(scheduleSrc) &&
    scheduleSrc.includes('分配日程'),
  '等效学生只能看；班委/管理员多一个「分配日程」')
  check(/v-if="userStore\.isCommittee && !viewAs"[\s\S]{0,120}?importDialog\.open = true/.test(scheduleSrc),
    '班委/管理员权限的域外账号也能导入课表')
  check(scheduleSrc.includes('v-if="userStore.isCommittee && !editDialog.isEdit"') &&
    scheduleSrc.includes('<el-radio v-if="!isExternal" value="self">仅自己</el-radio>') &&
    scheduleSrc.includes('<el-radio value="selected">指定学生</el-radio>'),
  '域外账号可选全体/指定学生，但没有「仅自己」')
  check(scheduleSrc.includes("target_all: userStore.isCommittee && form.scope_mode === 'all'") &&
    /createExternalSchedule\(\{[\s\S]{0,140}?targetFields\(\)/.test(scheduleSrc),
  '域外分配把选中的目标学生一起提交，不再强制全体')
  check((scheduleSrc.match(/v-if="!isExternal && !viewAs"/g) || []).length >= 2,
    '域外账号的详情弹窗不出现编辑/删除')
  check(scheduleSrc.includes('if (isExternal.value && !userStore.isCommittee) return'),
    '等效学生点空白格子也不会弹出新建表单')
  check(scheduleSrc.includes('@click="batchDialog = true"') &&
    scheduleSrc.includes('<ScheduleBatchPanel v-if="batchDialog" />'),
  '日程页「批次」入口只列自己的；管理员要撤别人的去系统管理')
  check(scheduleSrc.includes('listStudentSchedules(viewAs.value.id, start, end)') &&
    scheduleSrc.includes('searchStudentSchedules(viewAs.value.id, kw)') &&
    scheduleSrc.includes('getStudentSemesterInfo(viewAs.value.id)'),
  '视角模式的数据走独立只读接口')
  check(/v-if="userStore\.isCommittee"[\s\S]{0,120}?openViewPicker/.test(scheduleSrc) &&
    scheduleSrc.includes('正在查看') && scheduleSrc.includes('退出视角'),
  '班委及以上有「视角」入口，查看时显示只读提示和退出')
  check(scheduleSrc.includes('if (viewAs.value) return') &&
    scheduleSrc.includes('if (isExternal.value || viewAs.value) return'),
  '视角下所有写操作入口都被挡住')
  const scheduleApiView = readFileSync(`${ROOT}src/api/schedule.js`, 'utf8')
  check(scheduleApiView.includes("url: `/schedules/view/${studentId}`") &&
    scheduleApiView.includes("url: `/schedules/view/${studentId}/search`") &&
    scheduleApiView.includes("url: `/schedules/view/${studentId}/semester`"),
  '视角接口：列表 / 搜索 / 周次')
  check(scheduleSrc.includes('@click="handleAllDayClick(day.date)"') &&
    scheduleSrc.includes('function handleAllDayClick') &&
    scheduleSrc.includes('editForm.value.all_day = true'),
  '全天格点击后打开全天日程表单')
  check(scheduleSrc.includes('if (isExternal.value && !userStore.isCommittee) return') &&
    scheduleSrc.includes('if (viewAs.value) return'),
  '全天格与普通格一样挡住域外等效学生和视角只读')
  check(scheduleSrc.includes(':student-id="viewAs?.id || null"') &&
    scheduleSrc.includes('<ScheduleReportDialog') &&
    scheduleApiView.includes("url: '/schedules/report'") &&
    scheduleApiView.includes("url: `/schedules/view/${studentId}/report`"),
  '自己视角和替学生视角都能打开报告')
  const reportSrc = readFileSync(`${ROOT}/src/components/ScheduleReportDialog.vue`, 'utf8')
  check(reportSrc.includes('仅统计系统内日程，数据仅供参考娱乐'),
    '报告注明数据仅供参考娱乐')
  check(reportSrc.includes('最早 {{ formatTime(report.earliest_time) }}') &&
    reportSrc.includes('最晚 {{ formatTime(report.latest_time) }}') &&
    reportSrc.includes('辛苦了') && !reportSrc.includes('呼吸的缝隙'),
  '最早/最晚取当天时刻并分两行对齐，评语只赞美不评判忙闲')
  check(reportSrc.includes('report.off_hours_events') &&
    reportSrc.includes('offHoursText') &&
    reportSrc.includes('8:00–11:30、13:30–17:00 之外'),
  '报告显示非工作时间日程数与时长')
  check(reportSrc.includes('report.weekend_events') &&
    reportSrc.includes('weekendText') && reportSrc.includes('周末加班日程'),
  '报告显示周六周日的日程数与时长')
  check(reportSrc.includes('grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)') &&
    reportSrc.includes('grid-column: 1 / -1'),
  '非工作时间与周末加班四项按两列对齐')
  check(reportSrc.includes('最常去的地方') && reportSrc.includes('report.collective') &&
    reportSrc.includes('集体生活') && reportSrc.includes('collective.breakdown'),
  '报告显示最常去地点，并把集体生活按工作/会议/活动展开')
}

console.log('\n▶ 我的日程：点卡片先看详情，详情里才能改')
{
  const MARKER = 'const editForm = ref(defaultForm())'
  const EVT = (o) => ({
    repeat_type: 'none', repeat_end_date: null, notify_enabled: false, notify_minutes_before: 10,
    location: '', description: '', event_type: '', ...o
  })
  const detailWith = (evt, records = null) => `${MARKER}
    userStore.info = { role: 'student' }
    currentMonday.value = new Date(2026, 9, 5)
    openDetail(${JSON.stringify(evt)}${records ? `, ${JSON.stringify(records)}` : ''})`
  // 详情是 el-descriptions、不是 el-form-item，上面那个 labels(h) 断不到，按单元格断
  const hasCell = (h, t) => h.includes(`>${t}<`)

  // 入口：点卡片开的是详情。直接开编辑的话，只想看一眼教室在哪也得先进到表单里
  const src = readFileSync(`${ROOT}/src/views/Schedule.vue`, 'utf8')
  check((src.match(/@click\.stop="openDetail\(/g) || []).length === 2,
    '全天条和定时块两处点击都开详情')
  check(!src.includes('@click.stop="openEdit('),
    '没有哪一处还直接弹编辑表单')
  // 跨天全天条是靠 records 认出来的，详情里带没了它就退化成单天
  check(/function editFromDetail\(\)[\s\S]{0,300}?openEdit\(evt, records\)/.test(src),
    '详情里点「编辑」把整条的 records 带过去')
  check(/function deleteFromDetail\(\)[\s\S]{0,400}?fillEditState\(evt, records\)[\s\S]{0,80}?handleDelete\(true\)/.test(src),
    '详情里点「删除」先借编辑那套状态，再走 handleDelete')

  const course = EVT({
    id: 1, title: '高等数学', all_day: false, instance_date: '2026-10-08',
    start_time: '2026-10-08T08:00:00', end_time: '2026-10-08T09:40:00',
    event_type: '课程', location: '教学楼D 301', description: '带教材',
    repeat_type: 'weekly', repeat_end_date: '2026-12-25',
    notify_enabled: true, notify_minutes_before: 15
  })
  const { html, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    detailWith(course), { ElDialog: ElDialogStub })

  check(html.includes('高等数学'), '详情弹窗里是日程标题')
  check(hasCell(html, '日期') && html.includes('2026-10-08'), '有日期')
  check(html.includes('08:00 ~ 09:40'), '非全天给起止时刻')
  check(html.includes('教学楼D 301'), '有地点')
  check(html.includes('课程'), '有类型')
  check(html.includes('带教材'), '有描述')
  check(html.includes('每周（到 2026-12-25）'), '重复写明重复到哪天')
  check(html.includes('提前 15 分钟'), '有提醒')
  for (const t of ['编辑', '删除', '关闭']) {
    check(html.includes(t), `详情弹窗底部有「${t}」`)
  }
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')

  // 没填的字段不占行：弹出来是张干净的卡片，不是一个排满「-」的表
  const bare = EVT({
    id: 2, title: '自习', all_day: false, instance_date: '2026-10-09',
    start_time: '2026-10-09T19:00:00', end_time: '2026-10-09T21:00:00'
  })
  const { html: plain } = await renderPatched('/src/views/Schedule.vue', MARKER,
    detailWith(bare), { ElDialog: ElDialogStub })
  check(plain.includes('自习'), '对照组确实渲染出了详情弹窗')
  for (const t of ['地点', '类型', '描述', '提醒', '重复', '分配']) {
    check(!hasCell(plain, t), `没填${t}就不占一行`)
  }

  // 跨天的全天条：一条日程在日历上是一根连着几天的条，详情里要有起止
  const day = (d) => EVT({
    id: 3, title: '运动会', all_day: true, instance_date: d,
    start_time: `${d}T00:00:00`, end_time: `${d}T23:59:00`
  })
  const { html: span } = await renderPatched('/src/views/Schedule.vue', MARKER,
    detailWith(day('2026-10-08'), [day('2026-10-08'), day('2026-10-09'), day('2026-10-10')]),
    { ElDialog: ElDialogStub })
  check(span.includes('2026-10-08 至 2026-10-10'), '跨天的全天条给「起 至 止」')
  check(!hasCell(span, '时间'), '全天的不给时刻')
  check(!span.includes('00:00 ~ 23:59'), '全天的不显示库里那对 00:00 / 23:59')

  // 分配出去的那条：详情里先说清删它会不会动别人的表
  const { html: shared } = await renderPatched('/src/views/Schedule.vue', MARKER,
    detailWith(EVT({ ...course, share_count: 3 })), { ElDialog: ElDialogStub })
  check(shared.includes('已分配给 3 人（含你）'), '自己分配出去的在详情里点明人数')

  // 负对照：没点卡片时详情弹窗压根不渲染 —— 没有它，上面那些断言也可能只是
  // 「页面里本来就有这几个字」
  const { html: none } = await renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    userStore.info = { role: 'student' }
    currentMonday.value = new Date(2026, 9, 5)`, { ElDialog: ElDialogStub })
  check(!hasCell(none, '日期'), '没点卡片时没有详情弹窗')
}

console.log('\n▶ 运行维护：日程批次面板')
{
  // 表桩对每行跑 default 插槽，所以这里能真断到行里的内容（见文件头）
  const BATCHES = `batches.value = [
    { id: 1, name: '秋季课表', target_count: 36, min_schedule_count: 42, schedule_count: 42, total_count: 1512, created_at: '2026-10-07T10:00:00' },
    { id: 2, name: '运动会安排', target_count: 3, min_schedule_count: 1, schedule_count: 2, total_count: 5, created_at: '2026-10-08T09:30:00' }
  ]`
  const { html, warns } = await renderPatched(
    '/src/components/ScheduleBatchPanel.vue', 'onMounted(load)', BATCHES)

  check(html.includes('秋季课表') && html.includes('运动会安排'), '两条批次名都渲出来了')
  check(html.includes('>36<') && html.includes('>42<'), '目标人数 / 每人日程数各自成列')
  check(html.includes('>1512<') && html.includes('>5<'), '合计展示后端实时条数')
  check(html.includes('1–2'), '学生现存条目数不同时显示范围')
  const panelSrc = readFileSync(`${ROOT}src/components/ScheduleBatchPanel.vue`, 'utf-8')
  check(panelSrc.includes('label="每人现存条目"') && panelSrc.includes('prop="total_count"'),
    '批次使用实时人数和条目数')
  check(!panelSrc.includes('没有学籍档案'), '不再按域外账号整块隐藏批次管理')
  check(panelSrc.includes('onMounted(load)') && !panelSrc.includes('!userStore.isExternal'),
    '域外账号也拉批次列表（后端已按 operator_user_id 支持）')
  check(panelSrc.includes('adminMode') &&
    panelSrc.includes('listBatches(props.adminMode, page.value, pageSize.value)') &&
    panelSrc.includes('prop="operator_name"'),
  '管理员视图拉全站批次，并显示创建人')
  check(panelSrc.includes('<el-pagination') && panelSrc.includes('handlePageChange') &&
    panelSrc.includes('共 {{ total }} 个批次'),
  '批次列表带分页器与总数，不会静默截断到前 N 条')
  const adminSrc = readFileSync(`${ROOT}src/views/AdminOps.vue`, 'utf-8')
  check(adminSrc.includes('<ScheduleBatchPanel admin-mode />'),
    '运行维护页的批次面板以管理员模式挂载')
  const scheduleApiSrc = readFileSync(`${ROOT}src/api/schedule.js`, 'utf-8')
  check(/export function listBatches\(all = false, page = 1, pageSize = 20\)/.test(scheduleApiSrc) &&
    scheduleApiSrc.includes('page_size: pageSize') &&
    /\.\.\.\(all \? \{ all: true \} : \{\}\)/.test(scheduleApiSrc),
  '批次列表接口带分页参数；管理员再额外带 all=true')
  check(html.split(/撤销(?:<!--\]-->)?<\/span>/).length - 1 === 2, '两行各有一个「撤销」按钮')
  check(html.includes('撤销一个批次'), '说明写清了撤销的后果')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')
}

console.log('\n▶ 裸挂在 @事件 上的处理器：名字要真有，带默认参数的还得加括号')
{
  // 裸挂（@click="openCreate"）时 Vue 会把 MouseEvent 当第一个实参传进去。openCreate(date = null)
  // 就是这么把事件对象写进 editForm.date / end_date 的：点「新建日程」→ 选个开始日期（结束日期
  // 没动，还是那个事件对象）→ 保存全天事件，daysInRange 里 (endStr || startStr).split 直接炸。
  // 单看 `@click="xxx"` 分不出对错（@row-click / @change 本来就该收到各自的载荷），所以判据是
  // 「这个名字在本文件里的声明，第一个参数带默认值」—— 带默认值就等于「可以不给」。
  //
  // 同一个正则还顺带管另一件事：**裸挂的名字在本文件里得真有**。
  // StudentList.vue 的 @done="fetchList" 就是这么坏掉很久没人发现的 —— 组件里根本没这个名字
  // （真名 fetchData），页面不报错、控制台也只留一句提示，结果导入学生/照片后列表一直是旧的。
  const files = []
  const walk = (dir) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (e.isDirectory()) walk(`${dir}/${e.name}`)
      else if (e.name.endsWith('.vue')) files.push(`${dir}/${e.name}`)
    }
  }
  walk(`${ROOT}src`)

  const bad = []
  const undeclared = []
  for (const f of files) {
    const src = readFileSync(f, 'utf-8')
    for (const m of src.matchAll(/@[a-z:.-]+="([A-Za-z_$][\w$]*)"/g)) {
      const name = m[1]
      // 同名函数在本文件里声明过、且第一个参数有默认值 → 裸挂必然把事件对象喂进去
      if (new RegExp(`function\\s+${name}\\(\\s*\\w+\\s*=`).test(src)) {
        bad.push(`${f.slice(ROOT.length)} @…="${name}"`)
      }
      // 声明可能是 function / const / let / var / import，也可能是解构赋值
      const declared = new RegExp(
        `(?:function\\s+${name}\\b)|(?:\\b(?:const|let|var)\\s+${name}\\b)|(?:import\\s[^;]*\\b${name}\\b)|(?:\\{[^}]*\\b${name}\\b[^}]*\\}\\s*=)`
      ).test(src)
      if (!declared) undeclared.push(`${f.slice(ROOT.length)} @…="${name}"`)
    }
  }
  check(bad.length === 0, `没有裸挂的处理器${bad.length ? `（${bad.join('；')}）` : ''}`)
  check(undeclared.length === 0, `裸挂的名字都能在本文件里找到声明${undeclared.length ? `（找不到：${undeclared.join('；')}）` : ''}`)

  const src = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(src.includes('@click="openCreate()"'), '「新建日程」写的是 openCreate()，不是裸挂')

  // 导入和批量签字都会改数据，做完都得叫调用方刷新列表
  const listSrc = readFileSync(`${ROOT}src/views/StudentList.vue`, 'utf-8')
  check(['StudentImportDialog', 'PhotoImportDialog', 'BatchSignDialog'].every((name) =>
    new RegExp(`<${name}[^>]*@done="fetchData"`).test(listSrc)),
  '学生导入、照片导入、批量签字三个弹窗，做完都去刷新列表')
}

console.log('\n▶ 我的日程：全天条的范围选择与几处「点了没反应」')
{
  const MARKER = 'const editForm = ref(defaultForm())'
  const EVT = (o) => ({
    repeat_type: 'none', repeat_end_date: null, notify_enabled: false, notify_minutes_before: 10,
    location: '', description: '', event_type: '', share_count: 1, ...o
  })
  const labels = (h) => [...h.matchAll(/class="el-form-item__label"[^>]*>(?:<!--\[-->)?([^<]+)/g)].map(m => m[1])
  const editWith = (evts, records) => `${MARKER}
    userStore.info = { role: 'committee' }
    schedules.value = ${JSON.stringify(evts)}
    currentMonday.value = new Date(2026, 9, 5)
    openEdit(schedules.value[0]${records ? ', schedules.value' : ''})`

  // 单条的全天重复日程（比如「每周三值日」）：改范围必须能选，且只有它能选
  const single = EVT({
    id: 1, title: '值日', all_day: true, instance_date: '2026-10-07',
    start_time: '2026-10-07T00:00:00', end_time: '2026-10-07T23:59:00',
    repeat_type: 'weekly', repeat_end_date: '2026-12-31'
  })
  const { html, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    editWith([single]), { ElDialog: ElDialogStub })
  check(labels(html).includes('修改范围'), '全天 + 重复：能选「修改范围」（单条时）')

  // 跨天的全天条（一天一条，日历上是一根）：整条一起改，那就别摆出「仅本次」骗人
  const run = ['2026-10-05', '2026-10-06', '2026-10-07'].map((d, i) => EVT({
    id: i + 10, title: '国庆放假', all_day: true, instance_date: d,
    start_time: `${d}T00:00:00`, end_time: `${d}T23:59:00`,
    repeat_type: 'weekly', repeat_end_date: '2026-12-31'
  }))
  const { html: bar } = await renderPatched('/src/views/Schedule.vue', MARKER,
    editWith(run, true), { ElDialog: ElDialogStub })
  check(labels(bar).includes('开启通知'), '对照组：跨天的那根条确实渲染出了编辑弹窗')
  check(labels(bar).includes('结束日期'), '跨天的条能改起止日期')
  check(!labels(bar).includes('修改范围'), '跨天的整条不显示「修改范围」（保存/删除都是整条走，摆出来就是骗人）')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')

  // 左上角那格显示当前时间（hh:mm）：表头本来空着，正好放
  const clock = html.match(/class="now-clock"[^>]*>([^<]*)</)
  check(clock && /^\d{2}:\d{2}$/.test(clock[1]), `表头角上是 hh:mm 的当前时间（实际：${clock && clock[1]}）`)
  check(html.includes('当前时间'), '时钟上方写着「当前时间」')

  // 表头两处可点：周几把自己那列居中，左上角「当前时间」跳到当前时间所在行
  check((html.match(/title="点击把这一天移到中间"/g) || []).length === 7,
    '七个周几表头都能点')
  check(/title="点击跳到当前时间"/.test(html), '左上角「当前时间」那格也能点')

  const src = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(/@click="centerDay\(day\.date, true\)"/.test(src), '点周几把那一列移到中间')
  check(/function centerDay\(date, smooth = false\)[\s\S]{0,500}?box\.scrollTo\(\{ left, behavior: 'smooth' \}\)/.test(src),
    '表头点击用平滑滚动（首次进页面仍瞬间定位，不在眼前自己滑一下）')
  check(/@click="scrollToNow\(\)"/.test(src), '点「当前时间」跳到当前时间附近')
  check(/function scrollToSlot\(label, smooth = true\)[\s\S]{0,500}?data-slot="\$\{label\}"/.test(src)
    && /box\.scrollTo\(\{ top: Math\.max\(0, top\), behavior: smooth \? 'smooth' : 'auto' \}\)/.test(src),
  '按时间格标签找到那一行，滚到日历容器中间')
  check(/function nowSlotLabel\(\) \{[\s\S]{0,300}?Math\.min\(Math\.max\(floored, 0\), 24 \* 60 - SLOT_MINUTES\)/.test(src),
    '当前时间夹在 00:00–23:45 之间，不越界')
  check(/openRangeForNow/.test(src) && /scrollToSlot\(nowSlotLabel\(\), false\)/.test(src),
    '首次进入 / 点今天 / 点当前时间时，折叠的清晨深夜会先展开再滚过去')
  // 时钟靠定时器走，离开页面必须停掉，否则每进一次日程页就多一个永不回收的定时器
  check(/onUnmounted\(\(\) => \{[\s\S]{0,200}?clearInterval\(clockTimer\)/.test(src), '离开页面时停掉时钟定时器')
  // 窄窗口（半屏、手机）下工具栏一行放不下，「新建日程」会被挤出可见区域点不到
  const toolbar = src.slice(src.indexOf('.toolbar {'), src.indexOf('.week-nav {'))
  check(/flex-wrap:\s*wrap/.test(toolbar), '顶部工具栏允许换行，窄屏按钮不会被挤出去')
  // 搜索/导入/订阅/新建日程必须同一行：Element 给相邻按钮的 margin-left
  // 加上默认内边距，375px 上正好把「新建日程」顶到下一行
  check(/\.actions \{\s*flex-wrap: nowrap;[\s\S]{0,120}?width: 100%;[\s\S]{0,120}?gap: 6px;/.test(src),
    '手机上操作按钮强制同一行')
  check(/\.actions :deep\(\.el-button \+ \.el-button\) \{\s*margin-left: 0;/.test(src),
    '去掉相邻按钮自带的 margin-left（否则还是会换行）')

  // 全天条保存时把「修改范围」照用户选的传（写死 'all' 时，选「仅本次」会改掉整个序列）
  check(/scope:\s*form\.scope/.test(src), 'saveAllDay 用的是用户选的 scope')
  // 清空「结束日期」会缩小范围 → 先确认再删，不能悄悄把其余几天抹掉
  check(src.includes("'确认缩小范围'"), '缩小日期范围会先确认，再删多余的天数')
  // 关掉「全天」时整条一起转，别只转点中的那一天
  check(/isMultiDayBar\.value\)\s*\{/.test(src), '跨天的条关掉「全天」时整条一起转')

  // 请求失败不能是「点了没反应」：request.js 的拦截器只打 console
  for (const fn of ['runImportPreview', 'handleImportConfirm']) {
    const body = src.slice(src.indexOf(`function ${fn}`) || src.indexOf(`async function ${fn}`))
    check(/catch \(e\)/.test(body.slice(0, 1600)), `${fn} 接住了失败并给了提示`)
  }
  // 关掉导入弹窗要把 el-upload 一起销毁：它的文件列表留着，配上 :limit="1"
  // 会把下次选的文件直接吞掉，「下一步」永远是灰的
  check(/destroy-on-close/.test(src) && /@closed="resetImport"/.test(src),
    '导入弹窗关掉即复位（否则再选的文件会被 :limit="1" 吞掉）')
  check(/importTouched/.test(src), '反选到一条不剩时不当成「全选」')
}

console.log('\n▶ 我的日程：窄屏不把 7 天挤扁，今天默认居中')
{
  // 把某一列摆到正中间的换算（两端要夹住：滑到最右的周日不能滚出内容外）
  const { centerScrollLeft } = await server.ssrLoadModule('/src/utils/schedule.js')
  check(centerScrollLeft(410, 140, 1100, 0) === 0, '桌面上放得下 → 不滚')
  check(centerScrollLeft(324, 132, 375, 609) === 202.5, '手机上把周三那列摆到正中间')
  check(centerScrollLeft(60, 132, 375, 609) === 0, '周一本来就靠左，不往回滚')
  check(centerScrollLeft(852, 132, 375, 609) === 609, '周日靠右 → 夹到最右，不滚出内容外')

  // 「今天」钉在当周显示的那一周的周三：不然这条断言会随真实日期一起过期
  const TODAY = `const today = new Date()
  today.setHours(0, 0, 0, 0)`
  const { html } = await renderPatched('/src/views/Schedule.vue', TODAY,
    `${TODAY}
  today.setTime(new Date(
    currentMonday.value.getFullYear(), currentMonday.value.getMonth(),
    currentMonday.value.getDate() + 2
  ).getTime())`)

  // 居中就是靠这个类找列的（.cal-header .cal-day-col.today），表头里必须正好一个。
  // 按类名分词找、别按顺序：:class 渲染在静态 class 前面（「today cal-day-col」）
  const head = html.slice(html.indexOf('cal-header'), html.indexOf('cal-allday'))
  const cols = [...head.matchAll(/class="([^"]*)"/g)]
    .map((m) => m[1].split(/\s+/))
    .filter((list) => list.includes('cal-day-col'))
    .map((list) => list.includes('today'))
  check(cols.length === 7, '表头还是 7 列')
  check(cols.filter(Boolean).length === 1 && cols[2] === true,
    '正好一列带 today，就是当天那一列（滚动居中的钩子）')

  const src = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(/\.calendar-wrapper\s*\{[^}]*overflow:\s*auto/.test(src), '表格能横向滚（不再 overflow: hidden 裁掉），全天也能竖向滚')
  check(/\.calendar-grid\s*\{[^}]*min-width:\s*calc\(60px \+ 7 \* 132px\)/.test(src),
    '列宽有底线：时间列 + 7 × 132px —— 窄屏照电脑上的宽来，不挤窄')
  check(/\.cal-time-col\s*\{[^}]*position:\s*sticky[^}]*left:\s*0/.test(src),
    '时间刻度钉在左边（滑到今天那列还看得见几点）')
  check(/ref="calendarWrapper"/.test(src) && /const calendarWrapper = ref\(null\)/.test(src),
    '模板上的滚动容器 = 居中逻辑用的那个 ref')
  check((src.match(/nextTick\(\(\) => \{\s*centerToday\(\)/g) || []).length === 2,
    '居中 + 滚到当前时间接在「首次加载完」和「点今天」两处')
}

console.log('\n▶ 我的日程：「前往」跳到某一天')
{
  // 弹窗正文在 el-dialog 里，SSR 默认不渲染 —— 盖个会渲染正文的桩。
  // 标记取整个两行声明块：只换第一行的话，后面那句 const goDate 会留下来撞名字
  const MARKER = `const goDialog = ref({ open: false })
const goDate = ref('')`
  const openWith = (date, call = '') => `const goDialog = ref({ open: true })
const goDate = ref('${date}')${call}`

  // 跳完停在目标那一周：换周是靠 currentMonday，周标签跟着 weekDays 一起重算。
  // 两个不同的日子各跳一次 —— 只跳一次的话，万一那天正好落在本周，断言会假通过
  const { html: nov, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    openWith('2026-11-05', '\ngoToDate()'), { ElDialog: ElDialogStub })
  check(nov.includes('11月2日 - 8日'), '选 11-05（周四）→ 停在它那一周（11/02–11/08）')
  check(nov.includes('11.05'), '目标那一天就在表里（列跟着一起翻过去了）')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '没有未解析的组件/指令')

  const { html: dec } = await renderPatched('/src/views/Schedule.vue', MARKER,
    openWith('2026-12-25', '\ngoToDate()'), { ElDialog: ElDialogStub })
  check(dec.includes('12月21日 - 27日'), '换成 12-25 就停到 12/21–12/27 那一周（真在按日期跳）')
  check(!dec.includes('11月2日 - 8日'), '不留下上一次跳的那一周')

  // 负对照：没点「前往」时不会停在目标那一周。
  // 固定默认日期到 11-05（11/02–11/08），避免今天恰好落在 12/25 所在的目标周时误报。
  const { html: plain } = await renderPatched('/src/views/Schedule.vue',
    `const currentMonday = ref(getMonday(new Date()))`,
    `const currentMonday = ref(getMonday(new Date('2026-11-05')))`,
    { ElDialog: ElDialogStub })
  const weekLabel = (html) => (html.match(/(\d+月\d+日 - \d+日)/) || [])[1] || ''
  check(weekLabel(plain) !== weekLabel(dec), '负对照：不点就不换周')

  // 弹窗正文：默认填眼前的周一，正文里说清跳的是「那一天所在的那一周」
  const { html: dialog } = await renderPatched('/src/views/Schedule.vue', MARKER,
    openWith('2026-11-05'), { ElDialog: ElDialogStub })
  // el-dialog 的标题走 props（桩只渲染正文和 footer），所以标题只能断源码
  check(dialog.includes('跳到所在周'), '正文说清跳的是那一天所在的那一周')
  check(dialog.includes('el-date-editor'), '是个日期选择器')
  check(!plain.includes('跳到这一天所在的那一周'), '负对照：弹窗没打开时不出现')

  // 工具栏那个按钮（弹窗关着也看得见）
  check(/<button\b[^>]*>(?:(?!<\/button>)[\s\S])*?前往/.test(plain), '工具栏上有「前往」按钮')

  const src = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(/title="前往某一天"/.test(src), '弹窗标题是「前往某一天」')
  check(/currentMonday\.value = getMonday\(d\)/.test(src), '换成所选日期那一周的周一')
  check(/nextTick\(\(\) => centerDay\(goDate\.value\)\)/.test(src),
    '跳完把目标那一列滚到中间')
  check(/weekDays\.value\.findIndex\(d => d\.date === date\)/.test(src),
    '居中按日期找列（不是只认「今天」那一列）')
  check(/function centerToday\(\) \{\s*centerDay\(formatDate\(new Date\(\)\)\)/.test(src),
    '「今天」居中走的还是同一条路，两处不会各算一套')
}

console.log('\n▶ 我的日程：导入的周次锚点')
{
  // 导入弹窗的正文在 el-dialog 里，得盖个会渲染正文的桩；预览表和「下一步」
  // 也一样（footer 由桩一起渲染出来）。
  // 灌的是「文件里最小是第 8 周、锚点已定在 11/02」这一档 —— 日期列要能核对锚点
  const MARKER = 'const importForm = ref({'
  const openWith = (extra = '') => `importDialog.value = { open: true }
  importStep.value = 1
  importPreview.value = {
    items: [{
      title: '高等数学', weekday: 1, start_date: '2026-11-02',
      start_time: '08:00', end_time: '09:50',
      all_day: false, repeat_type: 'none', location: '教学楼C101',
    }],
    week_count: 3, week_first: 8, week_last: 10, anchor_monday: '2026-11-02',
    schedule_count: 1, all_day_count: 0, warnings: [],
  }
  ${extra}
${MARKER}`

  const { html, warns } = await renderPatched('/src/views/Schedule.vue', MARKER,
    openWith(), { ElDialog: ElDialogStub })

  check(html.includes('周次锚点'), '确认这一步摆着「周次锚点」')
  check(html.includes('最小是') && html.includes('第 8 周'),
    '提示里带上文件里最小的周次（第 8 周），用户才知道该指认哪一周')
  check(html.includes('由它推算'), '说明了所有日期都由锚点推算')
  check(html.includes('2026-11-02 周一'),
    '日程表按日期列核对：锚点选错时日期一眼就能看出来（原来只显示「周一」）')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '没有未解析的组件/指令')
  check(html.includes('el-date-editor'), '锚点是个日期选择器')

  // 负对照：弹窗没打开时上面这些一个字都不该有，否则「压根没渲染」也能假通过
  const { html: closed } = await render('/src/views/Schedule.vue', { ElDialog: ElDialogStub })
  check(!closed.includes('周次锚点') && !closed.includes('2026-11-02 周一'),
    '负对照：弹窗没打开时不出现')

  // 锚点没定下来就不让往下走：日期全靠它算，空着进了「选择目标」等于导出一堆错日期
  const src = readFileSync(`${ROOT}src/views/Schedule.vue`, 'utf-8')
  check(src.includes('importStep === 1 && !importAnchor'),
    '锚点为空时「下一步」是灰的')
  check(/@change="runImportPreview"/.test(src),
    '改锚点拿同一份文件重新解析（日期全部重算）')
  check(/:disabled-date="notMonday"/.test(src),
    '只让选周一 —— 锚点按定义就是某一周的周一')
  // 解析失败（后端 400）时不能往下走：会跳进一个「第 0 周、0 条」的空预览，
  // 勾不了任何东西也回不去，用户只会以为文件读进去了
  check(/if \(await runImportPreview\(\)\) importStep\.value = 1/.test(src),
    '「下一步」看解析结果决定要不要进第 2 步')
  check(/errText\(e, '解析文件失败'\)\)\s*return false/.test(src),
    '解析失败返回 false（catch 里吞掉就永远不知道失败了）')
  check(/if \(anchorMonday\) formData\.append\('anchor_monday', anchorMonday\)/.test(
    readFileSync(`${ROOT}src/api/schedule.js`, 'utf-8')),
    '锚点以表单字段发给后端')
}

console.log('\n▶ 通知公告：RSS 订阅（需要登录）')
{
  const NOTICES = '/src/views/Notices.vue'

  // 判「订阅按钮在不在」不能直接找 'RSS 订阅' 这几个字：模板里的
  // `<!-- RSS 订阅弹窗 -->` 也是 SSR 输出的一部分，裸 includes 会被它命中，
  // 不管按钮渲没渲都是真。所以要求这几个字确实落在某个 <button> 里
  const hasSubscribeButton = (html) =>
    /<button\b[^>]*>(?:(?!<\/button>)[\s\S])*?RSS 订阅/.test(html)

  // 订阅按钮的可见性。pinia 的 info 是 state，直接赋值就能让 isLogin / isExternal
  // 这两个 getter 跟着变，不用真去登录
  const AS_MEMBER = `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: 'admin', is_external: false }`
  const { html: asMember } = await renderPatched(
    NOTICES, 'const userStore = useUserStore()', AS_MEMBER)
  check(hasSubscribeButton(asMember), '登录后能看到订阅按钮')

  const AS_EXTERNAL = `const userStore = useUserStore()
  userStore.info = { student_no: 'x', name: '示例老师', role: 'guest', is_external: true }`
  const { html: asExternal } = await renderPatched(
    NOTICES, 'const userStore = useUserStore()', AS_EXTERNAL)
  check(!hasSubscribeButton(asExternal),
    '域外账号看不到（后端给这个身份签订阅令牌是 403）')

  // 弹窗正文：把三个状态量的声明整段换掉，让弹窗「已经打开、链接已取到」
  const { html } = await renderPatched(
    NOTICES,
    `const subscribeDialog = ref({ open: false })
const subscribeLoading = ref(false)
const subscribeUrl = ref('')`,
    `const subscribeDialog = ref({ open: true })
const subscribeLoading = ref(false)
const subscribeUrl = ref('http://oa.example.com/api/notices/rss/cafebabe.xml')`,
    { ElDialog: ElDialogStub })

  check(html.includes('你的私有订阅链接'), '弹窗里有订阅链接这一块')
  check(html.includes('cafebabe.xml'), '链接原样显示在输入框里')
  check(html.includes('请勿分享给他人'), '写明链接里是私人令牌')
  check(html.includes('Feedly'), '说明是给 RSS 阅读器用的')
  check(html.includes('共用同一令牌'), '写明了和「我的日程」共用令牌')
  check(!html.includes('重置订阅令牌'),
    '没有重置按钮 —— 重置的是日程那条共用令牌，只在日程页做')

  // 负对照：弹窗没打开时上面那些文案一个都不该出现。
  // 少了这一步，「弹窗压根没渲染」也能让上面的断言全部假通过
  const { html: closed } = await render(NOTICES, { ElDialog: ElDialogStub })
  check(!closed.includes('你的私有订阅链接') && !closed.includes('Feedly'),
    '负对照：弹窗没打开时这些文案不出现')

  // ---------- ?id=123 定位 ----------
  const { noticeIdFromQuery } = await server.ssrLoadModule('/src/utils/notice.js')
  check(noticeIdFromQuery({ id: '123' }) === 123,
    'query 里是字符串，转成数字（不转的话 :name 是数字，面板不展开）')
  check(noticeIdFromQuery({ id: ['7', '8'] }) === 7, '?id=1&id=2 成了数组时取第一个')
  for (const bad of [undefined, {}, { id: '' }, { id: 'abc' }, { id: '0' },
                     { id: '-1' }, { id: '1.5' }, { id: '  ' }]) {
    check(noticeIdFromQuery(bad) === null, `取不到 id 时给 null：${JSON.stringify(bad)}`)
  }
  check(noticeIdFromQuery({ id: ' 12 ' }) === 12, '两头带空格也认')

  // 更新标志只在底部出现一次，用完整时间；标题行不再重复一个标签
  const src = readFileSync(`${ROOT}src/views/Notices.vue`, 'utf-8')
  check(!src.includes('<el-tag v-if="item.updated_at"') &&
    src.includes('v-if="item.updated_at || userStore.isCommittee"') &&
    src.includes('本条已于 {{ formatDateTime(item.updated_at) }} 更新'),
  '更新标志只在底部显示一次，用完整时间格式')
  check(src.includes('<template v-if="userStore.isCommittee">'),
    '底部更新提示对普通同学也可见，管理按钮仍然只给班委')
  const shareNotice = readFileSync(`${ROOT}src/views/share/ShareNotice.vue`, 'utf-8')
  check(shareNotice.includes('formatDateTime(notice.updated_at)'),
    '分享出去的公告页用完整时间')

  // Markdown 元素样式统一在全局：表格要有边框、整体居中，分享页也吃同一套
  const mainCss = readFileSync(`${ROOT}src/styles/main.css`, 'utf-8')
  check(mainCss.includes('border-collapse: collapse') &&
    mainCss.includes('margin: 12px auto') &&
    mainCss.includes('border: 1px solid var(--el-border-color)'),
  'Markdown 表格有边框线，并且整体居中')
  check(!src.includes('.markdown-body :deep(h1)') &&
    !readFileSync(`${ROOT}src/views/StudentList.vue`, 'utf-8').includes('.markdown-body h1'),
  '各页面不再各写一份 Markdown 元素样式')
  check(src.includes('v-if="userStore.isLogin && !userStore.isExternal"'),
    '模板上的可见性条件就是这一条')
  check(src.includes('copyText(subscribeUrl.value)'),
    '复制走公共的 copyText（带 execCommand 降级）')
  check(!/navigator\.clipboard/.test(src),
    '这一页不出现裸的 navigator.clipboard（内网 http 下它拿不到）')
  check(/:id="'notice-item-' \+ item\.id"/.test(src),
    '每个面板挂上定位用的 id')

  // 定位必须绕开 fetchList 结尾那句「展开第一条」，否则每次搜索/发布都会跳回第一条
  const fetchBody = src.slice(
    src.indexOf('async function fetchList'),
    src.indexOf('/** 按 ?id= 定位'))
  check(fetchBody.indexOf('if (target)') < fetchBody.indexOf('activeNames.value = list.value.length'),
    '有目标时提前 return，不被下面那句「展开第一条」覆盖')
  check(fetchBody.indexOf('markRead([target])') < fetchBody.indexOf('markRead(list.value.slice(0, 1))'),
    '从链接进来只标目标那条已读，不顺手把最新那条也标了')
  check(src.includes('onMounted(focusFromQuery)'), '首屏走 focusFromQuery（没有 ?id= 就是普通加载）')
  check(src.includes('watch(() => route.query.id, focusFromQuery)'),
    '同标签内换到另一条时跟着切（组件不会重建）')
}

console.log('\n▶ 学生信息页：低频操作收进「更多」，年龄排序的方向没反')
{
  const src = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')

  // 「更多」原来挂着 v-if="isAdmin"：近期生日（所有人都能看）和导出（班委及以上）
  // 塞进去就不能再整块只给管理员。改成整块都显示、可见性逐项跟着原来那个按钮走
  check(!/el-dropdown v-if="userStore\.isAdmin" @command="handleMore"/.test(src),
    '「更多」不再整块只给管理员看（否则班委点不到导出、学生点不到近期生日）')
  const more = src.slice(src.indexOf('<el-dropdown @command="handleMore">'))
  const menu = more.slice(0, more.indexOf('</el-dropdown>'))
  check(menu.includes('command="birthday"'), '「近期生日」收进了「更多」')
  check(menu.includes('command="export"'), '「导出」收进了「更多」')
  check(/<el-dropdown-item v-if="userStore\.isCommittee" command="export">/.test(menu),
    '导出那一项跟着班委及以上走（和原来那个按钮的权限一致）')
  check((menu.match(/<el-dropdown-item v-if="userStore\.isAdmin" command="(import|photo-import|create)">/g) || []).length === 3,
    '管理员那三项仍只给管理员')

  // 批量签字：同样是管理员工具，把表格的勾选状态一并传过去（勾了人默认覆盖）
  check(/<el-dropdown-item v-if="userStore\.isAdmin" command="batch-sign">/.test(menu) &&
    menu.includes('批量签字'), '「批量签字」收进「更多」，只给管理员')
  check(src.includes('<BatchSignDialog ref="batchSignRef" @done="fetchData" />'),
    '批量签字弹窗挂在页面上，签完刷新列表')
  check(/command === 'batch-sign'\) batchSignRef\.value\?\.open\(selectedStudents\.value\)/.test(src),
    '打开时把当前勾选的人交给弹窗')

  // 近期生日改成了弹窗：下拉项里再套一层 popover 的话，点一下两层浮层一起关，
  // 天数根本填不进去
  check(!src.includes('<el-popover'), '近期生日不再是个挂在工具栏上的 popover')
  // 弹窗现在带 append-to-body（挂到 body 上，不受页面容器裁切），
  // 所以不能钉死 `<el-dialog v-model=` 的相邻顺序，用 [^>]* 吃掉中间属性
  check(/<el-dialog[^>]*v-model="birthdayDialogVisible"/.test(src) &&
    src.includes('const birthdayDialogVisible = ref(false)'), '它改成一个弹窗')
  check(/command === 'birthday'\) birthdayDialogVisible\.value = true/.test(src),
    '「更多」里那一项打开这个弹窗')
  check(/function applyBirthday\(\) \{[\s\S]{0,120}birthdayDialogVisible\.value = false/.test(src) &&
    /function clearBirthday\(\) \{[\s\S]{0,120}birthdayDialogVisible\.value = false/.test(src),
    '点「筛选」和「清除筛选」都把弹窗关掉（不然筛完还杵在那儿）')

  // 排的是 birth_date 这个生日列，方向和年龄相反：生日升序（早的在前）才是年龄大的在前。
  // 这两行原先正好标反了
  const age = src.match(/<el-dropdown-item command="birth_date_(?:asc|desc)">按年龄[^<]*<\/el-dropdown-item>/g) || []
  check(age.length === 2 && age[0].includes('birth_date_asc') && age[0].includes('从大到小') &&
    age[1].includes('birth_date_desc') && age[1].includes('从小到大'),
    '「按年龄从大到小」挂在 birth_date_asc 上（生日早 = 年龄大）')

  // 筛选区的控件宽度都是写死的（关键词 240px、下拉 100~130px），窄屏上放不下两个，
  // 一行一个把半屏占满 —— 媒体查询里得把宽度交回容器
  check(/@media \(max-width: 768px\)[\s\S]{0,1200}\.page-card :deep\(\.el-form--inline \.el-form-item\)/.test(src) &&
    src.includes('width: 100% !important'), '窄屏下筛选区两列自适应，控件不再写死宽度')

  // 前两列只留够放内容的宽度：窄屏横向滚动时先露出来的就是这几列，省下几十像素
  // 正好把「姓名」带进可视区（断上限而不钉死数值，以后微调宽度不该红）
  const selW = Number((src.match(/type="selection"[\s\S]{0,160}?width="(\d+)"/) || [])[1])
  // 属性之间允许换行：序号列带上 class-name 之后是多行写法
  const idxW = Number((src.match(/type="index"[\s\S]{0,160}?width="(\d+)"/) || [])[1])
  check(selW > 0 && selW <= 40 && idxW > 0 && idxW <= 45,
    `复选框列（${selW}）和序号列（${idxW}）都收窄了`)
}

console.log('\n▶ 学生信息页：抽签入口还在工具栏上（点名已挪去考勤页）')
{
  const src = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')

  // 1.11.4 收低频操作进「更多」时，顺手把按钮删了却没放进下拉：弹窗组件还挂在
  // 模板里、ref 也还声明着，**只是没有任何地方调 open()**，于是从界面上整个消失。
  // 抽签是天天要按的，得留在工具栏上。光断言「文案在不在」抓不住这个 ——
  // 组件名和 ref 声明里也有这个词，所以断言直接钉在调用点上
  check(/<el-button v-if="userStore\.isCommittee" @click="drawRef\?\.open\(\)">/.test(src),
    '「抽签」按钮在，权限与原来一致（班委及以上）')
  check(/<DrawDialog ref="drawRef"/.test(src), '抽签弹窗组件仍挂在模板里')

  // 点名挪到考勤页：这边连按钮、弹窗和 ref 都不该留，免得点出来的记录
  // 落在学生信息页却看不到结果
  check(!src.includes('rollCallRef') && !src.includes('RollCallDialog'),
    '学生信息页不再有点名的按钮、弹窗和 ref')

  const more = src.slice(src.indexOf('<el-dropdown @command="handleMore">'))
  const moreMenu = more.slice(0, more.indexOf('</el-dropdown>'))
  check(!/点名|抽签/.test(moreMenu), '抽签没被塞进「更多」下拉（它不是低频操作）')
}

console.log('\n▶ 学生信息页：列表缩略图进视口才下载（别把点名/抽签挤在后面）')
{
  const src = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')
  const thumb = src.slice(src.indexOf('class="thumb-photo"'))
  // 从 <img 开始切：它上面那几行注释里也写着 loading="lazy"（说明为什么不用它）
  const imgStart = thumb.indexOf('<img')
  const thumbImg = thumb.slice(imgStart, thumb.indexOf('/>', imgStart))

  // 一页 20 行，原生 loading="lazy" 的预加载距离有好几屏，等于 20 张原图同时开跑，
  // 把浏览器对本站的并发连接占满 —— 这时候点「点名」，要拉的名单就排在图片后面，
  // 看起来像按钮坏了
  check(thumbImg.includes('v-photo-src='), '列表缩略图走 v-photo-src（进视口才下载）')
  check(!/loading=/.test(thumbImg), '缩略图身上没有留着原来的 loading="lazy"')

  // 指令只写在模板上、忘了在 script 里定义的话，Vue 只会警告一句就跳过，
  // <img> 连 src 都不会有 —— 照片全空，而且不是报错
  check(src.includes('const vPhotoSrc = {'), 'v-photo-src 指令有定义（只写模板等于照片全空）')
  const dir = src.slice(src.indexOf('const vPhotoSrc = {'))
  const dirBody = dir.slice(0, dir.indexOf('\n}'))
  check(dirBody.includes('IntersectionObserver'), '靠 IntersectionObserver 判定是否可见')

  // 缩略图和详情大头照不再固定用高考照片：与顶栏头像同一优先级
  check(src.includes("const PRIMARY_PHOTO_ORDER = ['id', 'gaokao', 'on_site']"),
    '名单照片的优先级：自备证件照 > 高考照片 > 实地采集')
  check(thumb.includes('primaryPhoto(row).type'),
    '列表缩略图挑优先级最高的那张')
  check(src.includes('primaryPhoto(currentStudent).type'),
    '详情大头照和缩略图用同一张，不会点开就换人似的')
  check(/function openRowPhotos\(row\) \{\s*openPhotoViewer\(row, primaryPhoto\(row\)\?\.type/.test(src),
    '点缩略图从当前显示的那张开始看')
  check(dirBody.includes('el.src = binding.value'), '没有 IntersectionObserver 时退回直接加载，不至于不显示')
}

console.log('\n▶ 学生信息页：序号列不折行（两位数挤在 40px 里会断成两截）')
{
  const src = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')

  // 40px 减掉 Element 默认左右各 12px 的内边距只剩 16px，两位数就折行了。
  // 靠 class-name 把这一列挑出来单独收内边距 —— Element 的列属性写错了不报错，
  // 只是样式落不到格子上，页面上看起来就像没改过
  check(/type="index"[\s\S]{0,120}class-name="col-index"/.test(src), '序号列带 col-index')
  check(/label-class-name="col-index"/.test(src), '表头的「序号」两个字同样收窄（它也会折）')

  check(src.includes(':deep(.col-index .cell)'), '样式里有 .col-index 这一条')
  const css = src.slice(src.indexOf(':deep(.col-index .cell)'))
  const rule = css.slice(0, css.indexOf('}'))
  check(rule.includes('white-space: nowrap'), '这一列不换行')
  check(/padding:\s*0 2px/.test(rule), '内边距收窄，40px 里放得下两位数')
}

console.log('\n▶ 点名：自动记的请假也得带上姓名（取错字段会静默写成空名）')
{
  const src = readFileSync(`${ROOT}/src/components/RollCallDialog.vue`, 'utf8')

  // 自动记 leave 的那组人是从 roster 里筛出来的学生对象（字段叫 name），
  // 不是请假记录（那套才叫 student_name）。取错字段不报错，只是往库里
  // 塞一条没有姓名的请假记录 —— 页面上那行就只剩学号
  check(!/name:\s*s\.student_name/.test(src), '没把学生对象当请假记录取姓名')
  check((src.match(/name:\s*s\.name/g) || []).length === 2,
    '点到的人和请假的人，两个分支都从学生对象取 name')
}

console.log('\n▶ 学生详情：考勤情况 / 办件记录默认收起，展开后分页')
{
  const src = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')
  check(src.includes('<el-collapse') && src.includes('name="attendance"') &&
    src.includes('name="cases"'), '详情卡片里有「考勤情况」「办件记录」两个折叠节')
  check(src.includes('const attendanceOpen = ref([])') &&
    src.includes('const caseOpen = ref([])'), '两节都默认收起')
  check(src.includes('@change="handleAttendanceChange"') &&
    src.includes('if (open) loadStudentAttendance()') &&
    src.includes('@change="handleCaseChange"') &&
    src.includes('if (open) loadStudentCases()'), '展开时才拉数据')
  check(src.includes('getStudentAttendance') && src.includes('getStudentSubmitted'),
    '接上班委查看某学生考勤 / 办件记录的接口')
  check(src.includes('ATTENDANCE_PAGE_SIZE') && src.includes('CASE_PAGE_SIZE') &&
    (src.match(/<el-pagination/g) || []).length >= 2, '两节展开后都分页')
  check(src.includes('label="考勤时间"') && src.includes('label="考勤标题"') &&
    src.includes('label="考勤类型"') && src.includes('label="参与范围"') &&
    src.includes('label="出勤情况"'), '考勤字段与学生端一致')
  check(src.includes('prop="type_name" label="类型"') &&
    src.includes('prop="title" label="事项"') &&
    src.includes('row.status_label'), '办件记录按一行一条展示')
  check(src.includes('function goReviewTab(row)') &&
    src.includes("router.push({ path: '/review', query: { tab } })") &&
    src.includes('@click="goReviewTab(row)"'), '办件记录的「详情」跳到审核审批对应 tab')
  check(src.includes('attendanceTag(row.status)'), '出勤状态同样按颜色区分')
  const attApi = readFileSync(`${ROOT}/src/api/attendance.js`, 'utf8')
  check(attApi.includes('url: `/attendance/student/${studentId}`'),
    '考勤走单独的按学生查询接口')
  const wsApi = readFileSync(`${ROOT}/src/api/workspace.js`, 'utf8')
  check(wsApi.includes('`/workspace/student/${studentId}/submitted`'),
    '办件记录走单独的按学生查询接口')
}

console.log('\n▶ 学生名单：签字图（管理员传、班委申请、学生看不见）')
{
  const LIST = '/src/views/StudentList.vue'
  const who = (role, name) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000009', name: '${name}', role: '${role}', is_external: false }`
  // 详情弹窗打开、且后端把「有图 + 已批准」的状态都给全了 —— 数据这边挑最坏的情况，
  // 断言的才是「按角色该不该渲染」，而不是「碰巧没数据所以没渲染」
  const DETAIL_OPEN = `const detailVisible = ref(true)
const currentStudent = ref({ id: 7, student_no: '2024000004', name: '丁' })`
  const signState = (status, downloadName) =>
    `const signStatus = ref({ status: '${status}', expires_at: null, download_name: '${downloadName}' })`

  // 取每个按钮里的纯文本。判「按钮在不在」必须这么取：页面上别处（标签、tips）也可能
  // 出现同样的字，只有落到 <button> 里才说明真渲染了按钮。文案那一层再掐掉模板注释
  // （`<!-- 签字图按钮：… -->` 里就写着「签字」两个字）
  const buttonTexts = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())

  // 1. 学生：连「签字」两个字都不该出现在他眼前（用户明确要求的「无文案」）
  const { html: asStudent } = await renderPatchedMany(
    LIST,
    [['const userStore = useUserStore()', who('student', '戊')],
     ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN],
     ["const signStatus = ref({ status: 'none', expires_at: null, download_name: '' })",
      signState('approved', '丁_签字.png')]],
    { ElDialog: ElDialogStub })
  const studentButtons = buttonTexts(asStudent)
  check(!studentButtons.some((t) => t.includes('签字') || t.includes('申请')),
    '学生角色的详情弹窗上没有「申请签署」这类按钮')
  check(!stripComments(asStudent).includes('签字'),
    '学生角色的整页里不出现「签字」二字（状态接口他压根不会去调）')

  // 2. 班委：四态各渲一次，文案跟着 status 走
  const STATES = [
    ['none', '丁_签字.png', '申请签署'],
    ['pending', '丁_签字.png', '申请待审核'],
    ['approved', '丁_签字.png', '查看签字'],
    ['expired', '丁_签字.png', '重新申请']
  ]
  for (const [status, name, text] of STATES) {
    const { html } = await renderPatchedMany(
      LIST,
      [['const userStore = useUserStore()', who('committee', '乙')],
       ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN],
       ["const signStatus = ref({ status: 'none', expires_at: null, download_name: '' })",
        signState(status, name)]],
      { ElDialog: ElDialogStub })
    check(buttonTexts(html).includes(text), `班委在 ${status} 状态下看到「${text}」`)
  }

  // 3. 该生没有签字图：后端不给 download_name，按钮整个不出现（不解释「为什么没有」）
  const { html: noPhoto } = await renderPatchedMany(
    LIST,
    [['const userStore = useUserStore()', who('committee', '乙')],
     ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN],
     ["const signStatus = ref({ status: 'none', expires_at: null, download_name: '' })",
      signState('none', '')]],
    { ElDialog: ElDialogStub })
  // 「申请查看完整档案」是另一条链路，这里只断言签字按钮没出现
  check(!buttonTexts(noPhoto).some((t) => t.includes('签字')),
    '该生没有签字图时按钮不渲染（判据是 download_name 空不空，不是状态字符串）')

  // 4. 编辑弹窗那一格：管理员看得见图（用户后来放宽的），班委看不到
  const EDIT_OPEN = `const editVisible = ref(true)
const editForm = reactive({ id: 7 })`
  const HAS_SIGN = "const signEdit = ref({ has: true, uploading: false, fileName: '丁_签字.png' })"
  const EDIT_PATCHES = [
    ['const editVisible = ref(false)\nconst editForm = reactive({})', EDIT_OPEN],
    ['const signEdit = ref({ has: false, uploading: false, fileName: \'\' })', HAS_SIGN],
    ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN],
    ["const signStatus = ref({ status: 'none', expires_at: null, download_name: '' })", signState('none', '')]
  ]
  const signImg = (html) => /<img[^>]*src="[^"]*\/api\/sign-photos\/image\//.test(html)

  const { html: adminEdit } = await renderPatchedMany(
    LIST,
    [['const userStore = useUserStore()', who('admin', '甲')], ...EDIT_PATCHES],
    { ElDialog: ElDialogStub })
  check(signImg(adminEdit), '管理员在编辑弹窗里能看到签字图（改成真 <img> 的前提就是它）')
  check(buttonTexts(adminEdit).some((t) => t.includes('选择图片')),
    '管理员那一格有传图入口')

  const { html: cmEdit } = await renderPatchedMany(
    LIST,
    [['const userStore = useUserStore()', who('committee', '乙')], ...EDIT_PATCHES],
    { ElDialog: ElDialogStub })
  check(!signImg(cmEdit), '班委的编辑弹窗里没有签字图这一格（要看只能走申请）')

  // 5. 出网的地址只带学生 id，不带库里的文件名 —— 库里存的是 uuid4().hex.jpg，
  //    前端一旦自己拼过文件名就等于把内部命名泄露出去
  const listSrc = readFileSync(`${ROOT}${LIST}`, 'utf8')
  //    sign_photo 现在只在「导出申请」的照片类型里出现（那不是取图，是勾选项）。
  //    真正要守的是：前端不能拿它当学生对象的字段去拼地址、也不走通用照片接口
  check(!/signImageUrl\([^)]*sign_photo/.test(listSrc)
    && !/\/photo\?type=sign/.test(listSrc),
    '前端不拿 sign_photo 拼取图地址（签字只能走 signImageUrl）')
  check(/signImageUrl\(editForm\.id/.test(listSrc),
    '取图地址由 signImageUrl() 拼，只带学生 id')
  check(/signImageUrl\(row\.student_id/.test(
    readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')),
    '审核页取图同样只带学生 id')
}

console.log('\n▶ 学生名单：班委只能看允许的字段，完整档案要申请')
{
  const LIST = '/src/views/StudentList.vue'
  const src = readFileSync(`${ROOT}${LIST}`, 'utf8')

  // 页面只是第二道锁，真正裁剪在后端；但页面也不能把入口摆出来让人点了才 403
  check(/<el-form-item v-if="userStore\.isAdmin" label="贫困生">/.test(src),
    '贫困生筛选只给管理员')
  check(/<el-dropdown-item v-if="userStore\.isAdmin" command="birthday">/.test(src),
    '「近期生日」入口只给管理员')
  check(/v-if="userStore\.isAdmin && !isMobile"[\s\S]{0,160}prop="gaokao_score"/.test(src),
    '高考分数列只给管理员，手机在详情中查看')
  check(/\.row-subtext \{[^}]*overflow-wrap: anywhere/.test(src),
    '手机名单的学号/职务允许在姓名列内换行，不把表格撑宽')
  check(/:min-width="isMobile \? 120/.test(src) &&
    src.includes('class="mobile-name-cell"') &&
    /<el-table-column v-if="!isMobile" label="操作"/.test(src),
  '手机名单把操作收进姓名列，不再被单独一列挤出屏幕')
  check(/:width="isMobile \? 44 : 70"/.test(src) &&
    /class-name="col-select"/.test(src) &&
    /\.thumb-photo,[\s\S]{0,80}width: 36px/.test(src) &&
    (src.match(/v-if="!isMobile"/g) || []).length >= 7,
  '手机名单保留头像和复选框，只收起序号及其余档案列')
  check(/<template v-if="userStore\.isAdmin">[\s\S]{0,600}command="birth_date_asc"[\s\S]{0,400}command="gaokao_score_desc"/.test(src),
    '年龄 / 分数排序只给管理员')
  check((src.match(/v-if="!currentStudent\.sensitive_hidden"/g) || []).length >= 10,
    '详情页的敏感字段按 sensitive_hidden 隐藏')
  check(src.includes('身份证号、出生日期、家庭联系方式、高考信息和实地采集照片等敏感内容已隐藏'),
    '被裁剪时说清楚哪些内容看不到')

  const who = (role, name) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000009', name: '${name}', role: '${role}', is_external: false }`
  const DETAIL_OPEN = `const detailVisible = ref(true)
const currentStudent = ref({ id: 7, student_no: '2024000004', name: '丁', sensitive_hidden: true })`
  const archiveState = (status) =>
    `const archiveStatus = ref({ status: '${status}', expires_at: null })`
  const buttonTexts = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())

  const STATES = [
    ['none', '申请查看完整档案'],
    ['pending', '档案申请待审核'],
    ['approved', '完整档案已开放'],
    ['expired', '重新申请完整档案']
  ]
  for (const [status, text] of STATES) {
    const { html } = await renderPatchedMany(
      LIST,
      [['const userStore = useUserStore()', who('committee', '乙')],
       ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN],
       ["const archiveStatus = ref({ status: 'none', expires_at: null })", archiveState(status)]],
      { ElDialog: ElDialogStub })
    check(buttonTexts(html).includes(text), `班委在档案 ${status} 状态下看到「${text}」`)
  }

  const { html: adminHtml } = await renderPatchedMany(
    LIST,
    [['const userStore = useUserStore()', who('admin', '甲')],
     ['const detailVisible = ref(false)\nconst currentStudent = ref(null)', DETAIL_OPEN]],
    { ElDialog: ElDialogStub })
  check(!buttonTexts(adminHtml).some((t) => t.includes('完整档案')),
    '管理员不需要申请完整档案')

  const api = readFileSync(`${ROOT}/src/api/archiveView.js`, 'utf8')
  check(api.includes('url: `/archive-views/status/${studentId}`') &&
    api.includes("url: '/archive-views/requests'"),
    '申请与状态接口路径和后端一致')
}

console.log('\n▶ 审核页：操作列统一固定，宽度分三档')
{
  const src = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  const ops = src.match(/label="操作"[^\n]*/g) || []
  check(ops.length === 8 && ops.every((line) => line.includes('fixed="right"')),
    '八个 tab 的操作列都固定右侧')
  check(src.includes('function opWidth(desktop, tablet, mobile = 100)') &&
    src.includes('useIsMobile(1024)') &&
    !src.includes('isMobile ? 100 : 460'),
  '操作列宽度按桌面 / iPad / 手机分档，不再给 iPad 留 460px')
}

console.log('\n▶ 审核页：档案查看申请 tab')
{
  const src = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  check(src.includes("'archive'"), "TABS 里有 archive（?tab=archive 才认得出来）")
  check(/<el-tab-pane v-if="userStore\.isAdmin" name="archive">/.test(src),
    '档案申请 tab 只给管理员')
  check(/<template #label>档案查看申请<span v-if="tabBadge\('archive'\)"/.test(src),
    'tab 上写着「档案查看申请」，并挂上待办红点')
  check(src.includes("activeTab.value === 'archive' && userStore.isAdmin"),
    '切到这个 tab 拉列表前先判管理员')
  const fetchArchive = src.slice(src.indexOf('async function fetchArchiveList'),
    src.indexOf('function handleApproveArchive'))
  check(fetchArchive.includes('reviewParams(') && fetchArchive.includes('badgeStore.refresh()'),
    '档案申请列表带上提交人 / 日期筛选，拉完刷红点')

  // 信息修改申请里也可能夹着班委看不到的字段：提示出来，且不让班委点通过
  check(src.includes('该申请还包含仅管理员可见的敏感字段'),
    '班委看到含敏感字段的修改申请时有明确提示')
  check(/v-if="userStore\.isAdmin \|\| !row\.sensitive_hidden"/.test(src),
    '含敏感字段的修改申请只给管理员「通过」按钮')
}

console.log('\n▶ 审核页：签字查看申请这个 tab')
{
  const REVIEW = '/src/views/Review.vue'
  const src = readFileSync(`${ROOT}${REVIEW}`, 'utf8')

  check(src.includes("'signphoto'"), "TABS 里有 signphoto（?tab=signphoto 才认得出来）")
  check(/<template #label>签字查看申请<span v-if="tabBadge\('signphoto'\)"/.test(src),
    'tab 上写着「签字查看申请」，并挂上待办红点')
  check(/<el-tab-pane v-if="userStore\.isAdmin" name="signphoto">/.test(src),
    '这个 tab 只给管理员（列表接口本身是 admin_required，班委进来只会看到一个红叉）')
  check(src.includes("activeTab.value === 'signphoto' && userStore.isAdmin"),
    '切到这个 tab 拉列表前先判管理员（通知里的 ?tab=signphoto 谁都可能点进来）')
  const fetchSign = src.slice(src.indexOf('async function fetchSignList'),
    src.indexOf('/** 管理员看一眼这条申请'))
  check(fetchSign.includes('badgeStore.refresh()'),
    '拉完列表刷红点（红点清了才说明这批待办真的处理完了）')

  // 管理员看签字图得现问文件名：列表里只有学号姓名，库里那个 uuid 名不能给前端
  const viewSign = src.slice(src.indexOf('async function viewSignImage'),
    src.indexOf('function handleApproveSign'))
  check(viewSign.includes('getSignStatus(row.student_id)') &&
    viewSign.includes('signFileName.value = s.download_name'),
    '预览用的文件名是后端拼的下载名，不是库里的裸文件名')
  check(viewSign.includes('没有签字图片'),
    '没有签字图时给一句提示，而不是打开一个必 404 的预览框')

  // tab 页签是 el-tabs 按每个 pane 的 label 插槽渲的，得真给管理员身份才出得来
  const { html } = await renderPatched(REVIEW, 'const userStore = useUserStore()',
    `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: 'admin', is_external: false }`)
  check(stripComments(html).includes('签字查看申请'),
    '管理员渲出来的 tab 页签上真有这四个字（label 插槽在 SSR 下是渲染的）')

  const { html: asCm } = await renderPatched(REVIEW, 'const userStore = useUserStore()',
    `const userStore = useUserStore()
  userStore.info = { student_no: '2024000002', name: '乙', role: 'committee', is_external: false }`)
  check(!stripComments(asCm).includes('签字查看申请'), '班委的审核页里没有这个 tab')
}

console.log('\n▶ 系统管理：域外账号的签字图（管理员传、只有管理员能取）')
{
  // Admin.vue 的弹窗正文在 SSR 下根本不渲染（el-dialog 的行为），所以这一节
  // 全是**源码断言** —— 和上面「前端不碰 sign_photo 这个列」同一个路子
  const ADMIN = '/src/views/Admin.vue'
  const src = readFileSync(`${ROOT}${ADMIN}`, 'utf8')

  // 这块与头像同构：只显示状态文字、不渲染预览。签字是敏感物，管理界面里不必
  // 把图摊在屏幕上 —— 连拼取图地址的代码都没有，想泄露也没有出口
  check(!src.includes('sign-photo'),
    'Admin.vue 里不出现取图地址（签字只给状态文字，不预览）')

  // 上限得按照片那套 10MB 拦：签字走的是 save_photo，不是头像的 2MB。
  // 复制粘贴头像那块忘了改阈值的话，用户会碰到「前端放行、后端 400」
  const pickSign = src.slice(src.indexOf('function handleExtSignPicked'),
    src.indexOf('function handleExtSignClear'))
  check(pickSign.includes('10 * 1024 * 1024'),
    '签字图的上限按照片那套 10MB 拦')
  check(!pickSign.includes('2 * 1024 * 1024'),
    '不是头像那个 2MB（阈值和提示文案都要跟着改）')
  // 选了新图就把「清除」标志复位：两个信号同时为真时后端按哪条走没有定论
  check(pickSign.includes('extForm.removeSignPhoto = false'),
    '选了新签字图就清掉「清除」标志')

  // 「清了」和「没动」必须回回都发 —— 不带 sign_photo 时后端分不清这两种，
  // 分不清就会把已有的签字图当成「没动」
  check(/fd\.append\('remove_sign_photo', extForm\.removeSignPhoto \? 'true' : 'false'\)/.test(src),
    '编辑时明确回传 remove_sign_photo')
  check(/if \(extForm\.signPhotoFile\) fd\.append\('sign_photo', extForm\.signPhotoFile\)/.test(src),
    '签字图跟着同一个 FormData 提交（与头像并列，不另开接口）')

  // 弹窗的「已有签字图」状态吃的是列表接口回传的 has_sign_photo
  check(src.includes('extForm.hasSignPhoto = !!row.has_sign_photo'),
    '弹窗按 has_sign_photo 显示「已有签字图」')
  check(/extForm\.hasSignPhoto = false/.test(src),
    '重置表单时一起清掉（否则新建时会显示上一个账号的状态）')

  // 头像与签字各有一个隐藏的 file input，各按各的按钮
  check(/ref="extSignInput"\s+type="file"/.test(src),
    '签字图有自己那个隐藏 file input')
  check(src.includes('ref="extAvatarInput"'),
    '头像那个还在（两块同构、互不影响）')
}

console.log('\n▶ 请假审批表：学生端下到的是 PDF，班导师意见跟着显示')
{
  const APPLY = '/src/views/LeaveApply.vue'
  const src = readFileSync(`${ROOT}${APPLY}`, 'utf8')

  // 旧入口是 admin_required 的 docx —— 学生点那个按钮必定 403，是个死按钮。
  // 这次把它连同地址一起换掉，残留一处就又是一条死路
  check(!/downloadLeaveDocx|downloadDocx/i.test(src), '学生端不再碰 docx（连名字都不留）')
  check(src.includes('viewLeaveTable(row)') && src.includes('/api/leaves/${row.id}/pdf'),
    '学生端点击先打开预览（不是直接下载）')
  check(src.includes(':file-url="tableViewer.url"') &&
    src.includes(':download-url="tableViewer.downloadUrl"') &&
    src.includes('`${base}?download=1`'),
  '预览记「查看」，预览弹窗里的下载带 download=1 记「下载」')
  check(/tableViewer\.fileName =[\s\S]{0,100}_请假审批表_[\s\S]{0,120}\.pdf/.test(src),
    '下载保存名仍是 .pdf（姓名_请假审批表_日期）')

  const api = readFileSync(`${ROOT}/src/api/leave.js`, 'utf8')
  check(api.includes('url: `/leaves/${id}/pdf`'), '接口地址是 /leaves/{id}/pdf')
  check(api.includes("url: '/leaves/advisor-signers'") &&
    api.includes('url: `/leaves/${id}/advisor-sign`'),
    '签字人列表与补签字各有自己的接口（补签字不是「再批一次」）')

  // 真渲染：班导师意见是批准时填的，学生要在「我的记录」里看得到。
  // onMounted 在 SSR 下不跑，直接把行灌进 leaves
  const row = (o) => ({
    id: 1, leave_type: '事假', start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00',
    reason: '家里有事', status: 'approved', reviewer_name: '甲', reject_reason: '',
    advisor_opinion: '', created_at: '2026-10-12 09:00', ...o
  })
  const history = (r) => [
    ["const activeTab = ref('apply')", "const activeTab = ref('history')"],
    ['const leaves = ref([])', `const leaves = ref(${JSON.stringify([r])})`]
  ]

  const { html } = await renderPatchedMany(APPLY, history(row({ advisor_opinion: '同意，注意安全' })))
  check(stripComments(html).includes('班导师意见：同意，注意安全'),
    '已通过的单子上能看到班导师意见')
  // 谁批的是过程信息：申请人那边只写结果。行里明明带着 reviewer_name: '甲'，
  // 渲染出来不该出现「甲 已通过」
  check(stripComments(html).includes('已通过') && !stripComments(html).includes('甲 已通过'),
    '审核意见只写「已通过」，不写审核人是谁')

  const { html: blank } = await renderPatchedMany(APPLY, history(row({})))
  check(!stripComments(blank).includes('班导师意见'),
    '没填意见就不占地方（意见是选填的）')
}

console.log('\n▶ 审核页：批准时填班导师意见、选谁的签字')
{
  const REVIEW = '/src/views/Review.vue'
  const src = readFileSync(`${ROOT}${REVIEW}`, 'utf8')

  const row = (o) => ({
    id: 1, student_name: '丙', student_no: '2024000003', leave_type: '事假',
    start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00', reason: '家里有事',
    status: 'pending', has_advisor_sign: false, advisor_sign_name: '', advisor_opinion: '',
    has_college_sign: false, college_sign_name: '', college_opinion: '',
    created_at: '2026-10-12 09:00', ...o
  })
  const who = (role) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: '${role}', is_external: false }`
  // 表桩对每行跑 default 插槽，所以行里的按钮和签字状态都能真断到
  const buttonTexts = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())
  // 默认停在「信息修改申请」那个 tab，钉到请假那个 tab 上去（?tab=leave 的效果）
  const leaveTab = (r) => [
    ["const activeTab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'change')",
      "const activeTab = ref('leave')"],
    ['const leaveList = ref([])', `const leaveList = ref(${JSON.stringify([r])})`]
  ]

  const { html: pending } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')], ...leaveTab(row({}))])
  const pb = buttonTexts(pending)
  check(pb.includes('通过') && pb.includes('驳回'), '待审核：管理员有「通过」「驳回」')
  check(!pb.includes('补签字'), '还没批准的单子没有「补签字」')
  check(stripComments(pending).includes('—'), '待审核的签字列是一横（还没到签字这一步）')

  const { html: signed } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')],
     ...leaveTab(row({ status: 'approved', has_advisor_sign: true, advisor_sign_name: '甲' }))])
  const sb = buttonTexts(signed)
  check(sb.includes('查看请假表'), '已批准：有「查看请假表」')
  check(!sb.includes('补签字'), '签过的没有「补签字」（后端也会 400）')
  check(stripComments(signed).includes('甲 已签'), '签字状态那列写着是谁签的')

  const { html: deferred } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')], ...leaveTab(row({ status: 'approved' }))])
  check(buttonTexts(deferred).includes('补签字') && buttonTexts(deferred).includes('补学院意见'),
    '「暂不签字」的才给补签和补学院意见')
  check(stripComments(deferred).includes('暂不签字'), '那一列写着「暂不签字」')

  // 班委：列表能看，但下载（别人的表）和签字都轮不到他
  const { html: asCm } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('committee')], ...leaveTab(row({ status: 'approved' }))])
  const cb = buttonTexts(asCm)
  check(!cb.includes('查看请假表'), '班委的列表里没有「查看请假表」')
  check(!cb.includes('补签字'), '班委也没有「补签字」')
  check(stripComments(asCm).includes('暂不签字'), '但那列状态他看得到（不是整列藏起来）')

  // 批准 / 补签字共用同一个弹窗，两个入口分别调各自的接口
  check(/label="班导师签字"/.test(src), '请假列表加了一列「班导师签字」')
  check(src.includes("openLeaveDialog('approve', row)") && src.includes("openLeaveDialog('sign', row)"),
    '「通过」和「补签字」都走同一个弹窗')
  check(/await approveLeave\(row\.id, payload\)/.test(src), '通过时把意见和签字人一起提交')
  check(/await advisorSign\(row\.id, \{/.test(src), '补签字走单独那个接口')
  check(/await collegeSign\(row\.id, \{/.test(src), '补学院意见走单独接口')

  // 弹窗正文在 SSR 下不渲染，得盖掉 el-dialog；顺便把候选人也灌进去
  const R = row({})
  const { html: dialog } = await renderPatchedMany(REVIEW, [
    ['const userStore = useUserStore()', who('admin')],
    ...leaveTab(R),
    ['const leaveDialogVisible = ref(false)', 'const leaveDialogVisible = ref(true)'],
    ['const leaveDialogRow = ref(null)', `const leaveDialogRow = ref(${JSON.stringify(R)})`],
    // 候选人由后端按「是管理员 + 签字图文件还在盘上」筛出来，这里照实灌一份：
    // 一个学生管理员（甲）加一个域外管理员（示例老师）
    ['const advisorSigners = ref([])', `const advisorSigners = ref([
  { student_no: '2024000001', name: '甲', is_external: false },
  { student_no: 'demo_teacher', name: '示例老师', is_external: true }
])`]
  ], { ElDialog: ElDialogStub })
  const dlg = stripComments(dialog)
  check(dlg.includes('班导师意见') && dlg.includes('班导师签字'), '意见和签字两个表单项都在')
  check(dlg.includes('学院意见') && dlg.includes('辅导员签字'), '学院意见和辅导员签字表单项都在')
  check(/maxlength="200"/.test(dialog), '意见卡 200 字（上限是排版算出来的，改这里要重跑版式测试）')
  check(dlg.includes('签的是批准当时这张图'), '写明了签的是快照')

  // 下面三条只能看源码：标题是 :title 传进去的 prop（桩不渲染 prop），
  // 两个 option 在一段没展开的下拉里（SSR 下连真 Element 都不渲染它的正文）。
  check(src.includes('`补班导师签字${suffix}`')
    && src.includes('`补学院意见 / 辅导员签字${suffix}`')
    && src.includes('`通过请假申请${suffix}`'),
  '弹窗标题按三种用途分（批次还在后面缀上人数）')
  check(/<el-option label="暂不签字" value="" \/>/.test(src),
    '签字人那栏第一项固定是「暂不签字」（默认值就是它）')
  check(/s\.is_external \? `\$\{s\.name\}（域外账号）` : s\.name/.test(src),
    '域外账号在后缀里标出来（域外同等权限，靠后缀让他自己知道）')

  // 弹窗里选的是空串（= 暂不签字）时，两个字段都要原样提交：漏掉 advisor_sign_no 的话
  // 后端拿不到「暂不签字」，会当成没选签字人
  check(/advisor_sign_no: leaveDialogForm\.value\.advisor_sign_no/.test(src),
    '提交时 advisor_sign_no 原样带上（空串就是「暂不签字」）')
  check(/advisor_opinion: leaveDialogForm\.value\.advisor_opinion/.test(src), '意见同样原样带上')
}

console.log('\n▶ 撤销：三个办件都能撤，撤完是终态')
{
  const REVIEW = '/src/views/Review.vue'
  const src = readFileSync(`${ROOT}${REVIEW}`, 'utf8')

  const who = (role) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: '${role}', is_external: false }`
  const buttons = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())

  // 三个 tab 的行长得不一样，但「管理员能看到撤销按钮、撤完就没了」是同一套语义
  const PAGES = [
    {
      name: '请假', tab: 'leave', list: 'leaveList',
      row: (o) => ({
        id: 1, student_name: '丙', leave_type: '事假', reason: '家里有事',
        start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00',
        status: 'approved', has_advisor_sign: true, advisor_sign_name: '甲',
        created_at: '2026-10-12 09:00', ...o
      }),
      download: '查看请假表'
    },
    {
      name: '电动车', tab: 'evpass', list: 'evPassList',
      row: (o) => ({
        id: 1, student_name: '戊', brand: '雅迪', plate_number: '京A1234567',
        status: 'approved', has_sign: true, sign_name: '甲',
        created_at: '2026-10-12 09:00', ...o
      }),
      download: '申请表'
    },
    {
      name: '证明', tab: 'certificate', list: 'certificateList',
      row: (o) => ({
        id: 1, student_name: '丙', title: '在读证明', recipient: '某某公司',
        status: 'approved', attachments: [],
        // 成品是一份时按钮直接显示「查看成品」；多份才变成下拉
        results: [{ index: 0, name: '在读证明.pdf' }],
        created_at: '2026-10-12 09:00', ...o
      }),
      download: '查看成品'
    }
  ]

  const show = async (p, role, r) => {
    const { html } = await renderPatchedMany(REVIEW, [
      ['const userStore = useUserStore()', who(role)],
      ["const activeTab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'change')",
        `const activeTab = ref('${p.tab}')`],
      [`const ${p.list} = ref([])`, `const ${p.list} = ref(${JSON.stringify([r])})`]
    ])
    return { text: stripComments(html), labels: buttons(html) }
  }

  for (const p of PAGES) {
    const approved = await show(p, 'admin', p.row({}))
    check(approved.labels.includes('撤销'), `${p.name}：管理员对已通过的单子有「撤销」`)
    check(approved.labels.includes(p.download), `${p.name}：撤销之前下载入口还在`)

    const revoked = await show(p, 'admin', p.row({ status: 'revoked' }))
    check(revoked.text.includes('已撤销'), `${p.name}：状态 tag 写着「已撤销」`)
    check(!revoked.labels.includes('撤销') && !revoked.labels.includes(p.download),
      `${p.name}：撤完之后没有「撤销」，也没有下载入口`)
    check(!revoked.labels.includes('补签字'), `${p.name}：撤完之后不能再补签字`)

    const asCm = await show(p, 'committee', p.row({}))
    check(!asCm.labels.includes('撤销'), `${p.name}：班委没有「撤销」（后端也是 admin_required）`)
  }

  // 撤销是终态，确认框得把后果说清楚
  check(/撤销后这条申请会变成「已撤销」[\s\S]{0,80}不能恢复/.test(src),
    '二次确认写明了「已撤销」「不能恢复」')
  check(src.includes('revokeLeave') && src.includes('revokeEvPass') &&
    src.includes('revokeCertificate'), '三个办件的接口都接上了')

  for (const [p, url] of [
    ['/src/api/leave.js', '/leaves/${id}/revoke'],
    ['/src/api/evPass.js', '/ev-passes/${id}/revoke'],
    ['/src/api/certificate.js', '/certificates/${id}/revoke']
  ]) {
    check(readFileSync(`${ROOT}${p}`, 'utf8').includes(url), `${p} 的撤销地址是 ${url}`)
  }
}

console.log('\n▶ 电动车：两份都改成 PDF，批准时选经办班委签字')
{
  const REVIEW = '/src/views/Review.vue'
  const src = readFileSync(`${ROOT}${REVIEW}`, 'utf8')
  const api = readFileSync(`${ROOT}/src/api/evPass.js`, 'utf8')

  // 旧的两个下载地址是 admin_required 的 docx —— 学生点那个必然 403，是死按钮。
  // 地址连同 docx 这三个字母一起清掉，残留一处就又是一条死路
  check(api.includes('url: `/ev-passes/${id}/pass-pdf`') &&
    api.includes('url: `/ev-passes/${id}/promise-pdf`'), '申请表与承诺书各有一个 PDF 地址')
  check(!/docx/i.test(api), '接口层不再留 docx 的痕迹')
  check(/export function approveEvPass\(id, payload\)/.test(api) && /data: payload/.test(api),
    '通过时把签字人一起提交（payload 可省，老调用点照样能用）')
  check(api.includes('url: `/ev-passes/${id}/sign`'), '补签字走单独那个接口（不是「再批一次」）')
  check(api.includes("url: '/ev-passes/signers'"), '签字人列表单独一个接口')

  // 学生端：两份成品都先预览，下载按钮在 FileViewer 弹窗里；文件名仍是 .pdf
  const stu = readFileSync(`${ROOT}/src/views/EvPass.vue`, 'utf8')
  check(!/docx/i.test(stu), '学生端不再碰 docx')
  check(/docViewer\.fileName =[\s\S]{0,140}\.pdf/.test(stu),
    '预览/下载文件名仍是 .pdf')
  check(/viewDoc\(row, 'pass'\)/.test(stu) && /viewDoc\(row, 'promise'\)/.test(stu) &&
    stu.includes('pass-pdf') && stu.includes('promise-pdf'),
  '申请表、承诺书两个入口都先打开预览')
  check(stu.includes(':file-url="docViewer.url"') &&
    stu.includes(':download-url="docViewer.downloadUrl"') && stu.includes('`${base}?download=1`'),
  '预览记「查看」，预览弹窗里的下载带 download=1 记「下载」')
  // 学生端「我的申请」不再挂「经办班委签字」列：状态列已经是「已通过」，
  // 谁签的是管理员批准那一步的事（审核页那列还要用来判断补签字，保留）
  check(!stu.includes('经办班委签字'), '学生端电动车列表不再有「经办班委签字」列')

  // --- 审核页那一列与那几个按钮，真渲染 ---
  const row = (o) => ({
    id: 1, student_name: '戊', student_no: '2024000005', brand: '雅迪',
    plate_number: '京A1234567', status: 'pending', sign_name: '', has_sign: false,
    created_at: '2026-10-12 09:00', ...o
  })
  const who = (role) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: '${role}', is_external: false }`
  // 表桩对每行跑 default 插槽，所以行里的按钮和签字状态都能真断到
  const buttonTexts = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())
  // 默认停在「信息修改申请」那个 tab，钉到电动车那个 tab 上去（?tab=evpass 的效果）
  const evTab = (r) => [
    ["const activeTab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'change')",
      "const activeTab = ref('evpass')"],
    ['const evPassList = ref([])', `const evPassList = ref(${JSON.stringify([r])})`]
  ]

  const { html: pending } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')], ...evTab(row({}))])
  const pb = buttonTexts(pending)
  check(pb.includes('通过') && pb.includes('驳回'), '待审核：管理员有「通过」「驳回」')
  check(!pb.includes('补签字'), '还没批准的单子没有「补签字」')
  check(!pb.includes('申请表') && !pb.includes('承诺书'), '没批准就没得下载（后端也会 400）')
  check(stripComments(pending).includes('—'), '待审核的签字列是一横（还没到签字这一步）')

  const { html: signed } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')],
     ...evTab(row({ status: 'approved', has_sign: true, sign_name: '甲' }))])
  const sb = buttonTexts(signed)
  check(sb.includes('申请表') && sb.includes('承诺书'), '已批准：两份文档都能下')
  check(!sb.includes('补签字'), '签过的没有「补签字」（后端也会 400）')
  check(stripComments(signed).includes('甲 已签'), '签字状态那列写着是谁签的')

  const { html: deferred } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('admin')], ...evTab(row({ status: 'approved' }))])
  check(buttonTexts(deferred).includes('补签字'), '「暂不签署」的才给「补签字」')
  check(stripComments(deferred).includes('暂不签署'), '那一列写着「暂不签署」')

  // 班委：两份文档他也能下（留档、报学院盖章用），但签字轮不到他
  const { html: asCm } = await renderPatchedMany(REVIEW,
    [['const userStore = useUserStore()', who('committee')], ...evTab(row({ status: 'approved' }))])
  const cb = buttonTexts(asCm)
  check(cb.includes('申请表') && cb.includes('承诺书'), '班委的列表里两份文档照样能下')
  check(!cb.includes('补签字') && !cb.includes('通过'), '班委没有「补签字」，也没有「通过」')
  check(stripComments(asCm).includes('暂不签署'), '但那列状态他看得到（不是整列藏起来）')

  // 批准 / 补签字共用同一个弹窗，两个入口分别调各自的接口
  check(/label="经办班委签字"/.test(src), '电动车列表加了一列「经办班委签字」')
  check(src.includes("openEvPassDialog('approve', row)") &&
    src.includes("openEvPassDialog('sign', row)"), '「通过」和「补签字」都走同一个弹窗')
  check(/await approveEvPass\(row\.id, payload\)/.test(src), '通过时把签字人一起提交')
  check(/await signEvPass\(row\.id, payload\)/.test(src), '补签字走单独那个接口')
  check(/\? '补经办班委签字' : '通过电动车通行证申请'/.test(src), '弹窗标题按两种用途分')
  check(/<el-option label="暂不签署" value="" \/>/.test(src),
    '签字人那栏第一项固定是「暂不签署」（默认值就是它）')

  // 弹窗正文在 SSR 下不渲染，得盖掉 el-dialog；顺便把候选人也灌进去
  const R = row({})
  const { html: dialog } = await renderPatchedMany(REVIEW, [
    ['const userStore = useUserStore()', who('admin')],
    ...evTab(R),
    ['const evPassDialogVisible = ref(false)', 'const evPassDialogVisible = ref(true)'],
    ['const evPassDialogRow = ref(null)', `const evPassDialogRow = ref(${JSON.stringify(R)})`],
    ['const evPassSigners = ref([])', `const evPassSigners = ref([
  { student_no: '2024000001', name: '甲', is_external: false },
  { student_no: 'demo_teacher', name: '示例老师', is_external: true }
])`]
  ], { ElDialog: ElDialogStub })
  const dlg = stripComments(dialog)
  check(dlg.includes('经办班委签字'), '弹窗里有「经办班委签字」那一栏')
  check(dlg.includes('签的是批准当时这张图'), '写明了签的是快照')
  check(dlg.includes('申请表落款处不会出现「经办班委」这一行'),
    '说明「暂不签署」的后果（那一行整行不出现）')
  // 这一条得切源码来看：整页里别的弹窗（请假那个）本来就有「班导师意见」
  const dialogAt = src.indexOf('v-model="evPassDialogVisible"')
  check(!src.slice(dialogAt, dialogAt + 1500).includes('意见'),
    '弹窗里没有意见输入框 —— 这份表上没有意见栏')
}

console.log('\n▶ 办件下载按钮：慢网络下显示百分比，与其他下载按钮一致')
{
  // 直接跑 composable：ref 在组件外也能用，不必为了三个断言去搭一个组件
  const { useDownloadProgress } = await server.ssrLoadModule('/src/composables/useDownloadProgress.js')
  const d = useDownloadProgress()
  let midPercent = 0
  const ret = await d.run('leave-1', async (onProgress) => {
    onProgress(30, 100)
    midPercent = d.percent.value
    return 'ok'
  })
  check(ret === 'ok', 'run 把 task 的返回值交回调用方')
  check(midPercent === 30, '进度按 loaded / total 算成百分比')
  check(d.isDownloading('leave-1') === false && d.percent.value === 0,
    '下载完清掉 key 和百分比（按钮回到原文案）')

  // total 为 0 = 后端没给 Content-Length，这时只能显示原文案，不能除以 0
  let zeroPercent = -1
  await d.run('a', async (onProgress) => {
    onProgress(500, 0)
    zeroPercent = d.percent.value
  })
  check(zeroPercent === 0, '拿不到总大小时百分比保持 0（不除以 0、也不显示 NaN）')

  // 同一时间只跑一个：第二个按钮点了也不发请求，免得两份一起下
  let secondRan = false
  let release
  const first = d.run('a', () => new Promise((resolve) => { release = resolve }))
  const second = await d.run('b', async () => { secondRan = true })
  check(second === undefined && !secondRan, '下载中的第二次点击直接被忽略')
  release()
  await first

  // 出错也要复位，否则按钮会永远转圈
  try {
    await d.run('x', async () => { throw new Error('boom') })
  } catch (e) { /* 预期内 */ }
  check(!d.isDownloading('x') && d.percent.value === 0, '下载失败也复位')

  // 接口层：onProgress 一律经 progressHandler 交给 axios，没传回调时是 undefined
  const reads = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const apis = {
    '/src/api/leave.js': ['export function downloadLeavePdf(id, onProgress)'],
    '/src/api/certificate.js': ['function downloadCertificateResult(id, index = 0, onProgress)'],
    '/src/api/feedback.js': ['export function downloadFeedbackAttachment(feedbackId, index, onProgress)']
  }
  for (const [p, sigs] of Object.entries(apis)) {
    const src = reads(p)
    for (const sig of sigs) check(src.includes(sig), `${p} 的下载函数收 onProgress`)
    check(src.includes('onDownloadProgress: progressHandler(onProgress)'),
      `${p} 把进度回调挂到 onDownloadProgress`)
  }
  const evApi = reads('/src/api/evPass.js')
  check(evApi.includes('export function downloadEvPassPdf(id, onProgress)') &&
    evApi.includes('export function downloadEvPromisePdf(id, onProgress)'),
    '申请表、承诺书两个下载函数都收 onProgress')
  check((evApi.match(/onDownloadProgress: progressHandler\(onProgress\)/g) || []).length === 2,
    '两个地址都挂了进度回调')
  check((evApi.match(/params: \{ download: 1 \}/g) || []).length === 2,
    '电动车两个下载函数都带 download=1（管理端直接下载仍记「下载」）')

  // 页面层：key 区分「哪一行、哪个按钮」，按钮 loading 与百分比都用同一个 key
  const keys = {
    // 单份成品改成了预览；依据和成品的打包下载都在各自下拉菜单里
    '/src/views/Certificate.vue': ['cert-zip', 'cert-zip-a']
  }
  for (const [p, list] of Object.entries(keys)) {
    const src = reads(p)
    for (const k of list) {
      check(src.includes(`isDownloading(\`${k}-\${`) && src.includes(`runDownload(\`${k}-\${`),
        `${p}：「${k}」这个下载入口接了进度`)
    }
    check(src.includes("import { useDownloadProgress } from '@/composables/useDownloadProgress'"),
      `${p} 用的是同一个下载进度实现（不是各写一套）`)
  }
  // 学生端三份办件成品都改成先预览，下载按钮由 FileViewer 接管，不再各自拼 blob 下载
  const evStu = reads('/src/views/EvPass.vue')
  check(!evStu.includes('downloadEvPassPdf') && !evStu.includes('downloadEvPromisePdf') &&
    !reads('/src/views/LeaveApply.vue').includes('downloadLeavePdf'),
    '学生端：申请表、承诺书、请假表不再直接下载，改走 FileViewer 预览')

  const review = reads('/src/views/Review.vue')
  for (const k of ['leave-zip', 'cert-zip']) {
    check(review.includes(`isDownloading(\`${k}-\${`) && review.includes(`runDownload(\`${k}-\${`),
      `审核页：「${k}」这个下载入口接了进度`)
  }
  // 审核页三份办件成品也改成先预览：预览记查看、弹窗下载带 download=1 记下载
  check(review.includes('openLeaveTableViewer(row)') &&
    review.includes('const base = `/api/leaves/${row.id}/pdf`') &&
    review.includes(':download-url="leaveTableViewer.downloadUrl"') &&
    review.includes('`${base}?download=1`'),
  '审核页：请假审批表先预览，弹窗里的下载带 download=1')
  check(review.includes("openEvPassDocViewer(row, 'pass')") &&
    review.includes("openEvPassDocViewer(row, 'promise')") &&
    review.includes(':download-url="evDocViewer.downloadUrl"') &&
    review.includes("isPass ? 'pass-pdf' : 'promise-pdf'"),
  '审核页：电动车申请表、承诺书先预览，下载带 download=1')
  check(review.includes('openCertResultViewer(row, 0)') &&
    review.includes('openCertResultViewer(row, item.index)') &&
    review.includes(':download-url="certResultViewer.downloadUrl"') &&
    review.includes("`/api${documentTypeFor(row).api}/${row.id}/result/${index}`") &&
    review.includes('canPreviewFile(name)'),
  '审核页：证明成品先预览（压缩包直接下），下载带 download=1')
  check(!review.includes('apiDownloadLeavePdf') &&
    !review.includes('downloadEvPassPdf') && !review.includes('downloadEvPromisePdf') &&
    !review.includes('handleDownloadLeavePdf') && !review.includes('downloadEvPassDoc'),
  '审核页：单份成品不再保留直接下载旧入口')
  // 百分比为 0（后端没给总大小）时保留原文案，别把菜单项变成空白
  const certificateSrc = reads('/src/views/Certificate.vue')
  check(certificateSrc.split("? `打包下载 ${downloadPercent}%` : '打包下载'").length - 1 === 2,
    '/src/views/Certificate.vue：依据和成品菜单没有百分比时都显示「打包下载」')
  check(/isDownloading\([^)]*\) && downloadPercent\s*\n?\s*\? `\$\{downloadPercent\}%`/.test(reads('/src/views/Review.vue')),
    '/src/views/Review.vue：没有百分比时显示原文案')
}

console.log('\n▶ 扫描弹窗按叉退出＝取消选图，不保留原图')
{
  const dialog = readFileSync(`${ROOT}/src/components/DocumentScanDialog.vue`, 'utf8')
  const scan = readFileSync(`${ROOT}/src/utils/documentScan.js`, 'utf8')
  const whiten = readFileSync(`${ROOT}/src/composables/useWhitenFile.js`, 'utf8')
  check(dialog.includes('@close="cancelScan"') && !dialog.includes('@close="useOriginal"'),
    '按叉关掉弹窗走取消，不再当成「使用原图」')
  check(dialog.includes('cancelDocumentScan(props.job.id)'), '取消调用 cancelDocumentScan')
  check(dialog.includes('v-if="job.options.crop && !resultUrl" class="scan-note"') &&
    dialog.includes('v-if="job.options.crop && !resultUrl" :disabled="busy" @click="selectFullPage"'),
  '预览效果页隐藏全页按钮与说明，只保留调整选区')
  check(/export function cancelDocumentScan\(id\)[\s\S]{0,300}finish\(current, null\)/.test(scan),
    '取消交回 null（原图交回 job.file）')
  check(scan.includes('finish(current, current?.file)'), '「使用原图」交回原图文件')
  check(scan.includes('return Promise.resolve(file)'), '引擎不可用时退回原图')
  check(scan.includes('finish(job, job.file)'), '准备失败退回原图')
  const evpass = readFileSync(`${ROOT}/src/views/EvPass.vue`, 'utf8')
  check(/if \(!source\)\s*\{[\s\S]{0,160}handleRemove\(file\)/.test(evpass), '行驶证取消后从上传列表撤掉')
  const leave = readFileSync(`${ROOT}/src/views/LeaveApply.vue`, 'utf8')
  check(/if \(!source\)\s*\{[\s\S]{0,120}fileList\.value = \[\]/.test(leave), '请假证明取消后清空列表')
  const cert = readFileSync(`${ROOT}/src/views/Certificate.vue`, 'utf8')
  check(/if \(processed === null\)/.test(cert) && cert.includes('handleRemove(file)'), '证明附件取消后撤掉')
  const ballot = readFileSync(`${ROOT}/src/components/CollectBallot.vue`, 'utf8')
  check(ballot.includes('removeEntry(question, entry)'), '收集图片取消后撤掉那一项')
  check(/if \(whitened === null\) return false/.test(ballot), '收集图片取消时不走上传')
  check(whiten.includes('if (!result)') && whiten.includes('return null'), 'useWhitenFile 取消返回 null')
}

console.log('\n▶ QQ 头像开关：默认照片逻辑，开启后才拉取一次并缓存')
{
  const setting = readFileSync(`${ROOT}/src/components/QqAvatarSetting.vue`, 'utf8')
  const myinfo = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  const api = readFileSync(`${ROOT}/src/api/auth.js`, 'utf8')
  const header = readFileSync(`${ROOT}/src/components/HeaderAvatar.vue`, 'utf8')
  check(setting.includes('打开后将使用个人档案中登记的QQ（'), '文案写明将使用个人档案中登记的 QQ')
  check(setting.includes('el-switch') && setting.includes('刷新头像'), '有开关与刷新按钮')
  check(setting.includes('getQqAvatarSetting') && setting.includes('setQqAvatarSetting') &&
    setting.includes('refreshQqAvatar'), '读取、保存、刷新分别走对应接口')
  check(setting.includes("await userStore.fetchMe()"), '开关或刷新后重新同步顶栏头像')
  check(myinfo.includes('QqAvatarSetting'), '账户设置里挂上 QQ 头像开关')
  check(api.includes("url: '/auth/qq-avatar-setting'") && api.includes("url: '/auth/qq-avatar/refresh'"),
    '前端接入设置与刷新接口')
  check(header.includes('qqFailed.value') && header.includes('props.info.qq_avatar') &&
    header.includes('props.info.avatar'), '未开启时没有 qq_avatar，自动使用个人档案照片')
}

console.log('\n▶ 考勤与签到明细：事后把人移出范围（降级成 N 人、最后一人不可删）')
{
  const att = readFileSync(`${ROOT}/src/views/Attendance.vue`, 'utf8')
  const chk = readFileSync(`${ROOT}/src/components/CheckinDetailDialog.vue`, 'utf8')
  const attApi = readFileSync(`${ROOT}/src/api/attendance.js`, 'utf8')
  const chkApi = readFileSync(`${ROOT}/src/api/checkin.js`, 'utf8')
  check(att.includes('removeAttendanceItem') && att.includes("label=\"操作\""),
    '点名明细有「操作」列与删除入口')
  check(att.includes('此操作不可修改、不可恢复') && att.includes('ElMessageBox.confirm'),
    '点名删除前弹不可恢复确认')
  check(att.includes('范围里最后一位同学不能删除') && att.includes('(detail.items?.length || 0) <= 1'),
    '点名最后一人禁用删除并拦截')
  check(/范围标记会改为「\$\{remaining\}人」/.test(att), '确认文案说明范围标记改成剩余人数')
  check(chk.includes('removeCheckinTarget') && chk.includes("label=\"操作\""),
    '签到明细有「操作」列与删除入口')
  check(chk.includes('此操作不可修改、不可恢复') && chk.includes('ElMessageBox.confirm'),
    '签到删除前弹不可恢复确认')
  check(chk.includes('范围里最后一位同学不能删除') && chk.includes('(detail.targets?.length || 0) <= 1'),
    '签到最后一人禁用删除并拦截')
  check(chk.includes('结算后的出勤状态') && chk.includes('不能再签到'),
    '签到确认文案区分已签 / 未签 / 已结算三种情形')
  check(attApi.includes("url: `/attendance/${recordId}/items/${studentNo}`") &&
    attApi.includes("method: 'delete'"), '前端调用点名移出接口（DELETE）')
  check(chkApi.includes("url: `/checkins/${id}/targets/${studentNo}`") &&
    chkApi.includes("method: 'delete'"), '前端调用签到移出接口（DELETE）')
  check(/export function signCheckin[\s\S]{0,400}?form\.append\('source', 'web'\)/.test(chkApi),
    '签到提交始终带一个表单字段（空 multipart 会被宝塔 WAF 拦成 HTML，整页误显示已结束）')
}

console.log('\n▶ 扫描资源后台静默预加载：不阻塞、不重复下载')
{
  const app = readFileSync(`${ROOT}/src/App.vue`, 'utf8')
  const preload = readFileSync(`${ROOT}/src/utils/scanPreload.js`, 'utf8')
  const preloadWorker = readFileSync(`${ROOT}/src/workers/scanPreload.js`, 'utf8')
  const cdn = readFileSync(`${ROOT}/src/utils/cdn.js`, 'utf8')
  check(app.includes("from '@/utils/scanPreload'") && app.includes('preloadScanAssets()'),
    '入口在页面挂载后调用预加载')
  check(preload.includes("addEventListener('load'") && preload.includes('requestIdleCallback'),
    '等 load 完成并空闲后才开始，不和首屏抢资源')
  check(preload.includes('setTimeout(run, PRELOAD_DELAY)'), '空闲后还再等一会儿')
  check(preload.includes('navigator.connection?.saveData'), '开启省流量模式时跳过')
  check(preload.includes('allCached()'), '已缓存过就不重复下载')
  check(preload.includes('new Worker('), '下载与校验放在独立 Worker，不占主线程')
  check(preload.includes('try {') && preload.includes('catch {') && preload.includes('.catch(() => {})'),
    '任何失败都静默忽略，不影响业务操作')
  check(preloadWorker.includes('fetchCdnAsset(') && !/\bfetch\(/.test(preloadWorker),
    '预加载走同一套 CDN 校验与缓存，不绕过完整性校验')
  check(cdn.includes('export const CACHE') && cdn.includes('export function assetCacheKey'), '缓存名与键抽成共用工具')

  // 触发页：首页、办事中心及四个办件表单、投票收集页、收集分享页
  for (const name of ['Dashboard', 'ServiceCenter', 'LeaveApply', 'EvPass', 'Feedback', 'Certificate', 'Vote'])
    check(app.includes(`'${name}'`), `进入「${name}」时触发预加载`)
  check(app.includes("route.name === 'SharePage'") && app.includes("route.params?.kind === 'collect'"),
    '仅收集分享页触发，投票分享页不触发')
  check(app.includes("watch([() => route.name, () => route.params?.kind], preloadForRoute)"),
    '换页进入目标页时再次尝试触发')
  check(preload.includes('if (inFlight || pending || allDone) return'),
    '正在下载时重复进入不另起一份')
  check(!/WORKER_TIMEOUT/.test(preload), '不设硬超时，弱网慢慢下完而非中途掐掉')
  check(preload.includes('worker?.terminate()') && !preload.includes('cancelDocumentScans'),
    'Worker 与路由无关，换页不终止')

  // 跨 Worker 协调：按资源加锁去重 + 广播进度 + 显式下载优先
  check(cdn.includes('LOCK_PREFIX + asset.path'), '按资源路径加 Web Locks 互斥，避免重复下载')
  check(cdn.includes('EXPLICIT_LOCK') && cdn.includes("mode: 'shared'") && cdn.includes("mode: 'exclusive'"),
    '显式下载持共享锁，预加载等它结束')
  check(cdn.includes('progressListeners') && cdn.includes("type: 'snapshot-request'") &&
    cdn.includes("type: 'progress'"), '等待方订阅广播进度并先要一次快照')
  const scanWorker = readFileSync(`${ROOT}/src/workers/documentScan.js`, 'utf8')
  check(scanWorker.includes('explicit: true'), '扫描 Worker 取资源标记为显式下载')
  check(preloadWorker.includes('waitForExplicitDownloads()'), '预加载每个文件前等显式下载结束')
}

console.log('\n▶ 扫描处理：新增「仅矫正」，只做四角透视裁边')
{
  const dialog = readFileSync(`${ROOT}/src/components/DocumentScanDialog.vue`, 'utf8')
  const worker = readFileSync(`${ROOT}/src/workers/documentScan.js`, 'utf8')
  check(dialog.includes('value="rectify"') && dialog.includes('>仅矫正<'), '弹窗里有「仅矫正」选项')
  check(worker.includes("options.mode === 'rectify'"), 'worker 认得 rectify 模式')
  check(worker.includes('warpAndTrim'), '仅矫正走透视裁边（warpAndTrim），不做色彩增强')
  const block = worker.slice(worker.indexOf("options.mode === 'rectify'"), worker.indexOf("options.mode === 'rectify'") + 900)
  check(block.includes('return') && !block.includes('scanner.scan('),
    '仅矫正提前返回，不进入彩色/灰度/黑白增强管线')
}

console.log('\n▶ 签到明细：活跃期间每 5 秒自动刷新，操作中不能强刷')
{
  const dialog = readFileSync(`${ROOT}/src/components/CheckinDetailDialog.vue`, 'utf8')
  const ticker = readFileSync(`${ROOT}/src/components/RefreshTicker.vue`, 'utf8')
  check(dialog.includes("from '@/components/RefreshTicker.vue'") &&
    /<RefreshTicker[\s\S]{0,160}@refresh="refreshDetail"/.test(dialog) &&
    dialog.includes('pollingActive'),
  '活跃期间在标题旁显示 RefreshTicker 并调用 refreshDetail')
  check(/status === 'ongoing' \|\| detail\.value\.status === 'paused'/.test(dialog),
    '正常时段、宽限期、迟到期及暂停窗口内轮询，未开始和已结束不轮询')
  for (const field of ['loading', 'savingStatus', 'removingBusy', 'extending', 'reminding',
    'downloadingPhotos', 'exportingDetail', 'titleEditing', 'photoViewer.value.visible', 'recordPdf.visible']) {
    check(dialog.includes(field), `刷新阻塞条件包含 ${field}`)
  }
  check(dialog.includes('if (!pollingActive.value || refreshing.value || refreshBlocked.value) return') &&
    dialog.includes('if (!visible.value || detail.value.id !== id || refreshBlocked.value) return'),
  '自动/手动刷新有前置拦截，过期响应也丢弃')
  check(ticker.includes('disabled: Boolean') &&
    ticker.includes('if (props.busy || props.disabled) return'),
  'RefreshTicker 禁用时手动强刷也会被拦截')
}

console.log('\n▶ 请假与电动车：材料入口收进详情窗')
{
  const src = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  const leaveTab = src.slice(src.indexOf('<!-- ============ 请假申请'), src.indexOf('<!-- ============ 电动车通行证'))
  const evTab = src.slice(src.indexOf('<!-- ============ 电动车通行证'), src.indexOf('<!-- ============ 证明开具'))
  check(leaveTab.includes('openLeaveDetail(row)') && !leaveTab.includes('viewLeaveProof(row)') && !leaveTab.includes('showBatchMembers'), '请假行只有详情入口，材料和成员入口已移入窗口')
  check(evTab.includes('openEvDetail(row)') && !evTab.includes('viewEvLicense(row)') && !evTab.includes('openEvCopy('), '电动车行驶证和复印件入口已移入详情')
  const base = { id: 1, student_name: '甲同学', student_no: '2026001', leave_type: '事假', reason: '竞赛', start_at: '2026-12-18 08:00', end_at: '2026-12-19 08:00', created_at: '2026-12-17 08:00', status: 'pending', proof_original_name: '参赛通知.pdf' }
  const showLeave = async row => stripComments((await renderPatchedMany('/src/views/Review.vue', [
    ['const leaveDetailVisible = ref(false)', 'const leaveDetailVisible = ref(true)'],
    ['const leaveDetail = ref(null)', `const leaveDetail = ref(${JSON.stringify(row)})`]
  ], { ElDialog: ElDialogStub })).html)
  const single = await showLeave(base)
  check(single.includes('参赛通知.pdf') && single.includes('竞赛') && !single.includes('成员详情（'), '单人详情显示请假信息及证明，不显示成员区')
  const batch = await showLeave({ ...base, is_batch: true, count: 2, members: [{ student_no: '2026001', student_name: '甲同学' }, { student_no: '2026002', student_name: '乙同学' }] })
  check(batch.includes('成员详情（2 人）') && batch.includes('乙同学') && batch.includes('2026002'), '只有批量代请显示完整成员姓名学号')
}

console.log('\n▶ 电动车审核：管理员按需生成行驶证复印件')
{
  const review = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  const backend = readFileSync(`${ROOT}/../backend/app/api/ev_passes.py`, 'utf8')
  // 按钮只给管理员、且要有行驶证；有单独留存的原图才弹小菜单选哪张
  check(/v-if="userStore\.isAdmin && canCopyLicense\(evDetail\) && evDetail\.license_raw_name"/.test(review),
    '有扫描处理图与原图时出下拉菜单')
  check(review.includes('function canCopyLicense(row)') &&
    review.includes('.pdf$/i.test(row.license_original_name)'),
    '学生上传的是 PDF 行驶证时不给复印件按钮')
  check(review.includes('command="processed"') && review.includes('command="original"'),
    '菜单里能选扫描处理图或原图')
  check(review.includes("@click=\"openEvCopy(evDetail, 'original')\""),
    '只提交了原图时直接拿原图生成')
  check(review.includes('`/api/ev-passes/${row.id}/copy-pdf?source=${source}`'),
    '复印件走 copy-pdf 接口并带上所选来源')
  check(review.includes('电动车行驶证复印件_${dateStr}.pdf'), '下载名带学生姓名与申请日期')
  check(/v-model="evCopyViewerVisible"[\s\S]{0,200}title="电动车行驶证复印件"/.test(review),
    '生成后用 FileViewer 给管理员看（下载按钮在组件上）')
  check(backend.includes('def download_copy_pdf(') &&
    /def download_copy_pdf\([\s\S]{0,900}admin_required/.test(backend),
    '后端接口仅管理员可用')
  check(backend.includes('行驶证是 PDF，不提供复印件'), '后端拒绝为 PDF 行驶证生成复印件')
}

console.log('\n▶ 请假与电动车：承诺语照抄表上原话，各加一条「确认签字」')
{
  // 两个页面默认就停在「提交申请」那个 tab，表单本来就在页面上，不用灌数据
  const leaveDays = async (start, end) => {
    const { html } = await renderPatched('/src/views/LeaveApply.vue',
      `const form = reactive({
  leave_type: '病假',
  start_at: '',
  end_at: '',`,
      `const form = reactive({
  leave_type: '病假',
  start_at: '${start}',
  end_at: '${end}',`)
    return (html.match(/共 [\d.]+ 天/) || [''])[0]
  }
  check(await leaveDays('2026-12-12 09:00', '2026-12-13 00:00') === '共 1 天',
    '请假天数：结束在 0 点算上一天（12日9时-13日0时共1天）')
  check(await leaveDays('2026-12-12 00:00', '2026-12-12 23:00') === '共 1 天',
    '请假天数：12日0时-23时还是一天')
  check(await leaveDays('2026-12-12 01:00', '2026-12-12 12:00') === '共 0.5 天',
    '请假天数：同一天 1时-12时不跨 12 点算半天')
  check(await leaveDays('2026-12-12 12:00', '2026-12-12 18:00') === '共 0.5 天',
    '请假天数：同一天 12时-18时不跨 12 点算半天')
  check(await leaveDays('2026-12-12 09:00', '2026-12-12 13:00') === '共 1 天',
    '请假天数：同一天但跨过 12 点仍按一天')
  const { html: leave, warns: lw } = await render('/src/views/LeaveApply.vue')
  const lh = stripComments(leave)
  check(lh.includes('本人承诺：'), '请假表单上多了「本人承诺」')
  check(lh.includes('1、请假期间保持与班导师和辅导员的联系，请假期满按时返校并办理销假手续。'),
    '第一条与《请假审批表》上的一致（保持联系、期满销假）')
  check(lh.includes('2、请假期间个人人身安全及财产安全责任自负。'),
    '第二条与《请假审批表》上的一致（安全责任自负）')
  check(lh.includes('我确认在请假审批表上签字'), '有「确认在请假审批表上签字」这一项')

  const { html: ev, warns: ew } = await render('/src/views/EvPass.vue')
  const eh = stripComments(ev)
  check(eh.includes('本人承诺申请通行证所对应车辆为本人实际使用') &&
    eh.includes('绝不进行代办、伪造、线上买卖通行证等违反校规的行为'),
    '电动车那句换成了《承诺书》上的原话')
  check(!eh.includes('提交前已与班委联系'), '原来那句自拟措辞已经撤掉')
  check(eh.includes('我确认在承诺书上签字'), '有「确认在承诺书上签字」这一项')

  // 漏挂校验的勾选框等于白摆：不勾也能交上去
  const L = readFileSync(`${ROOT}/src/views/LeaveApply.vue`, 'utf8')
  const E = readFileSync(`${ROOT}/src/views/EvPass.vue`, 'utf8')
  const C = readFileSync(`${ROOT}/src/views/Certificate.vue`, 'utf8')

  // 请假证明已改成选填：不能再挂 required / 必填 validator，否则不传或传了
  // 都会被自动必填规则卡死。管理员另有补录入口。
  check(!L.includes('prop="proof"') && !L.includes("validateField('proof')") &&
    L.includes('label="辅助证明"') && L.includes("appendMaterial(fd, 'proof'"),
    '请假：辅助证明是选填，选填后能正常提交')
  const R = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  check(R.includes('uploadLeaveProof') && R.includes('补证明') &&
    R.includes('handleLeaveProofPicked'),
    '审核页：管理员可以给缺证明的请假补录')

  // 证明开具的依据也改成了选填（原来必填，学生手里没材料就交不上），
  // 并且改名「依据/范本」。星号、必填 validator、validateField 全撤掉；
  // 缺的由管理员在审核页补录，口径跟请假的辅助证明一致
  check(!C.includes('<span class="req-star">*</span>依据/范本') &&
    !C.includes("validateField('attachments')") &&
    !C.includes('validateAttachments') &&
    C.includes('<template #label>依据/范本</template>') &&
    C.includes(':limit="MAX_FILES"'),
    '证明：依据/范本是选填，缺了由管理员后补')
  check(C.includes('const MAX_FILES = 5'), '证明：份数上限放到 5 个')
  check(R.includes('uploadCertificateAttachment') && R.includes('pickCertProof') &&
    R.includes('handleCertProofPicked') && R.includes('const CERT_MAX_FILES = 5'),
    '审核页：管理员可以给缺依据的证明补录')

  // 班委在证明表上什么都做不了：附件、成品、受理、审批全归管理员。
  // 打码（留首尾）在接口里做，前端直接显示后端给的值，不再按角色二次判断
  check(R.includes('仅管理员可操作') &&
    R.includes('{{ row.title }}') && R.includes('{{ row.recipient }}') &&
    !R.includes("'＊＊＊＊'"),
    '审核页：班委看到的是接口打码后的列表，没有任何操作')
  // 依据/范本的查看与下载都收进了「详情」弹窗（仅管理员可见），
  // 行上不再单独开下拉；多附件仍能在弹窗里一次打成 zip
  check(R.includes('downloadCertAttachmentsZip') && R.includes('打包下载') &&
    R.includes('viewCertAttachment(certDetail') && R.includes('downloadCertAttachmentFile'),
    '审核页：多附件可以在详情弹窗里打包成一个 zip 下载')
  // 这两个弹窗里是私事和整班名单，截出去得有主：弹窗内容第一层就压水印
  check(/<el-dialog[^>]*v-model="exportDetailVisible"[\s\S]{0,600}<Watermark :text="watermarkText"/.test(R),
    '审核页：导出详情弹窗带水印')
  check(/<el-dialog[^>]*v-model="certDetailVisible"[\s\S]{0,600}<Watermark :text="watermarkText"/.test(R),
    '审核页：证明详情弹窗带水印')
  // 成品只收 PDF 与压缩包：整包扫描件压成 zip 是常事，裸图片不算正式件
  check(R.includes('accept=".pdf,.zip,.rar,.7z"'),
    '审核页：成品收 PDF 与压缩包')

  for (const f of ['agreed', 'promised', 'signConfirmed']) {
    check(new RegExp(`${f}: mustCheck\\(`).test(L), `请假：${f} 挂了校验`)
  }
  for (const f of ['confirmed', 'signConfirmed']) {
    check(new RegExp(`${f}: \\[\\{ validator: validate`).test(E), `电动车：${f} 挂了校验`)
  }
  check(L.includes('请确认会在请假审批表上签字') && E.includes('请确认会在承诺书上签字'),
    '没勾时提示的是缺哪一项，不是笼统的「请勾选」')

  check(![...lw, ...ew].some((w) => /Failed to resolve (component|directive)/.test(w)),
    '没有未解析的组件/指令')

  // 这几句在手机上都超过一行，而 Element 的复选框默认 nowrap + 死高 32px：
  // 不带上放开折行的那套 class，第二行会被直接裁掉
  const hasWrap = (src, cls) => {
    const blocks = src.match(new RegExp(`\\.${cls}[^{]*\\{[^}]*\\}`, 'g')) || []
    return blocks.some((b) => /white-space:\s*normal/.test(b) && /height:\s*auto/.test(b))
  }
  check((L.match(/class="agree-checkbox"/g) || []).length === 3,
    '请假三个勾选项都挂着 agree-checkbox')
  check(hasWrap(L, 'agree-checkbox'), 'agree-checkbox 放开了 nowrap 和固定高度')
  check((E.match(/class="confirm-item"/g) || []).length === 2,
    '电动车两个勾选项都挂着 confirm-item')
  check(hasWrap(E, 'confirm-item'), 'confirm-item 放开了 nowrap 和固定高度')

  // 没有签字图时先手写：勾上「我确认签字」那一刻就弹，不用等点提交
  for (const [name, src] of [['请假', L], ['电动车', E]]) {
    check(src.includes('<QuickSignDialog ref="signGuard" />'),
      `${name}：页面上挂了签字弹窗`)
    check(/prop="signConfirmed"[\s\S]{0,220}@change="handleSignConfirmedChange"/.test(src),
      `${name}：「我确认签字」的勾选框触发签名检查`)
    check(/async function handleSignConfirmedChange\(value\)[\s\S]{0,180}form\.signConfirmed = false/.test(src),
      `${name}：手写被取消时把勾去掉，不能留下一个假确认`)
    check(src.includes('await signGuard.value?.ensure()'),
      `${name}：提交前再兜底检查一次签字图`)
    const guardAt = src.indexOf('signGuard.value?.ensure()')
    check(guardAt > -1 && guardAt < src.indexOf('submitting.value = true'),
      `${name}：先签完再开始上传材料`)
  }

  const quick = readFileSync(`${ROOT}/src/components/QuickSignDialog.vue`, 'utf8')
  check(quick.includes('getMySignStatus') && quick.includes('if (uploaded) return true'),
    '快捷手签先查 /my-status，已经有图就直接放行')
  check(quick.includes('uploadSignImage') && quick.includes('if (!value) settle(false)'),
    '签完走同一个上传接口；取消则中止提交')
  check(quick.includes('还没有签名，请先手写一张'), '弹窗标题说清楚为什么要签')

  // 真渲染一次：弹窗打开时确实是一块能写的签名板，签名人不是空的
  const { html: quickHtml, warns: qw } = await renderPatched(
    '/src/components/QuickSignDialog.vue',
    'const visible = ref(false)',
    `const visible = ref(true)
  userStore.info = { name: '测试同学', student_no: '2026001' }`,
    { ElDialog: ElDialogStub }
  )
  const qh = stripComments(quickHtml)
  check(qh.includes('请在此处签名') && qh.includes('测试同学') &&
    qh.includes('2026001'), '弹窗打开就是签名板，签名人和学号都对')
  check(!qw.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '快捷手签没有未解析的组件/指令')
}

console.log('\n▶ 报送盖章：复用表单并显示独立文案')
{
  const { html } = await render('/src/views/Certificate.vue', {}, { kind: 'submission' })
  const text = stripComments(html)
  for (const label of ['班级协助向上级单位报送材料或申请加盖上级单位公章，如竞赛材料等', '申请报送', '报送事项', '报送单位', '描述与要求', '备注', '依据/范本', '如：xx学院学生工作部']) {
    check(text.includes(label), `报送表单显示：${label}`)
  }
  check(!text.includes('证明标题') && !text.includes('收文单位') && !text.includes('证明正文'), '报送表单不残留证明字段名')

  const approved = {
    id: 2, title: '竞赛材料报送', recipient: 'xx学院学生工作部', status: 'approved',
    attachments: [{ name: '承诺书.pdf' }, { name: '汇总表.pdf' }],
    results: [{ index: 0, name: '盖章材料.pdf' }],
    created_at: '2026-12-18 12:00:00'
  }
  const renderResults = async (kind) => {
    const { html: resultHtml } = await renderPatchedMany('/src/views/Certificate.vue', [
      ["const activeTab = ref('apply')", "const activeTab = ref('mine')"],
      ['const list = ref([])', `const list = ref(${JSON.stringify([approved])})`]
    ], {}, { kind })
    return stripComments(resultHtml)
  }
  const buttonLabels = (html) =>
    [...html.matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((match) => match[1].replace(/<[^>]+>/g, '').trim())
  const submissionResult = await renderResults('submission')
  const submissionButtons = buttonLabels(submissionResult)
  check(submissionButtons.includes('查看范本（2）') && submissionButtons.includes('办结材料')
    && !submissionButtons.includes('查看依据（2）') && !submissionButtons.includes('查看报送材料'),
    '报送盖章只显示「查看范本」和「办结材料」两个主入口')
  const certificateResult = await renderResults('certificate')
  const certificateButtons = buttonLabels(certificateResult)
  check(certificateButtons.includes('查看依据（2）') && certificateButtons.includes('办结材料')
    && !certificateButtons.includes('查看证明'),
    '证明开具只显示「查看依据」和「办结材料」两个主入口')

  const certificateSrc = readFileSync(`${ROOT}/src/views/Certificate.vue`, 'utf8')
  const template = certificateSrc.slice(0, certificateSrc.indexOf('<script setup>'))
  check(template.includes('<el-dropdown-item divided @click="downloadAttachmentsZip(row)">')
    && (template.match(/downloadAttachmentsZip\(row\)/g) || []).length === 1,
    '依据/范本只有一个打包下载入口，放在多文件下拉菜单里')
  check(template.includes('<el-dropdown-item divided @click="downloadResultsZip(row)">')
    && (template.match(/downloadResultsZip\(row\)/g) || []).length === 1,
    '办结材料只有一个打包下载入口，放在多文件下拉菜单里')
}

console.log('\n▶ 三个办件的顶部说明：办件详情、提交材料、办结材料一套写法')
{
  const PAGES = [
    {
      path: '/src/views/LeaveApply.vue',
      name: '请假',
      intro: '因病因事无法参加课程或集体活动时',
      deadline: '3 个工作日（仅供参考）',
      notice: '本服务仅简化流程，是否准假由学校决定。',
      submitted: '请假证明',
      finished: '请假审批表（PDF）'
    },
    {
      path: '/src/views/EvPass.vue',
      name: '电动车',
      intro: '校内电动自行车通行证补办',
      deadline: '7 个工作日（仅供参考）',
      notice: '本站仅生成信息表',
      submitted: '行驶证（图片或 PDF）',
      finished: '通行证申请表'
    },
    {
      path: '/src/views/Certificate.vue',
      name: '证明开具',
      intro: '开具在读证明、实习介绍信等文书',
      deadline: '7 个工作日（仅供参考）',
      notice: '提交前请先与班委联系',
      submitted: '依据/范本，PDF / 图片 / Word / 压缩包',
      finished: '班委上传的成品（PDF / 压缩包）'
    }
  ]

  for (const p of PAGES) {
    const { html, warns } = await render(p.path)
    const h = stripComments(html)
    check(h.includes('办件详情') && h.includes('提交材料') && h.includes('办结材料'),
      `${p.name}：三段名目都在`)
    check(h.includes(p.notice), `${p.name}：原来那条提示语搬进了「注意事项」—— 没丢`)
    check(h.includes(p.submitted) && h.includes(p.finished),
      `${p.name}：提交材料、办结材料都按实际流程写上了`)
    check(h.includes(p.intro) && h.includes(p.deadline),
      `${p.name}：办件介绍与办结时限都写上了`)
    // 办结时限是承诺不是规矩（实际快慢看班委什么时候看到），三处都得带这四个字
    check(p.deadline.endsWith('（仅供参考）'), `${p.name}：办结时限标了「仅供参考」`)
    // 五项都填齐了，页面上就不该再落占位
    check(!h.includes('未指定'), `${p.name}：办件详情三项 + 两份材料都填齐，无占位`)
    check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
      `${p.name}：没有未解析的组件/指令`)
  }

  // 三页共用同一个组件：各写一份的话，改一次措辞得动三处、还容易漏
  for (const p of PAGES) {
    const src = readFileSync(`${ROOT}${p.path}`, 'utf8')
    check(src.includes("import ServiceIntro from '@/components/ServiceIntro.vue'") &&
      src.includes('<ServiceIntro'),
      `${p.name}：用的是公共组件，不是自己再写一份`)
    check(!/el-alert/.test(src), `${p.name}：原先那条 alert 已经撤干净`)
  }

  // 组件本身：什么都不传时五项全是「未指定」
  const { html: bare } = await render('/src/components/ServiceIntro.vue')
  check((stripComments(bare).match(/未指定/g) || []).length === 5,
    '组件什么都不传时，五个位置都落「未指定」')
}

console.log('\n▶ 页面铺满工作区：不套定宽的壳，宽屏不留空')
{
  // 早先几个页面各自在根节点上套了一层 max-width（请假 860、意见反馈 800、
  // 办事中心 720），后来加的页面都是裸 <div> 直接放 page-card —— 同一个工作区，
  // 点进去有的铺满、有的两边空一大块。根节点上挂类，十有八九就是想给这一页
  // 单独定宽，这里一并钉住。
  const PAGES = ['LeaveApply', 'EvPass', 'Certificate', 'Feedback', 'ServiceCenter']
  for (const name of PAGES) {
    const lines = readFileSync(`${ROOT}/src/views/${name}.vue`, 'utf8').split('\n')
    // <template> 的下一行就是根节点
    check(lines[1].trim() === '<div>',
      `${name}：根节点是裸 <div>，不给这一页单独套定宽的壳`)
    check(lines[2].includes('<div class="page-card"'),
      `${name}：page-card 直接铺在根节点里，宽度跟着工作区走`)
  }

  // 办事中心那四张服务卡：铺满之后若还是 flex 竖着排，宽屏上每张都拉成一条横幅
  //（左边图标、右边箭头，中间一片空白）。得用 auto-fit 的网格，宽屏分列、窄屏一列
  const sc = readFileSync(`${ROOT}/src/views/ServiceCenter.vue`, 'utf8')
  const grid = /\.service-grid\s*\{[^}]*\}/.exec(sc)?.[0] || ''
  check(/display:\s*grid/.test(grid) && /repeat\(auto-fit, minmax\(/.test(grid),
    '办事中心：服务卡是自适应网格，宽屏自动分列')
  check(/@media \(max-width: 768px\)[\s\S]*?\.service-grid\s*\{[^}]*grid-template-columns:\s*1fr/.test(sc),
    '办事中心：手机上定死一列，不挤成两列')
}

console.log('\n▶ 投票与收集：题目数量上限为 200 题')
{
  const pollSrc = readFileSync(`${ROOT}/src/components/PollCreateDialog.vue`, 'utf8')
  const collectSrc = readFileSync(`${ROOT}/src/components/CollectionCreateDialog.vue`, 'utf8')
  check(pollSrc.includes('form.questions.length >= 200') && pollSrc.includes('最多 200 题') &&
    !pollSrc.includes('最多 50 题'), '投票出卷允许最多 200 题')
  check(collectSrc.includes('form.questions.length >= 200') &&
    !collectSrc.includes('form.questions.length >= 50'), '收集出卷允许最多 200 题')
  const { POLL_LETTERS } = await server.ssrLoadModule('/src/utils/poll.js')
  check(pollSrc.includes('q.options.length >= 26') && pollSrc.includes('选项最多 26 个') &&
    collectSrc.includes('question.options.length >= 26') &&
    POLL_LETTERS.length === 26 && POLL_LETTERS[25] === 'Z',
  '选择题选项上限为 26 个（A–Z）')
}

console.log('\n▶ 系统管理：令牌限流展板可吊销令牌、拉黑 IP')
{
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')
  const api = readFileSync(`${ROOT}/src/api/admin.js`, 'utf8')
  check(src.includes('token_active') && src.includes('handleRevokeRateToken') &&
    src.includes('revokeUserToken(row.user_no, Number(row.key))'),
  '令牌行按状态显示吊销操作，调管理员吊销接口')
  check(src.includes('row.banned') && src.includes('row.is_self') &&
    src.includes('handleBlacklistRateIp') && src.includes('minutes: null') &&
    src.includes('fetchIpBans()'),
  'IP 行可一键拉黑进持久封禁区，并刷新上方封禁列表')
  check(api.includes("url: '/admin/rate-limits'") && api.includes("url: '/admin/ip-bans'"),
    '限流展板与 IP 封禁接口均已接入')
}

console.log('\n▶ 系统管理：水印溯源认得电动车申请表与承诺书')
{
  // 同上一节：这块在 tab 正文里，SSR 下不渲染，走源码断言
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')

  const at = src.indexOf("watermarkResult.source_type === 'evpass'")
  check(at > 0, '水印结果有电动车这一支')
  const branch = src.slice(at, at + 1500)
  // 两份共用一个 source_type，到底是哪一份靠后端写好的 file_title 分
  check(branch.includes('watermarkResult.file_title'),
    '这一支直接显示后端写好的标题（「某某的电动车通行证申请表（日期）」）')
  check(branch.includes('watermarkResult.log_matched') &&
    branch.includes("watermarkResult.action === 'download'") &&
    branch.includes('extract-ip') && branch.includes('动作未知'),
    '申请表/承诺书核对到日志就显示下载/在线查看与 IP，核不到显示动作未知')
  check(branch.includes('watermarkResult.message'),
    '核不到时照后端说明说清楚（老文件或按设计不记日志的复印件）')
  const generic = src.indexOf("检测到水印：\n                <strong>", at)
  check(generic > at, '通用那一支（带 log_matched 的）排在它后面')
}

console.log('\n▶ 系统管理：计票报告与选票的水印溯源按访问日志核对')
{
  // 3.0.12 起这两份也写文件访问日志了，原先那句「不写文件访问日志，水印记录的是
  // 导出人和导出时间」已经不对：核对到就该报动作和 IP
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')

  const at = src.indexOf("['poll', 'poll_tally'].includes(watermarkResult.source_type)")
  check(at > 0, '水印结果有选票/计票报告这一支')
  const branch = src.slice(at, at + 1500)
  check(!branch.includes('不写文件访问日志'), '不再写死「计票报告不写文件访问日志」')
  check(branch.includes('watermarkResult.log_matched') && branch.includes("watermarkResult.action === 'download'"),
    '核对到记录时按动作显示「下载 / 在线查看」')
  check(branch.includes('watermarkResult.ip'), '核对到记录时把 IP 也显示出来')
  check(branch.includes('watermarkResult.message'),
    '核不到时用后端那句「从 3.0.12 起才写入文件访问日志」解释，不在前端重写')
}

console.log('\n▶ 系统管理：材料校验按校验码查记录')
{
  // 纸质件没有 PDF 原件可重算摘要，只能反过来查库：输码 → 调出这条记录
  // 应有的样子 → 拿手里的纸逐项对。这块独立在溯源框下面，不掺水印
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')
  const api = readFileSync(`${ROOT}/src/api/admin.js`, 'utf8')

  check(src.includes('材料校验：'), '文件访问日志 tab 里有「材料校验」入口')
  // 名字叫「材料」而不是「选票」：以后还会有别的纸印码，前端别按 kind 写死文案
  check(src.includes('checkLookupResult.data.label')
    && src.includes('checkLookupResult.data.pdf_label')
    && !/data\.kind === 'tally' \?/.test(src),
  '材料的名称与「应有票面/报告」都读后端给的 label，不写死类型')
  check(!src.includes('watermarkResult.check'),
    '校验码不再挂在水印结果里（水印说「谁取的」，校验码说「该长什么样」）')
  check(api.includes("url: '/admin/code-lookup'"),
    '按码查记录有一个接口')

  const lookupAt = src.indexOf('async function handleCodeLookup()')
  check(lookupAt > 0, '有按码查记录的方法')
  const lookupBody = src.slice(lookupAt, lookupAt + 1200)
  check(lookupBody.includes('e.response?.data?.detail'),
    '码抄错、选举已删这类话照抄后端，不在前端另编')

  const pdfAt = src.indexOf('function handleCodeLookupPdf()')
  check(pdfAt > 0, '有取「应有票面」的方法')
  const pdfBody = src.slice(pdfAt, pdfAt + 1200)
  check(pdfBody.includes('codePdfVisible.value = true') &&
    pdfBody.includes('/api/admin/code-lookup/pdf?code='),
    '票面/报告交给内嵌查看器打开，地址由页面拼好')
  check(!src.includes("window.open(url, '_blank')"),
    '不另开新标签页 —— 那边只有浏览器自带的下载和打印')
  check(src.includes('<PdfViewer') && src.includes(':file-url="codePdfUrl"'),
    '票面走内嵌查看器，和「文件公开」同一个组件、同一层可见水印')

  // 「不记名」这一支必须在显示姓名的分支之前判断，否则匿名票也能露出投票人
  const anonAt = src.indexOf('checkLookupResult.data.anonymous')
  check(anonAt > 0 && anonAt < src.indexOf('checkLookupResult.data.owner.name'),
    '不记名投票先挡住，不给投票人')

  // 框里只写这条记录的元信息（第几张、谁投的、何时、算不算有效），勾选不列 ——
  // 谁投了谁得按「查看应有票面」到票面上看，框里堆一排标签反而喧宾夺主
  check(!src.includes('checkLookupResult.data.marks'),
    '框里不列勾选，投了谁按「查看应有票面」看')
  // 按钮自己写着「查看应有票面」，边上再挂一句「对着纸核…」是废话；
  // 副本与原件差在哪（不印导出人那行）也是 PDF 自己的事，不占这几行
  check(!src.includes('对着纸核') && !src.includes('其余与原件一致'),
    '「查看应有票面」按钮边上不挂说明文字')

  // 办件成品（请假审批表 / 电动车两份）：补签字、补意见后旧码仍可查，
  // 但用不同样式展示旧码与当前码；码本身只摆一串号，不带「校验码：」字样或说明
  check(src.includes('class="code-chips"') &&
    src.includes("checkLookupResult.data.outdated ? 'old' : 'current'") &&
    src.includes('checkLookupResult.data.current_code'),
  '办件成品校验码展示旧码与当前码，并按新旧分样式')
  const chipAt = src.indexOf('class="code-chips"')
  const chipBlock = src.slice(chipAt, chipAt + 500)
  check(chipBlock.includes('checkLookupResult.data.code') &&
    !chipBlock.includes('校验码：') && !chipBlock.includes('旧校验码') &&
    !chipBlock.includes('当前校验码') && !chipBlock.includes('说明'),
  '校验码只摆一串号，不加「校验码：」字样或说明')
  check(/checkLookupResult\.data\.outdated[\s\S]{0,80}'outdated'[\s\S]{0,120}'revoked'/.test(src) &&
    /<el-tag[^>]*>\s*已过时\s*<\/el-tag>/.test(src) &&
    src.includes('.code-chip.old') && src.includes('.code-chip.current'),
  '过时版本用不同的样式提示')
  check(/<el-tag[^>]*>\s*已撤销\s*<\/el-tag>/.test(src) &&
    src.includes('.extract-result.revoked') &&
    src.includes('查看应有{{ checkLookupResult.data.pdf_label'),
  '已撤销材料仍可查看应有原件，查询结果标注已撤销')

  // 新旧版本的修改摘要只在「查看应有材料」弹窗里给，查询结果区不堆说明
  const viewer = readFileSync(`${ROOT}/src/components/PdfViewer.vue`, 'utf8')
  check(src.includes(':details="codePdfDetails"') &&
    src.includes('codePdfDetails.value = data?.changes || []') &&
    viewer.includes('details: { type: Array') &&
    viewer.includes('v-if="details.length"') &&
    viewer.includes('v-for="(item, i) in details"') &&
    viewer.includes('.pdf-details'),
  '修改摘要只在查看应有材料弹窗里展示，没有就不占位置')
  check(!src.includes('outdated_notice') && !src.includes('status_notice'),
    '查询结果区不显示额外说明文案')
}

console.log('\n▶ 系统管理：水印溯源认得请假审批表')
{
  // 这块在「文件访问日志」那个 tab 的正文里，SSR 下 tab 正文不渲染 —— 照本节
  // 其它几条的老路子走源码断言
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')

  const leaveBranch = src.slice(src.indexOf("watermarkResult.source_type === 'leave'"))
  check(leaveBranch.length > 0, '水印结果有请假审批表这一支')
  check(leaveBranch.slice(0, 1200).includes('检测到水印：请假审批表'),
    '这一支的措辞是「请假审批表」，不是笼统的「文件」')
  // 请假表的水印时间戳是**下载那一刻**现打的（不像导出是生成时间），措辞必须跟着分
  check(leaveBranch.slice(0, 1200).includes('下载'), '说的是「谁于何时下载的」')
  check(!leaveBranch.slice(0, 1200).includes('不写文件访问日志'),
    '不再解释「为什么没有访问日志」，只显示谁于何时下载')

  // 顺序要紧：这一支必须排在那个通用 v-else 之前，排后面就永远轮不到它
  const at = src.indexOf("watermarkResult.source_type === 'leave'")
  const fallback = src.indexOf('watermarkResult.log_matched', at)
  check(at > 0 && fallback > at, '通用那一支（带 log_matched 的）排在它后面')
}

console.log('\n▶ 系统管理：材料类也写下发记录，核不上时措辞要说得准')
{
  const src = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')
  check(src.includes('const MATERIAL_LOG_SOURCES = ['), '有一份「会写下发记录」的材料清单')
  for (const code of ['certificate', 'leave_proof', 'evpass_license', 'student_remark']) {
    check(src.includes(`'${code}'`), `清单里有 ${code}`)
  }
  // 收集答卷附件一批几十份，明确不记；核不上时同样用后端说明，不能说成「日志丢了」
  check(/const NO_LOG_SOURCES = \['collection'\]/.test(src)
    && /NO_LOG_SOURCES\.includes\(watermarkResult\.source_type\)/.test(src),
  '收集答卷附件不记下发日志，核不上时说「按设计不记」')
  // 材料类核不上时显示后端的解释（过保 / 不是本实例签发），不套用「日志丢了」
  // 签名不过就不能往下报「谁于何时下载」—— 那可能是在冤枉人，单独一支先说不可信
  check(/watermarkResult\.verify_error/.test(src)
    && src.indexOf('watermarkResult.verify_error') < src.indexOf("source_type === 'export'"),
  '签名不过时单独一支说「水印不可信」，排在所有来源分支之前')
  check(/MATERIAL_LOG_SOURCES\.includes\(watermarkResult\.source_type\)/.test(src) &&
    src.includes('{{ watermarkResult.message }}') &&
    src.includes('180 天保留期'),
    '材料类没核到记录时显示后端说明，并说清 180 天保留期')
}

console.log('\n▶ 文件公开：删掉的文件，水印溯源要说得出「它已经没了」')
{
  // 文件公开里的文件被删时，它的查看/下载记录也一并清了。这时再拿一份流出去的
  // PDF 溯源，公告表里查不到那一行、日志里也核不到 —— 若还照旧显示成
  // 「动作未知 + 文件#5」，那个编号此刻已经指不回任何东西了，得换个说法。
  const admin = readFileSync(`${ROOT}/src/views/AdminSecurity.vue`, 'utf8')

  const generic = admin.indexOf('动作未知')
  check(generic > 0, '通用那一支还在（「动作未知」那个兜底）')
  check(admin.includes('watermarkResult.file_deleted'), '通用那一支里分了「文件已删除」')
  // 这一支就一句话：文件没了、记录也没了，编号此刻指不回任何东西，
  // 逐条解释「所以不能确定是查看还是下载」只是废话
  const deletedAt = admin.indexOf('watermarkResult.file_deleted')
  const deletedBranch = admin.slice(deletedAt, deletedAt + 300)
  check(deletedBranch.includes('该文件已被删除'),
    '只说「该文件已被删除」')
  check(!deletedBranch.includes('不能确定是查看还是下载'),
    '不再铺开解释查不到动作')

  // 顺序要紧：这一支得排在「动作未知」**之后**，也就是落在通用分支内部。
  // 提到前面（比如做成 leave / evpass 那几支的兄弟节点）不会报错，
  // 但会把正常文件也拦下来，连标题都不显示了
  check(admin.indexOf('watermarkResult.file_deleted') > generic,
    '「已删除」这一支落在通用分支里，没拦在正常文件前面')

  // 通用分支里那句「核不到」的解释也只留一句，不再逐条交代可能性
  check(admin.includes('日志查找失败，可能已过 180 天保留期'),
    '通用分支只说一句，并写明保留期')

  // 删确认框：删完之后「文件访问日志」里再也查不到这份文件，管理员溯源时只会看到
  // 「已删除」—— 先说清楚，免得事后翻旧账
  const ann = readFileSync(`${ROOT}/src/views/Announcements.vue`, 'utf8')
  const handle = ann.slice(ann.indexOf('async function handleDelete'))
  check(handle.slice(0, 600).includes('查看/下载记录也会一并清理'),
    '删确认框里写明「查看/下载记录也会一并清理」')
}

console.log('\n▶ 首页：统计卡已移除')
{
  const src = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')
  check(!src.includes('stat-card') && !src.includes('stat-label'),
    '四张统计小卡片已移除')
  check(!src.includes('genderChartRef') && !src.includes('性别分布</h3>') && src.includes('最近通知'),
    '首页性别图替换为最近通知')
}

console.log('\n▶ 首页：品牌标签、快捷入口、最新通知')
{
  const src = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')

  // 学院 / 专业两个品牌标签各自判空。**不是拼成一句话再过滤**：SITE 里没配就是空字符串
  // （utils/site.js 明确不做兜底），拼的话两个都空会渲染出一句孤零零的「 · 」
  check(/<span v-if="SITE\.college" class="brand-chip">/.test(src), '学院配了才渲染那个标签')
  check(/<span v-if="SITE\.major" class="brand-chip">/.test(src), '专业配了才渲染那个标签')

  // 首页不再重复摆侧边菜单已有的快捷入口
  check(!src.includes('快捷入口') && !src.includes('quick-card'),
    '首页不再重复展示快捷入口磁贴')

  // 最新通知
  check(/getNotices\(\{ limit: NOTICE_COUNT \}\)/.test(src),
    '通知按条数取，不是取回来再切片（每条都带整篇 Markdown 正文）')
  check(src.includes('class="notice-empty">暂无通知'), '没有通知时保留同尺寸的空卡片')
  check(/v-if="noticesLoading"/.test(src) && src.includes('notice-skeleton-row'),
    '通知还在路上时先占三行骨架，不显示假空状态')
  check(/v-if="userStore\.isLogin && !item\.is_read"/.test(src),
    '未读圆点只在登录时渲染 —— 后端对游客恒返回未读，不判断就是整列红点')
  check(src.includes('/notices?id=${item.id}'),
    '点一条直接定位到那一篇（通知页认 ?id=，见 utils/notice.js）')
  check(/Promise\.allSettled\(/.test(src),
    '生日和通知两路一起发、各自兜异常，不串着等也不连累首页统计')

  // 判据只有一份：侧边菜单改成 import 了，不许再抄回去一份
  // （布局已从 App.vue 拆到 AppLayout.vue，菜单在那里）
  const app = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(/import \{ canSee \} from '@\/utils\/roles'/.test(app), '菜单用的是公共那份 canSee')
  check(!/function canSee\(/.test(app), 'AppLayout 里没有第二份 canSee 实现')

  // 「关于班级」是公开页：路由放行，游客侧栏也看得到入口
  const router = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  const flags = (text) => ({ public: /public: true/.test(text) })
  const aboutAt = router.indexOf("path: '/about'")
  const aboutMeta = (router.slice(aboutAt).match(/meta: \{([^}]*)\}/) || ['', ''])[1]
  check(flags(aboutMeta).public, '关于班级路由不需要登录')
  check(/\{ path: '\/about', title: '关于班级', icon: 'InfoFilled', public: true \}/.test(app),
    '游客的侧边菜单里有「关于班级」')
}

console.log('\n▶ 班级云盘')
{
  const { canSee } = await server.ssrLoadModule('/src/utils/roles.js')
  const disabled = { isLogin: true, info: { role: 'student', archive_enabled: false } }
  const enabled = { isLogin: true, info: { role: 'student', archive_enabled: true } }
  check(!canSee({ path: '/space', archive: true }, disabled),
    '运行维护关闭云盘后，侧栏不再显示入口')
  check(canSee({ path: '/space', archive: true }, enabled),
    '云盘开启时普通学生也能看到入口')

  const routerSrc = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  check(routerSrc.includes("meta: { title: '班级云盘', archive: true }") &&
    /to\.meta\.archive && !userStore\.info\?\.archive_enabled/.test(routerSrc),
  '直链同样受云盘开关保护')
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(layout.includes("{ path: '/space', title: '班级云盘'") &&
    layout.includes('archive: true'), '班级事务菜单使用新名称和开关标记')

  const ready = await renderPatched('/src/views/Space.vue', 'onMounted(prepare)', 'ready.value = true')
  check(ready.html.includes('src="/space/"') && ready.html.includes('title="班级云盘"'),
    '准备完成后用同源 iframe 嵌入班级云盘')
  const deepReady = await renderPatchedMany('/src/views/Space.vue', [
    ['onMounted(prepare)', 'ready.value = true'],
    ['const route = useRoute()', "const route = { query: { path: '公共空间/公告' } }"],
  ])
  const deepUrl = `/space/files/${encodeURIComponent('公共空间')}/${encodeURIComponent('公告')}`
  check(deepReady.html.includes(`src="${deepUrl}"`), '?path= 深链会打开对应云盘目录')
  const spaceLink = await server.ssrLoadModule('/src/utils/spaceLink.js')
  check(spaceLink.spaceFilesUrl('公共空间/公告') === deepUrl &&
    spaceLink.spaceFilesUrl('') === '/space/' &&
    spaceLink.spaceFilesUrl('../秘密') === '/space/',
  '云盘深链会编码目录并拦截 .. 越界路径')
  check(spaceLink.pathnameToSpacePath(deepUrl) === '公共空间/公告' &&
    spaceLink.pathnameToSpacePath('/space/') === '',
  '能从 iframe 当前地址还原目录路径')
  check(spaceLink.buildSpaceDeepLink('公共空间/公告', { origin: 'https://oa.example.com', pathname: '/' })
    === `https://oa.example.com/#/space?path=${encodeURIComponent('公共空间/公告')}`,
  '复制出的目录链接指向 OA 的 /space 路由')
  const failed = await renderPatched(
    '/src/views/Space.vue',
    'onMounted(prepare)',
    "error.value = '班级云盘账号权限尚未完成同步'",
  )
  check(failed.html.includes('班级云盘账号权限尚未完成同步') &&
    !failed.html.includes('<iframe'), '同步失败时显示说明，不进入文件界面')
  const archiveSrc = readFileSync(`${ROOT}/src/views/Space.vue`, 'utf8')
  check(archiveSrc.includes('useRoute()') && archiveSrc.includes('route.query.path') &&
    archiveSrc.includes('openFolderLink') &&
    archiveSrc.includes('contentWindow?.location?.pathname'),
  '云盘页用 ?path= 作为 iframe 目录并能读取当前目录生成链接')
  check(!archiveSrc.includes('archive-toolbar') && !archiveSrc.includes('>复制本目录链接</el-button>'),
    '目录链接入口只在右键菜单里，页面顶部不再占一条工具栏')
  check(archiveSrc.includes('oa-copy-dir-link') && archiveSrc.includes('injectCopyDirAction') &&
    archiveSrc.includes("querySelector('.listing-view-root')") &&
    archiveSrc.includes("addEventListener('contextmenu'") &&
    archiveSrc.includes("item?.dataset?.dir === 'true'") &&
    archiveSrc.includes('复制本目录链接'),
  'Quantum 文件列表右键菜单里注入「复制本目录链接」')
  const injectBlock = archiveSrc.slice(
    archiveSrc.indexOf('const injectCopyDirAction'), archiveSrc.indexOf('const hideForbiddenControls'))
  check(!injectBlock.includes('material-symbols') && !injectBlock.includes("createElement('i')"),
    '右键菜单里的「复制本目录链接」只显示纯文字，不带图标')
  check(archiveSrc.includes('#users-sidebar') &&
    archiveSrc.includes('#systemAdmin-sidebar') &&
    archiveSrc.includes('#shares-sidebar') &&
    archiveSrc.includes('a.person-button[href*="/settings"]') &&
    archiveSrc.includes("icon === 'share'") &&
    archiveSrc.includes('button.logout-button') &&
    archiveSrc.includes('stopImmediatePropagation'),
  '嵌入界面隐藏并拦截 Quantum 设置、用户、系统、API、分享和注销入口')

  const runtimePy = readFileSync(`${ROOT}/../backend/app/services/runtime_config.py`, 'utf8')
  check(runtimePy.includes('"dav_enabled"') &&
    runtimePy.includes('"dav_rate_limit_enabled"') &&
    runtimePy.includes('"dav_rate_limit"') &&
    runtimePy.includes('"dav_ip_rate_limit"'),
  '运维页可单独开关 WebDAV 并配置其限流')
  for (const file of ['nginx.conf', 'nginx.conf.template', 'docker-entrypoint.sh']) {
    const conf = readFileSync(`${ROOT}/${file}`, 'utf8')
    check(conf.includes('proxy_pass http://cloud_drive_gateway;') &&
      conf.includes('client_max_body_size 0;') &&
      conf.includes('proxy_read_timeout 3600s;'),
    `${file}: 云盘代理支持 WebDAV 长连接、大请求与长超时`)
    const davStart = conf.indexOf('location ^~ /space/dav/')
    const davBlock = davStart >= 0 ? conf.slice(davStart, conf.indexOf('\n    }', davStart)) : ''
    check(davBlock.includes('proxy_buffering on;') &&
      davBlock.includes('proxy_buffers 8 64k;') &&
      davBlock.includes('proxy_request_buffering off;'),
    `${file}: WebDAV 响应启用缓冲、上传仍流式转发`)
    check(!conf.includes('gzip_proxied'),
      `${file}: 不给 Quantum 页面响应开 gzip_proxied，避免影响页面注入/修改`)
  }
  for (const file of ['nginx.conf', 'nginx.conf.template']) {
    check(readFileSync(`${ROOT}/${file}`, 'utf8').includes('upstream cloud_drive_gateway'),
      `${file}: 到云盘网关配置了长连接 upstream`)
  }
}

console.log('\n▶ 首页事务空状态与统一快捷入口')
{
  const { html } = await renderPatched('/src/components/DashboardWork.vue', 'onMounted(load)', `
    loading.value = false
  `)
  const src = readFileSync(`${ROOT}/src/components/DashboardWork.vue`, 'utf8')
  check(html.includes('都完成啦，真棒！') && html.includes('暂时没有投票、收集和待补正的申请'), '近期事项显示新的完成提示')
  // 空态文案本身能渲染到，但「查看本周日程」是个 router-link ——
  // 测试桩没装 vue-router，它整段渲染成空注释（同文件里其它链接也都只断源码）
  check(html.includes('今天暂无日程，休息一下~') && src.includes('>查看本周日程<'),
    '今日日程空态保留周日程入口')
  check(src.includes('>我的消息<') && src.includes('>办事中心<')
    && !src.includes('查看消息') && !src.includes('查看申请'),
  '快捷入口统一为消息和办事中心')
}

console.log('\n▶ 分类统计：概览卡点开是哪些人')
{
  // 这一页渲染不了，原因和上一节的 Dashboard.vue 一样：顶层 import echarts，而 zrender
  // 在模块加载时就摸 document（render.mjs 只补了 window，没补 document）。
  // 所以：分组规则抽在 utils/statGroups.js 里**真跑**，页面那点接线只能断源码。
  const { buildRoster, countMinority } = await server.ssrLoadModule('/src/utils/statGroups.js')

  // 边界值都塞进来：职务有 真职务/「无」/空串/null 四种写法，民族有汉族、少数民族和空串。
  // 学号等长，字符串升序排出来就是人眼看的顺序
  const s = (no, name, extra) => ({ id: Number(no), student_no: no, name, ...extra })
  const students = [
    s('001', '甲', { gender: '男', ethnicity: '汉族', political_status: '共青团员', class_position: '班长', league_position: '学研部', is_poor: '否' }),
    s('002', '乙', { gender: '女', ethnicity: '满族', political_status: '群众', class_position: '无', league_position: '无', is_poor: '是' }),
    s('003', '丙', { gender: '男', ethnicity: '回族', political_status: '共青团员', class_position: '', league_position: '', is_poor: '否' }),
    s('004', '丁', { gender: '女', ethnicity: '汉族', political_status: '群众', class_position: null, league_position: null, is_poor: '是' }),
    s('005', '戊', { gender: '男', ethnicity: '回族', political_status: '中共预备党员', class_position: '学习委员', league_position: '学研部', is_poor: '否' }),
    s('006', '己', { gender: '女', ethnicity: '汉族', political_status: '共青团员', class_position: '生活委员', league_position: '文体部', is_poor: '否' }),
    s('007', '庚', { gender: '男', ethnicity: '汉族', political_status: '群众', class_position: null, league_position: '文体部', is_poor: '是' }),
    s('008', '辛', { gender: '女', ethnicity: '满族', political_status: '群众', class_position: '', league_position: '学研部', is_poor: '否' }),
  ]
  /** 名单里的学号按顺序连起来：一次断言「恰好是这些人、就这个顺序」 */
  const nos = (key) => buildRoster(key, students).rows.map((x) => x.student_no).join(',')

  check(nos('male') === '001,003,005,007', '男生名单：只有男生')
  check(nos('female') === '002,004,006,008', '女生名单：只有女生')
  check(nos('league') === '001,003,006', '共青团员名单：只认「共青团员」，预备党员不算团员')

  // 班委/团学会是「有职务」的三张写法里排掉「无」和空串 —— 组名按码点排：
  // 学(5b66) < 班(73ed) < 生(751f)、学(5b66) < 文(6587)
  check(nos('committee') === '005,001,006', '班委任职表：按职务分组，排掉「无」/空串/null')
  check(nos('leagueMember') === '001,005,008,006,007', '团学会名单：按部门分组，同一部门的人挨在一起')
  check(buildRoster('committee', students).rows[0].group === '学习委员', '班委那张的 group 是职务本身')

  check(nos('poor') === '002,004,007', '贫困生名单：只认「是」，「否」不进')
  check(nos('minority') === '003,005,002,008', '少数民族名单：按民族分组，汉族不进，空民族也不进')

  check(buildRoster('committee', students).column === '职务'
    && buildRoster('leagueMember', students).column === '部门'
    && buildRoster('minority', students).column === '民族', '分组卡各自的分组列名')
  check(buildRoster('male', students).column === ''
    && buildRoster('male', students).rows.every((r) => !('group' in r)), '平铺的卡没有分组列')
  check(buildRoster('male', students).rows.every((r) => r.id === Number(r.student_no)),
    '每行都带 id（名单里的「详情」靠它跳学生详情）')
  check(buildRoster('committee', students).title === '班委任职表'
    && buildRoster('minority', students).title === '少数民族名单', '弹窗标题按名单取')

  check(buildRoster(null, students) === null && buildRoster('total', students) === null
    && buildRoster(undefined, students) === null, '没有 key 的卡（总人数）不返回名单 —— 点了不弹窗')
  check(buildRoster('male', [])?.rows.length === 0 && buildRoster('male')?.rows.length === 0,
    '空名单/没给名单也不炸')

  // 卡片上的数字点开必须和弹窗里的条数相等：这里刻意造一份「有两个少数民族、但民族种类
  // 比少数民族人数少」的字典（汉族 4 + 满族 2 + 回族 2），种类数是 3、人数是 4
  const ethDict = {}
  for (const st of students) ethDict[st.ethnicity] = (ethDict[st.ethnicity] || 0) + 1
  const minorityRows = buildRoster('minority', students).rows.length
  check(countMinority(ethDict) === minorityRows && minorityRows === 4,
    `「少数民族人数」卡与弹窗行数相等（${countMinority(ethDict)} = ${minorityRows}，而民族种类数是 ${Object.keys(ethDict).length}）`)
  check(countMinority({ 汉族: 30 }) === 0 && countMinority({}) === 0 && countMinority(undefined) === 0,
    '只有汉族 / 空字典 / 没数据时是 0')

  // 页面接线：这一页渲染不了，只能断源码
  const src = readFileSync(`${ROOT}/src/views/Statistics.vue`, 'utf8')
  const cards = ['总人数', '男生', '女生', '共青团员', '班委', '团学会成员', '贫困生', '少数民族人数']
  check(cards.every((label) => src.includes(`label: '${label}'`)), `八张概览卡都在（${cards.join(' / ')}）`)
  check(!src.includes("label: '民族数'"), '原来那张「民族数」已改名为「少数民族人数」')

  // 「总人数」那张不许有 key：有 key 就会弹出一个没有名单的空弹窗
  const totalLine = src.split('\n').find((l) => l.includes("label: '总人数'")) || ''
  check(!!totalLine && !/key:/.test(totalLine), '「总人数」卡没有 key（保持不可点）')
  const keyed = [['男生', 'male'], ['女生', 'female'], ['共青团员', 'league'], ['班委', 'committee'],
    ['团学会成员', 'leagueMember'], ['贫困生', 'poor'], ['少数民族人数', 'minority']]
  check(keyed.every(([label, key]) => new RegExp(`label: '${label}'[^}]*key: '${key}'`).test(src)),
    '另外七张卡各自指向对的名单（' + keyed.map(([, k]) => k).join(' / ') + '）')

  check(/@click="openRoster\(item\.key\)"/.test(src), '点卡片走 openRoster（key 为空时它自己 return）')
  check(/class="mini-card"[\s\S]{0,200}clickable/.test(src)
    && /\.mini-card\.clickable\s*\{[\s\S]{0,120}cursor:\s*pointer/.test(src),
    '可点的卡有手型光标，看得出能点')
  check(/<el-dialog[^>]*v-model="rosterVisible"[\s\S]{0,400}<Watermark :text="watermarkText" \/>/.test(src),
    '名单弹窗里盖了水印（同「学生详情」那个弹窗）')
  check(/<el-table-column v-if="roster\?\.column" prop="group"/.test(src), '分组卡多一列，平铺的卡没有')
  check(/prop="name" label="姓名"/.test(src) && /prop="student_no" label="学号"/.test(src),
    '名单里是姓名 + 学号')
  check(/max-height="420px"/.test(src), '长名单（团员近三十人）用 max-height 管住弹窗高度')
  check(/goStudentDetail[\s\S]{0,200}path: '\/students', query: \{ open: row\.id \}/.test(src),
    '「详情」跳学生信息页并弹开这个人（那边认 ?open=<id>）')
  check(/studentStore\.fetchAllStudents\(\)/.test(src), '名单走 store 的 fetchAllStudents（一次拉全班，本地分组）')
}

console.log('\n▶ 点名与抽签：头像默认不显示，打开「显示照片」才有')
{
  // 两个弹窗的正文都在 el-dialog 里（SSR 下不渲染），所以给它盖上会渲染正文的桩，
  // 再把弹窗拨到「台上正好有人」的那一步，真渲染一遍看输出里有什么。
  //
  // 夹具里的人**特意带 gaokao_photo**：有照片字段却不默认出图，才证明是开关在管
  // 这件事，而不是照片恰好为空 —— 后者用空字段测会假通过。
  const WHO = "{ id: 1, name: '张三', student_no: '20260000001', gaokao_photo: 'gk.png' }"
  const DIALOG = { ElDialog: ElDialogStub }

  const rollBase = [
    ['const visible = ref(false)', 'const visible = ref(true)'],
    ["const step = ref('scope')", "const step = ref('calling')"],
    ['const queue = ref([])', `const queue = ref([${WHO}])`]
  ]

  // 默认（开关关着）：有照片字段也不出图
  const roll = await renderPatchedMany('/src/components/RollCallDialog.vue', rollBase, DIALOG)
  const rollHtml = stripComments(roll.html)
  check(rollHtml.includes('张三') && rollHtml.includes('20260000001'),
    '点名第二步真渲染出来了（台上的姓名学号都在）')
  check(!rollHtml.includes('<img'), '默认不显示头像')

  // 第一步的开关：「显示照片」常在；「包含请假」只在真有请假的人时出现。
  // 这里把弹窗拨回选范围那一步，分别铺「没人请假」和「有人请假」两种名单
  const scopeBase = [
    ['const visible = ref(false)', 'const visible = ref(true)']
  ]
  const scopeBare = await renderPatchedMany('/src/components/RollCallDialog.vue',
    [...scopeBase, ['const onLeave = ref([])', 'const onLeave = ref([])']], DIALOG)
  const bareHtml = stripComments(scopeBare.html)
  check(bareHtml.includes('显示照片'), '「显示照片」开关一直在')
  check(!bareHtml.includes('包含请假'), '没人请假时不出现「包含请假」')

  const scopeLeave = await renderPatchedMany('/src/components/RollCallDialog.vue',
    [...scopeBase,
      ['const onLeave = ref([])',
        "const onLeave = ref([{ student_no: '20260000002', student_name: '李四', leave_type: '事假' }])"]
    ], DIALOG)
  check(stripComments(scopeLeave.html).includes('包含请假'), '有人请假时「包含请假」出现')

  // 打开「显示照片」：出图，且走的是带鉴权的照片接口、type 取自备证件照
  const rollPhoto = await renderPatchedMany('/src/components/RollCallDialog.vue', [
    ...rollBase,
    ['const showPhoto = ref(false)', 'const showPhoto = ref(true)']
  ], DIALOG)
  const photoHtml = stripComments(rollPhoto.html)
  check(photoHtml.includes('<img'), '打开开关后头像真出现了')
  check(photoHtml.includes('/api/students/1/photo?type='), '头像走带鉴权的照片接口')

  // 抽签台上仍然不显示头像（那条产品决定没变）
  const draw = await renderPatchedMany('/src/components/DrawDialog.vue', [
    ['const visible = ref(false)', 'const visible = ref(true)'],
    ["const step = ref('setup')", "const step = ref('drawing')"],
    ["const mode = ref('batch')", "const mode = ref('one')"],
    ['const latest = ref(null)', `const latest = ref(${WHO})`]
  ], DIALOG)
  const drawHtml = stripComments(draw.html)
  check(drawHtml.includes('张三') && drawHtml.includes('20260000001'),
    '抽签「点一回取一个」真渲染出来了（台上的姓名学号都在）')
  check(!drawHtml.includes('<img'), '抽签台上没有头像')

  // 源码兜底：抽签那边不许有照片相关的任何东西（防止哪天把头像块搬过去）
  const drawSrc = readFileSync(`${ROOT}/src/components/DrawDialog.vue`, 'utf8')
  check(!drawSrc.includes('<img') && !drawSrc.includes('gaokao_photo') && !drawSrc.includes('/photo')
    && !drawSrc.includes('.dr-photo') && !drawSrc.includes('.dr-img')
    && !drawSrc.includes('.dr-placeholder'),
    'DrawDialog.vue 里没有图片、照片接口和头像块的样式')
}

console.log('\n▶ 共青团员：点名能选、出卷能筛，判据只有一份')
{
  const { pickByScope, isLeagueMember } = await server.ssrLoadModule('/src/utils/roster.js')

  // 边界值都塞进来：空串、整个字段缺失，还有「中共预备党员」—— 它带「党员」二字，
  // 写成 includes('团员') 之类会把「预备党员」也算进去，这条就是拦那种写法
  const st = (no, ps) => ({
    id: Number(no),
    student_no: no,
    name: no,
    ...(ps === undefined ? {} : { political_status: ps })
  })
  const roster = [
    st('001', '共青团员'),
    st('002', '群众'),
    st('003', '共青团员'),
    st('004', '中共预备党员'),
    st('005', ''),
    st('006', undefined)
  ]
  const nos = (list) => list.map((s) => s.student_no).join(',')

  check(nos(pickByScope(roster, '共青团员')) === '001,003',
    '点名选「共青团员」只出团员：群众 / 预备党员 / 空 / 整个字段没有的都不进')
  check(isLeagueMember(null) === false && isLeagueMember(undefined) === false,
    '判据对 null / undefined 不炸（名单里字段可能是空的）')
  check(nos(pickByScope(roster, '全班')) === '001,002,003,004,005,006'
    && nos(pickByScope(roster, '男生')) === '',
    '加了这一条没有影响原有的「全班」和按性别的两个范围')

  // 统计页那张团员卡必须和点名、出卷是同一批人 —— 哪边单独重写一遍判据，这条会红
  const { buildRoster } = await server.ssrLoadModule('/src/utils/statGroups.js')
  check(nos(buildRoster('league', roster).rows) === '001,003',
    '分类统计的共青团员名单与点名/出卷共用同一个判据')

  // 点名第一步真渲染：按钮上的人数按政治面貌现算
  const DIALOG = { ElDialog: ElDialogStub }
  const TWO = '{ id: 1, student_no: "001", name: "甲", political_status: "共青团员" },'
    + '{ id: 2, student_no: "002", name: "乙", political_status: "群众" }'
  const roll = await renderPatchedMany('/src/components/RollCallDialog.vue', [
    ['const visible = ref(false)', 'const visible = ref(true)'],
    ['const roster = ref([])', `const roster = ref([${TWO}])`]
  ], DIALOG)
  const rollHtml = stripComments(roll.html)
  check(rollHtml.includes('共青团员（1）'),
    '点名第一步真渲染出团员按钮，人数只算团员（两个人里一个）')
  check(rollHtml.includes('全班（2）'), '同一次渲染里「全班」还是两个人，没被带偏')

  // 点了会发生什么 SSR 测不到（事件不进 HTML），只能断源码
  const rollSrc = readFileSync(`${ROOT}/src/components/RollCallDialog.vue`, 'utf8')
  check(/@click="startCall\('共青团员'\)"/.test(rollSrc),
    '这个按钮按「共青团员」这个范围点名 —— 范围名会原样写进考勤记录')

  // 出卷弹窗的「仅团员」：和「仅班委」并排，用的是同一份判据
  const pollSrc = readFileSync(`${ROOT}/src/components/PollCreateDialog.vue`, 'utf8')
  check(pollSrc.includes('>仅团员<'), '出卷「有权表决的人」多了一枚「仅团员」')
  check(/roster\.value\.filter\(isLeagueMember\)/.test(pollSrc),
    '「仅团员」调的是共用判据，不是在这儿再比一遍「共青团员」四个字')
  check(/import \{[^}]*isLeagueMember[^}]*\} from '@\/utils\/roster'/.test(pollSrc),
    '判据是从 utils/roster.js 引进来的，不是本地又定义了一个')

  // 后端得把政治面貌带出来，否则上面这个判据没有数据可判
  const pollsApi = readFileSync(`${ROOT}/../backend/app/api/polls.py`, 'utf8')
  check(/"political_status": student\.political_status/.test(pollsApi),
    '出卷名单接口回填每个人的政治面貌')
  const pollSchema = readFileSync(`${ROOT}/../backend/app/schemas/poll.py`, 'utf8')
  check(/class PollRosterItem[\s\S]{0,500}political_status/.test(pollSchema),
    'PollRosterItem 里有 political_status 字段')
}

console.log('\n▶ 投票页盖水印：整页 + 两个弹窗')
{
  const voteSrc = readFileSync(`${ROOT}/src/views/Vote.vue`, 'utf8')
  const { html } = await render('/src/views/Vote.vue')
  const { SITE } = await server.ssrLoadModule('/src/utils/site.js')

  // 水印字样是 encodeURIComponent 塞进 SVG 再当背景图的，中文在 HTML 里是 %XX，
  // 所以断言也得编码后再比 —— 直接 includes('示例班') 永远为假
  check(html.includes(encodeURIComponent(SITE.shortName)),
    '整页真渲染出一层水印（字样「当前登录人@班级」，SSR 里没登录态所以是「未知用户」）')
  const wmSrc = readFileSync(`${ROOT}/src/composables/useWatermark.js`, 'utf8')
  check(/computed\(/.test(wmSrc) && /userStore\.info\?\.name/.test(wmSrc),
    '水印姓名跟着异步登录态更新，不会一直停在「未知用户」')
  check((html.match(/class="watermark"/g) || []).length === 1,
    '页面上只铺一层：弹窗没打开，水印不该跟着混进来')

  check(/<div class="vote">[\s\S]{0,300}?<Watermark/.test(voteSrc), '水印放在根容器第一行')
  check(/\.vote \{[\s\S]{0,120}?position: relative/.test(voteSrc),
    '根容器是 position: relative —— 水印是 absolute，没有定位基准会铺到整页之外')

  // 投票答卷现在是整页分享页；结果/名单弹窗仍留在列表页。两处的字样必须同一份
  const shareVoteSrc = readFileSync(`${ROOT}/src/views/share/ShareVote.vue`, 'utf8')
  check(/<Watermark :text="watermarkText" \/>/.test(shareVoteSrc),
    '整页答卷盖了水印（投过之后这里会回显「我投了什么」）')
  check(/<Watermark :text="watermarkText" \/>\s*<div v-loading="resultLoading"/.test(voteSrc),
    '结果/名单弹窗盖了水印（名单里是「谁投了、谁还没投」）')
  check(/import \{ useWatermark \} from '@\/composables\/useWatermark'/.test(voteSrc),
    '水印字样用的还是那份共用的 composable，没有在页面里另写一套')
}

console.log('\n▶ 应当选的候选人：末位同票一起当选，但没被挤掉的同票不能报成并列')
{
  // 判定在 utils/poll.js 的纯函数里，**真跑它**。在 SSR 出来的 HTML 里断不出来：
  // 这块要投票结束、结果可见才有数据，渲染一次拿不到
  const { electedList } = await server.ssrLoadModule('/src/utils/poll.js')
  const C = (name, agree, percent = 70) => ({ name, agree, percent })
  const names = (r) => r.list.map((c) => c.name).join(',')
  const tiedNames = (r) => r.list.filter((c) => c.tie).map((c) => c.name).join(',')

  // 用户报的用例：A15 B15 C14 D13 选 3 人 → A、B、C，D 差一票落选。
  // 15 票的并列全在名额内、C 正好填满最后一个名额，一个名次都不含糊，不能报并列
  const plain = electedList([C('A', 15), C('B', 15), C('C', 14), C('D', 13)], 3)
  check(names(plain) === 'A,B,C', 'A15 B15 C14 D13 选 3 人是 A、B、C，D 落选')
  check(plain.tieNote === '' && tiedNames(plain) === '',
    '名额内同票不报并列（都当选了，没有需要人工裁的名字）')

  // 三人打成一片、正好占满名额：同样不该报
  const exact = electedList([C('A', 15), C('B', 15), C('C', 15), C('D', 13)], 3)
  check(names(exact) === 'A,B,C' && exact.tieNote === '',
    '三人同票占满 3 个名额也不报并列')

  // 同票跨过名额边界才报：B/C/D 三人同为 14 票，抢剩下的 2 个名额
  const cross = electedList([C('A', 15), C('B', 14), C('C', 14), C('D', 14)], 3)
  check(names(cross) === 'A,B,C,D', '同票跨边界时并列的一起进名单，不偷偷切掉第 4 名')
  check(tiedNames(cross) === 'B,C,D', '并列的整组都打标记，不只标末位那一个')
  check(/^第 2 名起有 3 人同为 14 票（B、C、D）/.test(cross.tieNote),
    '提示按「第几名起」说，而不是含混的「末位」')

  // 五个人挤在末位：人数和名字都要对，名字多了要截断
  const many = electedList(
    [C('A', 10), C('B', 9), C('C', 7), C('D', 7), C('E', 7), C('F', 7), C('G', 7)], 3)
  check(names(many) === 'A,B,C,D,E,F,G' && tiedNames(many) === 'C,D,E,F,G',
    '5 人末位同票：名单收全，并列标记也收全')
  check(/第 3 名起有 5 人同为 7 票/.test(many.tieNote) && /多于应选 3 名/.test(many.tieNote),
    '5 人并列时提示里的名次和人数都对')
  // 前两名稳、后面 8 人同票：名字只列五个，剩下的报人数
  const wide = electedList(
    [C('A', 10), C('B', 9), ...['C', 'D', 'E', 'F', 'G', 'H', 'I', 'J'].map((n) => C(n, 6))], 3)
  check(/第 3 名起有 8 人同为 6 票（C、D、E、F、G 等 8 人）/.test(wide.tieNote),
    '并列的人太多时只列前五个，剩下的报人数 —— 否则提示语铺满一行')

  // 全员同票：没有名次可言，说法要换
  const all = electedList([C('A', 5), C('B', 5), C('C', 5)], 2)
  check(/^全部 3 人同为 5 票，无法按票数区分名次/.test(all.tieNote),
    '全员同票时不说「末位」，直接说无法区分名次')

  // 候选人比名额少、名额没配
  const few = electedList([C('A', 3), C('B', 2)], 5)
  check(names(few) === 'A,B' && few.tieNote === '', '候选人不足名额时全当选，不报并列')
  check(electedList([C('A', 3)], 0) === null && electedList([], 3) === null,
    '名额没配或没有候选人时给 null，界面不出这块')

  // 同意率不过半的人即使票数靠前也要点出来
  const low = electedList([C('A', 9, 40), C('B', 8, 80)], 1)
  check(/A（40%） 同意率不足 50%/.test(low.lowNote), '同意率不足 50% 的当选者要点名')

  // 同票按选票上的顺序排：名字给的是乱序，输出要还原成票面次序
  const order = electedList([C('B', 9), C('A', 9), C('C', 9)], 2)
  check(names(order) === 'B,A,C', '同票按选票上的顺序排，不按字母表')

  // 卡片长在「票数」标签页里、票数表格之前：先看结论再看明细。放在标签页外面
  // 会同时出现在「名单」页，那页是看谁投了票的，跟当选与否没关系
  const voteSrc = readFileSync(`${ROOT}/src/views/Vote.vue`, 'utf8')
  check(/<el-tab-pane label="票数" name="tally">[\s\S]{0,1200}?class="vt-elected"[\s\S]{0,1200}?<el-table :data="ballotResult\.candidates"/.test(voteSrc),
    '应当选的候选人卡片在「票数」标签页内，且排在票数表格之前')
}

console.log('\n▶ 投票能编辑：标题描述随时改，题目只在没开始时能改')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const pollSrc = src('/src/components/PollCreateDialog.vue')

  // 「详情填进表单」那一段映射（formFromPoll）是纯函数，**真跑它**。
  // 不能在渲染结果里断：SSR 下 el-input 只输出 placeholder、不输出 value（实测过），
  // 所以「标题填回来了没有」在 HTML 里根本看不见 —— 断它只会断到假的东西
  const { formFromPoll, blankForm, blankQuestion } =
    await server.ssrLoadModule('/src/utils/poll.js')

  const DETAIL = (status) => ({
    id: 7, title: '关于班服的表决', description: '先看看款式', anonymous: false,
    status, start_at: '2026-11-01T08:00:00', end_at: '2026-11-02T20:00:00', target_count: 38,
    questions: [
      { id: 11, sort: 0, title: '你赞成哪一款？', multiple: false, max_choices: 1,
        options: ['A 款', 'B 款'], my_choices: [], tallies: null }
    ]
  })

  // ---------- 详情 → 表单（真跑） ----------
  const f = formFromPoll(DETAIL('pending'))
  check(f.title === '关于班服的表决', '标题填回来了')
  check(f.description === '先看看款式', '描述填回来了')
  // 这条是这一节最该钉住的：详情回的是 ISO 串，picker 的 value-format 是
  // 'YYYY-MM-DD HH:mm'，中间那步格式化一旦没了，两个时间栏就都是空的
  check(f.start_at === '2026-11-01 08:00' && f.end_at === '2026-11-02 20:00',
    '起止时间转成了 picker 认的格式（ISO 串原样塞进去这一栏会是空的）')
  check(f.questions.length === 1 && f.questions[0].title === '你赞成哪一款？',
    '题干填回来了')
  check(JSON.stringify(f.questions[0].options) === JSON.stringify(['A 款', 'B 款']),
    '选项填回来了，而且原顺序不动')
  check(f.questions[0].multiple === false && f.questions[0].max_choices === 1,
    '单选题的「最多选几项」固定是 1')
  check(f.targets.length === 0, '不带表决范围（范围改不了，选中的名单也不该被回填）')

  // 填空题、脏数据和兜底
  const multi = formFromPoll({ questions: [{ title: 'q', multiple: true, max_choices: 9, options: ['a', 'b'] }] })
    .questions[0]
  check(multi.multiple && multi.max_choices === 2,
    '「最多选几项」超过选项数就夹回选项数（照抄组件里 removeOption 的口径）')
  check(formFromPoll({ questions: [{ title: 'q', multiple: true, options: ['a', 'b', 'c'] }] })
    .questions[0].max_choices === 2, '多选没给 max_choices 时默认 2')
  check(formFromPoll({ questions: [{ title: 'q', multiple: false, max_choices: 3, options: ['a', 'b'] }] })
    .questions[0].max_choices === 1, '单选就算库里存着别的数，也一律按 1 来')
  check(JSON.stringify(formFromPoll({ questions: [{ title: 'q', options: [] }] })
    .questions[0].options) === JSON.stringify(['', '']), '选项为空时补两个空框，不然没法输入')
  check(formFromPoll({ questions: [] }).questions.length === 1,
    '详情里一道题都没有时补一道空题，弹窗不能是空的')
  check(formFromPoll({ start_at: null, end_at: '' }).start_at === '',
    '时间缺失给空串，不能是 formatDateTime 那个「-」（picker 里会显示成一个破折号）')

  // blankForm / blankQuestion：出卷和编辑共用同一份「空表单」定义
  check(blankForm().questions.length === 1, '空表单自带一道题')
  check(blankQuestion().max_choices === 1 && blankQuestion(true).max_choices === 2,
    '空题的选项数跟着单选/多选走')
  check(/Object\.assign\(form, blankForm\(\), formFromPoll\(poll\)\)/.test(pollSrc),
    'openForEdit 用的是这段纯函数（拿详情拼表单只有这一处实现）')

  // ---------- 未开始：题目能改（这一半是渲染接线） ----------
  // 通用的 ElDialogStub 不渲染 title 这个 prop，而这节要断「标题切没切」——
  // 就地补一个把它渲出来的，比去 grep 源码 :title 那句结实
  const DialogWithTitle = {
    name: 'DialogWithTitle',
    props: { modelValue: Boolean, title: String },
    setup(props, { slots }) {
      return () => (props.modelValue
        ? h('div', [h('div', props.title), slots.default?.(), slots.footer?.()])
        : null)
    }
  }
  /** 打开编辑态：openForEdit 是父组件调用的，SSR 里没人调，干脆在 setup 里补一句 */
  async function editMode(status) {
    const r = await renderPatchedMany('/src/components/PollCreateDialog.vue', [
      ['defineExpose({ open, openForEdit })',
        `openForEdit(${JSON.stringify(DETAIL(status))})\n` + 'defineExpose({ open, openForEdit })']
    ], { ElDialog: DialogWithTitle })
    return stripComments(r.html)
  }

  /** 某个 placeholder 的输入框那一整个标签（要按属性名判 disabled 就只能看整条） */
  function inputTag(html, placeholder) {
    return (html.match(/<(?:input|textarea)[^>]*>/g) || [])
      .find((t) => t.includes(`placeholder="${placeholder}"`)) || ''
  }

  const draft = await editMode('pending')
  check(draft.includes('编辑投票'), '弹窗标题切成「编辑投票」')
  check(draft.includes('保存修改'), '按钮切成「保存修改」')
  check(!/\sdisabled/.test(inputTag(draft, '题干，例如：你赞成哪一款班服？')),
    '没开始：题干能改')
  check(!draft.includes('已开始，题目不能改了'), '没开始：不挂「题目不能改」的说明')
  check(draft.includes('共 38 人 · 不能改'), '表决范围只显示人数')
  check(!draft.includes('仅团员'), '编辑时整块名单不渲染（范围本来就改不了，也不用拉）')

  // ---------- 已开始：题目锁住，标题描述还能改 ----------
  const started = await editMode('open')
  check(/\sdisabled/.test(inputTag(started, '题干，例如：你赞成哪一款班服？')),
    '已开始：题干是只读的')
  check(/\sdisabled/.test(inputTag(started, '选项 1')), '已开始：选项也是只读的')
  check(started.includes('已开始，题目不能改了'), '已开始：挂出为什么不能改')
  check(!/\sdisabled/.test(inputTag(started, '例如：关于班服款式的表决')),
    '已开始：**标题照样能改**（封的是题目，不是整场投票）')
  check(!/\sdisabled/.test(inputTag(started, '选填。写清背景或注意事项')),
    '已开始：描述照样能改')

  // ---------- 提交那一下 ----------
  check(/if \(!startedLocked\.value && form\.mode === 'questionnaire'\)[\s\S]{0,80}payload\.questions = buildQuestions\(\)/.test(pollSrc),
    '题目锁着时**一个字都不传 questions** —— 后端只在收到它时才替换，已开始带了会被 400')
  check(/await updatePoll\(editingId\.value, payload\)/.test(pollSrc), '编辑走 updatePoll')
  check(/defineExpose\(\{ open, openForEdit \}\)/.test(pollSrc), 'openForEdit 暴露给父组件')
  check(/const emit = defineEmits\(\['saved'\]\)/.test(pollSrc),
    '出卷和编辑发同一个 saved：父组件一律重拉列表')

  // ---------- 入口 ----------
  const voteSrc = src('/src/views/Vote.vue')
  check(/<el-dropdown-item command="edit">编辑<\/el-dropdown-item>/.test(voteSrc),
    '管理下拉里多了「编辑」')
  check(/command === 'edit'[\s\S]{0,80}?handleEdit\(row\)/.test(voteSrc), '「编辑」分发到 handleEdit')
  check(/async function handleEdit[\s\S]{0,300}?openForEdit\(await getPoll\(row\.id\)\)/.test(voteSrc),
    '编辑前先拉一次详情（列表行里没有题目）')
  check(/@saved="handleSaved"/.test(voteSrc), '保存后父组件重拉列表')

  const voteApi = src('/src/api/vote.js')
  check(/export function updatePoll[\s\S]{0,400}?method: 'patch'/.test(voteApi),
    'updatePoll 走 PATCH')

  // ---------- 后端 ----------
  const pollsPy = src('/../backend/app/api/polls.py')
  check(/@router\.patch\("\/\{poll_id\}"/.test(pollsPy), '后端有 PATCH /api/polls/{poll_id}')
  // 状态是上面算好一次的 `status`（记名那段也用它），不再在题目这里现算一遍
  check(/status != STATUS_PENDING[\s\S]{0,400}?题目改不了/.test(pollsPy),
    '题目只在未开始时能换，否则回一句中文原因（不是 422 的数组）')
  // 窗口 800：update_poll 光是 docstring 就五百来字，卡太紧会因为「注释写长了」而红
  check(/def update_poll[\s\S]{0,800}?_load_manageable\(db, poll_id, user, is_admin\(user\)\)/
    .test(pollsPy), '编辑走的是「我能管」那道闸，越权一律 404')
  check(/_check_questions\(data\.questions\)/.test(pollsPy),
    '替换题目复用出卷那份校验，没有另写一套')
}

console.log('\n▶ 出卷能复用旧卷子：只搬题目，其余重新填')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const pollSrc = src('/src/components/PollCreateDialog.vue')

  // 映射和「编辑填回表单」共用一段，真跑它
  const { questionsFromPoll, formFromPoll, hasQuestionContent, blankQuestion } =
    await server.ssrLoadModule('/src/utils/poll.js')

  const OLD = () => ({
    id: 9, title: '上一场表决', status: 'closed', anonymous: true,
    start_at: '2026-10-01T08:00:00', end_at: '2026-10-02T20:00:00',
    questions: [
      { id: 1, title: '旧题一', multiple: false, max_choices: 1, options: ['甲', '乙'] },
      { id: 2, title: '旧题二', multiple: true, max_choices: 9, options: ['A', 'B', 'C'] }
    ]
  })

  const old = OLD()
  const qs = questionsFromPoll(old)
  check(qs.length === 2 && qs[0].title === '旧题一' && qs[1].title === '旧题二',
    '旧卷子里的题一道道搬过来')
  check(qs[1].multiple && qs[1].max_choices === 3,
    '「最多选几项」超过选项数就夹回选项数，和编辑走同一段映射')
  check(JSON.stringify(qs[0].options) === JSON.stringify(['甲', '乙']),
    '选项原样照抄，顺序不动')
  qs[0].options[0] = '改过'
  check(old.questions[0].options[0] === '甲',
    '复制出来的是深拷贝：复用后接着改，不会动到原来那场投票')
  check(questionsFromPoll({ questions: [] }).length === 1,
    '旧卷子一道题都没有时回一道空题，弹窗不会空着')

  check(JSON.stringify(formFromPoll(OLD()).questions) === JSON.stringify(questionsFromPoll(OLD())),
    '「编辑」和「复用」用的是同一段映射，没有各写一套')
  check(formFromPoll(OLD()).title === '上一场表决',
    '复用不影响编辑：formFromPoll 照旧把标题带回来（复用时只取它的 questions）')

  // 要不要先确认覆盖：空题不算填过
  check(!hasQuestionContent([blankQuestion()]), '刚打开时的空题不算填过，直接复制不打扰')
  check(hasQuestionContent([{ ...blankQuestion(), title: '敲了一半' }]),
    '题干填过就要先确认')
  check(hasQuestionContent([{ ...blankQuestion(), options: ['甲', ''] }]),
    '只填了选项也算填过')
  check(hasQuestionContent([blankQuestion(), blankQuestion()]),
    '多加了一道题也算填过')

  // ---------- 组件接线（SSR 渲不到弹窗正文，只能断源码） ----------
  check(/<div v-if="!isEdit" class="pc-reuse">/.test(pollSrc),
    '复用入口只在出卷时出现 —— 编辑时题目本来就在表单里')
  check(pollSrc.includes('从之前的投票复制题目（可选）'), '下拉框写明了这是干什么的')
  const pollReuseBlock = pollSrc.slice(
    pollSrc.indexOf('class="pc-reuse"'),
    pollSrc.indexOf('<template v-if="form.mode === \'questionnaire\'">')
  )
  check(!pollSrc.includes('表决范围也会一起复制') && !pollSrc.includes('reuseTip') &&
    !pollReuseBlock.includes('pc-tip'),
  '复用框下方不再放说明文案')
  check(/getPolls\(\{ page: 1, page_size: 100 \}\)/.test(pollSrc),
    '拉可见的投票列表（100 是列表接口的上限）')
  check(/question_count > 0 \|\| p\.candidate_count > 0/.test(pollSrc),
    '没有题目也没有候选人的投票不列出来')
  check(/await getPoll\(id\)[\s\S]{0,220}?form\.questions = questionsFromPoll\(detail\)/.test(pollSrc),
    '列表行里没有题目，选中后拉详情，替换 questions')

  const reuseFn = (pollSrc.match(/async function reuseQuestions[\s\S]*?\n}/) || [''])[0]
  check(/hasQuestionContent\(form\.questions\)/.test(reuseFn) && /ElMessageBox\.confirm/.test(reuseFn),
    '当前题目有内容时先确认，覆盖不可撤销')
  check(/getBallots\(id\)/.test(reuseFn) && /scopeFromRows\(/.test(reuseFn) &&
    /form\.targets = targets/.test(reuseFn),
  '能管理的旧投票：表决范围也一起带过来，并按当前名单过滤')
  check(!/form\.(title|description|start_at|end_at|anonymous)\s*=/.test(reuseFn),
    '复用不动标题、时间和记名方式')

  // 选票模式同样能复用：候选人和选票配置跟着搬
  const { ballotFromPoll, hasBallotContent, blankBallot } =
    await server.ssrLoadModule('/src/utils/poll.js')
  const OLD_BALLOT = () => ({
    org_name: '旧单位',
    ballot_title: '旧选票',
    subtitle: '按姓氏笔画',
    instructions: '旧说明',
    max_winners: 2,
    writein_slots: 1,
    candidates: [{ id: 1, name: '甲' }, { id: 2, name: '乙' }, { id: 3, name: '丙' }]
  })
  const copied = ballotFromPoll(OLD_BALLOT())
  check(copied.candidates.length === 3 && copied.candidates[0].name === '甲' &&
    copied.max_winners === 2 && copied.ballot_title === '旧选票' &&
    copied.instructions === '旧说明',
  '选票复用时候选人和配置原样搬过来')
  copied.candidates[0].name = '改过'
  check(OLD_BALLOT().candidates[0].name === '甲',
    '选票也是深拷贝：复用后接着改，不会动到原来那场')
  check(ballotFromPoll({ max_winners: 9, candidates: [{ name: '甲' }] }).max_winners === 1,
    '应选人数超过候选人数时夹回候选人数')
  check(ballotFromPoll(null).candidates.length === 1,
    '旧选票没有候选人时回一条空候选，弹窗不会空着')
  check(!hasBallotContent(blankBallot()), '刚打开时的空选票不算填过')
  check(hasBallotContent({ ...blankBallot(), candidates: [{ name: '甲' }] }),
    '写了候选人就算填过，覆盖前要确认')
  check(ballotFromPoll(OLD_BALLOT()).instructions !== blankBallot().instructions,
    '说明是旧选票自己的，不会被默认说明盖掉')

  check(pollSrc.indexOf('从之前的选票复制（可选）') > 0 &&
    pollSrc.indexOf('从之前的选票复制（可选）') <
      pollSrc.indexOf('v-if="form.mode === \'questionnaire\'"'),
  '复制历史的入口挪到两种模式共用，选举模式也能复用')
  check(/form\.mode === 'ballot'[\s\S]{0,80}?p\.mode === 'ballot'/.test(pollSrc),
    '选票模式只列选票，问卷只列问卷')
  check(/form\.ballot = ballotFromPoll\(detail\.ballot\)/.test(pollSrc),
    '选票复用拉详情后替换 form.ballot')

  const { scopeFromRows } = await server.ssrLoadModule('/src/utils/roster.js')
  check(
    JSON.stringify(scopeFromRows(
      [{ student_no: 'a' }, { student_no: 'b' }, { student_no: 'a' }],
      [{ student_no: 'a' }, { student_no: 'c' }]
    )) === '["a"]',
    '复用范围：只留当前名单里还有的人，并去重'
  )
  check(scopeFromRows([{ student_no: 'a' }], []).length === 0,
    '当前名单为空时不把旧学号硬塞进来（提交会被后端拒）')

  check(/function open\(\)[\s\S]{0,300}?fetchReusePolls\(\)/.test(pollSrc),
    '每次打开出卷弹窗都重拉一遍，刚建的那场也能马上复用')
}

console.log('\n▶ 投票能暂停：暂停不是结束')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')

  // ---------- 判定规则：真跑 utils/poll.js ----------
  const { statusLabel, statusTag, myStateText, canToggleLock, voteBlockReason } =
    await server.ssrLoadModule('/src/utils/poll.js')

  check(statusLabel('locked') === '已暂停', '第四种状态的标签是「已暂停」')
  check(statusTag('locked') === 'danger', '暂停用红色 —— 它看着像进行中，其实投不了')
  check(new Set(['pending', 'open', 'closed', 'locked'].map(statusTag)).size === 4,
    '四种状态四种颜色，互不撞：撞了暂停就和别的状态分不出来')

  // 我的状态那一列：暂停只影响「还能不能投」，改不了另两种处境
  const row = (o) => ({ has_voted: false, is_target: true, status: 'open', ...o })
  check(myStateText(row({ status: 'locked' })) === '已暂停',
    '进行中没投的人，暂停后显示「已暂停」')
  check(myStateText(row({ status: 'locked', has_voted: true })) === '已投',
    '投过的人照样显示「已投」—— 暂停不是把票退回来')
  check(myStateText(row({ status: 'locked', is_target: false })) === '无需投票',
    '范围外的人也不该被暂停影响（那两条判据排在前面）')
  check(myStateText(row({})) === '待投票', '原样的进行中还是「待投票」，没被带偏')

  check(canToggleLock(row({ status: 'open' })) && canToggleLock(row({ status: 'locked' })),
    '只有进行中和已暂停的能来回切')
  check(!canToggleLock(row({ status: 'pending' })) && !canToggleLock(row({ status: 'closed' })),
    '没开始、已结束的都不给点（菜单项是禁用的）')

  // **顺序是这一段最该钉的**：「不在范围内」排在「已暂停」前面
  check(voteBlockReason({ status: 'locked', is_target: true })
    === '等发起人解锁后才能继续投', '锁定时给的是「等解锁」那句')
  check(voteBlockReason({ status: 'locked', is_target: false })
    === '你不在本次投票的表决范围内，只能看题目',
    '范围外的人先看范围：跟他说「已暂停」是误导 —— 等解锁他也投不了')
  check(voteBlockReason({ status: 'closed', is_target: false }) === '投票已结束',
    '已结束排在范围前面（结束这件事对谁都一样）')
  check(voteBlockReason({ status: 'open', is_target: true }) === '现在不能投票',
    '兜底那句话说得出话')
  check(typeof voteBlockReason() === 'string' && voteBlockReason() !== '',
    '弹窗没开时传进来的是空对象，不能抛异常、也不能返回空白')

  // ---------- 列表状态列真渲染 ----------
  // 表格数据行在 SSR 下不渲染（见文件头），把 rows 灌进去才看得到那一列
  const LIST_ROW = (status) => JSON.stringify([{
    id: 1, title: '要不要聚餐', description: '', anonymous: false, status,
    question_count: 1, target_count: 3, voted_count: 1, end_at: '2026-10-13 18:00',
    closed_at: null, is_target: true, has_voted: true, results_visible: true,
    can_manage: true, can_vote: false
  }])
  const listHtml = async (status) => stripComments(
    (await renderPatchedMany('/src/views/Vote.vue',
      [['const rows = ref([])', `const rows = ref(${LIST_ROW(status)})`]])).html
  )

  const paused = await listHtml('locked')
  check(paused.includes('已暂停'), '列表状态列真渲染出「已暂停」')
  // 不记名那一枚没渲染时，页面上就这一个 el-tag，所以断颜色是准的
  check(paused.includes('el-tag--danger'),
    '暂停的标签是红的（别和进行中的绿混了，两者一眼看上去都是「还没结束」）')
  check((await listHtml('open')).includes('el-tag--success'),
    '进行中照旧是绿的 —— 暂停没有把原有那一档也染红')

  // ---------- 接线：入口、分发、轮询 ----------
  const voteSrc = src('/src/views/Vote.vue')
  check(/<el-dropdown-item command="toggleLock"/.test(voteSrc), '管理下拉里多了这一项')
  check(/:disabled="!canToggleLock\(row\)"/.test(voteSrc),
    '没开始 / 已结束的那两行是禁用的')
  check(/row\.status === 'locked' \? '恢复投票' : '暂停投票'/.test(voteSrc),
    '一个入口两用，文案跟着状态走')
  check(/command === 'toggleLock'[\s\S]{0,80}?handleToggleLock\(row\)/.test(voteSrc),
    '「暂停投票」分发到 handleToggleLock')
  check(/async function handleToggleLock[\s\S]{0,1200}?\(locking \? lockPoll : unlockPoll\)\(row\.id\)/
    .test(voteSrc), '按当前状态决定调 lock 还是 unlock（不是两个函数各写一遍）')
  check(/if \(locking\) stopPolling\(\)[\s\S]{0,80}?else startPolling\(\)/.test(voteSrc),
    '暂停时停掉轮询、恢复时开回来 —— startPolling 不在 refreshResult 里，'
    + '不自己管这一次，解锁之后票数就再也不会自动刷新了')
  // 实时状态弹窗的自动刷新带倒计时：标题右边一个 22px 小圆圈，点一下就刷
  check(/class="vt-timer"[\s\S]{0,900}?class="vt-timer-num">\{\{ pollLeft \}\}/.test(voteSrc) &&
    /@click="refreshPollNow"/.test(voteSrc),
  '弹窗标题挂倒计时圆环，点击立即刷新')
  // 圆环是进度条式的：绿色描边按剩余秒数退，不是单纯一个数字
  // 数到 1 时要退干净（分母 4 段），回满那一下不能走过渡动画
  check(/vt-timer-bar/.test(voteSrc) && /:stroke-dashoffset="ringOffset"/.test(voteSrc) &&
    /RING_C \* \(\(POLL_SECONDS - pollLeft\.value\) \/ \(POLL_SECONDS - 1\)\)/.test(voteSrc),
  '圆环描边随秒数退回，数到 1 正好退干净')
  check(/vt-timer-bar--jump/.test(voteSrc) && /transition: none/.test(voteSrc),
  '刷新后环瞬间满上，不看着它慢慢长回去')
  check(/const POLL_SECONDS = 5/.test(voteSrc) && /pollLeft\.value -= 1/.test(voteSrc),
  '每秒减一，数到 1 刷一轮再回到 5')
  check(/if \(!resultVisible\.value\)/.test(voteSrc) &&
    /resultPoll\.value\.status !== 'closed'/.test(voteSrc),
  '已结束的不刷新、弹窗关掉后异步回包不会把定时器又拉起来')
  // 刷新不能把数据先清空再填：那样摘要行、票数表格会整块卸载重建，看着像弹窗重开
  check(!/ballotResult\.value = null[\s\S]{0,120}?getBallotResult/.test(voteSrc) &&
    /if \(!sameData\(ballotResult\.value, ballotRes\)\)/.test(voteSrc) &&
    /if \(!sameData\(ballots\.value, roster\)\)/.test(voteSrc),
  '轮询取齐数据后原子赋值，内容没变不重新渲染')
  check(/if \(pollBusy\(\)\) return/.test(voteSrc) && /exportingBallot\.value \|\|/.test(voteSrc),
  '导出 PDF、翻看选票、填报告期间跳过自动刷新，不打断手上的操作')
  const ballotSrc = src('/src/components/VoteBallot.vue')
  check(/voteBlockReason/.test(ballotSrc) && /import \{ POLL_LETTERS as letters, voteBlockReason \}/.test(ballotSrc),
    '「不能投的原因」用 utils/poll.js 的纯函数，答卷组件不重写一份判据')
  check(/const blockReason = computed\(\(\) => voteBlockReason\(props\.poll\)\)/.test(ballotSrc),
    'computed 转调那个纯函数')

  // 筛选项仍是三档：暂停归在「进行中」里（用户口径），不新增选项。
  // 只数筛选那个 el-select 里的项 —— 页面上还有别的下拉（计票报告的监票人/计票人）
  const statusSelect = voteSrc.slice(voteSrc.indexOf('<el-select v-model="status"'))
  const statusBlock = statusSelect.slice(0, statusSelect.indexOf('</el-select>'))
  check((statusBlock.match(/<el-option\b/g) || []).length === 4
    && !/value="locked"/.test(statusBlock), '筛选下拉还是「全部 + 三档」，没多出「已暂停」')

  const voteApi = src('/src/api/vote.js')
  // 计票报告：生成过（report_generated_at）就只剩「下载」，不给第二次「生成」
  check(/report_generated_at/.test(voteSrc)
    && /openReportViewer/.test(voteSrc) && /openBlankBallot/.test(voteSrc)
    && /createBallotReport/.test(voteApi) && /prepareBallotReport/.test(voteApi)
    && /downloadBallotReport/.test(voteApi),
  '计票报告按钮按 report_generated_at 在「生成 / 下载」之间切换')
  check(/function openReportViewer[\s\S]{0,400}?download=1/.test(voteSrc) &&
    /function openBlankBallot[\s\S]{0,300}?download=1/.test(voteSrc) &&
    /<FileViewer[\s\S]{0,200}pdfViewer\.visible/.test(voteSrc),
  '空白票和计票报告先预览，下载由 FileViewer 接管')
  check(voteSrc.includes('pdfViewer.fileName = reportFileName()') &&
    /function reportFileName\(\)/.test(voteSrc),
  '计票报告首次生成与后续下载用同一个文件名')

  // 到会率不到五分之四只提醒不拦：硬拦会把「报告必须出」的现场堵死
  check(/到会率偏低/.test(voteSrc) && /未达惯例 80%/.test(voteSrc)
    && /结果可能不具备效力/.test(voteSrc) && /仍要生成/.test(voteSrc),
  '到会率低于 80% 生成前弹确认，只提示不阻断')

  // 域外账号也能当监票人/计票人：本场表决人在投票名单里，域外账号得单独拉
  check((voteSrc.match(/<el-option-group[^>]*label="域外账号">/g) || []).length === 2,
    '监票人、计票人两个下拉都带上「域外账号」这一组')
  check(/getBallotReportSigners/.test(voteSrc)
    && /export function getBallotReportSigners[\s\S]{0,120}?\/ballot-report\/signers/.test(voteApi),
  '域外签字人名单走单独接口，不和投票名单混在一起')

  // 计票报告的两个填充按钮：只往输入框填数，不落库、不锁定
  check(/全员到会/.test(voteSrc) && /关联签到/.test(voteSrc)
    && /function fillAllPresent\(\)[\s\S]{0,200}?target_count/.test(voteSrc),
  '计票报告提供「全员到会 / 关联签到」两个填充按钮')
  check(/getTallyAttendances/.test(voteSrc)
    && /export function getTallyAttendances[\s\S]{0,160}?\/tally-attendances/.test(voteApi),
  '关联签到的人数走 tally-attendances 接口，前端不算')
  // 展开时清空选中值：不清的话再选同一场 @change 不触发，按钮看着就是坏的
  check(/function toggleCheckinPicker[\s\S]{0,300}?checkinId = ''/.test(voteSrc)
    && /function fillAllPresent[\s\S]{0,300}?reportCheckinOpen\.value = false/.test(voteSrc),
  '两个填充按钮可以来回切，不会因残留选中值失灵')
  // 「到」的人少于已收回选票的场次置灰；实到输入框的上限跟着应到走
  check(/:disabled="!row\.usable"/.test(voteSrc)
    && /v-model="reportDialog\.present"[\s\S]{0,120}?:max="reportDialog\.expected"/.test(voteSrc),
  '不可用的签到场次置灰，实到最后被应到封顶')

  check(/export function lockPoll[\s\S]{0,200}?\/lock`[\s\S]{0,60}?method: 'post'/.test(voteApi)
    && /export function unlockPoll[\s\S]{0,200}?\/unlock`[\s\S]{0,60}?method: 'post'/.test(voteApi),
    'lockPoll / unlockPoll 都是 POST')

  // ---------- 后端 ----------
  const pollsPy = src('/../backend/app/api/polls.py')
  check(/@router\.post\(\s*"\/\{poll_id\}\/lock"/.test(pollsPy)
    && /@router\.post\(\s*"\/\{poll_id\}\/unlock"/.test(pollsPy), '后端有这两个接口')
  check(/if status == STATUS_LOCKED:[\s\S]{0,300}?return detail\(db, poll, user\.student_no, admin\)[\s\S]{0,200}?if status != STATUS_OPEN/.test(pollsPy),
    '锁定的幂等分支排在「不是进行中」前面 —— 反了的话再点一次会收到 400')
  check(voteSrc && /"投票已暂停，等发起人解锁后才能继续投"/.test(pollsPy),
    '暂停期间投票回的是「暂停」那句，不是「还没开始或已经结束」')

  const serviceSrc = src('/../backend/app/services/poll_service.py')
  check(/if now > poll\.end_at:\s*\n\s*return STATUS_CLOSED\s*\n\s*if poll\.locked_at is not None:/
    .test(serviceSrc),
    '**判断截止时间那条排在暂停之前** —— 顺序反了，被暂停过的投票到点也结束不了，'
    + '永远挂在「已暂停」上没人能收尾')

  const migrateSrc = src('/../backend/app/database_migrate.py')
  check(/\("polls", "locked_at", "DATETIME"\)/.test(migrateSrc),
    '老库启动时会补出 polls.locked_at（create_all 不给已存在的表补列）')

  const schemaSrc = src('/../backend/app/schemas/poll.py')
  check(/status: str = Field[\s\S]{0,220}?locked 已暂停/.test(schemaSrc),
    '接口文档里的 status 说明补上了第四种取值')
}

console.log('\n▶ 投票分享：管理里给链接、复制和二维码')
{
  const voteSrc = readFileSync(`${ROOT}/src/views/Vote.vue`, 'utf8')
  check(voteSrc.includes('<el-dropdown-item command="share">分享</el-dropdown-item>'),
    '管理下拉里有「分享」')
  check(voteSrc.includes('function openShare(row)') &&
    voteSrc.includes('voteShareLink(row)') &&
    voteSrc.includes('<VoteShareDialog v-model="shareVisible" :link="shareLink" :poll="sharePoll" />'),
  '分享打开弹窗，链接由投票行里的签名串生成')
  check(voteSrc.includes("shareUrl('vote', poll.share_token)"),
    '分享链接是 /share/vote/{token} 真实路径，微信能抓到这一场的摘要')
  check(voteSrc.includes('attachSharePath') && voteSrc.includes("detachSharePath('/share/vote/')"),
    '分享弹窗打开时保留真实路径，关闭时还原')
  check(voteSrc.includes('function applyPollShareMeta') &&
    voteSrc.includes('pollCard(poll)') && voteSrc.includes('applyShareMeta'),
  '打开分享弹窗时把投票标题和摘要写进 meta')
  const shareMetaSrc = readFileSync(`${ROOT}src/utils/share-meta.js`, 'utf8')
  check(shareMetaSrc.includes('/icons/share-512.jpg'),
    '分享图用优化过的 512 JPEG，尺寸够大、体积小')
  check(shareMetaSrc.includes('og:image:width') && shareMetaSrc.includes('og:locale'),
    '摘要和图片尺寸也一起写进页面头')
  check(voteSrc.includes('function openSharePage(row)') &&
    voteSrc.includes("openShareInNewTab('vote'") &&
    !voteSrc.includes('v-model="voteVisible"'),
  '列表主按钮在新标签页打开整页分享页，投票弹窗已经移除')
  check(voteSrc.includes("router.replace({ name: 'SharePage'"),
    '旧站内信 ?id= 深链仍能落到分享页')
  const indexHtml = readFileSync(`${ROOT}index.html`, 'utf8')
  check(indexHtml.includes('og:image') && indexHtml.includes('icons/share-512.jpg') &&
    indexHtml.includes('SITE_PUBLIC_URL'), '静态首页也有站点级 OG 图兜底')

  const shareSrc = readFileSync(`${ROOT}/src/components/VoteShareDialog.vue`, 'utf8')
  check(shareSrc.includes('>复制</el-button>') && shareSrc.includes('class="vs-qr"'),
    '弹窗有链接、复制和二维码')
  check(shareSrc.includes('`投票：${poll?.title') &&
    shareSrc.includes("poll?.anonymous ? '不记名' : '记名'") &&
    shareSrc.includes('应投 {{ poll?.target_count || 0 }} 人') &&
    shareSrc.includes('{{ poll?.question_count || 0 }} 道题') &&
    shareSrc.includes('formatDateTime(poll?.end_at)') &&
    shareSrc.includes('备注'),
  '弹窗展示标题、记名标记、备注、人数、题数和截止时间')
  check(shareSrc.includes('makeQrDataUrl'), '二维码复用公共生成工具')
  const qrUtil = readFileSync(`${ROOT}/src/utils/qr.js`, 'utf8')
  check(qrUtil.includes("errorCorrectionLevel: 'H'") && qrUtil.includes('drawImage(logo'),
    '二维码中间同样嵌校徽')
}

console.log('\n▶ 投票能改时间：没开始的都能改，开始了只能改截止时间')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const { canEditTimes } = await server.ssrLoadModule('/src/utils/poll.js')

  // ---------- 分档规则（真跑） ----------
  check(JSON.stringify(canEditTimes('pending')) === '{"start_at":true,"end_at":true}',
    '未开始：两个都能改（把开场时间往后推 = 推迟开场）')
  check(JSON.stringify(canEditTimes('open')) === '{"start_at":false,"end_at":true}',
    '进行中：只能改截止时间')
  check(JSON.stringify(canEditTimes('locked')) === '{"start_at":false,"end_at":true}',
    '已暂停也是只能改截止时间 —— 暂停只是不收票，不等于回到未开始')
  check(JSON.stringify(canEditTimes('closed')) === '{"start_at":false,"end_at":false}',
    '已结束：一个都不给改（closed_at 优先，改了也不生效，允许就是骗人）')
  check(canEditTimes('').end_at === true && canEditTimes().end_at === true,
    '状态取不到时按「还能改」兜底 —— 宁可让后端去拒，也别把框锁死让人干瞪眼')

  // ---------- 接线：两个 picker 各绑各的字段 ----------
  const dlgSrc = src('/src/components/PollCreateDialog.vue')
  check(!/时间不能改/.test(dlgSrc),
    '那句「时间不能改：投票进行中改截止时间…要改就删了重发」删干净了')
  check(/const timeEdit = computed\(\(\) => canEditTimes\(editingStatus\.value\)\)/.test(dlgSrc),
    '能不能改时间来自那个纯函数，组件里不另写一份判据')
  check(/editingStatus\.value = poll\.status \|\| 'pending'/.test(dlgSrc),
    'openForEdit 把这场投票的状态记下来 —— 忘了记，进行中的开始时间就会被当成未开始放开')
  check(/editingStatus\.value = 'pending'/.test(dlgSrc),
    '出卷 / 重置时状态回到 pending（不然上一次编辑留下的状态会串到下一次）')

  // 两个 disabled 绑反了会怎样：开始时间那一栏跟着 end_at 走，「进行中还能改截止时间」
  // 就变成了「还能改开始时间」，看着能编辑、提交却被后端 400
  const startPicker = dlgSrc.slice(dlgSrc.indexOf('form.start_at'), dlgSrc.indexOf('form.end_at'))
  const endPicker = dlgSrc.slice(dlgSrc.indexOf('form.end_at'), dlgSrc.indexOf('是否记名'))
  check(/:disabled="!timeEdit\.start_at"/.test(startPicker), '开始时间那个框绑的是 start_at')
  check(/:disabled="!timeEdit\.end_at"/.test(endPicker), '截止时间那个框绑的是 end_at')

  // ---------- 接线：校验与提交 ----------
  check(/if \(timeEdit\.value\.end_at\) \{[\s\S]{0,600}?投票跨度不能超过一年'/.test(dlgSrc),
    '编辑时也走同一套时间校验 —— 原先整块包在「只有出卷才填」里，编辑改的时间没人管')
  check(/if \(timeEdit\.value\.start_at\) payload\.start_at = form\.start_at/.test(dlgSrc)
    && /if \(timeEdit\.value\.end_at\) payload\.end_at = form\.end_at/.test(dlgSrc),
    '不能改的字段一个字都不往上传（灰着的框还传，读代码的人会以为它真能改）')

  // ---------- 后端 ----------
  const pollsPy = src('/../backend/app/api/polls.py')
  check(/if status == STATUS_CLOSED:\s*\n\s*raise HTTPException\(status_code=400, detail="投票已经结束，时间改不了了"\)/
    .test(pollsPy), '已结束的投票改时间直接 400')
  check(/if data\.start_at is not None and status != STATUS_PENDING:/.test(pollsPy),
    '已经开始的改不了开始时间（它已经过去了）')
  // **顺序即口径**：时间先校验、题目在中间、赋值放最后。反过来先赋值的话，「把开场提早
  // 到现在」会当场把这场变成进行中，同一份表单里刚填好的题目就莫名改不了了
  const checkTimeAt = pollsPy.indexOf('_check_time(data.start_at or poll.start_at')
  const questionsAt = pollsPy.indexOf('if data.questions is not None:')
  const assignAt = pollsPy.indexOf('poll.start_at = data.start_at')
  check(checkTimeAt > 0 && checkTimeAt < questionsAt && questionsAt < assignAt,
    '顺序：先校验时间 → 再处理题目 → 最后落库（题目那段要按改时间之前的状态判）')
  check(/poll\.end_at = data\.end_at\s*\n\s*changed\.append\("截止时间"\)/.test(pollsPy),
    '值真变了才写、才记一笔 —— 「原样回传」和「真改了」在操作日志上得分得开')

  const schemaSrc = src('/../backend/app/schemas/poll.py')
  check(/start_at: datetime \| None = Field\(/.test(schemaSrc)
    && /end_at: datetime \| None = Field\(/.test(schemaSrc),
    'PollUpdate 里多了这两个可选字段（不传 = 不改）')
  check(!/匿名与否、起止时间、表决范围这三样一个都不在这里/.test(schemaSrc),
    'schema 的说明里不再写着「起止时间不在可编辑之列」')

  const voteApi = src('/src/api/vote.js')
  check(/start_at\?: string, end_at\?: string/.test(voteApi),
    'api 的 JSDoc 里也标出了这两个字段')
}

console.log('\n▶ 投票能改记名：开始前随便改，开始了不许')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const { canEditBeforeStart } = await server.ssrLoadModule('/src/utils/poll.js')

  // ---------- 判据（真跑） ----------
  check(canEditBeforeStart('pending') === true, '未开始：能改')
  check(canEditBeforeStart('open') === false, '进行中：不许改 —— 那会儿已经有票了')
  check(canEditBeforeStart('locked') === false,
    '已暂停也不许改：暂停只是不收票，票还挂在那儿，不等于回到未开始')
  check(canEditBeforeStart('closed') === false, '已结束：更不用说了')
  check(canEditBeforeStart() === false, '状态取不到时按「不许改」兜底 —— 后端说了算')

  // ---------- 接线 ----------
  const dlgSrc = src('/src/components/PollCreateDialog.vue')
  check(/const startedLocked = computed\(\(\) => !canEditBeforeStart\(editingStatus\.value\)\)/
    .test(dlgSrc), '题目和记名共用同一个判据（都是「只有没开始才改得动」），不另写一份')
  check(!/questionsLocked/.test(dlgSrc),
    '原来那个 questionsLocked 已改名 —— 留着会让人以为它只管题目，记名就能绕过去')

  // 记名那一整块：开关绑的是状态，不是「在不在编辑」——绑 isEdit 的话，
  // 编辑一场还没开始的投票时，记名会被无端锁死（明明还能改）
  const anonAt = dlgSrc.indexOf('<el-form-item label="是否记名">')
  const anonBlock = dlgSrc.slice(anonAt, dlgSrc.indexOf('二、有权表决的人'))
  check(/:disabled="startedLocked"/.test(anonBlock), '记名开关绑的是「已经开始了没有」')
  check(!/isEdit/.test(anonBlock), '它不再绑 isEdit —— 未开始的投票编辑时记名照样能改')
  check(/投票已经开始，记名方式改不了了/.test(anonBlock),
    '灰掉时说清为什么，不然看着像坏了')
  check(/if \(!startedLocked\.value\) payload\.anonymous = form\.anonymous/.test(dlgSrc),
    '没开始的才把记名往上传')

  // ---------- 那句「表决范围不能改」按用户要求删掉了 ----------
  check(!/表决范围不能改/.test(dlgSrc), '那句「要换人请删了重发」删干净了')
  check(/共 \{\{ editTargetCount \}\} 人 · 不能改/.test(dlgSrc),
    '但范围本身还是改不了：编辑时只显示一个人数，整块名单都不渲染')

  // ---------- 后端 ----------
  const pollsPy = src('/../backend/app/api/polls.py')
  check(/if data\.anonymous is not None:\s*\n\s*if status != STATUS_PENDING:\s*\n\s*raise HTTPException\(status_code=400, detail="投票已经开始，记名方式改不了了"\)/
    .test(pollsPy), '已经开始的改记名直接 400')
  const statusAt = pollsPy.indexOf('status = poll_status(poll)')
  const anonAt2 = pollsPy.indexOf('if data.anonymous is not None:')
  const assignAt2 = pollsPy.indexOf('poll.anonymous = data.anonymous')
  check(statusAt > 0 && statusAt < anonAt2 && anonAt2 < assignAt2,
    '状态在任何改动之前算一次，记名段用的就是它（一次请求里的改动是原子的）')
  check(/if data\.anonymous != bool\(poll\.anonymous\):\s*\n\s*poll\.anonymous = data\.anonymous/
    .test(pollsPy), '值真变了才写、才记一笔（「原样回传」和「真改了」得分得开）')
  check(/题目和记名与否都只在这张卷子还没开始时能改/.test(pollsPy),
    '接口注释里的口径跟着改了（题目和记名同一条理由：改了都是「换一张票」）')

  const schemaSrc = src('/../backend/app/schemas/poll.py')
  check(/anonymous: bool \| None = Field\(/.test(schemaSrc),
    'PollUpdate 里多了 anonymous（不传 = 不改）')
  check(/记名与否只有还没开始时能改/.test(schemaSrc), 'schema 的说明跟着换成新口径')

  const voteApi = src('/src/api/vote.js')
  check(/anonymous\?: boolean/.test(voteApi), 'api 的 JSDoc 里标出了这个字段')
  check(!/记名与否还是改不了/.test(voteApi), '那句过期的话删了')
}

console.log('\n▶ 日程选人：仅班委 / 仅团员 / 仅团学成员，判据与分类统计共用一份')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const { hasPosition, isLeagueMember, COMMITTEE_FIELD, LEAGUE_OFFICER_FIELD } =
    await server.ssrLoadModule('/src/utils/roster.js')

  // ---------- 判据（真跑） ----------
  // 「有职务」的坑都在这一份名单里：字面量「无」、空串、null、字段整个没填
  const st = (id, o = {}) => ({ id, student_no: String(id), name: String(id), ...o })
  const roster = [
    st(1, { class_position: '班长' }),                        // 只是班委
    st(2, { class_position: '无', league_position: '部长' }),  // 只是团学（「无」不算职务）
    st(3, { class_position: '团支书', league_position: '副部长' }), // 两个都是
    st(4, {}),                                                // 什么都没有
    st(5, { class_position: '', league_position: null }),     // 空串 / null
    st(6, { political_status: '共青团员' }),                   // 只是团员、没有职务
    st(7, { political_status: '群众', league_position: '干事' }) // 团学但不是团员
  ]
  // 顺带排一下序：统计那边是按职务分组重排过的，比集合而不是比顺序
  const idSet = (list) => list.map((s) => s.id).sort((a, b) => a - b).join(',')

  check(idSet(roster.filter(hasPosition(COMMITTEE_FIELD))) === '1,3',
    '仅班委：填了班级职务的才是，「无」/ 空串 / null / 没填的都不进')
  check(idSet(roster.filter(hasPosition(LEAGUE_OFFICER_FIELD))) === '2,3,7',
    '仅团学成员：看的是团学会职务，与性别、政治面貌无关')
  check(roster.filter(isLeagueMember).length === 1 && isLeagueMember(roster[5]),
    '仅团员：仍用点名/出卷那份判据（这 7 个人里只有 6 号是）')
  check(hasPosition(COMMITTEE_FIELD)(null) === false
    && hasPosition('league_position')(undefined) === false,
    '判据对 null / undefined 不炸（学生的职务字段可能是空的）')

  // 统计页那两张卡必须和日程选人是同一批人 —— 谁单独重写一份判据，这条会红
  const { buildRoster } = await server.ssrLoadModule('/src/utils/statGroups.js')
  check(idSet(buildRoster('committee', roster).rows) === '1,3',
    '分类统计的班委名单与日程「仅班委」共用同一个判据')
  check(idSet(buildRoster('leagueMember', roster).rows) === '2,3,7',
    '分类统计的团学会名单与日程「仅团学成员」共用同一个判据')

  // statGroups 那份是本地的还是引来的：留着本地定义迟早和 roster 那份漂开
  const statSrc = src('/src/utils/statGroups.js')
  check(/import \{ hasPosition, isLeagueMember \} from '\.\/roster'/.test(statSrc),
    '分类统计的职务判据是从 utils/roster.js 引的')
  check(!/function hasPosition/.test(statSrc), '本地那份 hasPosition 已经删干净了')

  // ---------- 接线 ----------
  const schedSrc = src('/src/views/Schedule.vue')
  check(/import \{ COMMITTEE_FIELD, LEAGUE_OFFICER_FIELD, hasPosition, isLeagueMember \} from '@\/utils\/roster'/
    .test(schedSrc), '日程页的判据同样引自 utils/roster.js')
  check(/const studentScopes = scopePickers\(selectedStudents\)/.test(schedSrc)
    && /const importScopes = scopePickers\(importSelectedStudents\)/.test(schedSrc),
    '两个选人弹窗（新建日程、导入日程）各挂一份快捷范围')
  check(/target\.value = allStudents\.value\.filter\(predicate\)\.map\(\(s\) => s\.id\)/.test(schedSrc),
    '点一次是整份替换（选中的是学生 id，和复选框绑的是同一个东西），不是往上加')
  check(/committee: pick\(hasPosition\(COMMITTEE_FIELD\)\)/.test(schedSrc)
    && /league: pick\(isLeagueMember\)/.test(schedSrc)
    && /officer: pick\(hasPosition\(LEAGUE_OFFICER_FIELD\)\)/.test(schedSrc),
    '三枚按钮各自接的是共用判据，不是就地再比一遍字符串')

  // 三枚按钮要在两个弹窗里都渲染出来（少了哪边，那边就只能靠手点几十下）
  for (const [name, scope] of [['新建日程', 'studentScopes'], ['导入日程', 'importScopes']]) {
    for (const [label, fn] of [['仅班委', 'committee'], ['仅团员', 'league'], ['仅团学成员', 'officer']]) {
      check(schedSrc.includes(`@click="${scope}.${fn}">${label}</el-button>`),
        `${name}的选人弹窗里有「${label}」`)
    }
  }
  // 范围说的始终是「全班里哪些人」，不能被搜索框里剩下的那几个左右
  check(/function scopePickers\(target\) \{\s*\n\s*const pick = \(predicate\) => \(\) => \{\s*\n\s*target\.value = allStudents\.value\.filter/
    .test(schedSrc), '快捷范围从全班名单里取人，不受搜索框影响')

  // 学生列表接口得把两个职务字段带出来，否则上面这些判据没有数据可判
  const stuSchema = src('/../backend/app/schemas/student.py')
  check(/class_position: Optional\[str\]/.test(stuSchema) && /league_position: Optional\[str\]/.test(stuSchema),
    '学生列表返回的字段里有班级职务和团学会职务')
}

console.log('\n▶ 日程重叠：同一时段撞在一起的要并排，不再一条压住一条')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const { columnizeDay } = await server.ssrLoadModule('/src/utils/schedule.js')

  // startIdx / endIdx 现在是分钟数（06:31 = 391），不再是格子下标
  const ev = (id, startIdx, endIdx) => ({ id, startIdx, endIdx })
  const scheduleSrc = src('/src/views/Schedule.vue')
  check(scheduleSrc.includes('const SLOT_MINUTES = 15') &&
    scheduleSrc.includes('const slotHeight = 30') &&
    scheduleSrc.includes('const startHour = 0') &&
    scheduleSrc.includes('const endHour = 24') &&
    scheduleSrc.includes('const pxPerMinute = slotHeight / SLOT_MINUTES'),
  '日历全天 00:00–24:00，15 分钟一行，日程按分钟定位')
  check(scheduleSrc.includes("slot.endsWith(':30')"),
    '15 分钟一格，但时间刻度每半小时才显示一次')
  check(scheduleSrc.includes('<el-time-picker') &&
    scheduleSrc.includes('format="HH:mm"') &&
    scheduleSrc.includes('value-format="HH:mm"') &&
    !scheduleSrc.includes('el-time-select'),
  '时间选择改成时/分两栏滚轮，精确到分钟')
  check(/function scrollToSlot/.test(scheduleSrc) &&
    /scrollToSlot\(nowSlotLabel\(\), false\)/.test(scheduleSrc) &&
    /max-height:\s*calc\(100dvh - 200px\)/.test(scheduleSrc) &&
    /overflow:\s*auto/.test(scheduleSrc),
  '全天网格在容器内滚动，首次进入自动停在当前时间')
  check(scheduleSrc.includes('const EARLY_END_MIN = 6 * 60') &&
    scheduleSrc.includes('const LATE_START_MIN = 22 * 60') &&
    scheduleSrc.includes('const COLLAPSED_ROW_HEIGHT = 34') &&
    scheduleSrc.includes('const gridRows = computed') &&
    scheduleSrc.includes('cal-collapsed') &&
    /function minuteTop/.test(scheduleSrc),
  '00–06 / 22–24 没日程时折叠，事件按折叠后的偏移定位')
  check(/function foldRange/.test(scheduleSrc) &&
    /canFoldEarly/.test(scheduleSrc) && /canFoldLate/.test(scheduleSrc) &&
    /cal-fold-btn/.test(scheduleSrc) &&
    /ArrowUp/.test(scheduleSrc) && /ArrowDown/.test(scheduleSrc),
  '手动展开的 00:00 / 22:00 有收起箭头')
  // 按 id 排序再比：结果本身与入参同序，直接比字符串会被「谁先传进来」带着走
  const cols = (list) => {
    const laid = columnizeDay(list)
    return list
      .map((e, i) => ({ id: e.id, ...laid[i] }))
      .sort((a, b) => a.id - b.id)
      .map((x) => `${x.id}:${x.col}/${x.cols}`)
      .join(' ')
  }

  check(cols([ev(1, 0, 6)]) === '1:0/1', '一天只有一条：独占整列（宽度和从前一样）')
  check(cols([ev(1, 0, 6), ev(2, 3, 9)]) === '1:0/2 2:1/2', '两条重叠：并成两列，各占半列')
  check(cols([ev(2, 3, 9), ev(1, 0, 6)]) === '1:0/2 2:1/2',
    '换个传进来的顺序，谁在第几列不变（内部按开始时间重排）')
  check(cols([ev(1, 0, 6), ev(2, 6, 12)]) === '1:0/1 2:0/1',
    '首尾相接（8:00-9:00 接 9:00-10:00）不算重叠，各自独占整列')
  check(cols([ev(1, 0, 6), ev(2, 0, 6), ev(3, 0, 6)]) === '1:0/3 2:1/3 3:2/3',
    '三条同一时刻：并成三列')
  check(cols([ev(1, 0, 12), ev(2, 3, 6)]) === '1:0/2 2:1/2', '长会压短：照样两列')
  check(cols([ev(1, 0, 6), ev(2, 0, 6), ev(3, 8, 12), ev(4, 8, 12)]) === '1:0/2 2:1/2 3:0/2 4:1/2',
    '上午两条、下午两条：各分各的列，下午那两条不会被拖成 1/4 宽')
  // 链式重叠：1 压 2、2 压 3，可 1 和 3 自己并不重叠。断开得看「簇里最晚的结尾」，
  // 拿上一条的结尾比的话 3 会另起一簇、独占整列，画出来正好盖住 1
  check(cols([ev(1, 0, 6), ev(2, 3, 9), ev(3, 6, 12)]) === '1:0/2 2:1/2 3:0/2',
    '链式重叠的三条同一簇，第 3 条接着第 1 条腾出来的那列排 —— 只用两列，不是三列')
  check(columnizeDay([]).length === 0, '这天没有定时日程：返回空数组')
  check(cols([ev(1, 0, 6)]) === cols([ev(1, 0, 6)]), '同样的输入算两次结果一样（排序不飘）')

  // ---------- 接线 ----------
  const schedSrc = src('/src/views/Schedule.vue')
  check(/import \{ daysInRange, centerScrollLeft, columnizeDay \} from '@\/utils\/schedule'/
    .test(schedSrc), '并排的算法是从 utils/schedule.js 引的纯函数')
  check(/const laid = columnizeDay\(list\)/.test(schedSrc)
    && /const \{ col, cols \} = laid\[k\]/.test(schedSrc),
    '按天分组后真调了它，并且用的是「第几列、共几列」')
  check(/const colWidth = 100 \/ 7 \/ cols/.test(schedSrc)
    && /left: `calc\(\$\{dayIndex \* \(100 \/ 7\) \+ col \* colWidth\}%/.test(schedSrc)
    && /width: `calc\(\$\{colWidth\}% - \$\{gap \* 2\}px\)`/.test(schedSrc),
    '宽度按列数平分、位置按列号偏移')
  check(/const gap = cols === 1 \? 4 : 2/.test(schedSrc),
    '一条独占时留白还是 4px/8px —— 没有重叠的日子观感分毫不变')
  check(!/\$\{100 \/ 7\}% - 8px/.test(schedSrc),
    '原来那条「整列宽、后画的盖住先画的」的写法定死了，改不回去')

  // 窄块上那颗铃铛正好压在标题的字上，藏掉
  check(/'evt-narrow': evt\.narrow/.test(schedSrc), '并排出来的窄块带上了 evt-narrow')
  check(/\.evt-narrow \.evt-bell \{\s*\n\s*display: none;/.test(schedSrc),
    '窄块里藏着那颗铃铛（点开卡片还有提醒那一栏）')

  // ---------- 真渲染：量一下两种块实际的宽和位置 ----------
  // 灌数据的手段同上面几节（onMounted 在 SSR 里不跑，只能在 setup 里直接赋值）
  const MARKER = 'const editForm = ref(defaultForm())'
  const EVT = (o) => ({
    repeat_type: 'none', repeat_end_date: null, notify_enabled: false, notify_minutes_before: 10,
    location: '', description: '', event_type: '', ...o
  })
  const at = (id, title, start, end) => EVT({
    id, title, all_day: false, instance_date: '2026-10-06',
    start_time: `2026-10-06T${start}:00`, end_time: `2026-10-06T${end}:00`
  })
  // 08:00-09:00 和 08:30-09:30：重叠半小时
  const [班, 团] = [at(21, '班会', '08:00', '09:00'), at(22, '团学会例会', '08:30', '09:30')]
  const render2 = (evts) => renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    schedules.value = ${JSON.stringify(evts)}
    currentMonday.value = new Date(2026, 9, 5)`, { ElDialog: ElDialogStub })

  // 从渲染结果里量：left / width 都被写成 calc(百分比 + 像素)
  const pcts = (h, prop) => [...h.matchAll(new RegExp(`${prop}:calc\\(([\\d.]+)% ([+-]) (\\d+)px\\)`, 'g'))]
    .map((m) => [Number(m[1]), m[2] === '+' ? Number(m[3]) : -Number(m[3])])

  const both = await render2([班, 团])
  const bothLeft = pcts(both.html, 'left')
  const bothWidth = pcts(both.html, 'width')
  const colPct = 100 / 7
  check(bothLeft.length === 2 && bothWidth.length === 2, '重叠的两个块都真渲染出来了')
  check(new Set(bothLeft.map(([p]) => p)).size === 2,
    '两个块的横向位置不同 —— 真是并排，不是一上一下压着')
  check(bothWidth.every(([p]) => Math.abs(p - colPct / 2) < 1e-9),
    `每个块占整列的一半（${colPct.toFixed(2)}% → ${(colPct / 2).toFixed(2)}%）`)
  check(bothLeft.every(([, px]) => px === 2) && bothWidth.every(([, px]) => px === -4),
    '并排时留白收成 2px/4px（原来是 4px/8px），两条之间才不会空出大半条缝')

  // 对照：同样这一天只留一条，得和从前一模一样
  const alone = await render2([班])
  const aloneLeft = pcts(alone.html, 'left')
  const aloneWidth = pcts(alone.html, 'width')
  check(aloneLeft.length === 1 && Math.abs(aloneWidth[0][0] - colPct) < 1e-9,
    '没有重叠的日子照样占满整列 —— 宽度、位置分毫未动')
  check(aloneLeft[0][1] === 4 && aloneWidth[0][1] === -8,
    '没有重叠时留白仍是原来的 4px/8px')
  check(!/evt-narrow/.test(alone.html) && /evt-narrow/.test(both.html),
    '只有并排出来的块才带 evt-narrow')

  const eventStyle = (h) =>
    (/class="[^"]*cal-event[^"]*"[^>]*style="([^"]*)"/.exec(h) || [])[1] || ''
  const collapsedCount = (h) =>
    (h.match(/class="cal-row cal-collapsed"/g) || []).length

  // 没有清晨/深夜日程：两条折叠栏都在，时间行只剩 06:00–21:45 的 64 行
  const quiet = (await render2([])).html
  check(collapsedCount(quiet) === 2, '00–06 / 22–24 都没日程时，折成两条窄栏')
  check((quiet.match(/class="[^"]*cal-time-row[^"]*"/g) || []).length === 64,
    '折叠后只渲染 06:00–21:45 的 64 行，页面不会又拉成四千像素')

  // 分钟级：06:31 在折叠栏之后按分钟落位（34 + 31 × 2 = 96px）
  const minuteEvt = EVT({
    id: 31, title: '早间活动', all_day: false, instance_date: '2026-10-06',
    start_time: '2026-10-06T06:31:00', end_time: '2026-10-06T06:47:00'
  })
  const minuteHtml = (await render2([minuteEvt])).html
  const minuteStyle = eventStyle(minuteHtml)
  check(/top:96px/.test(minuteStyle), '06:31 按分钟落位（折叠栏 34 + 31 × 2 = 96px），没有被格子取整')
  check(/height:30px/.test(minuteStyle), '16 分钟的事件高度按分钟算（16 × 2 - 2 = 30px）')

  // 有清晨日程：00–06 自动展开，不再显示那条折叠栏
  const earlyEvt = EVT({
    id: 32, title: '早操', all_day: false, instance_date: '2026-10-06',
    start_time: '2026-10-06T05:30:00', end_time: '2026-10-06T05:45:00'
  })
  const earlyHtml = (await render2([earlyEvt])).html
  check(collapsedCount(earlyHtml) === 1, '清晨有日程时只折叠 22–24')
  check(/top:660px/.test(eventStyle(earlyHtml)), '05:30 落在展开后的清晨段（330 × 2 = 660px）')
  check(!earlyHtml.includes('cal-fold-btn'), '清晨有日程时不给收起箭头（收起也会被日程重新撑开）')

  // 手动点开清晨：00:00 那一格要有收起箭头，点一下回到窄栏
  const manualHtml = (await renderPatched('/src/views/Schedule.vue', MARKER,
    `${MARKER}
    currentMonday.value = new Date(2026, 9, 5)
    earlyManual.value = true`, { ElDialog: ElDialogStub })).html
  check((manualHtml.match(/class="cal-fold-btn"/g) || []).length === 1,
    '手动展开 00–06 后，00:00 那里正好一个收起箭头')

  // 有深夜日程：22–24 自动展开
  const lateEvt = EVT({
    id: 33, title: '夜间活动', all_day: false, instance_date: '2026-10-06',
    start_time: '2026-10-06T23:45:00', end_time: '2026-10-06T23:59:00'
  })
  const lateHtml = (await render2([lateEvt])).html
  check(collapsedCount(lateHtml) === 1, '深夜有日程时只折叠 00–06')
  check(/top:2164px/.test(eventStyle(lateHtml)),
    '23:45 落在主段之后（34 + 1920 + 210 = 2164px）')
}

console.log('\n▶ 结果页的「按得票排序」：只是换个看的顺序，票数一分不动')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const { tallyOrder } = await server.ssrLoadModule('/src/utils/poll.js')

  const q = { options: ['甲', '乙', '丙', '丁'], tallies: [3, 11, 5, 1] }
  check(tallyOrder(q, false).join('') === '0123', '开关没开：还是原来的选项顺序（A/B/C/D 原样）')
  check(tallyOrder(q, true).join('') === '1203', '开了就按票数从多到少：乙(11) 丙(5) 甲(3) 丁(1)')
  check(tallyOrder(q, true).map((j) => q.options[j]).join('') === '乙丙甲丁',
    '排的是行不是选项本身：下标仍指着原来那个选项')

  // 同票必须稳住。结果页轮到新票会重渲染（5 秒一次），同票的两项来回换的话，
  // 每次刷新位置都在跳，看着像自己看错了
  check(tallyOrder({ options: ['甲', '乙', '丙'], tallies: [2, 5, 2] }, true).join('') === '102',
    '同票的按原顺序（甲和丙都是 2 票，甲还排在丙前面）')
  check(tallyOrder({ options: ['甲', '乙'], tallies: [0, 0] }, true).join('') === '01', '全是 0 票也不乱动')
  check(tallyOrder({ options: ['甲', '乙'] }, true).join('') === '01', 'tallies 整个缺了也不炸')
  check(tallyOrder({}, true).length === 0 && tallyOrder(null, false).length === 0,
    '没有题目 / 没有选项：返回空数组')

  // ---------- 接线 ----------
  const voteSrc = src('/src/views/Vote.vue')
  check(/v-for="j in q\.qtype === 'confirm' \? \[\] : tallyOrder\(q, tallySorted\)"/.test(voteSrc),
    '结果页的选项行照 tallyOrder 给的次序渲染')
  check(/class="vt-opt-letter">\{\{ letters\[j\] \}\}\.<\/span> \{\{ q\.options\[j\] \}\}/.test(voteSrc),
    '字母和选项名按同一个下标取 —— 排完序每一行还是原来那个选项')
  check(/:percentage="percentOf\(q, j\)"/.test(voteSrc) && /q\.tallies\?\.\[j\] \?\? 0/.test(voteSrc),
    '进度条和票数也仍按原下标算，排序没顺手把它们也换一遍')
  check(/@click="tallySorted = !tallySorted"/.test(voteSrc), '那枚按钮翻的就是这个开关')
  check(/\{\{ tallySorted \? '按选项顺序' : '按得票排序' \}\}/.test(voteSrc),
    '按钮上的字跟着当前状态变，按下去会变成什么一看就知道')
  check(/const tallySorted = ref\(false\)/.test(voteSrc), '开关默认关着，进页面不会无端重排')

  // 参与者看的外链整页也要能排序（管理员看的是上面的旧弹窗）
  const shareVoteSource = src('/src/views/share/ShareVote.vue')
  check(/v-for="j in tallyOrder\(q, tallySorted\)"/.test(shareVoteSource),
    '分享页结果也按 tallyOrder 的次序渲染')
  check(/@click="tallySorted = !tallySorted"/.test(shareVoteSource) &&
    shareVoteSource.includes("'按得票排序'"),
  '分享页也有一枚按得票排序的开关')

  // ---------- 真渲染：两行的先后，以及字母跟不跟着走 ----------
  const RESULT = {
    id: 1, title: '入党推优选举（系统测试）', status: 'closed', anonymous: false,
    results_visible: true, can_manage: false, voted_count: 20, target_count: 20,
    start_at: '2026-10-01T08:00:00', end_at: '2026-10-02T08:00:00',
    questions: [{
      id: 1, title: '选谁', multiple: false,
      options: ['甲', '乙', '丙'], tallies: [3, 11, 5]
    }]
  }
  const renderResult = (sorted) => renderPatchedMany('/src/views/Vote.vue', [
    ['const resultVisible = ref(false)', 'const resultVisible = ref(true)'],
    ['const resultPoll = ref({})', `const resultPoll = ref(${JSON.stringify(RESULT)})`],
    ['const tallySorted = ref(false)', `const tallySorted = ref(${sorted})`]
  ], { ElDialog: ElDialogStub })
  // SSR 会在插值两边插注释记号（<!--[-->…<!--]-->），不剥掉就断不到那几个字；
  // 名字列里还套着字母格那一层（.vt-opt-letter），所以两头都要取上再剥标签。
  // 这条也顺带钉住了结构：字母格要是没了（退回「字母和名字一条行内文本」），
  // 这里一条都匹配不上，下面几条会当场全红。
  const rows = (h) => [
    ...h.matchAll(
      /class="vt-opt-name"[^>]*>\s*(<span class="vt-opt-letter"[^>]*>[\s\S]*?<\/span>)([\s\S]*?)<\/span>/g
    )
  ].map((m) =>
    (m[1] + m[2]).replace(/<!--[\s\S]*?-->/g, '').replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim()
  )

  const plain = rows((await renderResult(false)).html)
  check(plain.join(' | ') === 'A. 甲 | B. 乙 | C. 丙', '没开排序：A/B/C 按卷子上的顺序排')
  const sorted = rows((await renderResult(true)).html)
  check(sorted.join(' | ') === 'B. 乙 | C. 丙 | A. 甲',
    '开了排序：乙(11) 丙(5) 甲(3)，而且字母跟着选项走 —— 乙排到第一行也还叫 B')
  check((await renderResult(false)).warns.every((w) => !/Failed to resolve/.test(w)),
    '没有未解析的组件/指令')
}

console.log('\n▶ 选项字母单占一格：名字的起点才对得齐')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const voteSrc = src('/src/views/Vote.vue')
  const ballotSrc = src('/src/components/VoteBallot.vue')

  // 字母和名字本来是**同一条行内文本**（「A. 名字」）。字母是比例字形：「I.」两三个像素宽、
  // 「M.」十几个 —— 于是每行名字的起点跟着这行的字母有多宽左右跳。截图里那十六行量过：
  // 全 0 票、进度条左端都钉在同一个 x 上，唯一参差的就是这一列名字。
  const CELL = /class="vt-opt-letter">\{\{ letters\[j\] \}\}\.<\/span> \{/g
  const BALLOT_CELL = /class="vb-opt-letter">\{\{ letters\[j\] \}\}\.<\/span> \{/g
  check((voteSrc.match(CELL) || []).length === 1 &&
    (ballotSrc.match(BALLOT_CELL) || []).length === 3,
    '四处都套上了字母格：结果页、单选、多选、只读回显（少拿一处，那处就还是歪的）')
  check(!/\{\{ letters\[j\] \}\}\. \{\{/.test(voteSrc) &&
    !/\{\{ letters\[j\] \}\}\. \{\{/.test(ballotSrc),
    '没有漏网的：字母直接拼进文本的老写法一处都不剩')

  check(/\.vt-opt-letter\s*\{[^}]*display: inline-block/.test(voteSrc)
    && /\.vt-opt-letter\s*\{[^}]*min-width: 1\.5em/.test(voteSrc)
    && /\.vb-opt-letter\s*\{[^}]*display: inline-block/.test(ballotSrc)
    && /\.vb-opt-letter\s*\{[^}]*min-width: 1\.5em/.test(ballotSrc),
    '这一格是行内块 + 钉住宽度 —— 只包一层不钉宽度，宽度仍跟着字母走，等于没改')
  // 用 min-width 而不是 width：万一某套字体把「M.」撑得比这一格还宽，写死宽度会让它压到名字上
  check(!/\.vt-opt-letter\s*\{[^}]*[^-]width: /.test(voteSrc) &&
    !/\.vb-opt-letter\s*\{[^}]*[^-]width: /.test(ballotSrc),
  '钉的是下限不是死宽度')
  check(/class="pc-opt-label"/.test(src('/src/components/PollCreateDialog.vue')),
    '和出卷弹窗早就有的定宽写法一个路子，不是另发明一种')

  // ---------- 真渲染：结果页和作答弹窗里字母都真进了那一格 ----------
  const RESULT = {
    id: 1, title: '选谁', status: 'closed', anonymous: false, can_vote: false,
    results_visible: true, can_manage: false, voted_count: 3, target_count: 3,
    questions: [{ id: 1, title: '选谁', multiple: false, options: ['甲', '乙'], tallies: [2, 1] }]
  }
  const resultsHtml = stripComments((await renderPatchedMany('/src/views/Vote.vue', [
    ['const resultVisible = ref(false)', 'const resultVisible = ref(true)'],
    ['const resultPoll = ref({})', `const resultPoll = ref(${JSON.stringify(RESULT)})`]
  ], { ElDialog: ElDialogStub })).html)
  check(/class="vt-opt-name"[^>]*>\s*<span class="vt-opt-letter"[^>]*>A\.<\/span> 甲/.test(resultsHtml),
    '结果页里字母归字母格、名字跟在后面（名字的起点由这一格决定，不再由字母的宽窄决定）')

  // 站内站外统一：列表主按钮跳分享页，答卷整页渲染（不再弹窗）
  const VOTE_SHARE = {
    id: 1, share_token: '1.abcdef', title: '要不要聚餐', description: '',
    anonymous: false, status: 'open',
    start_at: '2026-10-21T10:00:00', end_at: '2026-10-21T18:00:00',
    scope_label: '全班', question_count: 2, target_count: 3, voted_count: 0,
    is_login: true, in_scope: true, is_target: true, has_voted: false,
    results_visible: false, can_manage: false, can_vote: true,
    questions: [
      { id: 1, title: '单选', multiple: false, max_choices: 1, options: ['甲', '乙'], my_choices: [], tallies: null },
      { id: 2, title: '多选', multiple: true, max_choices: 2, options: ['丙', '丁'], my_choices: [], tallies: null }
    ]
  }
  const voteHtml = stripComments((await renderPatchedMany('/src/views/share/ShareVote.vue', [
    ['const loading = ref(true)', 'const loading = ref(false)'],
    ['const poll = ref(null)', `const poll = ref(${JSON.stringify(VOTE_SHARE)})`]
  ])).html)
  const cells = [...voteHtml.matchAll(/class="vb-opt-letter"[^>]*>([\s\S]*?)<\/span>/g)]
    .map((m) => m[1].replace(/<!--[\s\S]*?-->/g, '').trim())
  check(cells.join(' ') === 'A. B. A. B.',
    '分享页整页答卷里四个字母各占一格（单选两个、多选两个；每道题各自从 A 数起）')
  check(/vb-opt-letter"[^>]*>B\.<\/span> 丁/.test(voteHtml),
    '名字就跟在那一格后面（单选和多选共用这条写法）—— 学生作答时看见的也是齐的')
  check(voteHtml.includes('要不要聚餐') && voteHtml.includes('范围：全班') &&
    voteHtml.includes('应投 3 人'),
  '公开信息（标题、范围、人数）在页面上直接可见')
  check(voteHtml.includes('提交投票'), '能投时整页给出提交按钮')

  // ---------- 已结束：整页退成只读，按记名与否决定看得到什么 ----------
  const renderShare = (over) => renderPatchedMany('/src/views/share/ShareVote.vue', [
    ['const loading = ref(true)', 'const loading = ref(false)'],
    ['const poll = ref(null)', `const poll = ref(${JSON.stringify({ ...VOTE_SHARE, ...over })})`]
  ])
  const closedVoted = stripComments((await renderShare({
    status: 'closed', can_vote: false, has_voted: true,
    questions: VOTE_SHARE.questions.map((q) => ({ ...q, my_choices: [0] }))
  })).html)
  check(closedVoted.includes('以下是你当时的选择') &&
    closedVoted.includes('vb-picked') && !closedVoted.includes('提交投票'),
  '问卷已结束：投过的看到「你当时的选择」只读回显，没有提交按钮')
  const closedMissed = stripComments((await renderShare({
    status: 'closed', can_vote: false, has_voted: false
  })).html)
  check(closedMissed.includes('你没有参与本次投票') &&
    !closedMissed.includes('vb-picked'),
  '问卷已结束：没投过的说清楚「你没有参与」，不装作空白回显')

  const BALLOT_SHARE = {
    ...VOTE_SHARE, mode: 'ballot', status: 'closed', can_vote: false, question_count: 0,
    candidate_count: 2, questions: [],
    ballot: {
      ballot_title: '选票', max_winners: 1, instructions: '',
      candidates: [{ id: 11, name: '张三' }, { id: 12, name: '李四' }]
    }
  }
  const votedBallot = await renderShare({
    ...BALLOT_SHARE, has_voted: true,
    my_ballot: { student_name: '学生02', marks: [{ candidate_id: 11, mark: 'agree' }] }
  })
  check(stripComments(votedBallot.html).includes('以下是你当时提交的选票') &&
    stripComments(votedBallot.html).includes('投票人姓名：学生02') &&
    stripComments(votedBallot.html).includes('bp-mark') &&
    stripComments(votedBallot.html).includes('○') &&
    !stripComments(votedBallot.html).includes('提交选票'),
  '记名选票已结束：只读回显本人选票，符号还在，没有提交按钮')
  const anonymousVoted = stripComments((await renderShare({
    ...BALLOT_SHARE, has_voted: true, anonymous: true, my_ballot: null
  })).html)
  check(anonymousVoted.includes('不记名选票提交后不再提供查看') &&
    !anonymousVoted.includes('投票人姓名') &&
    !anonymousVoted.includes('bp-mark') && !anonymousVoted.includes('bp-table'),
  '不记名选票已结束：只留一句「不再提供查看」，连表都不铺')
  const ballotMissed = stripComments((await renderShare({
    ...BALLOT_SHARE, has_voted: false, my_ballot: null
  })).html)
  check(ballotMissed.includes('你没有提交选票') &&
    !ballotMissed.includes('bp-footer'),
  '选票已结束且没投：说明没提交，给的是只读空票而不是可点按钮')

  // ---------- 结果发布之后：这一页换成统计，自己的答卷不再出现 ----------
  const publishedVoted = stripComments((await renderShare({
    status: 'closed', can_vote: false, has_voted: true, results_visible: true,
    results_published: true, voted_count: 3,
    questions: VOTE_SHARE.questions.map((q) => ({ ...q, my_choices: [0], tallies: [2, 1] }))
  })).html)
  check(publishedVoted.includes('投票结果') && publishedVoted.includes('sv-opt-num') &&
    !publishedVoted.includes('vb-picked') &&
    !publishedVoted.includes('以下是你当时的选择'),
  '结果发布后问卷页只摆统计，自己的答卷（打勾回显）不再出现')
  const publishedBallot = stripComments((await renderPatchedMany('/src/views/share/ShareVote.vue', [
    ['const loading = ref(true)', 'const loading = ref(false)'],
    ['const poll = ref(null)',
      `const poll = ref(${JSON.stringify({
        ...BALLOT_SHARE, has_voted: true, results_visible: true, results_published: true,
        voted_count: 2,
        my_ballot: { marks: [{ candidate_id: 11, mark: 'agree' }] }
      })})`],
    ['const ballotResult = ref(null)', `const ballotResult = ref(${JSON.stringify({
      total_submissions: 2, valid_count: 2, invalid_count: 0, target_count: 2,
      candidates: [{ name: '张三', agree: 1, disagree: 0, abstain: 1, percent: 50, is_writein: false }]
    })})`]
  ])).html)
  check(publishedBallot.includes('计票结果') &&
    !publishedBallot.includes('bp-mark') && !publishedBallot.includes('bp-table') &&
    !publishedBallot.includes('以下是你当时提交的选票'),
  '结果发布后选票页只摆统计，本人那张选票不再回显')
  // 发起人/管理员自己打开同一链接，看到的也是统计而不是自己的答卷
  const publishedAsManager = stripComments((await renderShare({
    status: 'closed', can_vote: false, has_voted: true, results_visible: true,
    results_published: true, can_manage: true, voted_count: 3,
    questions: VOTE_SHARE.questions.map((q) => ({ ...q, my_choices: [0], tallies: [2, 1] }))
  })).html)
  check(publishedAsManager.includes('投票结果') &&
    !publishedAsManager.includes('vb-picked') &&
    !publishedAsManager.includes('以下是你当时的选择'),
  '结果发布后发起人/管理员在分享页也只摆统计，不回显自己的答卷')
  // 管理权者的 results_visible 恒为 true，页面不能拿它当开关：未投就是题目
  const managerOpen = stripComments((await renderShare({
    status: 'open', can_vote: true, has_voted: false, results_visible: true,
    results_published: false, can_manage: true, voted_count: 2,
    questions: VOTE_SHARE.questions.map((q) => ({ ...q, my_choices: [], tallies: [2, 1] }))
  })).html)
  check(managerOpen.includes('提交投票') && !managerOpen.includes('sv-results'),
  '发起人在进行中看到的是题目：不会因为 results_visible 恒真被统计顶掉、投不了票')
  // 「票数之和会大于人数」只对多选题成立，全是单选时不该挂着
  const publishedSingle = stripComments((await renderShare({
    status: 'closed', can_vote: false, has_voted: true, results_visible: true,
    results_published: true, voted_count: 3,
    questions: VOTE_SHARE.questions.map((q) => ({
      ...q, multiple: false, my_choices: [0], tallies: [2, 1]
    }))
  })).html)
  check(!publishedSingle.includes('票数之和会大于人数'),
  '全是单选题的结果页不再挂「多选题票数之和会大于人数」')
}

console.log('\n▶ 审核页：受理环节 —— 没受理审批按钮是灰的，受理过才敢批')
{
  const REVIEW = '/src/views/Review.vue'
  const src = readFileSync(`${ROOT}${REVIEW}`, 'utf8')

  // 筛选器就四档（待处理 / 待补正 / 已办结 / 全部），默认停在「全部」—— 进来先看见
  // 所有的，要收窄再自己点。待受理与已受理合在「待处理」里（都要同一个人动手），
  // 已通过和已驳回合在「已办结」里（谁都不用再动手）：具体是哪个状态看行上的 tag，
  // 不靠筛选按钮一个个摆出来（原来五个状态各占一个，一排按钮占掉半条工具栏）
  for (const v of ['leaveStatus', 'evPassStatus', 'certificateStatus']) {
    check((v === 'certificateStatus' ? src.includes("const certificateStatus = documentField('status')") && src.includes("certificate: { status: '',") && src.includes("submission: { status: '',") : new RegExp(`const ${v} = ref\\(''\\)`).test(src)), `${v} 默认停在「全部」档`)
  }
  // 逐块断，不整个文件数按钮：「已通过」「已驳回」这几个词在信息修改、导出申请那几个
  // tab 里也有（那些办件没有受理环节，该留的留着），整个文件数会数到别人身上
  for (const v of ['leaveStatus', 'evPassStatus', 'certificateStatus']) {
    const i = src.indexOf(`v-model="${v}"`)
    const block = src.slice(i, src.indexOf('</el-radio-group>', i))
    check(block.includes('value="open"') && block.includes('value="correcting"') &&
      block.includes('value="closed"') && block.includes('value=""'),
      `${v}：就四档 —— 待处理 / 待补正 / 已办结 / 全部`)
    check(!/value="(pending|accepted|approved|rejected)"/.test(block),
      `${v}：五个状态不再各占一个按钮（收进状态 tag 和这两档合称里了）`)
  }

  // 打开材料即受理：不 await（别让网络拖慢预览）、出错静默（管理员只是想看眼材料，
  // 不该因为已被别人审掉就弹红条）。显式的「受理」按钮是兜底
  const auto = src.match(
    /if \(userStore\.isAdmin\) (?:documentApiFor\(row\)\.)?accept\w+\(row\.id\)\.then\(fetch\w+List\)\.catch\(\(\) => \{\}\)/g) || []
  check(auto.length === 3, '三个预览函数各顺手受理一次，且不阻塞、出错静默')
  // 受理、撤回受理、退回补正这三件套收在一个工厂里：三个办件的动作逐字一样，
  // 抄三遍就是三次各写各的漂移机会（各自那个接口按办件传进去）
  check(src.includes('function makeReviewActions({ accept, unaccept, correct, reload, keyPrefix })') &&
    (src.match(/= makeReviewActions\(\{/g) || []).length === 3 &&
    (src.match(/keyPrefix: '/g) || []).length === 3,
    '受理三件套只有一份实现，三个办件各自调一次（key 前缀区分实体）')
  for (const fn of ['accept', 'unaccept', 'correct']) {
    check((src.match(new RegExp(`\\b${fn}: ${fn}\\w+`, 'g')) || []).length === 2 && src.includes(`${fn}: (id, ${fn === 'correct' ? 'reason, row' : 'row'}) => documentApiFor(row).${fn}Certificate`),
      `三个办件各自接下自己的 ${fn} 接口（接错一家就是给请假调证明的接口）`)
  }
  check((src.match(/correct\(row\.id, value\.trim\(\), row\)/g) || []).length === 1 &&
    src.includes('请写清楚要补什么'),
    '退回补正带着理由提交（理由要通知给申请人，空的不让交）')

  // ---------- 真渲染：同一行在四种状态下长什么样 ----------
  const who = (role) => `const userStore = useUserStore()
  userStore.info = { student_no: '2024000001', name: '甲', role: '${role}', is_external: false }`
  // 表桩对每行跑 default 插槽，所以行里那几个按钮能真断到
  const buttons = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>[\s\S]*?<\/button>/g)].map((m) => m[0])
  const label = (b) => b.replace(/<[^>]+>/g, '').trim()
  // ⚠️ 别拿 /disabled/ 直接扫整个标签：Element 渲出来的按钮里还有 class 的
  // is-disabled 和 aria-disabled="false"，两处都含「disabled」六个字母，
  // 于是「灰的」永远为真、「亮的」永远为假。只认那个真的布尔属性
  const isDisabled = (b) => /<button[^>]*\sdisabled(?=[\s>=])/.test(b)

  const WORKFLOWS = [
    {
      name: '请假', tab: 'leave', listRef: 'leaveList',
      row: (o) => ({
        id: 1, student_name: '丙', student_no: '2024000003', leave_type: '事假',
        start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00', reason: '家里有事',
        status: 'pending', has_advisor_sign: false, advisor_sign_name: '',
        advisor_opinion: '', correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    },
    {
      name: '电动车', tab: 'evpass', listRef: 'evPassList',
      row: (o) => ({
        id: 1, student_name: '戊', student_no: '2024000005', brand: '雅迪',
        plate_number: '京A1234567', status: 'pending', sign_name: '', has_sign: false,
        correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    },
    {
      name: '证明', tab: 'certificate', listRef: 'certificateList',
      row: (o) => ({
        id: 1, student_name: '己', student_no: '2024000006', title: '在读证明',
        recipient: '某某公司', status: 'pending', attachments: [{ name: 'basis.png' }],
        correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    },
    {
      name: '报送盖章', tab: 'submission', listRef: 'certificateList',
      row: (o) => ({
        kind: 'submission', id: 2, student_name: '己', student_no: '2024000006', title: '竞赛材料报送',
        recipient: '某某公司', status: 'pending', attachments: [{ name: 'basis.png' }],
        correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    }
  ]

  /** 把一行灌进对应 tab 的列表，渲一遍，回那一行里的按钮与整页文字 */
  const renderRow = async (w, role, status, extra = {}) => {
    const { html } = await renderPatchedMany(REVIEW, [
      ['const userStore = useUserStore()', who(role)],
      ["const activeTab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'change')",
        `const activeTab = ref('${w.tab}')`],
      [`const ${w.listRef} = ref([])`,
        `const ${w.listRef} = ref(${JSON.stringify([w.row({ status, ...extra })])})`]
    ])
    const bs = buttons(html)
    return { text: stripComments(html), buttons: bs, labels: bs.map(label) }
  }

  for (const w of WORKFLOWS) {
    if (['certificate', 'submission'].includes(w.tab)) {
      const empty = await renderRow(w, 'admin', 'approved', { results: [] })
      check(empty.labels.includes('上传成品'), `${w.name}：已通过但无成品时有常驻上传入口`)
      const full = await renderRow(w, 'admin', 'approved', { results: Array.from({ length: 5 }, (_, index) => ({ index, name: `${index}.pdf` })) })
      check(full.labels.includes('管理成品'), `${w.name}：已有五份仍能进入管理，删除后再补传`)
      const committee = await renderRow(w, 'committee', 'approved', { results: [] })
      check(!committee.labels.includes('上传成品') && !committee.labels.includes('管理成品'), `${w.name}：班委不能上传或管理成品`)
    }
    // 待受理：能受理，但审批按钮亮着点不动 —— 逼着人先看过材料
    const pending = await renderRow(w, 'admin', 'pending')
    check(pending.labels.includes('受理'), `${w.name}：待受理的单子有「受理」按钮`)
    check(!pending.labels.includes('撤回受理'), `${w.name}：还没受理就没有「撤回受理」`)
    const pass = pending.buttons.find((b) => label(b) === '通过')
    const reject = pending.buttons.find((b) => label(b) === '驳回')
    check(pass && isDisabled(pass) && reject && isDisabled(reject),
      `${w.name}：待受理时「通过」「驳回」是灰的`)
    check(pending.text.includes('需先受理'), `${w.name}：旁边写明了为什么点不动`)
    check(pending.text.includes('待受理'), `${w.name}：状态 tag 写着「待受理」`)

    // 已受理：按钮亮起来，并给出「撤回受理」「退回补正」两条回头路
    const accepted = await renderRow(w, 'admin', 'accepted')
    check(accepted.labels.includes('撤回受理') && accepted.labels.includes('退回补正'),
      `${w.name}：已受理的给了「撤回受理」和「退回补正」（点错了能回头）`)
    check(!accepted.labels.includes('受理'), `${w.name}：受理过的没有「受理」按钮`)
    const apass = accepted.buttons.find((b) => label(b) === '通过')
    check(apass && !isDisabled(apass), `${w.name}：已受理之后「通过」才点得动`)
    check(accepted.text.includes('已受理'), `${w.name}：状态 tag 写着「已受理」`)

    // 待补正：球在申请人那边，管理员这里不摆审批也不摆受理
    const correcting = await renderRow(w, 'admin', 'correcting')
    check(!correcting.labels.includes('通过') && !correcting.labels.includes('驳回') &&
      !correcting.labels.includes('受理'),
      `${w.name}：待补正时不摆审批和受理按钮（这时候在等申请人补齐材料）`)
    check(correcting.text.includes('待补正'), `${w.name}：状态 tag 写着「待补正」`)

    // 班委：列表看得到，受理和审批都轮不到他
    const asCm = await renderRow(w, 'committee', 'accepted')
    check(!asCm.labels.includes('受理') && !asCm.labels.includes('撤回受理') &&
      !asCm.labels.includes('通过'),
      `${w.name}：班委的列表里没有受理和审批按钮`)
  }
}

console.log('\n▶ 学生端三页：待受理/待补正能改，撤只有待受理能撤')
{
  // 三页的「我的记录」那个 tab 名和列表变量各不一样，其余断言逐字一样
  const PAGES = [
    {
      path: '/src/views/LeaveApply.vue', name: '请假',
      tabPatches: (rows) => [
        ["const activeTab = ref('apply')", "const activeTab = ref('history')"],
        ['const leaves = ref([])', `const leaves = ref(${JSON.stringify(rows)})`]
      ],
      row: (o) => ({
        id: 1, leave_type: '事假', start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00',
        reason: '家里有事', status: 'pending', reviewer_name: '', reject_reason: '',
        advisor_opinion: '', correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    },
    {
      path: '/src/views/EvPass.vue', name: '电动车',
      tabPatches: (rows) => [
        ["const activeTab = ref('apply')", "const activeTab = ref('mine')"],
        ['const list = ref([])', `const list = ref(${JSON.stringify(rows)})`]
      ],
      row: (o) => ({
        id: 1, brand: '雅迪', plate_number: '京A1234567', status: 'pending',
        sign_name: '', reject_reason: '', correction_reason: '',
        created_at: '2026-10-12 09:00', ...o
      })
    },
    {
      path: '/src/views/Certificate.vue', name: '证明',
      tabPatches: (rows) => [
        ["const activeTab = ref('apply')", "const activeTab = ref('mine')"],
        ['const list = ref([])', `const list = ref(${JSON.stringify(rows)})`]
      ],
      row: (o) => ({
        id: 1, title: '在读证明', recipient: '某某公司', status: 'pending',
        attachments: [], result_original_name: '', reject_reason: '',
        correction_reason: '', created_at: '2026-10-12 09:00', ...o
      })
    }
  ]

  const buttons = (html) =>
    [...stripComments(html).matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)]
      .map((m) => m[1].replace(/<[^>]+>/g, '').trim())

  for (const p of PAGES) {
    const show = async (row) => {
      const { html } = await renderPatchedMany(p.path, p.tabPatches([row]))
      return { text: stripComments(html), labels: buttons(html) }
    }

    const pending = await show(p.row({}))
    check(pending.labels.includes('修改') && pending.labels.includes('撤销'),
      `${p.name}：待受理的单子能改也能撤`)
    check(pending.text.includes('待受理'), `${p.name}：状态 tag 写着「待受理」`)

    const accepted = await show(p.row({ status: 'accepted' }))
    check(!accepted.labels.includes('修改') && !accepted.labels.includes('撤销'),
      `${p.name}：受理之后改不了也撤不了（要改得先找管理员撤回受理）`)
    check(accepted.text.includes('已受理'), `${p.name}：状态 tag 写着「已受理」`)

    const correcting = await show(p.row({ status: 'correcting' }))
    check(correcting.labels.includes('修改') && !correcting.labels.includes('撤销'),
      `${p.name}：待补正能改，但撤不掉（撤掉就没人知道这条要补什么了）`)
    check(correcting.text.includes('待补正'), `${p.name}：状态 tag 写着「待补正」`)

    const approved = await show(p.row({ status: 'approved', reviewer_name: '甲' }))
    check(!approved.labels.includes('修改') && !approved.labels.includes('撤销'),
      `${p.name}：办结的单子改不了也撤不了`)

    // 管理员撤销后：状态变「已撤销」，和学生自己撤（记录删掉）不是一回事 ——
    // 这条记录还在，但改不了、下不了、也不再显示当初的驳回/补正说明
    const revoked = await show(p.row({ status: 'revoked', reviewer_name: '甲' }))
    check(revoked.text.includes('已撤销'), `${p.name}：状态 tag 写着「已撤销」`)
    check(!revoked.labels.includes('修改') && !revoked.labels.includes('撤销'),
      `${p.name}：已撤销的单子改不了（撤销是终态）`)
    check(!revoked.text.includes('驳回原因') && !revoked.text.includes('补正说明'),
      `${p.name}：已撤销的不再展示当初的审核说明`)
  }

  // 退回补正的理由是让申请人照办的话，得看得见才补得对。请假那页有一列「审核意见」
  // 直接摊开写；另两页挂在「补正说明」的悬浮提示上（提示内容是 prop，SSR 渲不出来，
  // 那两页只能断源码）
  const APPLY = '/src/views/LeaveApply.vue'
  const leaveRow = (o) => ({
    id: 1, leave_type: '事假', start_at: '2026-10-15 08:00', end_at: '2026-10-17 18:00',
    reason: '家里有事', status: 'correcting', reviewer_name: '', reject_reason: '',
    advisor_opinion: '', created_at: '2026-10-12 09:00', ...o
  })
  const history = (r) => [
    ["const activeTab = ref('apply')", "const activeTab = ref('history')"],
    ['const leaves = ref([])', `const leaves = ref(${JSON.stringify([r])})`]
  ]
  const { html: correcting } = await renderPatchedMany(APPLY,
    history(leaveRow({ correction_reason: '照片反光看不清车牌' })))
  check(stripComments(correcting).includes('需补正：照片反光看不清车牌'),
    '请假：退回补正的理由跟状态一起看得见')

  // ⚠️ 这条是修的一个自相矛盾：tag 写着「已受理」，旁边那列却还写「待审核」
  const { html: accepted } = await renderPatchedMany(APPLY, history(leaveRow({ status: 'accepted' })))
  check(stripComments(accepted).includes('已受理，等待审批'),
    '请假：已受理那一行的「审核意见」列不写「待审核」（同一行两句话得对得上）')

  for (const p of ['/src/views/EvPass.vue', '/src/views/Certificate.vue']) {
    const src = readFileSync(`${ROOT}${p}`, 'utf8')
    check(/:content="row\.correction_reason"/.test(src),
      `${p.slice(p.lastIndexOf('/') + 1)}：补正理由挂在悬浮提示上`)
    check(src.includes('补正说明'), `${p.slice(p.lastIndexOf('/') + 1)}：那一处有可点的说明`)
  }
}

console.log('\n▶ 待办口径：红点、删学生拦截、状态名与状态机同源')
{
  const be = (p) => readFileSync(`${ROOT}/../backend/app/${p}`, 'utf8')

  // 五个状态字面量散在三个 api、badges、students、workspace 里各写一遍的话，写错
  // 一处不报错、只会静默计数为 0 —— 所以口径统一由这一个模块出
  const flow = be('services/review_flow.py')
  check(/ADMIN_TODO = \(STATUS_PENDING, STATUS_ACCEPTED\)/.test(flow),
    '待办 = 待受理 + 已受理')
  check(/UNFINISHED = \(STATUS_PENDING, STATUS_ACCEPTED, STATUS_CORRECTING\)/.test(flow),
    '未办结比待办多一个待补正（那种单子在等申请人，管理端不催它）')

  const badges = be('api/badges.py')
  check((badges.match(/_count\(db, \w+, ADMIN_TODO\)/g) || []).length === 4,
    '三个办件的红点数的是 ADMIN_TODO（已受理未审批的也得进红点）')
  check(!/_count\(db, (LeaveRequest|EvPassRequest|CertificateRequest), "pending"\)/.test(badges),
    '没有哪个办件还在数裸 "pending" —— 那样写的红点会在受理那一刻凭空少一个')

  const students = be('api/students.py')
  const blockers = students.slice(students.indexOf('checks = ('),
    students.indexOf('for model, belongs, label, statuses'))
  const blocks = blockers.split(/\n(?=        \()/).map((s) => s.trim())
  const blockOf = (model) => blocks.find((s) => s.includes(`${model},`)) || ''
  for (const m of ['LeaveRequest', 'CertificateRequest', 'SubmissionRequest', 'EvPassRequest']) {
    check(blockOf(m).endsWith('UNFINISHED),'),
      `删学生拦得住没办结的${m}（已受理、待补正的都算没办结，不然那些待办没人收尾）`)
  }
  // 信息修改和签字查看没有受理环节，只认 pending —— 整组套 UNFINISHED 会让这两类
  // 永远删不掉学生
  for (const m of ['ChangeRequest', 'SignPhotoRequest']) {
    check(blockOf(m).includes('(STATUS_PENDING,)'), `${m} 没有受理环节，仍只认 pending`)
  }

  const ws = be('api/workspace.py')
  for (const label of ['待受理', '已受理', '待补正']) {
    check((ws.match(new RegExp(`\\("${label}", "\\w+"\\)`, 'g')) || []).length === 4,
      `「我提交的」里三个办件都认得「${label}」（漏一档就把英文状态名直接显示给学生）`)
  }
}

console.log('\n▶ 材料预览小窗：慢网络下要看得见在加载，关了就别再传')
{
  const src = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')

  // 图片分支原来既不显示进度、也没有遮罩：点开请假证明材料是一整片空白，
  // 而这些材料常有几 MB 的扫描件，慢网络下要等好一会儿，看着像点坏了
  // 下载按钮上的百分比：progress 是 { loaded, total }，直接拼进模板会印成
  // 「[object Object]%」。慢网络下用户看到的就是这一串乱码
  check(src.includes('const downloadPercent = computed'),
    '下载按钮的百分比从 { loaded, total } 算出来')
  check(src.includes('navigator.canShare') && src.includes('navigator.share') &&
    src.includes('>分享</el-button>') && src.includes('AbortError'),
  'FileViewer 下载按钮旁有系统分享入口，取消分享静默处理')
  check(!/progress \+ '%'/.test(src),
    '按钮上不再直接把 progress 对象拼成 [object Object]%')

  check(src.includes('v-loading="loadingImage"'), '图片分支挂了加载遮罩')
  check(/:element-loading-text="loadingText"/.test(src.slice(0, src.indexOf('<!-- PDF -->'))),
    '遮罩上带进度文字（和 PDF 分支共用同一句）')

  const loadImage = src.slice(src.indexOf('async function loadImage()'))
  const body = loadImage.slice(0, loadImage.indexOf('\n}'))
  check(body.includes('progress.value = { loaded, total }'),
    '取图片时报进度 —— 不报的话遮罩上只能写「正在加载…」')
  check(body.includes('inFlight.signal'), '把取消信号递给请求')
  check(body.includes('isCanceled(e)'), '关窗掐掉的请求不弹「加载失败」')

  // 关掉小窗时在传的那份要停：不掐的话它会一直占着带宽传完没人要的字节，
  // 用户重开一次就是两份在下
  check(/if \(!val\) \{[\s\S]{0,160}abortInFlight\(\)/.test(src), '关窗就把还在传的那份停掉')

  // PDF 那条路同样处理（大 PDF 比图片更占带宽）
  const loadPdf = src.slice(src.indexOf('async function loadPdf()'))
  check(loadPdf.slice(0, loadPdf.indexOf('\n}')).includes('inFlight.signal'), 'PDF 也递了取消信号')
}

console.log('\n▶ 材料预览小窗：图片能转正（手机拍的证明经常是躺着的）')
{
  const src = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')

  check(
    src.includes('@click="rotateLeft"') && src.includes('@click="rotateRight"'),
    '图片工具条有向左 / 向右旋转两个按钮'
  )
  check(
    /rotate\.value \+ 270\) % 360/.test(src) && /rotate\.value \+ 90\) % 360/.test(src),
    '每次转 90°，角度归一化到 0~359'
  )
  check(src.includes('rotate(${rotate}deg)'), '旋转真的应用在图片的 transform 上')
  check(/async function handleVisibilityChange\(val\)[\s\S]{0,400}rotate\.value = 0/.test(src) && src.includes('watch(() => props.modelValue, handleVisibilityChange)') && src.includes('onMounted(() => handleVisibilityChange(props.modelValue))'), '每次打开都从正向开始')
  // PDF 不跟着转：那两个按钮只写在图片分支里，PDF 分支没有
  const pdfBranch = src.slice(src.indexOf('<!-- PDF -->'), src.indexOf('<!-- 不支持的类型 -->'))
  check(!pdfBranch.includes('rotateLeft'), 'PDF 工具条没有旋转按钮')

  // 真渲染一遍图片分支。SSR 下 el-dialog 正文不渲染，得套上会渲染的桩
  const { html } = await render(
    '/src/components/FileViewer.vue',
    { ElDialog: ElDialogStub },
    { modelValue: true, fileName: '证明.jpg', fileUrl: '/x.jpg' }
  )
  check(html.includes('向左旋转'), '向左旋转按钮带说明（图标按钮没有文字）')
  check(html.includes('向右旋转'), '向右旋转按钮带说明')
}

console.log('\n▶ 材料预览小窗：Word 能看个文字，不还原排版也不带字体')
{
  const src = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')

  check(/\.docx\?\$/.test(src) && src.includes("return 'word'"), 'doc / docx 走 Word 分支')
  check(src.includes('extractWordText'), '正文抽取交给 utils/docText')

  const wordBranch = src.slice(src.indexOf("fileType === 'word'"), src.indexOf('<!-- 不支持的类型 -->'))
  check(wordBranch.includes('只抽取了文字内容示意'), '明说了只抽文字，排版不在预览范围')
  check(wordBranch.includes('v-loading="loadingWord"'), 'Word 分支也有加载遮罩')
  check(!/@font-face/.test(src), '不内置任何字体（不引字体、不塞样式）')

  const loadWord = src.slice(src.indexOf('async function loadWord()'))
  const body = loadWord.slice(0, loadWord.indexOf('\n}'))
  check(body.includes('inFlight.signal'), '取文件时递了取消信号')
  check(body.includes('progress.value = { loaded, total }'), '取文件时报进度')
  check(body.includes('wordTruncated'), '长文档只留前一段并提示后面还有')
  check(/if \(!val\) \{[\s\S]{0,160}abortInFlight\(\)/.test(src), '关窗就把还在传的那份停掉')

  // 不引第三方 docx / zip 库：docx 的解压交给浏览器自带的 DecompressionStream
  const docTextSrc = readFileSync(`${ROOT}/src/utils/docText.js`, 'utf8')
  check(docTextSrc.includes("DecompressionStream('deflate-raw')"), 'docx 用浏览器自带的 DecompressionStream 解包')
  check(!/from '(docx|mammoth|jszip|pizzip)/.test(docTextSrc), '没引第三方 docx / zip 解析库')

  const { html } = await render(
    '/src/components/FileViewer.vue',
    { ElDialog: ElDialogStub },
    { modelValue: true, fileName: '班会材料.docx', fileUrl: '/x.docx' }
  )
  check(stripComments(html).includes('只抽取了文字内容示意'), 'Word 弹框里能看见「只抽文字」的说明')
}

console.log('\n▶ 预览框翻页：左右触控 + 底部浮动栏，和 PdfViewer 一致')
{
  const viewer = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')
  const pdfViewer = readFileSync(`${ROOT}/src/components/PdfViewer.vue`, 'utf8')

  // 工具条那对文字按钮在手机上不好点也占地方，翻页改由左右热区承担
  const pdfBranch = viewer.slice(viewer.indexOf("fileType === 'pdf'"), viewer.indexOf('<!-- Word：只抽文字示意'))
  check(pdfBranch.includes('page-hit-left') && pdfBranch.includes('page-hit-right'),
    'PDF 预览有左右两侧的点击热区')
  check(pdfBranch.includes('pdf-bottom-bar') && pdfBranch.includes('{{ currentPage }} / {{ totalPages }}'),
    '底部浮动栏显示页码并提供翻页')
  check(!/上一页[\s\S]{0,40}<\/el-button>[\s\S]{0,200}viewer-toolbar/.test(pdfBranch.slice(0, 400)),
    '工具条不再放「上一页/下一页」文字按钮')
  check(/v-if="totalPages > 1"[\s\S]{0,80}page-hit-left/.test(pdfBranch),
    '单页文件不画热区（没有可翻的页，画出来只是碍眼）')

  // 两个查看器的交互要一致，不然同一份 PDF 在两处手感不同
  for (const cls of ['page-hit', 'hit-icon']) {
    check(viewer.includes(`class="${cls}`) && pdfViewer.includes(cls),
      `FileViewer 与 PdfViewer 都有 ${cls}`)
  }
}

console.log('\n▶ 成品是压缩包：不弹「不支持预览」，直接下载')
{
  // 成品允许 zip / rar / 7z（整包扫描件常这么交），这些在预览框里只有一句
  // 「不支持」，而下载按钮以前还被 fileType !== 'unknown' 一起藏掉 —— 点开就是死路
  const viewer = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')
  check(!viewer.includes("showDownload && fileType !== 'unknown'"),
    '不能再把「未知类型」的下载按钮藏起来')
  check(viewer.includes("class=\"unsupported-download\"") &&
    viewer.includes('@click="handleDownload"'),
  '不能预览时，下载按钮就摆在中间')

  const dl = readFileSync(`${ROOT}/src/utils/download.js`, 'utf8')
  check(/export function canPreviewFile/.test(dl), '能不能预览由 canPreviewFile 统一判')
  check(/export function isPdfFile/.test(dl) && /export function nativeDownload/.test(dl) &&
    /if \(isPdfFile\(filename\) && nativeDownload\(url, filename\)\) return/.test(dl),
  'PDF 下载统一交给浏览器原生附件下载，避开 Safari blob 预览')
  const downloadUtil = await server.ssrLoadModule('/src/utils/download.js')
  check(downloadUtil.isPdfFile('证明.PDF') && !downloadUtil.isPdfFile('材料.zip'),
    'PDF 判定按 .pdf 后缀且大小写不敏感')

  const { canPreviewFile } = await server.ssrLoadModule('/src/utils/download.js')
  check(canPreviewFile('证明.pdf') && canPreviewFile('扫描件.zip') === false,
    'PDF 能预览，压缩包不能')
  check(canPreviewFile('材料.docx') && canPreviewFile('依据.rar') === false,
    'Word 能预览，rar 不能')
  check(canPreviewFile('照片.JPG') && canPreviewFile('包.7Z') === false,
    '后缀大小写不影响判断')

  const cert = readFileSync(`${ROOT}/src/views/Certificate.vue`, 'utf8')
  check(/if \(!canPreviewFile\(name\)\) \{[\s\S]{0,120}downloadResult\(row, index, name\)/
    .test(cert), '点成品遇压缩包直接下载，不开预览框')
  check(/if \(!canPreviewFile\(item\?\.name\)\) \{[\s\S]{0,120}downloadAttachment\(row, index/
    .test(cert), '依据/范本遇压缩包同样直接下载')
  check(cert.includes('function downloadResult(') && cert.includes('function downloadAttachment('),
    '两条直接下载各自走 downloadFile，带 ?download=1 记成「下载」')
}

console.log('\n▶ Word 文字抽取：docx 走 zip+XML，doc 走 CFB，坏了要说人话')
{
  const { extractWordText } = await server.ssrLoadModule('/src/utils/docText.js')
  const { deflateRawSync } = await import('node:zlib')

  /** 拼一个只含一个文件的 zip（deflate 压缩，和真 docx 一致） */
  function makeZip(name, content) {
    const raw = Buffer.from(content, 'utf8')
    const packed = deflateRawSync(raw)
    const nameBuf = Buffer.from(name, 'utf8')
    const local = Buffer.alloc(30)
    local.writeUInt32LE(0x04034b50, 0)
    local.writeUInt16LE(20, 4)
    local.writeUInt16LE(0x800, 6) // 名字是 UTF-8
    local.writeUInt16LE(8, 8) // deflate
    local.writeUInt32LE(packed.length, 18)
    local.writeUInt32LE(raw.length, 22)
    local.writeUInt16LE(nameBuf.length, 26)
    const central = Buffer.alloc(46)
    central.writeUInt32LE(0x02014b50, 0)
    central.writeUInt16LE(20, 4)
    central.writeUInt16LE(20, 6)
    central.writeUInt16LE(0x800, 8)
    central.writeUInt16LE(8, 10)
    central.writeUInt32LE(packed.length, 20)
    central.writeUInt32LE(raw.length, 24)
    central.writeUInt16LE(nameBuf.length, 28)
    const eocd = Buffer.alloc(22)
    eocd.writeUInt32LE(0x06054b50, 0)
    eocd.writeUInt16LE(1, 8)
    eocd.writeUInt16LE(1, 10)
    eocd.writeUInt32LE(central.length + nameBuf.length, 12)
    eocd.writeUInt32LE(local.length + nameBuf.length + packed.length, 16)
    return new Uint8Array(Buffer.concat([local, nameBuf, packed, central, nameBuf, eocd]))
  }

  const docx = makeZip('word/document.xml',
    '<w:document><w:body>' +
    '<w:p><w:r><w:t>第一次班会通知</w:t></w:r></w:p>' +
    '<w:p><w:r><w:t>时间 &amp; 地点</w:t></w:r></w:p>' +
    '</w:body></w:document>')
  const paras = await extractWordText(docx, '通知.docx')
  check(paras.length === 2 && paras[0] === '第一次班会通知', 'docx 按段落抽出正文')
  check(paras[1] === '时间 & 地点', 'docx 里的 XML 实体还原成字符')
  check((await extractWordText(makeZip('word/styles.xml', '<w:styles/>'), '空.docx').catch(() => null)) === null,
    '没有正文的 docx 报错而不是显示一篇空白')

  /** 拼一个最小 CFB（Word 97-2003 的容器），WordDocument 流放在 mini stream 里 */
  function makeDoc(text) {
    const S = 512
    const content = Buffer.from(text, 'utf16le')
    const hdr = Buffer.alloc(S)
    Buffer.from('D0CF11E0A1B11AE1', 'hex').copy(hdr)
    hdr.writeUInt16LE(0x3e, 24)
    hdr.writeUInt16LE(3, 26)
    hdr.writeUInt16LE(0xfffe, 28)
    hdr.writeUInt16LE(9, 30)
    hdr.writeUInt16LE(6, 32)
    hdr.writeUInt32LE(1, 44) // FAT 扇区数
    hdr.writeUInt32LE(1, 48) // 目录扇区
    hdr.writeUInt32LE(4096, 56) // mini stream 阈值
    hdr.writeUInt32LE(2, 60) // mini FAT
    hdr.writeUInt32LE(1, 64)
    hdr.writeUInt32LE(0xfffffffe, 68)
    for (let i = 0; i < 109; i++) hdr.writeUInt32LE(i === 0 ? 0 : 0xffffffff, 76 + i * 4)

    const fat = Buffer.alloc(S, 0xff)
    ;[0xfffffffd, 0xfffffffe, 0xfffffffe, 0xfffffffe]
      .forEach((v, i) => fat.writeUInt32LE(v, i * 4))

    const entry = (name, type, start, size, child = 0xffffffff) => {
      const e = Buffer.alloc(128)
      const raw = Buffer.concat([Buffer.from(name, 'utf16le'), Buffer.alloc(2)])
      raw.copy(e)
      e.writeUInt16LE(raw.length, 64)
      e.writeUInt8(type, 66)
      e.writeUInt8(1, 67)
      e.writeUInt32LE(0xffffffff, 68)
      e.writeUInt32LE(0xffffffff, 72)
      e.writeUInt32LE(child, 76)
      e.writeUInt32LE(start, 116)
      e.writeUInt32LE(size, 120)
      return e
    }
    const dir = Buffer.alloc(S)
    entry('Root Entry', 5, 3, S, 1).copy(dir, 0)
    entry('WordDocument', 2, 0, content.length).copy(dir, 128)
    const minifat = Buffer.alloc(S, 0xff)
    minifat.writeUInt32LE(0xfffffffe, 0)
    const mini = Buffer.alloc(S)
    content.copy(mini)
    return new Uint8Array(Buffer.concat([hdr, fat, dir, minifat, mini]))
  }

  const docParas = await extractWordText(makeDoc('张三的请假申请\n因病请假三天'), '请假.doc')
  check(docParas.length === 1 && docParas[0].includes('张三的请假申请'),
    '.doc 能从 WordDocument 流里扫出正文')
  check(!/[\ufffd]/.test(docParas[0]), '.doc 里的中文没被拆成乱码')

  const badDoc = await extractWordText(new Uint8Array([1, 2, 3]), 'x.doc').catch((e) => e.message)
  check(badDoc === '不是有效的 Word 文档', '损坏的 doc 给一句人话，而不是静默空白')
}

console.log('\n▶ 弱网首屏：图表库按需且不挡首页，图标不整包进产物')
{
  const iconNames = new Set(Object.keys(Icons))

  /** 遍历 src 下每个 .vue/.js（main.js 除外），把源码交给回调 */
  function eachSource(fn) {
    ;(function walk(dir) {
      for (const e of readdirSync(dir, { withFileTypes: true })) {
        const p = `${dir}/${e.name}`
        if (e.isDirectory()) { walk(p); continue }
        if (!/\.(vue|js)$/.test(e.name) || p.endsWith('/src/main.js')) continue
        fn(p, readFileSync(p, 'utf8'))
      }
    })(`${ROOT}/src`)
  }

  // ---- 图表库 ----
  // 全站体积最大的一件就是它：裸 `import * as echarts from 'echarts'` 会把整个图表库
  // 打进产物（实测 1.04MB / gzip 343KB）。首页是落地页、还非要画两张饼图，于是每个访客、
  // 每台新设备头一屏都得先下完这一份。这一节盯的就是「别再引全量」「首屏别等它」。
  const chartSrc = readFileSync(`${ROOT}/src/utils/chart.js`, 'utf8')
  check(/from 'echarts\/core'/.test(chartSrc), '按需入口用 echarts/core，不是全量 echarts')

  // 用到的图表类型和交互组件都得在 use() 里注册。**漏一个不会报错** ——
  // echarts.init 照常成功，只是那张图一片空白，属于最难查的那种
  const useBlock = chartSrc.slice(chartSrc.indexOf('echarts.use(['), chartSrc.indexOf('])'))
  const modules = ['PieChart', 'BarChart', 'TooltipComponent', 'LegendComponent', 'GridComponent', 'CanvasRenderer']
  check(modules.every((m) => useBlock.includes(m)),
    `图表类型与交互组件都注册了（缺：${modules.filter((m) => !useBlock.includes(m)).join(', ') || '无'}）`)

  const dashSrc = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')
  check(!dashSrc.includes("@/utils/chart"),
    '首页移除性别图后不再下载图表库')
  check(!/^\s*import .*'echarts/m.test(dashSrc), '首页顶部没有静态引图表库（那样整页都得等它下完）')

  // 分类统计页是懒加载路由，静态引入没有代价；但也得从同一个按需模块拿
  const statSrc = readFileSync(`${ROOT}/src/views/Statistics.vue`, 'utf8')
  // 统计页现在从 utils/chart 拿的是「共用图表件」（renderDonut/renderBar + 色板），
  // 不再是裸的 echarts 实例；只要还从这个模块取、没绕过去直接引 'echarts' 就行
  check(/from '@\/utils\/chart'/.test(statSrc) && /renderDonut/.test(statSrc),
    '分类统计页从 utils/chart 拿图表件（与首页同一套）')

  // 兜底：除了 utils/chart.js 自己，全站不许再有第二处直接引 echarts ——
  // 绕过去一处，上面那些按需注册就全白做了，而且体积要到发版看产物才发现
  const bypass = []
  eachSource((p, s) => {
    if (p.endsWith('/src/utils/chart.js')) return
    if (/from\s+'echarts(\/|')/.test(s)) bypass.push(p.replace(ROOT, ''))
  })
  check(bypass.length === 0, `没有别处绕过 utils/chart 直接引 echarts（现在：${bypass.join(', ') || '无'}）`)

  // ---- 图标 ----
  // 原来写的是 `import * as ElementPlusIconsVue` + 循环注册，那会让打包器的 tree-shaking
  // 完全失效：图标包 293 个图标整包进首屏，而全站真正用到的只有六十来个。
  const mainSrc = readFileSync(`${ROOT}/src/main.js`, 'utf8')
  // 锚在行首：main.js 的注释里也写着「原来写的是 import * as ...」，不锚的话自己把自己判红
  check(!/^import \* as/m.test(mainSrc), '图标不再整包 import *（那会废掉 tree-shaking）')
  check(/} from '@element-plus\/icons-vue'/.test(mainSrc), '图标改为具名引入')

  // 注册表就是 main.js 里那份 ICONS 对象。漏登记**不会报错**，Vue 只在控制台留一句
  // "Failed to resolve component"，页面上那个位置就是空的 —— 图标本来就小，很难发现。
  // 所以反向扫一遍全站：用到哪些图标名，必须都在清单里。
  const at = mainSrc.indexOf('const ICONS = {')
  const registry = new Set(
    [...mainSrc.slice(at, mainSrc.indexOf('}', at)).matchAll(/[A-Z][A-Za-z0-9]*/g)].map((m) => m[0])
  )
  check(registry.size >= 40, `main.js 里登记着 ${registry.size} 个图标`)

  // 两种写法都要覆盖：模板里的 <el-icon><Bell /></el-icon> 与 :icon="Bell"，
  // 以及 App.vue 侧边菜单、首页快捷入口那种 `icon: 'Bell'` 字符串（最后走 <component :is>）。
  // 串里的假阳性（'Service' 之类）靠 iconNames 过滤掉
  const referenced = new Map()
  eachSource((p, s) => {
    for (const re of [/<([A-Z][A-Za-z0-9]*)\s*\/>/g, /:icon="([A-Z][A-Za-z0-9]*)"/g, /'([A-Z][A-Za-z0-9]*)'/g]) {
      for (const m of s.matchAll(re)) if (iconNames.has(m[1])) referenced.set(m[1], p.replace(ROOT, ''))
    }
  })
  const missing = [...referenced].filter(([name]) => !registry.has(name))
  check(missing.length === 0,
    `用到的 ${referenced.size} 个图标都登记了（缺：${missing.map(([n, p]) => `${n}@${p}`).join(', ') || '无'}）`)

  // 首页现在完全不引图表库（性别图已移除），SSR 这条路上自然也不会加载它，
  // 于是这一页能直接真渲染、断到用户看得见的文案
  const { html, warns } = await render('/src/views/Dashboard.vue')
  const body = stripComments(html)
  check(body.includes('class="dashboard"'), '首页真渲染出来了（图表库动态引入之前这一页渲染不了）')
  // 性别图已从首页移除（换成最近通知），页面不再需要任何图表容器 ——
  // 也没有图表库要等，这条同时说明首页彻底不依赖 ECharts
  check(!body.includes('chart-container'), '首页不再有图表容器（性别图已移除）')
  check(body.includes('最近通知'), '首页有最近通知卡')
  // 天气卡：SSR 时 weather 还是 null，走的是「未配置/取不到」那条占位分支，
  // 卡片本身必须渲染出来，否则客户端拿到数据也没地方放
  check(body.includes('weather-card') && body.includes('weather-body'),
    '天气卡渲染出来了（数据等接口）')
  const dashboardSrc = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')
  check(dashboardSrc.includes('weather.source_label'),
    '天气卡上的数据源名跟接口走，不写死 Open-Meteo')
  check(dashboardSrc.includes('weatherBannerClass') &&
    dashboardSrc.includes('weather-banner--${color}'),
  '天气横幅按后端给的预警颜色换肤')
  check(dashboardSrc.includes("banner.lines.join(' ')") &&
    !dashboardSrc.includes("banner.lines.join('；')"),
  '天气横幅多条详情用空格分隔，不再出现「。；」')

  // 夜间时段：个人提醒（免打扰）与管理员横幅（夜间时段）共用同一张表单。
  // 原先那个「忽略夜间天气」开关已经并进来，表单里不许再出现 ignore_night
  const ruleFormSrc = readFileSync(`${ROOT}/src/components/WeatherRuleForm.vue`, 'utf8')
  check(ruleFormSrc.includes('v-model="rule.quiet_start"') &&
    ruleFormSrc.includes('v-model="rule.quiet_end"') &&
    ruleFormSrc.includes('官方预警不受影响'),
  '天气规则表单里的夜间时段写清「不推送 + 降水/降雪/雷暴不算数」')
  check(!ruleFormSrc.includes('ignore_night'),
    '「忽略夜间天气」开关已合并进夜间时段，不再有第二个开关')
  const noticeSettingSrc = readFileSync(`${ROOT}/src/components/WeatherNotifySetting.vue`, 'utf8')
  const adminSrc = readFileSync(`${ROOT}/src/views/Admin.vue`, 'utf8')
  check(noticeSettingSrc.includes('quiet_start: 22') && noticeSettingSrc.includes('source_label'),
    '个人提醒默认 22–7 免打扰，数据源名字由后端下发')
  // 天气卡地点已从 .env 迁到「系统管理 → 天气」：三项都得是管理员可改的，
  // 并且配了高德 Key 时能用地图点选（MapPicker 自己降级成手填）
  check(adminSrc.includes('天气卡地点') &&
    ['name', 'lat', 'lng'].every((k) => adminSrc.includes(`weatherBanner.${k}`)),
  '管理员能改天气卡的显示名和经纬度')
  check(adminSrc.includes('<MapPicker') && adminSrc.includes(':auto-locate="false"') &&
    adminSrc.includes('onWeatherPoint'),
  '管理员配置地点时能用高德地图点选（没配 Key 时降级成填经纬度）')
  check(adminSrc.includes('经纬度要一起填'),
    '管理员只填一个坐标时会提示经纬度要成对')
  // 网站地址、巡检间隔（分钟）、数据源与和风 Key 也归管理员
  check(['site_url', 'notify_interval_minutes'].every(
    (k) => adminSrc.includes(`weatherBanner.${k}`)),
  '天气网站和巡检间隔（分钟）也能在后台改')
  check(adminSrc.includes('notify_interval_minutes: 10') && adminSrc.includes(':max="1440"'),
    '默认 10 分钟，上限 1440 分钟（24 小时）')
  check(adminSrc.includes("weatherBanner.source === 'qweather'") &&
    adminSrc.includes('qweather_key') && adminSrc.includes('qweather_host'),
  '管理员能选数据源并填和风 Key / API Host')
  check(adminSrc.includes('选了和风天气就要填 API Key'),
    '选了和风却没填 Key 时前端先拦住（后端同口径）')
  // 只盯图标：这个桩环境没装 vue-router，router-link 解析不到是桩的事，和图标无关
  const unresolved = warns
    .map((w) => (w.match(/Failed to resolve component: (\w+)/) || [])[1])
    .filter((n) => n && iconNames.has(n))
  check(unresolved.length === 0, `首页没有解析不到的图标（现在：${unresolved.join(', ') || '无'}）`)
}

console.log('\n▶ 首屏瘦身：Element Plus 改按需，弹窗文案还得是中文')
{
  // 断「源码里不再有 X」时得先把行注释去掉：解释这件事为什么要改的注释里
  // 恰恰会写着原来那句 —— 不断的话，注释自己把自己判红（这份文件里踩过）。
  // 只管整行的 //，本文件要断的几句都写在整行注释里
  const noLineComments = (s) => s.replace(/^\s*\/\/.*$/gm, '')

  const viteSrc = readFileSync(`${ROOT}/vite.config.js`, 'utf8')
  const mainSrc = noLineComments(readFileSync(`${ROOT}/src/main.js`, 'utf8'))

  // 全量 app.use(ElementPlus) 会把八十来个组件连同样式整个塞进首屏 ——
  // 实测入口因此多出 838KB JS（gzip 267KB）和 354KB 样式。改成按需之后，
  // 走哪页带哪些组件，入口的 gzip 从 468.9KB 掉到 234.6KB。
  check(!/app\.use\(ElementPlus\b/.test(mainSrc), 'main.js 不再整包 app.use(ElementPlus)')
  check(!/element-plus\/dist\/index\.css/.test(mainSrc), '也不再整包引 dist 那份样式')
  check(/ElementPlusResolver\(\{\s*importStyle:\s*'css'\s*\}\)/.test(viteSrc),
    'vite.config.js 挂着 Element Plus 的按需解析器')
  // dirs 置空是刻意的：本项目的组件一律显式 import，少一层「这个名字从哪来」的谜题，
  // 代码跳转和全局搜索都还认。填上 src/components 会让插件替我们隐式注册
  check(/dirs:\s*\[\]/.test(viteSrc), '按需插件只管 Element Plus（dirs 置空）')

  // 深色主题变量挂在 .dark 类下，不属于任何一个组件，按需插件带不上它。
  // 删掉不会报错，只是切到深色模式时颜色全不对
  check(/element-plus\/theme-chalk\/dark\/css-vars\.css/.test(mainSrc),
    '深色主题的 css-vars 还留着（按需插件不管它）')

  // ---------- 毛玻璃：三档浓度 + 两套降级 ----------
  // 全站一个 blur 值会让「浮层和内容面」看起来一样厚，也容易在手机上拖慢滚动；
  // 这两条钉住分档与降级，删掉其中任何一段都不会报错、只会悄悄退化成白底
  const styleCss = readFileSync(`${ROOT}src/styles/main.css`, 'utf8')
  check(styleCss.includes('--app-glass-blur:') &&
    styleCss.includes('--app-glass-blur-float:'),
  '磨砂分档：内容面 / 浮层用不同的 blur 与透明度')
  check(/\.page-card\s*\{[^}]*backdrop-filter:\s*blur\(var\(--app-glass-blur\)\)/.test(styleCss),
    '内容卡片真的开了磨砂，不再只是半透明白底')
  check(styleCss.includes('prefers-reduced-transparency: reduce') &&
    styleCss.includes('@supports not'),
  '磨砂有两套降级：不支持 backdrop-filter、系统开了「降低透明度」')
  check(styleCss.includes('手机上关掉内容面的磨砂') &&
    /\.page-card[\s\S]{0,200}?backdrop-filter: none/.test(styleCss),
  '手机上关掉内容面磨砂，滚动不掉帧')
  const loginSrc = readFileSync(`${ROOT}src/views/Login.vue`, 'utf8')
  const shareSrc = readFileSync(`${ROOT}src/components/share/ShareLayout.vue`, 'utf8')
  check(loginSrc.includes('var(--app-glass-blur-float)') &&
    shareSrc.includes('var(--app-glass-blur-float)'),
  '登录卡与分享卡用同一档浮层磨砂，不再各写一个 18px')

  // 这三样按需插件看不见：ElMessage / ElMessageBox 是当函数调出来的（模板里没有
  // 对应标签），ElLoading 是全局指令 v-loading 的本体（全站 49 处在用）。
  // 装它们不只是「能用」—— install 里那句 fn._context = app._context 是这些
  // 脱离组件树的弹窗/遮罩认出自己属于哪个应用、从而拿到全局配置的唯一途径
  for (const name of ['ElMessage', 'ElMessageBox', 'ElLoading']) {
    check(new RegExp(`app\\.use\\(${name}\\)`).test(mainSrc), `${name} 自己装了（按需插件看不见它）`)
  }

  // 中文文案。原来是 `app.use(ElementPlus, { locale: zhCn })` 顺手带的，
  // 现在靠 provideGlobalConfig 的第三个参数：它除了 provide 给整棵组件树，
  // 还把这配置写进模块级的**后备值** —— 函数调出来的弹窗并不在组件树上，
  // 拿不到 provide，走的正是这条后备路。少了那个 true，按钮会退回英文 OK / Cancel
  check(/provideGlobalConfig\(\s*\{\s*locale:\s*zhCn\s*\},\s*app,\s*true\s*\)/.test(mainSrc),
    'provideGlobalConfig 传了第三个参数 true（少了它弹窗按钮就是英文）')

  // SSR 回归测试靠全局注册的桩组件让表格出内容（本文件开头的 ElTableStub 那几件）。
  // 按需插件会让 SFC 直接 import 真组件、绕过全局注册，一百多条断言会一起红 ——
  // 所以测试态必须能把它关掉。这个口子没了，整个测试套件就废了
  check(/mode === 'test'/.test(viteSrc), "vite.config.js 留着 mode === 'test' 这个逃生口")
}

console.log('\n▶ 缓存：接口的默认值搬到了后端，压给上游的 Vary 不能少')
{
  /**
   * 取 `/api/` 那个 location 块的正文（到下一个 4 空格缩进的右花括号为止），
   * 并去掉 `#` 注释 —— 解释「这里原来有那句 add_header」的注释里正好写着那几个字，
   * 不去掉的话注释自己就把断言判红
   */
  function apiBlock(src) {
    const start = src.indexOf('location ^~ /api/')
    if (start < 0) return ''
    return src.slice(start, src.indexOf('\n    }', start)).replace(/^\s*#.*$/gm, '')
  }

  // 三份配置内容基本重合，改功能项三份都要改（这个仓库里踩过「只改一份、
  // 镜像里那份没动」的坑），所以这里三份一起断
  for (const file of ['nginx.conf', 'nginx.conf.template', 'docker-entrypoint.sh']) {
    const src = readFileSync(`${ROOT}/${file}`, 'utf8')

    // add_header 是**追加**不是覆盖：写在这儿会把后端特意给照片设的
    // 「private, max-age=31536000」顶成两个 Cache-Control，而 no-store 只要
    // 出现一个就生效 —— 学生名单页三十多张照片每进一次就重下一遍。
    // 那句默认值现在在后端 DefaultCacheControlMiddleware 里（它只补默认值、
    // 不覆盖已表态的），配套断言在 backend/tests/test_cache_control.py
    check(!/add_header\s+Cache-Control/.test(apiBlock(src)), `${file}: /api/ 里没有 add_header Cache-Control`)

    // 少这一句，中间任何一层共享缓存（宝塔反代的 proxy_cache、CDN）都可能把
    // 压缩过的响应发给不支持压缩的客户端 —— 那是乱码级的故障
    check(/gzip_vary on;/.test(src), `${file}: 开了 gzip_vary`)

    // 带哈希的产物名是唯一能安全长缓存的东西，这条规则本身别被删掉。
    // docker-entrypoint.sh 里那份包在 shell 双引号串里，引号是转义的（\"），
    // 所以引号位置得容许一个反斜杠
    check(/Cache-Control \\?"public, immutable\\?"/.test(src), `${file}: 带哈希的产物仍然长缓存`)
  }
}

console.log('\n▶ 改密地址：/.well-known/change-password')
{
  // 浏览器和密码管理器会探这个地址，标准做法是 302 到真正的改密页面。
  // 三份配置都查一遍：只改 nginx.conf、镜像里那份没动，线上就还是 404 页面。
  for (const file of ['nginx.conf', 'nginx.conf.template', 'docker-entrypoint.sh']) {
    const src = readFileSync(`${ROOT}/${file}`, 'utf8')
    check(
      src.includes('location = /.well-known/change-password'),
      `${file}: 响应密码管理器的探路地址`
    )
    // # 必须带引号（shell 那份是转义的 \"），否则 nginx 把它当注释开头
    check(
      /return 302 \\?"\/#\/my-info\?tab=account\\?";/.test(src),
      `${file}: 302 到账户设置里的改密表单`
    )
  }

  const myInfoSrc = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  check(
    myInfoSrc.includes("const accountTab = ref('security')"),
    '目标页默认落在「账号安全」子 tab（改密表单就在这里）'
  )
  check(myInfoSrc.includes('handleChangePassword'), '目标页确实有改密表单')
}

console.log('\n▶ 真实路径的 404：缺失路径不再回退成 200 的 index.html')
{
  const pagePath = `${ROOT}/public/404.html`
  check(existsSync(pagePath), '存在静态 404 页 public/404.html')
  const page = readFileSync(pagePath, 'utf8')
  check(page.includes('href="/"') && page.includes('src="/logo.png"') &&
    page.includes('href="/favicon.png"'), '404 页全部用绝对路径，任意深度的缺失路径都能取到资源')
  check(!/<script/i.test(page), '404 页不执行任何脚本')
  // 三份配置都要改（只改 nginx.conf 不会进镜像）：
  // location / 下缺失路径返回 404 → 内部跳到静态 404 页，且 404 页禁止直接访问
  for (const file of ['nginx.conf', 'nginx.conf.template', 'docker-entrypoint.sh']) {
    const src = readFileSync(`${ROOT}/${file}`, 'utf8')
    check(/try_files\s+\\?\$uri\s+\\?\$uri\/\s+=404;/.test(src), `${file}: location / 缺失路径返回 404`)
    check(!/try_files[^\n]*\/index\.html;/.test(src), `${file}: 不再把任意缺失路径回退成 index.html`)
    check(/error_page 404 \/404\.html;/.test(src), `${file}: 404 使用静态错误页`)
    check(/location = \/404\.html \{[^}]*internal;[^}]*\}/.test(src), `${file}: 404 页只允许内部跳转访问`)
  }
}

console.log('\n▶ 通行密钥：没有浏览器的环境要安静降级')
{
  // 后端发来的是 base64url，浏览器 API 要 ArrayBuffer，这一层掉了登录必失败
  const { _internal } = await server.ssrLoadModule('/src/utils/passkey.js')
  const bytes = new Uint8Array([0, 1, 2, 250, 255])
  const encoded = _internal.bytesToB64url(bytes.buffer)
  check(!/[+/=]/.test(encoded), 'base64url 里没有 + / = 这三个字符')
  check(
    _internal.b64urlToBytes(encoded).join(',') === bytes.join(','),
    '编码再解码还原出同样的字节'
  )
  check(
    _internal.b64urlToBytes('AQID-g').join(',') === '1,2,3,250',
    '解码时补回省略的 = 填充'
  )

  // SSR 里没有 window.PublicKeyCredential —— 登录页不能多出一个按了也登不了的按钮
  const off = await render('/src/views/Login.vue')
  check(off.html.includes('登 录'), '登录页照常渲染')
  check(!off.html.includes('使用通行密钥登录'), '不支持通行密钥的环境不显示那个按钮')

  // onMounted 在 SSR 不跑，直接改初始值模拟「支持」
  const on = await renderPatched(
    '/src/views/Login.vue',
    'const passkeyReady = ref(false)',
    'const passkeyReady = ref(true)'
  )
  check(on.html.includes('使用通行密钥登录'), '支持时登录页出现「使用通行密钥登录」')

  // 免账号：不再要求先填学号，按钮是和「登 录」同宽同高的白底次要按钮
  const loginSrc = readFileSync(`${ROOT}/src/views/Login.vue`, 'utf8')
  check(
    /class="login-btn passkey-btn"/.test(loginSrc),
    '通行密钥按钮与「登 录」同样式（白底、同宽）'
  )
  check(!loginSrc.includes('请先填写学号或账号'), '通行密钥登录不再要求先填学号')

  // 条件式 UI：登记过钥匙的人聚焦账号框就能从自动填充里选，不用先点按钮。
  // 没登记的人看到的仍是普通输入框 —— 这条路径失败时必须一声不吭
  check(
    on.html.includes('autocomplete="username webauthn"'),
    '账号框带 webauthn 自动填充标记'
  )
  check(loginSrc.includes("mediation: 'conditional'"), '登录页挂起条件式 UI')
  check(loginSrc.includes('new AbortController()'), '挂起的自动填充可以中止')
  check(
    /async function handlePasskeyLogin\(\) \{[\s\S]{0,400}?stopConditionalPasskey\(\)/.test(loginSrc),
    '点按钮前先中止自动填充，两条流程不会互相覆盖挑战'
  )
  const condBody = loginSrc.slice(
    loginSrc.indexOf('async function startConditionalPasskey'),
    loginSrc.indexOf('/** 中止挂起的自动填充')
  )
  check(!/ElMessage\.(error|warning|info)/.test(condBody), '自动填充失败时保持静默')

  const storeSrc = readFileSync(`${ROOT}/src/store/user.js`, 'utf8')
  check(
    /loginWithPasskey\(\{\s*remember, mediation, signal\s*\}\)/.test(storeSrc),
    '登录调用不再传学号，并透传自动填充参数'
  )

  check(
    !on.warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '登录页没有未解析的组件/指令'
  )

  // 账户设置里的那一段：不支持添加，但已有钥匙的列表还在（换设备后还得能删）
  const plain = await render('/src/components/PasskeySetting.vue')
  check(plain.html.includes('当前浏览器不支持通行密钥'), '不支持的浏览器给出说明')
  check(plain.html.includes('我的通行密钥'), '已有钥匙的列表仍然渲染')
  check(plain.html.includes('还没有添加过通行密钥'), '空列表有提示')
  check(
    !plain.warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '通行密钥组件没有未解析的组件/指令'
  )

  const usable = await renderPatched(
    '/src/components/PasskeySetting.vue',
    'const supported = ref(false)',
    'const supported = ref(true)'
  )
  check(usable.html.includes('添加通行密钥'), '支持时可以添加')
  check(usable.html.includes('登录密码'), '添加前要再确认一次密码')
  check(usable.html.includes('服务器只保存公钥'), '说明了私钥不离开设备')
}

console.log('\n▶ 账户设置：子 tab 栏末尾有退出登录')
{
  const { html, warns } = await render('/src/views/MyInfo.vue')
  const logsAt = html.indexOf('我的日志')
  const logoutAt = html.indexOf('退出登录')
  check(logsAt > 0 && logoutAt > logsAt, '退出登录排在「我的日志」之后')
  check(html.includes('el-tabs__new-tab'), '它挂在子 tab 栏上，不是另起一块')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)), '没有未解析的组件/指令')

  const src = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  check(
    /<el-tabs\s+v-model="accountTab"[\s\S]{0,100}@tab-add="handleLogout"/.test(src),
    '点它走的是退出登录，不是切换 tab'
  )
  check(src.includes('<template #add-icon>'), '按钮内容放在 add-icon 槽里')
  check(src.includes('await userStore.logout()'), '确认后真的清会话')
  check(src.includes("router.push('/dashboard')"), '退出后回首页（和左侧菜单一致）')
}

console.log('\n▶ 上传前压缩：证明材料、证件照、签字图与附件')
{
  const { fitSize, needsCompress, jpegName, COMPRESS_THRESHOLD, MAX_EDGE } =
    await server.ssrLoadModule('/src/utils/imageCompress.js')

  check(MAX_EDGE === 2000, '长边上限 2000px（纸面小字仍看得清）')
  check(COMPRESS_THRESHOLD === 1024 * 1024, '超过 1MB 才压')

  const wide = fitSize(4000, 3000)
  check(wide.width === 2000 && wide.height === 1500, '横图等比缩到长边 2000')
  const tall = fitSize(1200, 3000)
  check(tall.width === 800 && tall.height === 2000, '竖图也按长边缩')
  check(fitSize(800, 600).width === 800, '本来就不大的图不放大')

  check(needsCompress({ type: 'image/jpeg', size: 2 * 1024 * 1024 }), '大图要压')
  check(!needsCompress({ type: 'image/jpeg', size: 900 * 1024 }), '小于阈值不压')
  check(!needsCompress({ type: 'application/pdf', size: 9 * 1024 * 1024 }), 'PDF 原样放行')
  check(!needsCompress({ type: 'image/gif', size: 5 * 1024 * 1024 }), 'GIF 不压（转 JPEG 会只剩一帧）')
  check(jpegName('证明照片.PNG') === '证明照片.jpg', '压成 JPEG 后文件名跟着换后缀')

  const pages = [
    'LeaveApply.vue', 'EvPass.vue', 'MyInfo.vue',
    'StudentList.vue', 'Feedback.vue', 'Certificate.vue', 'Notices.vue'
  ]
  for (const page of pages) {
    const src = readFileSync(`${ROOT}/src/views/${page}`, 'utf8')
    check(src.includes("from '@/utils/imageCompress'"), `${page} 接上了压缩工具`)
  }

  // 单图 / 表单附件：选完当场 await，压完再校验、再上传
  for (const page of ['LeaveApply.vue', 'EvPass.vue', 'MyInfo.vue', 'StudentList.vue', 'Feedback.vue', 'Certificate.vue']) {
    const src = readFileSync(`${ROOT}/src/views/${page}`, 'utf8')
    check(/await compressImage\(/.test(src), `${page} 在上传前真的等它压完`)
  }

  // 公告附件一次能选多个：先登记全部压缩任务，提交时等齐
  const notices = readFileSync(`${ROOT}/src/views/Notices.vue`, 'utf8')
  check(notices.includes('const task = compressImage(raw)'), '公告图片走压缩')
  check(notices.includes('await Promise.all([...compressTasks])'), '发布前等压缩任务落地')

  // 学生照片、签字图、反馈、证明附件都各接了一处
  const student = readFileSync(`${ROOT}/src/views/StudentList.vue`, 'utf8')
  check(/async function uploadPhotoFile[\s\S]{0,300}await compressImage\(/.test(student),
    '学生照片（高考 / 实地 / 证件照）上传前压缩')
  // 白化也报进度之后，compressImage 离函数头更远了，窗口放到 900
  check(/async function handleSignPicked[\s\S]{0,900}await compressImage\(/.test(student),
    '签字图上传前压缩')
  const feedback = readFileSync(`${ROOT}/src/views/Feedback.vue`, 'utf8')
  check(/file\.__compressTask[\s\S]{0,200}compressImage\(/.test(feedback), '反馈附件里的图片压缩')
  const certificate = readFileSync(`${ROOT}/src/views/Certificate.vue`, 'utf8')
  // 扫描件处理串在压缩前面：先 enhanceFile 出结果，再拿结果压小，最后任务进 compressTasks
  const iEnhance = certificate.indexOf('await enhanceFile(')
  const iCompress = certificate.indexOf('await compressImage(')
  check(iEnhance > 0 && iCompress > iEnhance, '证明附件里的图片先扫描件处理再压缩')
  check(certificate.includes('compressTasks.value.push(task)'), '处理与压缩的任务在提交前会被等到')
  // 档位：只有行驶证固定保色，请假证明与证明依据走 normal（彩色纸服务端会自动降级）
  check(certificate.includes("enhanceFile(state.origin, 'normal')"), '证明依据用 normal 档位')
  const evpass = readFileSync(`${ROOT}/src/views/EvPass.vue`, 'utf8')
  check(/acceptLicense\(file\.raw,\s*'preserve'/.test(evpass), '只有行驶证保留 preserve 档位')

  // 操作列一行里好几个 link 按钮：不套 flex 的话下拉按钮会和普通按钮错开基线
  check(/class="cert-actions"/.test(certificate)
    && /\.cert-actions \{[\s\S]{0,120}?align-items: center/.test(certificate),
  '证明记录的操作列用 flex 对齐按钮')
  // 依据/范本多个时学生也能整包下载，入口放在文件下拉菜单里
  check(/downloadAttachmentsZip/.test(certificate)
    && /attachments\/zip/.test(certificate)
    && /打包下载/.test(certificate),
  '学生本人的依据/范本可以打包下载')
  check(/成品（PDF \/ 压缩包）/.test(certificate),
    '成品说明里写明也收压缩包')
  // 成品默认打开预览（inline，记「查看」），下载在弹窗里带 download=1（记「下载」）
  check(/function openResultViewer[\s\S]{0,400}?download=1/.test(certificate)
    && /:download-url="resultViewer\.downloadUrl"/.test(certificate),
  '成品先预览，下载走弹窗里的按钮，日志分开记')

  // 访问令牌可以选权限范围：默认只能动自己，要班委权限得显式选
  const tokenSetting = readFileSync(`${ROOT}/src/components/AccessTokenSetting.vue`, 'utf8')
  check(/权限范围/.test(tokenSetting)
    && /SCOPE_OPTIONS/.test(tokenSetting)
    && /scope: form\.scope/.test(tokenSetting),
  '访问令牌签发时可以选权限范围')
  check(/scopeOf\(row\.scope\)/.test(tokenSetting), '令牌列表显示每把的权限范围')
  // 角色挂在 store 的 info.role 上；写成 userStore.role 会一直是 undefined，
  // 管理员也会只看到「仅本人」这一档
  // 提示语按「等同于账户身份认证」那个口径写，别再出现裸的 Markdown 星号
  check(/请像保护密码一样保护您的令牌/.test(tokenSetting)
    && /供 MCP 等使用的凭据，等同于您的账户身份认证/.test(tokenSetting)
    && !/\*\*/.test(tokenSetting.split('</el-alert>')[0]),
  '令牌提示语与「等同于账户身份认证」一致，且没有裸的 Markdown 符号')
  check(/userStore\.info\?\.role/.test(tokenSetting) && !/userStore\.role/.test(tokenSetting),
    '签发范围按 store 里的真实角色裁剪')
  // 管理端：能看某个学生的令牌（带权限徽标）、能只吊销那一把
  const adminViewSrc2 = readFileSync(`${ROOT}/src/views/Admin.vue`, 'utf8')
  const adminApiSrc2 = readFileSync(`${ROOT}/src/api/admin.js`, 'utf8')
  check(/openUserTokens/.test(adminViewSrc2) && /handleRevokeUserToken/.test(adminViewSrc2)
    && /tokenDialog\.items/.test(adminViewSrc2),
  '账号管理里能打开某个学生的令牌清单并单独吊销')
  check(/relativeTime\(row\.last_used_at\)/.test(adminViewSrc2),
    '最后使用按粗粒度显示（一小时才刷一次，显示到分钟是假精确）')
  check(/users\/\$\{studentNo\}\/tokens/.test(adminApiSrc2),
    '令牌清单接口挂在账号下面')

  // 原来那套「接口密钥」已经撤掉，别再偷偷留着入口
  const adminViewSrc = readFileSync(`${ROOT}/src/views/Admin.vue`, 'utf8')
  const adminApiSrc = readFileSync(`${ROOT}/src/api/admin.js`, 'utf8')
  check(!/接口密钥/.test(adminViewSrc) && !/api-keys/.test(adminApiSrc),
    '接口密钥已撤掉，统一走访问令牌')

  // 补正时要明确「原证明仍可用」，不然人会以为要重新传一份
  const leaveApplySrc = readFileSync("" + ROOT + "/src/views/LeaveApply.vue", 'utf8')
  check(/editingProofName/.test(leaveApplySrc) && /仍使用原证明/.test(leaveApplySrc),
  '补正编辑时标出「仍使用原证明」')

  // 代理请假：班委替多名同学提，一批在审核页占一行
  const reviewSrc = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  const leaveApiSrc = readFileSync(`${ROOT}/src/api/leave.js`, 'utf8')
  check(/代理请假/.test(reviewSrc) && /submitProxyBatch/.test(reviewSrc)
    && /openProxyDialog/.test(reviewSrc),
  '审核页请假 tab 有「代理请假」入口')
  // 代理批在学生端要认出来：类型后挂「代理」标记，证明材料不给本人（后端也拦）
  check(/class="proxy-tag">代理<\/el-tag>/.test(leaveApplySrc)
    && /由代提人上传/.test(leaveApplySrc)
    && /row\.batch_no && row\.proof_original_name/.test(leaveApplySrc),
  '代理提交的记录带「代理」标签，证明材料改成「由代提人上传」不可点')
  // 审核页申请人列：代理批写「N人(某某代)」，学号那行换成批号
  check(/\{\{ row\.count \}\}人\(\{\{ row\.proxy_by_name \|\| '班委' \}\}代\)/.test(reviewSrc)
    && /\{\{ row\.batch_no \}\}/.test(reviewSrc),
  '代理批的申请人写「N人(某某代)」，副行显示批号')
  check(/QUICK_GROUPS/.test(reviewSrc) && /班委/.test(reviewSrc)
    && /团员/.test(reviewSrc) && /团学/.test(reviewSrc)
    && /男生/.test(reviewSrc) && /女生/.test(reviewSrc),
  '代理请假有五个快捷选择按钮')
  // 学生接口是分页对象（{items,total}）：当数组用会让下拉全是 undefined
  check(/getStudentList\(\{ page: 1, page_size: 500 \}\)/.test(reviewSrc),
    '代理请假取学生时带 page_size，别把分页对象当数组')
  check(/proxyFiles/.test(reviewSrc) && /onProxyProofRemove/.test(reviewSrc),
    '证明材料用 el-upload，不是原生 file 控件')
  // 请假时间只到「时」：代理弹窗与单人请假同一口径（后端也会把分钟截掉，
  // 前端要是还送 HH:mm:ss，选完看着像 09:30、库里却是 09:00）
  check(!/value-format="YYYY-MM-DD HH:mm:ss"/.test(reviewSrc)
    && (reviewSrc.match(/value-format="YYYY-MM-DD HH:00"/g) || []).length === 2,
  '代理请假的时间选择器只到「时」')
  // 窄屏把 .toolbar-left 拆开（display: contents），按钮才和状态筛选器挨在一行；
  // 留着这一层的话按钮会独占一行，中间空一大截。
  // 覆盖规则还必须在 .tab-toolbar / .toolbar-left 的基础规则之后：顺序反了会被
  // display: flex、space-between 吃掉，样式一条都不生效（踩过一次）
  const toolbarBaseAt = reviewSrc.search(/\.tab-toolbar \{\n\s+display: flex;/)
  const toolbarMobileAt = reviewSrc.indexOf('.tab-toolbar > .toolbar-left { display: contents; }')
  check(toolbarMobileAt > toolbarBaseAt && toolbarBaseAt >= 0
    && /justify-content: flex-start/.test(reviewSrc),
  '窄屏把代理请假按钮和状态筛选器并到一行（且覆盖规则写在基础规则之后）')
  check(/getLeaveBatches/.test(reviewSrc) && /toLeaveRow/.test(reviewSrc),
    '审核页改读批次接口，一批折成一行')
  check(/handleAcceptBatch/.test(reviewSrc) && /handleApproveBatch/.test(reviewSrc)
    && /handleRejectBatch/.test(reviewSrc) && /downloadBatchZip/.test(reviewSrc),
  '批次行能整批受理、通过、驳回、打包下载')
  // 整批通过＝单人那套签字弹窗：签字是批准这一步定的，不能「先空着、事后补」
  check(/function handleApproveBatch\(row\) \{\s*openLeaveDialog\('approve', row\)/.test(reviewSrc)
    && !/班导师签字这一步会先空着/.test(reviewSrc),
  '整批通过弹签字弹窗，不再静默跳过签字')
  check(/approveLeaveBatch\(row\.batch_no, payload\)/.test(reviewSrc),
    '整批通过把意见/签字一起送给整批接口')
  // 成员名单从 <br> 拼的纯文本换成卡片列表，人多时在弹窗里滚
  check(/batch-member-grid/.test(reviewSrc) && /leaveDetail\.is_batch/.test(reviewSrc)
    && !/confirmButtonText: '知道了'/.test(reviewSrc),
  '批次成员名单在请假详情内使用卡片，不是一堵纯文本')
  check(/proxy-batch/.test(leaveApiSrc) && /batches\/\$\{batchNo\}\/accept/.test(leaveApiSrc),
    '批量接口挂在 /leaves/batches 下')

  // 统计页的办件与考勤：数据来自后端聚合，前端只画
  const statsPage = readFileSync(`${ROOT}/src/views/Statistics.vue`, 'utf8')
  const statsApi = readFileSync(`${ROOT}/src/api/statistics.js`, 'utf8')
  check(/办件与考勤/.test(statsPage)
    && /getWorkloadStatistics/.test(statsPage)
    && /url: '\/statistics\/workload'/.test(statsApi),
  '统计页有「办件与考勤」，数字走 /statistics/workload')
  check(/出勤率/.test(statsPage) && /barHeight/.test(statsPage),
  '考勤给出勤率，办件给近 6 个月柱')

  const review = readFileSync(`${ROOT}/src/views/Review.vue`, 'utf8')
  check(/PDF 或压缩包，单个不超过 50MB/.test(review)
    && !/仅支持 PDF 格式/.test(review)
    && /将成品拖到此处/.test(review),
  '成品上传弹窗按实际支持的类型说明，不再只写 PDF')
  // 成品可以多份：一次多选、最多 5 份、按份删
  check(/MAX_CERT_RESULTS = 5/.test(review)
    && /multiple/.test(review)
    && /removeCertResult/.test(review)
    && /uploadCertificateResults/.test(review),
  '管理端成品支持多份（最多 5 份），能逐份删')
  // 多份时按份下或打包；裸 PDF 由后端盖水印
  const certificateApi = readFileSync(`${ROOT}src/api/certificate.js`, 'utf8')
  check(/downloadCertificateResultsZip/.test(review) && /打包下载/.test(review)
    && /result\/\$\{index\}/.test(certificateApi),
  '成品多份时可打包下载，单份按序号取')
}

console.log('\n▶ 账号安全：三块折叠面板之间不再叠分割线')
{
  const src = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  const start = src.indexOf('<!-- 访问令牌')
  const end = src.indexOf('</el-tab-pane>', start)
  check(start > 0 && end > start, '找得到账号安全那一段')
  const account = src.slice(start, end)
  check(!account.includes('<el-divider'),
    '访问令牌 / 通行密钥 / 二次验证之间没有 el-divider（折叠项自带边框）')
  check(src.includes('.channel-block + .channel-block :deep(.el-collapse)'),
    '相邻折叠面板去掉后一块的上边框，避免两条线并排')

  // 通知设置：每个渠道一张独立折叠卡（默认全收起），不再用 el-divider 串成一条
  const notify = src.slice(src.indexOf('后加的渠道'), src.indexOf('我的日志'))
  const iEmail = notify.indexOf('EmailNotifySetting')
  const iBark = notify.indexOf('Bark 推送')
  const iHook = notify.indexOf('WebhookSetting')
  check(iEmail > 0 && iBark > iEmail && iHook > iBark,
    '通知渠道顺序：电子邮件 → Bark → Webhook')
  check(!notify.includes('<el-divider'), '渠道之间不再用 el-divider 串成一条')
  check(notify.includes('<NotifyChannelPanel'), '浏览器通知 / Bark 用统一的折叠外壳包起来')
  check(src.includes('.notify-tab .notify-channel:deep(.el-collapse)'),
    '通知设置里每张折叠卡保留完整边框（相邻渠道不会吃掉上边框）')
  check(notify.includes('v-if="savedBarkKey"') &&
    notify.includes('推送成功即标记已读') &&
    notify.includes('barkForm.auto_read'),
  '绑定 Bark 后可配置推送成功即标记站内信已读')
  const barkApi = readFileSync(`${ROOT}src/api/bark.js`, 'utf8')
  check(barkApi.includes('auto_read: !!autoRead'),
    '保存 Bark 设置时一起提交自动已读开关')

  // 默认收起：外壳和三个自带状态的组件都必须是空数组
  for (const name of ['NotifyChannelPanel', 'EmailNotifySetting', 'WebhookSetting', 'WeatherNotifySetting']) {
    const body = readFileSync(`${ROOT}/src/components/${name}.vue`, 'utf8')
    check(/const active = ref\(\[\]\)/.test(body), `${name} 默认收起（active 为空数组）`)
  }
}

console.log('\n▶ 登录与账号操作：事件都映射成中文')
{
  // 我的日志与管理员「按账号查日志」共用这一份映射，两边不再各写一长串 v-if
  const labels = {
    login: '登录',
    dav_login: 'DAV 登录',
    change_password: '修改密码',
    token_create: '创建令牌',
    token_revoke: '吊销令牌',
    passkey_add: '添加通行密钥',
    passkey_delete: '删除通行密钥',
    two_factor_enable: '开启二次验证',
    two_factor_disable: '关闭二次验证',
    recovery_regenerate: '重新生成恢复码'
  }
  for (const [event, label] of Object.entries(labels)) {
    const { html, warns } = await render(
      '/src/components/AccountEventTag.vue', {}, { event }
    )
    check(stripComments(html).includes(label), `${event} 显示为「${label}」`)
    check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
      `${event}：没有未解析的组件/指令`)
  }

  // 后端将来加新事件类型时退回原始事件名，不会变成一片空白
  const unknown = await render('/src/components/AccountEventTag.vue', {}, { event: 'future_event' })
  check(unknown.html.includes('future_event'), '未知事件显示原始名')

  for (const page of ['/src/views/MyInfo.vue', '/src/views/Admin.vue']) {
    const src = readFileSync(`${ROOT}${page}`, 'utf8')
    check(src.includes('<AccountEventTag :event="row.event" />'),
      `${page} 用共享组件渲染事件标签`)
  }
}

console.log('\n▶ 文件预览弹窗也只剩一条滚动条')
{
  const src = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')

  check(src.includes('class="file-dialog"'), '预览弹窗挂上了 file-dialog')
  check(/max-height: calc\(100vh - 5vh - 50px\)/.test(src),
    '高度上限扣掉了 top 与 el-dialog 自带的 50px 下边距')

  // 第一个 </style> 收掉 scoped 段，之后那段是非 scoped 的外壳规则
  const cut = src.indexOf('</style>')
  const globalBlock = src.slice(cut)
  check(/\.file-dialog \{[^}]*display: flex/.test(globalBlock),
    '外壳 flex 规则在非 scoped 段（弹窗传送出去，scoped 匹配不到）')
  check(/\.file-dialog \.el-dialog__body \{[^}]*min-height: 0/.test(globalBlock),
    'body 给了 min-height: 0')

  const scoped = src.slice(0, cut)
  // 四个分支各写死过 90vh-200px，叠上 min-height:300px 必然超出视口
  check(!/calc\(90vh/.test(scoped), '四个分支不再写死 90vh 高度')
  for (const sel of ['image-wrap', 'pdf-wrap', 'word-wrap', 'unsupported-wrap']) {
    const block = scoped.slice(scoped.indexOf(`.${sel} {`))
    check(block.slice(0, block.indexOf('}')).includes('flex: 1 1 auto'),
      `${sel} 改为吃剩余高度`)
  }
  // 只认带分号的声明，注释里提到它不算
  check(!/min-height: 300px\s*;/.test(scoped),
    '容器不再有 min-height: 300px（和固定高度叠加会顶破视口）')
}

console.log('\n▶ PDF 弹窗只留一条滚动条')
{
  const src = readFileSync(`${ROOT}/src/components/PdfViewer.vue`, 'utf8')

  // 弹窗比视口高时 el-overlay（fixed + overflow:auto）会自己滚，和画布那条叠成两条
  check(src.includes('class="pdf-dialog"'), '弹窗挂上了 pdf-dialog')
  check(/max-height: calc\(100vh - var\(--el-dialog-margin-top, 5vh\) - 50px\)/.test(src),
    '高度上限扣掉了 top 与 el-dialog 自带的 50px 下边距')

  // 这两条必须写在非 scoped 的 style 里：弹窗传送到 body，scoped 的 data-v 带不过去
  const scopedEnd = src.indexOf('</style>')
  const globalBlock = src.slice(scopedEnd)
  check(/\.pdf-dialog \{[^}]*display: flex/.test(globalBlock),
    '外壳的 flex 规则在非 scoped 段里（scoped 匹配不到传送出去的节点）')
  check(/\.pdf-dialog \.el-dialog__body \{[^}]*min-height: 0/.test(globalBlock),
    'body 给了 min-height: 0，否则 flex 子项不肯收缩')

  // 高度不能再写死：原先 90vh-160 加上边框内边距在矮视口下必然超出
  const scopedPart = src.slice(0, scopedEnd)
  check(!/height: calc\(90vh/.test(scopedPart), '画布区不再写死 90vh 高度')
  check(/\.pdf-viewer-wrap \{[^}]*flex: 1 1 auto/.test(scopedPart), '画布区靠 flex 撑满剩余高度')
  check(/\.pdf-container \{[^}]*min-height: 0/.test(scopedPart), '滚动区也给了 min-height: 0')
}

console.log('\n▶ 顶栏两个入口：登录圆角药丸、帮助圆形问号，提示同一套')
{
  const help = readFileSync(`${ROOT}/src/components/HelpButton.vue`, 'utf8')
  const css = readFileSync(`${ROOT}/src/styles/main.css`, 'utf8')
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')

  check(help.includes('header-circle'), '帮助按钮用圆形档')
  check(!/import[^\n]*QuestionFilled/.test(help),
    '不 import QuestionFilled —— 它是带圈的实心问号，套在圆钮里成双层描边')
  check(/:circle[^>]*cx="12"/.test(help) === false && /r="1\.1"/.test(help),
    '钮里只有一笔问号加一个圆点，没有外圈')
  check(/\.header-circle \{[^}]*border-radius: 50%/.test(css), '圆形档是圆角 50%')
  check(/\.header-pill \{[^}]*border-radius: 20px/.test(css), '登录是药丸')

  // 两处提示必须同一种，否则并排出现时一个浅色一个深色
  check(help.includes('<el-tooltip'), '帮助用 el-tooltip')
  check(!/\stitle="帮助"/.test(help), '不再用原生 title（会和 el-tooltip 长得不一样）')
  check(layout.includes('<el-tooltip'), '主题钮也用 el-tooltip，两者一致')

  // 游客看到的登录按钮不该是 Element 的实心主按钮，否则和帮助钮不是一路
  check(/class="header-pill"[^>]*>\s*登录/.test(layout), '登录按钮走 header-pill')

  const { html, warns } = await render('/src/components/HelpButton.vue')
  check(html.includes('aria-label') && html.includes('帮助'),
    '仍然有可访问名称（图标按钮没有文字）')
  check(!warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '没有未解析的组件/指令')
}

console.log('\n▶ 登录页说明弹窗：固定说明写死，管理员只补「找谁」')
{
  const loginSrc = readFileSync(`${ROOT}/src/views/Login.vue`, 'utf8')
  check(loginSrc.includes('忘记密码？'), '登录页有「忘记密码？」入口')
  // 两个都是次要入口：一行内两端对齐、字号一致，别一个复选框一个大一个小字
  check(!loginSrc.includes('（7天）') && !loginSrc.includes('（7 天）'),
    '「保持登录」不再缀「（7天）」，天数在帮助里说明')
  check(/\.login-options \{[^}]*justify-content: space-between/.test(loginSrc),
    '保持登录与忘记密码分居一行两端')
  check(/\.opt-forgot \{[^}]*font-size: 14px/.test(loginSrc) &&
    /\.login-options \{[^}]*font-size: 14px/.test(loginSrc),
  '忘记密码的字号与左侧复选框一致')
  check(!/class="opt-forgot"[\s\S]{0,80}size="small"/.test(loginSrc),
    '忘记密码不再套 size="small"（那会让它比旁边小一号）')
  check(loginSrc.includes('LoginHelpDialog'), '说明走独立的弹窗组件')

  // 固定说明必须在源码里写死：交给管理员自由填写，写错一个字全班都按错的密码去试
  check(loginSrc.includes('暂不提供自助找回密码的功能'),
    '「不支持自助找回」是写死的，不来自配置')
  check(!/openPasswordHelp[\s\S]{0,200}lead = .*passwordHelp/.test(loginSrc),
    '固定说明不取管理员配置')

  const dlg = readFileSync(`${ROOT}/src/components/LoginHelpDialog.vue`, 'utf8')
  check(dlg.includes('renderMarkdown'),
    '管理员补充的 Markdown 走 renderMarkdown（含 DOMPurify），不直接 v-html 原文')
  check(dlg.includes(':markdown="helpDialog.markdown"') === false &&
    loginSrc.includes(':markdown="helpDialog.markdown"'),
  'Markdown 从登录页状态传进弹窗')

  // 弹窗正文在 SSR 下不渲染，套 ElDialogStub 才看得见
  const { html } = await renderPatched(
    '/src/views/Login.vue',
    `const helpDialog = reactive({
  visible: false,
  title: '',
  lead: '',
  markdown: ''
})`,
    `const helpDialog = reactive({
  visible: true,
  title: '忘记密码',
  lead: '出于安全性考虑，系统暂不提供自助找回密码的功能，请联系管理员。',
  markdown: '联系班长：张三'
})`,
    { ElDialog: ElDialogStub }
  )
  check(html.includes('暂不提供自助找回密码'), '弹窗里有固定说明')
  check(html.includes('联系班长'), '管理员补充的内容也显示出来')
  check(html.includes('知道了'), '只有确认按钮，不诱导用户以为能自助找回')
}

console.log('\n▶ 二次验证：登录第二步与账户设置')
{
  // 登录页默认还是密码表单，不会凭空多出验证码框
  const login = await render('/src/views/Login.vue')
  check(login.html.includes('登 录'), '没触发二次验证时仍是密码登录')

  // SSR 里 onMounted 不跑，直接改初始值模拟「密码已通过、等邮箱验证码」
  const email = await renderPatched(
    '/src/views/Login.vue',
    'const twoFactor = ref(null)',
    "const twoFactor = ref({ method: 'email', masked_email: 'a***@example.com', email_sent: true })"
  )
  check(email.html.includes('验证码已发送到'), '邮箱方式显示收件地址')
  check(email.html.includes('a***@example.com'), '地址是打码后的')
  check(email.html.includes('twofa-validity'), '有效期单独一行，不跟着邮箱地址折行')
  check(email.html.includes('10 分钟内有效'), '有效期文案还在')
  check(!email.html.includes('XXXX-XXXX'), '不再提示恢复码的格式')
  check(email.html.includes('一次性恢复码'), '提示可以改用恢复码')
  check(email.html.includes('twofa-sub'), '恢复码提示单独一行')
  check(email.html.includes('重新发送验证码'), '邮箱方式有重发入口')
  check(email.html.includes('返回重新登录'), '可以退回密码登录')
  check(!email.html.includes('登 录'), '第二步不再显示密码登录按钮')
  check(
    !email.warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '第二步没有未解析的组件/指令'
  )

  const totp = await renderPatched(
    '/src/views/Login.vue',
    'const twoFactor = ref(null)',
    "const twoFactor = ref({ method: 'totp', masked_email: '', email_sent: false })"
  )
  check(totp.html.includes('身份验证器 App'), 'TOTP 方式提示去 App 里看码')
  check(totp.html.includes('twofa-sub'), 'TOTP 方式的恢复码提示也在')
  check(!totp.html.includes('XXXX-XXXX'), 'TOTP 方式也不提恢复码格式')
  check(!totp.html.includes('重新发送验证码'), 'TOTP 方式没有重发按钮')

  // 两种方式共用同一套居中样式，不再按方式各写一份
  const loginSrc = readFileSync(`${ROOT}/src/views/Login.vue`, 'utf8')
  check(
    /\.twofa-tip\s*\{[^}]*text-align:\s*center/s.test(loginSrc),
    '第二步提示语整体居中'
  )
  check(!loginSrc.includes('twofa-tip--totp'), '不再按验证方式单独加居中样式')

  // 身份验证器要能扫码：otpauth 链接在浏览器里不一定点得动，二维码是主入口
  const tfSrc = readFileSync(`${ROOT}/src/components/TwoFactorSetting.vue`, 'utf8')
  check(tfSrc.includes("import('qrcode')"), '二维码库按需加载，不进首屏')
  check(tfSrc.includes('QRCode.toDataURL'), '用 otpauth 链接在本地画二维码')
  check(/class="totp-qr"/.test(tfSrc), '设置页把二维码显示出来')
  check(tfSrc.includes("qrDataUrl.value = ''"), '取消设置时清掉上一张二维码')

  // 账户设置里的那段：默认未开启，两种方式都摆出来
  const off = await render('/src/components/TwoFactorSetting.vue')
  check(off.html.includes('未开启'), '默认显示未开启')
  check(off.html.includes('电子邮件验证码'), '提供邮箱方式')
  check(off.html.includes('身份验证器（TOTP）'), '提供身份验证器方式')
  check(off.html.includes('开始设置'), '身份验证器有开始设置入口')
  check(off.html.includes('管理员还没配置发信服务'), '没配 SMTP 时说明原因')
  check(
    !off.warns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '二次验证组件没有未解析的组件/指令'
  )

  // 灌一个「已开启、恢复码用完」的状态
  const on = await renderPatched(
    '/src/components/TwoFactorSetting.vue',
    `  enabled: false,
  method: '',
  email: '',
  masked_email: '',
  smtp_enabled: false,
  recovery_codes_left: 0`,
    `  enabled: true,
  method: 'email',
  email: 'admin@example.com',
  masked_email: 'ad***@example.com',
  smtp_enabled: true,
  recovery_codes_left: 0`
  )
  check(on.html.includes('已开启'), '已开启时有标记')
  check(on.html.includes('当前方式：电子邮件验证码'), '显示当前方式')
  check(on.html.includes('验证码发到 ad***@example.com'), '已开启时邮箱是打码后的')
  check(!on.html.includes('admin@example.com'), '不显示完整邮箱')
  check(on.html.includes('剩余恢复码 0 个'), '显示剩余恢复码数量')
  check(on.html.includes('重新生成恢复码'), '提供重生成恢复码入口')
  check(on.html.includes('关闭二次验证'), '提供关闭入口')
  check(on.html.includes('恢复码已经用完'), '用完后提醒重新生成')
  check(!on.html.includes('开始设置'), '已开启时不再显示开启入口')
}

console.log('\n▶ 线上真实的 404：部署后的旧 chunk、通知里的已删投票')
{
  // 部署换包后，开着的旧页面点菜单会请求已删掉的旧哈希 chunk，页面毫无反应。
  // 路由层要接住这类错误自动刷新，而不是把错误丢在控制台
  const routerSrc = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  check(/router\.onError\(/.test(routerSrc), '接住了动态 import 失败')
  check(/dynamically imported module/.test(routerSrc), '只认旧 chunk 这一类错误')
  check(/navigator\.onLine/.test(routerSrc), '断网时先提示，不白白刷新')
  check(
    /sessionStorage\.setItem\(RELOAD_KEY/.test(routerSrc) && /Date\.now\(\) - last < 10000/.test(routerSrc),
    '10 秒内不重复刷新，断网也不会刷成死循环'
  )
  check(
    /window\.location\.hash = to\.fullPath/.test(routerSrc) && /window\.location\.reload\(\)/.test(routerSrc),
    '刷新后落在用户本来想去的页面'
  )

  // 通知跳到一场已被删除的投票时，后端回 404。完全静默会让用户以为点错了通知
  const voteSrc = readFileSync(`${ROOT}/src/views/Vote.vue`, 'utf8')
  const at = voteSrc.indexOf('async function openFromQuery')
  const block = at >= 0 ? voteSrc.slice(at, voteSrc.indexOf('onMounted', at)) : ''
  check(
    /status === 404/.test(block) && block.includes('这场投票不存在或你无权查看'),
    '通知点进已删除的投票：给提示而不是静默'
  )
}

console.log('\n▶ 输错地址：给一张「页面不存在」的卡片，而不是空白')
{
  // 哈希路由下服务端永远是 200（nginx 兜底回 index.html），能给的只有前端这张卡片。
  // 没有 catch-all 的话 router-view 什么都不渲染，正文区一片空白
  const routerSrc = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  check(/path: '\/:pathMatch\(\.\*\)\*'/.test(routerSrc), '路由表有 catch-all')
  check(
    routerSrc.indexOf("path: '/:pathMatch") > routerSrc.indexOf("path: '/about'"),
    'catch-all 排在所有具名路由之后'
  )
  check(/meta: \{ title: '页面不存在' \}/.test(routerSrc), '标签页标题是「页面不存在」')

  const { html } = await render('/src/views/NotFound.vue')
  const text = stripComments(html)
  check(text.includes('页面不存在'), '卡片上写着页面不存在')
  check(text.includes('页面不存在或链接已失效'), '说明了可能的原因')
  check(text.includes('返回首页'), '给了回首页的出口')

  const src = readFileSync(`${ROOT}/src/views/NotFound.vue`, 'utf8')
  check(src.includes("router.push('/dashboard')"), '「返回首页」真跳首页')
}

console.log('\n▶ 站内信：分页之外，还能一把删掉已读')
{
  // onMounted 在 SSR 里不跑，灌一个「25 条里 20 条未读」的状态
  const SEED = `
items.value = [
  { id: 1, title: '新消息', body: '正文', level: 'active', page: null,
    created_at: '2026-10-17T08:00:00', read_at: null },
  { id: 2, title: '旧消息', body: '正文', level: 'active', page: null,
    created_at: '2026-10-16T08:00:00', read_at: '2026-10-16T09:00:00' }
]
total.value = 25
unread.value = 20
`
  const { html } = await renderPatched('/src/views/Inbox.vue', 'onMounted(load)', SEED)
  const text = stripComments(html)
  check(text.includes('删除已读（5）'), '按钮上写着要删几条（total - unread）')
  check(text.includes('全部标为已读（20）'), '两个操作按钮并排出现')
  check(/class="inbox-pager"/.test(html), '超过 20 条时出分页器')

  // 全部已读：没有未读可标，但已读都能删；条数不够一页时不显示分页器
  const allRead = await renderPatched(
    '/src/views/Inbox.vue',
    'onMounted(load)',
    `
items.value = []
total.value = 3
unread.value = 0
`
  )
  check(allRead.html.includes('删除已读（3）'), '全是已读时删除按钮仍在')
  check(!allRead.html.includes('全部标为已读'), '没有未读时不显示「全部标为已读」')
  check(!/class="inbox-pager"/.test(allRead.html), '不超过一页时不出分页器')

  const apiSrc = readFileSync(`${ROOT}/src/api/inbox.js`, 'utf8')
  check(
    /url: '\/inbox\/read', method: 'delete'/.test(apiSrc),
    '删除走 DELETE /inbox/read（不是逐条删）'
  )

  const src = readFileSync(`${ROOT}/src/views/Inbox.vue`, 'utf8')
  check(!src.includes('所有推送给你的消息都在这里'), '消息页不再挂那句推送说明')
  check(src.includes('未读消息保留') && src.includes('删除后不可恢复'), '确认框说清了删什么、能不能反悔')
  check(src.includes('res.deleted'), '成功提示用的是后端真实删掉的条数')
  check(src.includes('page.value = 1'), '删完回到第一页（已读散在各页）')
}

console.log('\n▶ 投票收集：双 Tab、七种题型、本人答卷与撤回、Markdown')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')

  // ---------- 同一入口两个 Tab，搜索各自独立 ----------
  const { html } = await render('/src/views/Vote.vue')
  const voteHtml = stripComments(html)
  check(voteHtml.includes('投票收集'), '入口标题改为「投票收集」')
  check(voteHtml.includes('搜索投票标题'), '投票 Tab 的搜索还在')
  check(voteHtml.includes('搜索收集标题'), '收集 Tab 有自己的一份搜索')
  // 按钮带 v-if="userStore.isCommittee"，SSR 里没有登录态，渲染结果里不会有它 ——
  // 所以这条钉在源码的按钮文案上（切到投票 Tab 时才显示「发起投票」）
  check(/activeTab === 'vote' \? '发起投票' : '发起收集'/.test(src('/src/views/Vote.vue')),
    '投票 Tab 的按钮是发起投票')

  const voteSrc = src('/src/views/Vote.vue')
  check(/<el-tabs v-model="activeTab"/.test(voteSrc), '两个 Tab 绑同一个 activeTab')
  check(/<CollectPanel ref="collectRef" \/>/.test(voteSrc),
    '收集面板和投票一起常驻（v-show 切换），切走搜索条件不丢')
  check(voteSrc.includes("const activeTab = ref(route.query.tab === 'vote' ? 'vote' : 'collect')") &&
    !voteSrc.includes("usePageState('Vote', { currentPage, pageSize, status, keyword, activeTab }"),
  '进入投票收集默认停在收集页，页签不随旧页面状态恢复')
  check(/if \(tab === 'vote'\) query\.tab = 'vote'/.test(voteSrc) && /delete query\.tab/.test(voteSrc),
    '切到投票时写 ?tab=vote，切回收集清掉参数')
  check(src('/src/components/DashboardWork.vue').includes("'/#/vote?tab=vote'") &&
    src('/src/views/share/ShareVote.vue').includes('/vote?tab=vote'),
  '去投票、投票分享页返回仍指向投票页签')
  check(/command="extend"[\s\S]{0,120}?延长5分钟/.test(voteSrc) && /extendPoll/.test(voteSrc),
    '投票管理里也能延长5分钟')

  const studentListSrc = src('/src/views/StudentList.vue')
  check(studentListSrc.includes(':page-sizes="[20, 40, 80, 100]"') &&
    /const pageSize = ref\(40\)/.test(studentListSrc),
  '学生信息默认每页 40 条，可选 20/40/80/100')

  const panelSrc = src('/src/views/CollectPanel.vue')
  check(panelSrc.includes('label="标题" min-width="230" align="left"'),
    '收集列表的标题和详情靠左，不跟全局表格规则居中')
  const { collectionMyState, collectionActionText } = await server.ssrLoadModule(
    '/src/utils/collection.js'
  )
  check(
    collectionMyState({ status: 'paused', is_target: true, my_submitted_count: 0 }) === '已暂停',
    '暂停且还没填时，我的状态显示已暂停而不是待填写'
  )
  check(
    collectionActionText({ quota_reached: true, my_submitted_count: 1 }) === '查看答卷',
    '填满后列表按钮写「查看答卷」，不是不能点的「已填完」'
  )
  check(/const keyword = ref\(''\)/.test(panelSrc) && /const status = ref\(''\)/.test(panelSrc),
    '收集自己维护关键词和状态，不串到投票')
  check(/params\.keyword = keyword\.value\.trim\(\)/.test(panelSrc),
    '收集搜索把关键词带给后端')
  check(/pauseCollection/.test(panelSrc) && /resumeCollection/.test(panelSrc)
    && /closeCollection/.test(panelSrc) && /extendCollection/.test(panelSrc),
    '收集有暂停/恢复、立即结束、延长5分钟')
  check(/shareUrl\('collect'/.test(panelSrc), '分享链接是 /share/collect/{token}')
  check(/CollectionResponsesDialog/.test(panelSrc), '管理里有答卷详情入口')

  // ---------- 七种题型与出卷表单 ----------
  const collectionUtil = src('/src/utils/collection.js')
  for (const qtype of ['single', 'multiple', 'short_text', 'long_text', 'image', 'file', 'rating']) {
    check(collectionUtil.includes(`value: '${qtype}'`), `题型里有 ${qtype}`)
  }
  check(collectionUtil.includes('FILE_MAX_FILES') && collectionUtil.includes('ATTACH_SUFFIXES'),
    '附件题的数量上限和后缀白名单都在前端有一份（和后端同一口径）')
  check(/allow_withdraw: false/.test(collectionUtil), '新建默认不允许撤回，由出卷人显式打开')

  const { html: dlgHtml } = await renderPatched(
    '/src/components/CollectionCreateDialog.vue',
    'const visible = ref(false)',
    'const visible = ref(true)',
    { ElDialog: ElDialogStub }
  )
  const dlgText = stripComments(dlgHtml)
  for (const text of ['发起收集', '每人份数', '竞争填写', '开始提醒', '允许撤回', '添加题目', '必答']) {
    check(dlgText.includes(text), `出卷弹窗有「${text}」`)
  }
  check(dlgText.includes('支持 Markdown'), '详细说明提示支持 Markdown')
  const dlgSrc = src('/src/components/CollectionCreateDialog.vue')
  check(/payload\.allow_withdraw = form\.allow_withdraw/.test(dlgSrc),
    '编辑时把撤回设置一起提交')
  check(/question\.qtype === 'multiple'/.test(dlgSrc) && /typeHint\('image'\)|qtype === 'image'/.test(dlgSrc),
    '多选上限和图片提示都在出卷里')
  check(dlgSrc.includes("qtype === 'file'") && dlgSrc.includes('单个 50MB') && dlgSrc.includes('v-model="question.max_files"'),
    '附件题在出卷里有提示，并写清上限')

  // ---------- 复用旧卷：收集也要能复制题目和范围 ----------
  const { questionsFromCollection, blankQuestion: blankCollectionQuestion } = await server.ssrLoadModule('/src/utils/collection.js')
  const oldCollection = {
    questions: [
      { id: 1, title: '旧单选', qtype: 'single', required: true, options: ['甲', '乙'], max_choices: 1 },
      { id: 2, title: '旧图片', qtype: 'image', required: false, options: [], max_choices: null }
    ]
  }
  const copiedQuestions = questionsFromCollection(oldCollection)
  check(copiedQuestions.length === 2 && copiedQuestions[0].title === '旧单选' &&
    copiedQuestions[1].qtype === 'image', '旧收集的题目按题型搬进表单')
  check(JSON.stringify(copiedQuestions[0].options) === '["甲","乙"]', '选项和顺序原样照抄')
  copiedQuestions[0].options[0] = '改过'
  check(oldCollection.questions[0].options[0] === '甲', '复制的是深拷贝，接着改不会动到旧收集')
  check(questionsFromCollection({ questions: [] }).length === 1, '旧收集没有题时回一道空题')

  // ---------- 题目显示条件（显隐逻辑） ----------
  const {
    visibleQuestionFlags,
    evaluateVisibleIf,
    visibleIfOpLabel,
    QUESTION_TYPE_LABEL: TYPE_LABELS
  } = await server.ssrLoadModule('/src/utils/collection.js')
  check(Object.values(TYPE_LABELS).every((label) => !label.includes('题')) &&
    TYPE_LABELS.confirm === '确认',
  '题型徽标文案去掉「题」字')
  const logicQuestions = [
    { id: 1, qtype: 'single', options: ['参加', '不参加'] },
    { id: 2, qtype: 'short_text' },
    { id: 3, qtype: 'image' },
    { id: 4, qtype: 'file' },
    { id: 5, qtype: 'rating' },
    { id: 6, qtype: 'multiple', options: ['甲', '乙', '丙'] },
    { id: 7, qtype: 'confirm' }
  ]
  const logicValues = { 1: 0, 2: '有字', 3: [{ token: 't1' }], 4: [], 5: null, 6: [0, 2], 7: true }
  check(evaluateVisibleIf({ question_index: 0, op: 'selected', values: [0] }, logicQuestions[0], 0) &&
    !evaluateVisibleIf({ question_index: 0, op: 'selected', values: [0] }, logicQuestions[0], 1) &&
    evaluateVisibleIf({ question_index: 0, op: 'not_selected', values: [0] }, logicQuestions[0], null),
  '单选题条件：选中/没有选中；未答按「没有选中」')
  check(evaluateVisibleIf({ question_index: 0, op: 'any', values: [1, 2] }, logicQuestions[5], [0, 2]) &&
    evaluateVisibleIf({ question_index: 0, op: 'all', values: [0, 2] }, logicQuestions[5], [0, 2]) &&
    !evaluateVisibleIf({ question_index: 0, op: 'all', values: [0, 1] }, logicQuestions[5], [0, 2]) &&
    evaluateVisibleIf({ question_index: 0, op: 'none', values: [1] }, logicQuestions[5], [0, 2]),
  '多选题条件：任一 / 全部 / 一项都没选')
  check(evaluateVisibleIf({ question_index: 0, op: 'checked' }, logicQuestions[6], true) &&
    evaluateVisibleIf({ question_index: 0, op: 'unchecked' }, logicQuestions[6], false),
  '确认题条件：已勾选 / 未勾选')
  check(evaluateVisibleIf({ question_index: 0, op: 'filled' }, logicQuestions[1], '有字') &&
    evaluateVisibleIf({ question_index: 0, op: 'empty' }, logicQuestions[1], '   ') &&
    evaluateVisibleIf({ question_index: 0, op: 'filled' }, logicQuestions[2], [{ token: 'x' }]) &&
    evaluateVisibleIf({ question_index: 0, op: 'empty' }, logicQuestions[2], [{ token: '' }]) &&
    evaluateVisibleIf({ question_index: 0, op: 'empty' }, logicQuestions[3], []),
  '文本/图片/附件只做二元的「有内容 / 空」判断')
  check(evaluateVisibleIf({ question_index: 0, op: 'gte', values: [4] }, logicQuestions[4], 4) &&
    evaluateVisibleIf({ question_index: 0, op: 'gte', values: [4] }, logicQuestions[4], 5) &&
    !evaluateVisibleIf({ question_index: 0, op: 'gte', values: [4] }, logicQuestions[4], 3) &&
    evaluateVisibleIf({ question_index: 0, op: 'lte', values: [2] }, logicQuestions[4], 2) &&
    evaluateVisibleIf({ question_index: 0, op: 'lte', values: [2] }, logicQuestions[4], 1) &&
    !evaluateVisibleIf({ question_index: 0, op: 'lte', values: [2] }, logicQuestions[4], 3) &&
    !evaluateVisibleIf({ question_index: 0, op: 'gte', values: [4] }, logicQuestions[4], null),
  '评分题条件：x 分及以上 / x 分及以下')
  check(visibleIfOpLabel('short_text', 'filled') === '有文字' &&
    visibleIfOpLabel('short_text', 'empty') === '无字空白' &&
    visibleIfOpLabel('image', 'filled') === '有图片上传' &&
    visibleIfOpLabel('file', 'filled') === '有附件上传' &&
    visibleIfOpLabel('rating', 'gte') === '得分 ≥' &&
    visibleIfOpLabel('rating', 'lte') === '得分 ≤',
  '文本/上传/评分题的条件下拉文案清楚')
  const chainQuestions = [
    { id: 1, qtype: 'single', options: ['A', 'B'] },
    {
      id: 2,
      qtype: 'short_text',
      visible_if: { question_index: 0, op: 'selected', values: [0] }
    },
    {
      id: 3,
      qtype: 'short_text',
      visible_if: { question_index: 1, op: 'filled', values: [] }
    }
  ]
  const chainFlags = visibleQuestionFlags(chainQuestions, (q) => ({ 1: 0, 2: '', 3: '' })[q.id])
  check(chainFlags[0] === true && chainFlags[1] === true && chainFlags[2] === false,
    '显示条件按顺序求值：触发题没填，后续题目继续隐藏')
  const hiddenTriggerFlags = visibleQuestionFlags(chainQuestions, (q) => ({ 1: 1, 2: '残留', 3: '' })[q.id])
  check(hiddenTriggerFlags[1] === false && hiddenTriggerFlags[2] === false,
    '触发题本身被隐藏时，它残留的草稿不算数')
  const logicCopy = questionsFromCollection({
    questions: [
      { title: 'Q1', qtype: 'single', options: ['a', 'b'] },
      {
        title: 'Q2',
        qtype: 'short_text',
        visible_if: { question_index: 0, op: 'selected', values: [1] }
      }
    ]
  })
  check(logicCopy[1].visible_if.question_index === 0 &&
    logicCopy[1].visible_if.op === 'selected' &&
    logicCopy[1].visible_if.values[0] === 1,
  '复用旧卷时显示条件一起复制')
  logicCopy[1].visible_if.values[0] = 9
  check(logicCopy[1].visible_if.values[0] === 9, '复制的是深拷贝，改条件不动原数据')
  const descCopy = questionsFromCollection({
    questions: [{ title: 'Q1', description: '说明文字', qtype: 'short_text' }]
  })
  check(descCopy[0].description === '说明文字', '复用旧卷时题目说明一起复制')
  check(blankCollectionQuestion().description === '', '新题默认没有说明')
  check(dlgSrc.includes('显示条件') && dlgSrc.includes('onVisibleSourceChange') &&
    dlgSrc.includes('visible_if: question.visible_if') &&
    dlgSrc.includes('function removeQuestion') && dlgSrc.includes('function removeOption'),
  '出题弹窗可配置显示条件，删题/删选项会同步清理引用')
  check(dlgSrc.includes('isRatingSource') && dlgSrc.includes('ratingChoices') &&
    dlgSrc.includes('cc-logic-rating'),
  '评分题作为条件时可选 1–5 分阈值')
  check(dlgSrc.includes('v-model="question.description"') &&
    dlgSrc.includes('description: (question.description || \'\').trim()') &&
    !dlgSrc.includes('@click="form.questions.splice(index, 1)"'),
  '出题弹窗有可选的题目说明输入，删题会同步清理显示条件')
  const pollCreateSrcForTitle = src('/src/components/PollCreateDialog.vue')
  check(/v-model="question\.title"[\s\S]{0,180}?minRows: 1, maxRows: 5/.test(dlgSrc) &&
    /v-model="q\.title"[\s\S]{0,180}?minRows: 1, maxRows: 5/.test(pollCreateSrcForTitle),
  '题干框默认和单行框一样高，输入多行时再自动撑开')
  const logicTemplate = dlgSrc.slice(dlgSrc.indexOf('当该题'), dlgSrc.indexOf('</div>\n        </template>\n      </div>\n      <el-button\n        :disabled="structuralLocked || form.questions.length >= 200"'))
  check(logicTemplate.indexOf('当该题') >= 0 &&
    logicTemplate.indexOf('question.visible_if.op') > logicTemplate.indexOf('当该题') &&
    logicTemplate.indexOf('isChoiceSource(question)') > logicTemplate.indexOf('question.visible_if.op') &&
    logicTemplate.indexOf('时，才显示本题') > logicTemplate.indexOf('isChoiceSource(question)'),
  '显示条件按「当该题……选项……时，才显示本题」的顺序展示')
  check(dlgSrc.includes('v-if="question.visible_if" class="cc-logic"') &&
    dlgSrc.includes('index > 0 && !question.visible_if') &&
    dlgSrc.includes('添加显示条件') && dlgSrc.includes('addVisibleCondition') &&
    !dlgSrc.includes('不设置则始终显示'),
  '显示条件默认收起，添加按钮与添加选项同行')
  const headTemplate = dlgSrc.slice(dlgSrc.indexOf('<div class="cc-q-head">'), dlgSrc.indexOf('type="textarea"\n          :autosize="{ minRows: 1, maxRows: 4 }"'))
  check(headTemplate.includes('removeQuestion(index)') &&
    dlgSrc.includes('flex-wrap: nowrap') &&
    dlgSrc.includes('flex: 1 1 0;'),
  '删除按钮与题干、题型、必答放在同一行，不换行')
  const logicBallotSrc = src('/src/components/CollectBallot.vue')
  check(logicBallotSrc.includes('visibleQuestionFlags') && logicBallotSrc.includes('visibleQuestions') &&
    /if \(flags\[index\] === false\) continue/.test(logicBallotSrc) &&
    logicBallotSrc.includes('buildAnswers(flags)'),
  '答题页只渲染、校验并提交当前显示的题目')
  const logicAnswersSrc = src('/src/components/CollectionAnswers.vue')
  check(logicAnswersSrc.includes('visibleQuestionFlags') && logicAnswersSrc.includes('visibleQuestions'),
    '答卷回显也按当时的答案还原显示条件')
  check(logicAnswersSrc.includes('question-required-mark') &&
    logicAnswersSrc.includes('question-type-label') &&
    !logicAnswersSrc.includes('>必答</el-tag>'),
  '答卷回显同样用红色星号标必答、题型用轻量小字')
  check(logicAnswersSrc.includes('question-description') &&
    logicAnswersSrc.includes('renderQuestionStem(question.description)') &&
    src('/src/components/CollectionResponsesDialog.vue').includes('renderQuestionStem(item.description)'),
  '答卷回显与统计页也展示题目说明')
  const voteBallotSrc = src('/src/components/VoteBallot.vue')
  check(voteBallotSrc.includes('question-type-label') &&
    voteBallotSrc.includes("q.qtype === 'confirm' ? '确认'") &&
    !voteBallotSrc.includes('确认题'),
  '投票填写页题型徽标同样去掉「题」字并弱化')

  check(dlgSrc.includes('从之前的收集复制题目（可选）') &&
    !dlgSrc.includes('可填写范围也会一起复制') &&
    !/class="cc-reuse"[\s\S]{0,900}?class="cc-tip"/.test(dlgSrc),
  '收集出卷有复用入口，复用框下方不再放说明文案')
  check(/getCollections\(\{ page: 1, page_size: 100 \}\)/.test(dlgSrc),
    '拉最近 100 场可见收集（和投票复用同一上限）')
  check(/getCollectionTargets\(id\)/.test(dlgSrc) && /scopeFromRows\(/.test(dlgSrc) &&
    /form\.targets = targets/.test(dlgSrc),
  '能管理的旧收集：范围一起带过来，并按当前名单过滤')
  const collectionReuseFn =
    (dlgSrc.match(/async function reuseQuestions[\s\S]*?\n}/) || [''])[0]
  check(!/form\.(title|description|start_at|end_at|anonymous|submit_quota|max_responses)\s*=/
    .test(collectionReuseFn), '复用不动标题、时间、份数、记名方式')

  // ---------- 答卷表单：七种控件 ----------
  const sample = {
    id: 1,
    submit_quota: 2,
    my_submitted_count: 0,
    allow_withdraw: true,
    questions: [
      {
        id: 1,
        title: '单选题',
        description: '第一行说明\n[示例链接](https://example.com)',
        qtype: 'single',
        required: true,
        options: ['甲', '乙'],
        max_choices: 1
      },
      { id: 2, title: '多选题', qtype: 'multiple', required: false, options: ['甲', '乙', '丙'], max_choices: 2 },
      { id: 3, title: '短文本题', qtype: 'short_text', required: true, text_limit: 200 },
      { id: 4, title: '长文本题', qtype: 'long_text', required: false, text_limit: 2000 },
      { id: 5, title: '图片题', qtype: 'image', required: false, max_files: 5 },
      { id: 6, title: '附件题', qtype: 'file', required: false, max_files: 7 },
      { id: 7, title: '评分题', qtype: 'rating', required: true, rating_min: 1, rating_max: 5 }
    ]
  }
  const { html: ballotHtml } = await render('/src/components/CollectBallot.vue', {}, { collection: sample })
  const ballotText = stripComments(ballotHtml)
  check(ballotText.includes('单选题') && ballotText.includes('甲'), '单选渲染选项')
  check(ballotHtml.includes('question-description') &&
    ballotText.includes('第一行说明') &&
    ballotHtml.includes('href="https://example.com"'),
  '题目说明按 Markdown 渲染在题干下方')
  check(ballotText.includes('最多选 2 项'), '多选写出最多选几项')
  check(ballotText.includes('图片题') && ballotText.includes('添加图片（0/5）'), '图片题使用出题人指定的五张上限')
  check(ballotText.includes('附件题') && ballotText.includes('添加附件（0/7）'),
    '附件题使用出题人指定的七个上限')
  check(ballotText.includes('单个 ≤50MB') && ballotText.includes('压缩包'),
    '附件题写清大小和允许的类型')
  check(['1 分', '2 分', '3 分', '4 分', '5 分'].every((t) => ballotText.includes(t)),
    '评分固定 1–5')
  check(ballotText.includes('提交这份答卷'), '整卷一个提交按钮')
  check(ballotHtml.includes('question-required-mark') &&
    ballotText.includes('带 * 的题必须填写') && ballotText.includes('选答'),
  '必答题在题号前标红色星号，不再使用「必答」徽标')
  check(ballotHtml.includes('question-type-label') &&
    !/<el-tag[^>]*>\s*必答\s*</.test(ballotHtml),
  '题型徽标弱化为普通小字，必答不再使用徽标')
  check(ballotText.includes('发起人允许撤回'), '允许撤回时提前告诉答题人')

  // 附件题在安卓微信里曾经只能从相册挑图：模板里共用一个 input、点之前改 accept，
  // X5 内核不认运行时改的值，附件题于是还带着图片题那一串 accept。现在是每次点
  // 都新建 input，附件题一个 accept 都不给（设了就退化成「图片」选择器）。
  const fillBallotSrc = src('/src/components/CollectBallot.vue')
  check(/document\.createElement\('input'\)/.test(fillBallotSrc) &&
    /question\.qtype === 'image'\) input\.accept = IMAGE_ACCEPT/.test(fillBallotSrc),
    '选文件每次新建一个 input，只有图片题设 accept')
  check(!/accept=/.test(fillBallotSrc) && !/fileInput/.test(fillBallotSrc),
    '附件题不设 accept，安卓微信才会弹出系统文件选择器')
  // heic/heif 刻意不进图片题：iPhone 从相册选图时 iOS 自己就转成 JPEG 了，
  // 只有文件管理器直挑的原文件才是 .heic，那种浏览器解不开、前端转码得引 wasm
  const collectionSvc = src('/../backend/app/services/collection_service.py')
  const imageSuffixLine = (collectionSvc.match(/^IMAGE_SUFFIXES = .*$/m) || [''])[0]
  check(imageSuffixLine.includes('".jpg"') && !/heic|heif/.test(imageSuffixLine),
    '图片题只收 JPG/PNG/WEBP，不收 heic（iOS 选图时已经转成 JPEG）')

  // ---------- 答卷详情：管理员删除、实时刷新 ----------
  const { html: respHtml } = await render(
    '/src/components/CollectionResponsesDialog.vue',
    { ElDialog: ElDialogStub },
    { modelValue: true, collection: { id: 1, title: '新生信息收集' } }
  )
  const respText = stripComments(respHtml)
  const respSrc = src('/src/components/CollectionResponsesDialog.vue')
  check(respText.includes('导出 Excel'), '详情里有导出')
  check(respText.includes('新生信息收集 · 答卷详情'),
    '自定义头部把「收集名 · 答卷详情」渲染出来，标题取列表里那条的 name')
  check(respText.includes('提醒未填（0）') && respText.includes('提醒未填满（0）'),
    '未填和未填满是两个独立入口')
  check(respText.includes('复制未填名单（0）'), '未填名单旁有复制入口')
  check(/\.cr-head \{[\s\S]{0,120}?flex-direction: column/.test(respSrc) &&
    /\.cr-actions \{[\s\S]{0,150}?justify-content: flex-end/.test(respSrc) &&
    /\.cr-actions \.el-button \{[\s\S]{0,40}?margin-left: 0/.test(respSrc),
  '答卷详情顶部按钮单独占一行并排整齐，不再出现三个一行、最后一个掉到下一行')
  check((respSrc.match(/type="primary"\s*\n\s*plain/g) || []).length === 2,
    '两个提醒按钮使用同一套样式，不再一浅一深')
  check(respText.includes('答卷（0）') && respText.includes('未填满（0）') &&
    respText.includes('统计'), '三个页签都在')
  check(/hasUploadQuestions/.test(respSrc) && /isZip/.test(respSrc) &&
    /saveBlob\(blob/.test(respSrc),
  '导出有图片/附件时是 zip、纯文本仍是 xlsx，扩展名跟内容走')
  const shareCollectSrc = src('/src/views/share/ShareCollect.vue')
  check(/const fillStartedAt = ref\(null\)/.test(shareCollectSrc) &&
    /submitCollectionResponse\(info\.value\.id, answers, duration\)/.test(shareCollectSrc),
  '填写页从打开表单开始计时，提交时把用时一起发出去')
  check(/canDelete = computed\(\(\) => userStore\.isAdmin\)/.test(respSrc),
    '删除按钮只对系统管理员出现（后端 admin_required 兜底）')
  check(/setInterval\(\(\) => \{[\s\S]{0,500}?refreshAll\(\)\.then\(startPolling\)/.test(respSrc),
    '打开期间每秒走一格，数到 0 刷一轮答卷/未填/统计，刷完再决定要不要继续')
  check(respSrc.includes('class="cr-timer"') && respSrc.includes('cr-timer-num') &&
    respSrc.includes('function refreshPollNow') &&
    respSrc.includes('秒后自动刷新，点击立即刷新'),
  '标题右边有倒计时圆圈，点一下立刻刷一轮')
  check(/function pollBusy\(\)[\s\S]{0,160}?exporting\.value \|\| !!reminding\.value \|\| proxyVisible\.value/.test(respSrc),
    '导出、提醒、补录进行中跳过这一轮，别打断手上的事')
  check(/if \(detail\.value\.status === 'closed'\) return/.test(respSrc) &&
    /if \(detail\.value\.status === 'closed'\) stopPolling\(\)/.test(respSrc),
  '收集结束后不再刷新，圆圈也跟着消失')
  check(/function stopPolling\(\)[\s\S]{0,120}?pollLeft\.value = 0/.test(respSrc),
    '停轮询时把倒计时清零，关弹窗不留悬着的圆环')
  check(/batchDeleteCollectionResponses/.test(respSrc), '支持批量删除')
  check(/CollectionAnswers/.test(respSrc), '展开行复用同一份答卷展示')
  check(/\(page - 1\) \* pageSize \+ \$index \+ 1/.test(respSrc),
    '答卷列表的序号是当前页的连续行号（seq_no 是每个人的第几份）')
  check(respSrc.includes('label="用时"') &&
    /formatDuration\(row\.duration_seconds\)/.test(respSrc),
  '答卷列表逐份显示用时')
  check(respSrc.includes('答卷用时') && /statistics\.duration\?\.count/.test(respSrc) &&
    /duration\.median_seconds/.test(respSrc),
  '统计页给出平均/中位数/最短/最长用时')
  check(/label="提交人" min-width="170"/.test(respSrc) &&
    /label="提交时间" min-width="175"/.test(respSrc),
  '答卷表格的弹性列会铺满弹窗')
  check(respSrc.includes('canProxyRow(row)') && respSrc.includes('openProxy(row)') &&
    respSrc.includes('submitCollectionResponse(') &&
    respSrc.includes('proxyTarget.value.student_no'),
  '管理员可以在未填名单里以某位同学身份补录')
  check(respSrc.includes("['open', 'closed'].includes(detail.value.status)"),
    '收集结束后仍允许管理员补录')
  check(respSrc.includes('补录动作会写入操作日志'), '补录前说明答卷归属和日志留痕')
  const collectBallotSrc = readFileSync(`${ROOT}src/components/CollectBallot.vue`, 'utf8')
  check(collectBallotSrc.includes('props.studentNo') && collectBallotSrc.includes('props.proxyName') &&
    collectBallotSrc.includes('uploadCollectionFile(') && collectBallotSrc.includes('提交补录'),
  '补录时图片凭证绑目标同学，确认文案区分本人/他人')

  check(/row\.is_self/.test(respSrc) &&
    /pending\.unfilled_count/.test(respSrc) && /pending\.partial_count/.test(respSrc),
  '未填名单包含本人并标出来；两个催填入口分别用后端的可催人数')
  check(respSrc.includes('复制未填名单') && respSrc.includes('copyText(') &&
    /const unfilledRows = computed\(\(\) =>[\s\S]{0,120}?row\.unfilled && !row\.frozen/.test(respSrc) &&
    /function copyUnfilled\(\)[\s\S]{0,300}?copyText\(unfilledRows\.value\.map\([\s\S]{0,120}?\.join\('\\n'\)\)/.test(respSrc),
  '收集表复制只取未填人员（不含未填满和冻结账号），一行一个')
  check(/v-else-if="row\.unfilled"[\s\S]{0,60}>未填</.test(respSrc),
    '未填名单里的「未填」和「未填满」标签分得开')
  check(respSrc.includes('应填 {{ detail.target_count ?? 0 }} 人') &&
    respSrc.includes('未填 {{ pending.total }} 人'),
  '头部同时给出应填 / 已填 / 未填人数')
  check(/<el-tag v-if="row\.is_self"/.test(respSrc), '本人那一行单独标出来')
  check(respSrc.includes("handleRemind('unfilled')") &&
    respSrc.includes("handleRemind('partial')") &&
    /remindCollection\(detail\.value\.id, scope\)/.test(respSrc),
  '两个按钮分别请求 unfilled / partial，不会混成一个动作')
  const collectionsPy = src('/../backend/app/api/collections.py')
  check(/scope: str = Query\(\s*"all",\s*pattern="\^\(all\|unfilled\|partial\)\$"/.test(collectionsPy),
    '后端提醒接口收 scope')
  check(/row\["submitted_count"\] == 0/.test(collectionsPy) &&
    /row\["submitted_count"\] > 0/.test(collectionsPy),
  '后端按「一份没交 / 交过没填满」分组')
  check(/提醒未填满/.test(collectionsPy) && /提醒未填"/.test(collectionsPy),
    '两种提醒在操作日志里也分得开')

  // 投票主按钮不分管理权：和普通参与者一样进统一的投票页
  const voteListSrc = src('/src/views/Vote.vue')
  check(/\{\{ actionText\(row\) \}\}/.test(voteListSrc) &&
    !/can_manage \? '实时预览'/.test(voteListSrc) &&
    /function openMainAction\(row\) \{\s*openSharePage\(row\)/.test(voteListSrc),
  '投票：管理者的主按钮也进投票页，和普通参与者一致')
  check(/command="status">状态与导出</.test(voteListSrc) &&
    !/command="tally"/.test(voteListSrc) && !/command="roster"/.test(voteListSrc),
  '实时票数 / 投票名单合并在「状态与导出」一个入口里')
  check(/command="openSharePage"/.test(voteListSrc), '管理下拉仍保留去投票页的入口')
  const voteSharePageSrc = src('/src/views/share/ShareVote.vue')
  check(!/row\.mode === 'ballot'[^>]*>选举</.test(voteListSrc) &&
    !/poll\.mode === 'ballot'[^>]*>选票</.test(voteSharePageSrc),
  '投票列表与投票分享页不再显示区分选举和问卷的徽章')
  check(!/mode === 'ballot'[^>]*>选举</.test(voteListSrc),
  '投票列表页不显示选举徽章')
  check(voteListSrc.includes('复制未投名单') &&
    /const unvotedRows = computed\(\s*\(\) => ballots\.value\.rows\.filter\(\(r\) => !r\.voted && !r\.frozen\)\s*\)/.test(voteListSrc) &&
    /function copyUnvoted\(\)[\s\S]{0,260}?copyText\(rows\.map\([\s\S]{0,120}?\.join\('\\n'\)\)/.test(voteListSrc),
  '投票名单可复制未投人员（不含已投和冻结账号），一行一个')
  check(/row\.can_manage \? '答卷详情' : collectionActionText\(row\)/.test(panelSrc) &&
    /function openMainAction/.test(panelSrc),
  '收集：管理员/发起人主按钮打开答卷详情（弹窗本身实时轮询）')
  check(!/command="responses"/.test(panelSrc),
    '下拉里不再重复放「答卷详情」：同一个入口只留一块牌子')
  check(/command="openFillPage"/.test(panelSrc), '管理下拉仍保留去填写页的入口')

  // 列表可读性：标题与说明靠左；操作列两个入口用 flex 居中对齐
  check(/<el-table-column label="标题"[^>]*align="left"/.test(voteListSrc),
    '投票列表的标题与详情靠左')
  check(voteListSrc.includes('class="vt-actions"') &&
    /\.vt-actions \{[^}]*align-items: center/.test(voteListSrc),
  '投票的「实时预览 / 管理」纵向对齐')
  check(panelSrc.includes('class="cp-actions"') &&
    /\.cp-actions \{[^}]*align-items: center/.test(panelSrc),
  '收集的「答卷详情 / 管理」纵向对齐')
  // 不记名投票没有「选择」列，其余列全是固定宽度时表格会缩在左边
  check(voteListSrc.includes('label="投票时间" min-width="170"'),
    '投票名单的时间列可随弹窗宽度伸展')

  // 所有打开分享页的入口都开新标签：列表的填写/投票、管理下拉、站内信
  check(panelSrc.includes("openShareInNewTab('collect'"),
    '收集列表的填写入口在新标签页打开分享页')
  check(voteListSrc.includes("openShareInNewTab('vote'"),
    '投票列表的投票入口也在新标签页打开')
  check(/item\.page\?\.startsWith\('\/share\/'\)/.test(src('/src/views/Inbox.vue')) &&
    /window\.open\(item\.page, '_blank', 'noopener,noreferrer'\)/
      .test(src('/src/views/Inbox.vue')),
  '站内信的分享页「前往查看」也开新标签页')
  check(/window\.open\(sharePath\(kind, token\), '_blank', 'noopener,noreferrer'\)/
    .test(src('/src/utils/share-url.js')),
  '统一用真实分享路径新开标签，meta 由服务端注入')
  check(/const cleanHash = hash === `#\$\{path\}` \? '' : hash/
    .test(src('/src/utils/share-url.js')),
  '真实路径 + 重复 hash 路由时，地址栏只保留真实路径（转发卡片不带 # 段）')

  // ---------- 不记名只留徽章，去掉重复说明 ----------
  const ballotSrc = src('/src/components/VoteBallot.vue')
  check(!ballotSrc.includes('本次投票不记名'), '投票不记名不再出专门的横幅')
  check(!ballotSrc.includes('class="vb-meta"') && !ballotSrc.includes('截止'),
    '分享页头部的范围/人数/时间只出现一次，答卷里不再重复一行')
  check(!ballotSrc.includes('下面是你的选择') &&
    !src('/src/views/share/ShareVote.vue').includes('下面是你的选择'),
  '去掉「下面是你的选择」这句重复说明')
  check(!src('/src/views/share/ShareCollect.vue').includes('本次收集不记名'),
    '收集不记名同样只用徽章')
  check(/\.share-card\s*\{[^}]*margin-bottom: 32px/
    .test(src('/src/components/share/ShareLayout.vue')),
  '分享卡片和底栏之间留出空隙，长表单不会直接顶到页脚')
  check(existsSync(`${ROOT}/public/favicon.ico`),
    '根路径有实体 favicon.ico：浏览器自动请求不再 404')

  // iOS 的 Safari 除了认 index.html 里的 <link rel="apple-touch-icon">，还会直接探根路径；
  // nginx 用 alias 指到 /icons 下的同一张图，换校徽重跑脚本时根路径自动跟着变。
  for (const confName of ['nginx.conf.template', 'nginx.conf', 'docker-entrypoint.sh']) {
    const conf = readFileSync(`${ROOT}${confName}`, 'utf8')
    check(conf.includes('location = /apple-touch-icon.png') &&
      conf.includes('location = /apple-touch-icon-precomposed.png') &&
      conf.includes('alias /usr/share/nginx/html/icons/apple-touch-icon.png') &&
      conf.includes('Cache-Control'),
    `${confName} 把根路径 apple-touch-icon 指向 /icons 下的图标且不缓存`)
  }
  const appleIcon = readFileSync(`${ROOT}public/icons/apple-touch-icon.png`)
  const maskableIcon = readFileSync(`${ROOT}public/icons/icon-maskable-512.png`)
  check(appleIcon.readUInt32BE(16) === 180 && appleIcon.readUInt32BE(20) === 180,
    'apple-touch-icon.png 是 180×180')
  check(maskableIcon.readUInt32BE(16) === 512 && maskableIcon.readUInt32BE(20) === 512,
    'maskable 图标是 512×512')

  // ---------- 答过打开就是查看自己的答卷；允许时能撤回 ----------
  const myInfo = `info.value = {
    id: 9,
    title: '国庆去向登记',
    description: '<strong>重点</strong>：请如实填写',
    anonymous: false,
    allow_withdraw: true,
    status: 'open',
    start_at: '2026-10-01T08:00:00',
    end_at: '2026-10-02T20:00:00',
    scope_label: '全班',
    question_count: 1,
    target_count: 36,
    submitted_count: 1,
    submit_quota: 1,
    max_responses: null,
    remaining_slots: null,
    cap_reached: false,
    is_login: true,
    in_scope: true,
    my_submitted_count: 1,
    my_remaining: 0,
    quota_reached: true,
    can_submit: false,
    can_manage: false,
    questions: [{ id: 1, title: '去向', qtype: 'short_text', required: true,
      options: [], max_choices: null, text_limit: 200 }],
    my_responses: [{ id: 7, seq_no: 1, submitted_at: '2026-10-01T09:00:00',
      answers: [{ question_id: 1, qtype: 'short_text', choices: [],
        text: '回家', rating: null, files: [] }] }]
  }; loading.value = false`
  // SSR 里 DOMPurify 没有 window；Markdown 解析本身在浏览器跑，这里验证
  // 「正文是以 HTML 插进页面的」即可（源码断言另外盯着 renderMarkdown 那一句）
  const { html: shareHtml } = await renderPatchedMany(
    '/src/views/share/ShareCollect.vue',
    [
      ['onMounted(load)', myInfo],
      ['v-html="renderMarkdown(info.description)"', 'v-html="info.description"']
    ]
  )
  const shareText = stripComments(shareHtml)
  check(shareText.includes('国庆去向登记'), '分享页标题在')
  check(/<strong>重点<\/strong>/.test(shareText),
    '收集详细说明以 HTML 插入页面（renderMarkdown 的结果不会被转义）')
  check(shareText.includes('我的答卷') && shareText.includes('回家'),
    '每人一份且已交过：打开就是查看自己的答卷')
  check(shareText.includes('撤回答卷'), '允许撤回时给撤回按钮')
  check(!shareText.includes('提交这份答卷'), '已经填满 / 已交过时不再出空表单')
  check(!shareText.includes('class="watermark"'), '收集分享页（填写页）不再盖水印')
  check(!src('/src/views/share/ShareCollect.vue').includes('Watermark'), '分享页不再引用水印组件')
  check(/\.ca\s*\{[^}]*text-align:\s*left/.test(src('/src/components/CollectionAnswers.vue')),
    '答卷展开行里的作答文字左对齐')

  const shareSrc = src('/src/views/share/ShareCollect.vue')
  check(/my_responses/.test(shareSrc) && /withdrawCollectionResponse/.test(shareSrc),
    '撤回走独立接口，撤回后重新拉公开信息')
  check(/\.sc-mine \{[^}]*margin-bottom: 18px/.test(shareSrc) &&
    !/\.sc-mine \{[^}]*border-bottom/.test(shareSrc),
  '我的答卷区和作答区之间只留一条分割线，不再画两条')
  check(/async function fetchInfo\(\{ retry = true \}/.test(shareSrc) &&
    /setTimeout\(resolve, 800\)/.test(shareSrc),
  '弱网下自动重试一次')
  check(shareSrc.includes('syncError') && shareSrc.includes('显示的是刚才加载的内容'),
    '已有内容时刷新失败不整页变错误页，只给一条重试提示')
  check(shareSrc.includes('答卷已提交，但刷新页面状态失败'),
    '交卷成功但刷新失败时，不会误报成「提交失败」让人再交一遍')

  // ---------- 三处 Markdown 展示 ----------
  check(src('/src/views/share/ShareVote.vue').includes('renderMarkdown(poll.description)'),
    '投票分享页渲染 Markdown')
  check(src('/src/views/share/ShareCheckin.vue').includes('renderMarkdown(info.remark)'),
    '签到分享页渲染 Markdown')
  check(src('/src/components/CheckinDetailDialog.vue').includes('renderMarkdown(detail.remark)'),
    '签到详情弹窗也渲染 Markdown')
  check(src('/src/views/Vote.vue').includes('markdownPreview(row.description)'),
    '投票列表用纯文本摘要，不把 # ** 露出来')
  check(panelSrc.includes('markdownPreview(row.description)'),
    '收集列表同样用纯文本摘要')
  check(src('/src/components/CollectionCreateDialog.vue').includes('支持 Markdown'),
    '出卷时能看到 Markdown 提示')

  // ---------- 分享 kind / 菜单 ----------
  check(src('/src/views/share/SharePage.vue').includes('collect: defineAsyncComponent'),
    '分享页注册了 collect')
  check(src('/src/router/index.js').includes("meta: { title: '投票收集' }"),
    '路由标题改为投票收集')
  check(src('/src/components/AppLayout.vue').includes("title: '投票收集'"),
    '菜单改为投票收集')
}

console.log('\n▶ 标题行与搜索：投票、学生、考勤、成绩、审核')
{
  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')

  // ---------- 四个页面顶上都有标题行 ----------
  for (const [path, title] of [
    ['/src/views/Vote.vue', '投票收集'],
    ['/src/views/StudentList.vue', '学生信息'],
    ['/src/views/Attendance.vue', '考勤记录'],
    ['/src/views/Grade.vue', '成绩管理']
  ]) {
    const { html } = await render(path)
    check(
      new RegExp(`class="page-title"[^>]*>\\s*${title}\\s*<`).test(stripComments(html)),
      `${title}页有标题行`
    )
  }

  // ---------- 四页整页一张卡片（和审核审批一致） ----------
  for (const [path, title] of [
    ['/src/views/Vote.vue', '投票收集'],
    ['/src/views/StudentList.vue', '学生信息'],
    ['/src/views/Attendance.vue', '考勤记录'],
    ['/src/views/Grade.vue', '成绩管理']
  ]) {
    const pageSrc = src(path)
    check((pageSrc.match(/class="page-card/g) || []).length === 1,
      `${title}页只有一张卡片：操作区和信息区合在一起`)
  }
  const studentSrc = src('/src/views/StudentList.vue')
  check(!studentSrc.includes('>学生名单<'), '学生信息页不再出现「学生名单」')
  check(!studentSrc.includes('filter-card'), '临时的 filter-card 类名清干净了')

  // ---------- 投票：按标题搜 ----------
  const { html: voteHtml } = await render('/src/views/Vote.vue')
  check(stripComments(voteHtml).includes('搜索投票标题'), '投票页有标题搜索框')
  const voteSrc = src('/src/views/Vote.vue')
  check(/if \(keyword\.value\.trim\(\)\) params\.keyword = keyword\.value\.trim\(\)/.test(voteSrc),
    '投票列表把标题关键词带给后端')
  check(/function handleReset\(\) \{[\s\S]{0,80}?keyword\.value = ''/.test(voteSrc),
    '重置会清掉标题关键词')
  const pollsPy = src('/../backend/app/api/polls.py')
  check(/keyword: str \| None = Query\(None, description="按标题模糊搜索"\)/.test(pollsPy),
    '后端投票列表收 keyword')
  check(/keyword_like\(keyword, Poll\.title\)/.test(pollsPy), '投票按 Poll.title 过滤')

  // ---------- 考勤：全局搜索（两类记录都搜列表里的「标题」列） ----------
  const attendanceViewSrc = readFileSync(`${ROOT}/src/views/Attendance.vue`, 'utf8')
  const fullAttendanceSrc = readFileSync(`${ROOT}/src/components/FullAttendanceDialog.vue`, 'utf8')
  check(attendanceViewSrc.includes('fullAttendanceVisible = true') &&
    attendanceViewSrc.includes('<FullAttendanceDialog'), '考勤页有「全勤」小工具入口')
  check(fullAttendanceSrc.includes('lateCounts = ref(true)') &&
    fullAttendanceSrc.includes('leaveCounts = ref(false)'), '全勤默认迟到算、请假不算')
  check(fullAttendanceSrc.includes('getFullAttendance') && fullAttendanceSrc.includes('copyText'),
    '全勤名单走统计接口并可复制')
  const importDialogSrc = readFileSync(`${ROOT}/src/components/AttendanceImportDialog.vue`, 'utf8')
  check(attendanceViewSrc.includes('importVisible = true') &&
    attendanceViewSrc.includes('<AttendanceImportDialog'), '考勤页有 Excel 导入入口')
  check(attendanceViewSrc.includes("row.type === 'import'") &&
    attendanceViewSrc.includes('? \'导入\''), '导入记录在列表里显示为「导入」类型')
  check(importDialogSrc.includes('previewAttendanceImport') &&
    importDialogSrc.includes('confirmAttendanceImport') &&
    importDialogSrc.includes('type="datetime"'), '导入支持预览并逐场指定发生时间')
  const { html: attendanceHtml } = await render('/src/views/Attendance.vue')
  check(stripComments(attendanceHtml).includes('搜索标题'),
    '考勤页的搜索框搜两类记录的标题')
  const attendanceSrc = src('/src/views/Attendance.vue')
  check(attendanceSrc.includes('label="标题"') && !attendanceSrc.includes('label="备注"'),
    '列表那一列统一叫「标题」，不再出现「备注」')
  check(attendanceSrc.includes('class="at-filter"') && attendanceSrc.includes('class="at-search"')
    && !/el-form-item label="搜索"/.test(attendanceSrc),
    '筛选栏不再用表单项标签，搜索、日期和按钮收进同一条')
  check(/formatClock\(row\.type === 'checkin' \? \(row\.start_at \|\| row\.time\) : row\.time\)/
    .test(attendanceSrc)
    && !attendanceSrc.includes('formatDateTime(row.')
    && !attendanceSrc.includes("row.status === 'ongoing' ? '截止' : '结束'")
    && !attendanceSrc.includes('>开始</div>'),
  '时间列只显示时刻，不再标「截止 / 结束 / 开始」')
  check(attendanceSrc.includes('class="at-table"') &&
    attendanceSrc.includes('at-title-cell') &&
    attendanceSrc.includes('.el-table__cell:not(.at-title-cell) .cell'),
  '除标题外所有列都不折行，标题仍可省略')
  check(attendanceSrc.includes('label="日期" width="112"'),
    '日期列宽度够放完整的 2026-10-19，不会被截成省略号')
  check(/if \(keyword\.value\.trim\(\)\) params\.keyword = keyword\.value\.trim\(\)/
    .test(attendanceSrc), '考勤列表把关键词带给后端')
  check(/function handleReset\(\) \{[\s\S]{0,80}?keyword\.value = ''/.test(attendanceSrc),
    '重置会清掉关键词')
  const attendancePy = src('/../backend/app/api/attendance.py')
  check(/keyword: str \| None = Query\(None, description="按点名备注或签到标题模糊搜索"\)/
    .test(attendancePy), '后端汇总与导出都收同一个 keyword')
  check(/att_match = keyword_like\(keyword, AttendanceRecord\.remark\)/.test(attendancePy),
    '点名按 AttendanceRecord.remark 过滤')
  check(/chk_match = keyword_like\(keyword, Checkin\.title\)/.test(attendancePy),
    '签到按 Checkin.title 过滤')

  // 迟到：只能事后在明细里手动改，点名界面不提供
  check(attendanceSrc.includes('row.present + (row.late || 0)') &&
    attendanceSrc.includes('迟到 {{ row.late || 0 }}'),
  '列表的实到包含迟到，迟到单独列一项')
  check((attendanceSrc.match(/label="迟到" value="late"/g) || []).length === 1,
    '点名明细可以手动改成迟到')
  // 明细表直接用 detail.items 就按接口顺序（学号）排，找人得扒拉半天；
  // 非「到」的排前面，改成「到」之后当场沉下去
  check(attendanceSrc.includes(':data="detailRows"') &&
    attendanceSrc.includes("(a.status === 'present' ? 1 : 0) - (b.status === 'present' ? 1 : 0)"),
  '点名明细把不是「到」的人排在最前面')
  const rollCallSrc = src('/src/components/RollCallDialog.vue')
  check(!rollCallSrc.includes('value="late"'),
    '点名界面不提供迟到，保证只能事后手动标记')
  check(rollCallSrc.includes("mark('leave')") && rollCallSrc.includes('L = 请假'),
    '点名时可以标记请假，并提供 L 快捷键')
  check(rollCallSrc.includes('重点无应答') && rollCallSrc.includes('重点全部') &&
    !rollCallSrc.includes('再点一次'),
  '结束后可以重点无应答或重点全部，不再回到选范围')
  check(rollCallSrc.includes('function retryAbsent') && rollCallSrc.includes('function retryAll') &&
    rollCallSrc.includes('function beginRound()') &&
    rollCallSrc.includes("answered === false ? 'absent' : answered === 'leave' ? 'leave' : 'present'"),
  '补点只带无应答人员，全部补点沿用原范围，请假按请假状态上报')
  check(rollCallSrc.includes('mergeAttendanceRecords(savedId.value') &&
    rollCallSrc.includes('savedId.value = created?.id ?? null') &&
    rollCallSrc.includes('第 {{ rounds }} 轮结果已计入本场'),
  '补点并进同一场：第一轮创建、之后每轮 merge，不再新建一条考勤记录')
  check(rollCallSrc.includes('v-model="title"') && rollCallSrc.includes('maxlength="200"') &&
    rollCallSrc.includes("remark: title.value.trim()"),
  '开始点名页可以填本次标题，空标题也照常提交')
  const checkinDetailSrc = src('/src/components/CheckinDetailDialog.vue')
  check(checkinDetailSrc.includes('label="迟到" value="late"'),
    '签到结算后的明细也能手动标记迟到')
  for (const p of ['/src/views/MyInfo.vue', '/src/views/StudentList.vue']) {
    check(src(p).includes("if (status === 'late') return 'primary'"),
      `${p} 的迟到标签有自己的颜色`)
  }

  // ---------- 成绩：按考试名搜 ----------
  const { html: gradeHtml } = await render('/src/views/Grade.vue')
  check(stripComments(gradeHtml).includes('搜索考试名称'), '成绩页有考试名称搜索框')
  const gradeSrc = src('/src/views/Grade.vue')
  check(/if \(keyword\.value\.trim\(\)\) params\.keyword = keyword\.value\.trim\(\)/.test(gradeSrc),
    '成绩列表把关键词带给后端')
  check(/function handleReset\(\) \{[\s\S]{0,80}?keyword\.value = ''/.test(gradeSrc),
    '重置会清掉考试名称关键词')
  const gradesPy = src('/../backend/app/api/grades.py')
  check(/keyword: str \| None = Query\(None, description="按考试名称模糊搜索"\)/.test(gradesPy),
    '后端成绩列表收 keyword')
  check(/keyword_like\(keyword, GradeTest\.name\)/.test(gradesPy), '成绩按 GradeTest.name 过滤')

  // ---------- 审核审批：八个 tab 都能按提交人 / 提交时间搜 ----------
  // 懒加载的 tab 在 SSR 下只渲第一个，所以「八处都在」从源码断言，渲染只验证
  // 当前这个 tab 的搜索栏真的长出来了
  const reviewHtml = stripComments((await render('/src/views/Review.vue')).html)
  check(reviewHtml.includes('提交人姓名或学号'), '审核页渲染出了提交人搜索框')
  check(reviewHtml.includes('提交开始'), '审核页渲染出了提交日期范围')

  const reviewSrc = src('/src/views/Review.vue')
  check((reviewSrc.match(/<ReviewSearch/g) || []).length === 8,
    '八个 tab 各挂一个搜索栏')
  const fetchFns = [
    'fetchChangeList', 'fetchLeaveList', 'fetchEvPassList', 'fetchCertificateList',
    'fetchSignList', 'fetchArchiveList', 'fetchExportList', 'fetchFeedbackList'
  ]
  for (const fn of fetchFns) {
    const at = reviewSrc.indexOf(`async function ${fn}`)
    const block = reviewSrc.slice(at, reviewSrc.indexOf('\n}', at))
    check(at >= 0 && block.includes('reviewParams('), `${fn} 带上提交人 / 提交日期筛选`)
  }
  check(/if \(range\?\.length === 2\) \{\s*params\.start = range\[0\]\s*params\.end = range\[1\]/
    .test(reviewSrc), '日期范围拆成 start / end 两个参数')
  check(/params\.keyword = kw/.test(reviewSrc), '关键词去空白后才发给后端')

  const searchSrc = src('/src/components/ReviewSearch.vue')
  check(searchSrc.includes('value-format="YYYY-MM-DD"'), '搜索栏的日期是 YYYY-MM-DD')
  check(searchSrc.includes('@clear="emit(\'search\')"'), '清空关键词立即重查')
  check(/<span class="review-search-actions">[\s\S]*?查询[\s\S]*?重置[\s\S]*?<\/span>/
    .test(searchSrc), '查询和重置包成一组，窄屏换行时不会被拆散')

  // ---------- 三个筛选区在手机上的布局 ----------
  // 全局 ≤768px 规则会把每个表单项变成整行（main.css），所以这几页要自己
  // 把表单/控件排紧凑；SSR 不带样式，只能断源码
  const mobileCss = (pageSrc) => {
    const at = pageSrc.indexOf('@media (max-width: 768px)')
    return at < 0 ? '' : pageSrc.slice(at)
  }

  const reviewMobile = mobileCss(searchSrc)
  check(/grid-template-columns: minmax\(0, 1fr\) auto/.test(reviewMobile),
    '审核搜索栏：关键词和按钮一行，日期范围另起一行')
  check(/\.review-search-actions \{\s*grid-area: 1 \/ 2;/.test(searchSrc),
    '查询/重置固定在第一行右侧')
  check(/\.review-search :deep\(\.el-date-editor\) \{\s*width: 100% !important;/.test(searchSrc),
    '日期范围在手机上撑满整宽，不再右侧空一片')

  const studentMobile = mobileCss(studentSrc)
  check(/\.el-form--inline\) \{\s*display: flex;\s*flex-wrap: wrap;/.test(studentMobile),
    '学生筛选：表单变成可换行的 flex 容器，两列才落得下来')
  check(/\.el-form-item__label\) \{\s*width: 68px;/.test(studentMobile),
    '学生筛选：标签收到控件左侧，不再各占一行')
  check(/width: calc\(50% - 5px\)/.test(studentMobile),
    '学生筛选：中间五个下拉两两一行')

  const voteMobile = mobileCss(voteSrc)
  check(/<div class="vt-head">[\s\S]{0,500}?投票收集[\s\S]{0,500}?发起投票[\s\S]{0,500}?<div class="vt-bar">/
    .test(voteSrc), '「发起投票」和标题同一行，不再悬在筛选区右侧')
  check(/\.vt-filter :deep\(\.el-form-item__label\) \{\s*width: 44px;/.test(voteMobile),
    '投票筛选：标签挪到控件左侧，控件占满整行')

  // 后端七个列表接口都得收下这三项，少一个那个 tab 就会「搜了没反应」
  for (const file of ['leaves', 'ev_passes', 'certificates', 'change_requests',
                      'sign_photos', 'exports', 'feedback']) {
    const py = src(`/../backend/app/api/${file === 'certificates' ? 'document_requests' : file}.py`)
    check(/keyword: str \| None = Query\(None, description="按提交人姓名或学号模糊搜索"\)/
      .test(py), `${file} 接收 keyword`)
    check(/created_between\((query|q), \w+\.created_at, start, end\)/.test(py),
      `${file} 按 created_at 与日期范围过滤`)
  }

  // ---------- 文件公开：一个关键词框（标题或文号片段） + 发布时间 ----------
  const annSrc = src('/src/views/Announcements.vue')
  check(/label="文号" width="220"/.test(annSrc), '文号列加宽到 220')
  check(!/label="发布人"/.test(annSrc), '发布人列已去掉')

  const searchArea = annSrc.slice(
    annSrc.indexOf('<!-- 搜索区'), annSrc.indexOf('<!-- 文件列表'))
  check((searchArea.match(/<el-input/g) || []).length === 1,
    '搜索区只有一个输入框，标题和文号共用一个')
  check(searchArea.includes('按标题或文号搜索'), '搜索框说清了标题和文号都能搜')
  check(searchArea.includes('type="daterange"'), '发布时间区间照旧留着')
  check(/keyword: searchForm\.keyword\.trim\(\) \|\| undefined/.test(annSrc),
    '关键词去空白后带给后端')
  const annApi = src('/src/api/announcement.js')
  check(/url: '\/announcements', method: 'get', params/.test(annApi),
    '列表接口把筛选参数真的发出去了（之前这里漏了参数）')
  const annService = src('/../backend/app/services/announcement_service.py')
  check(/keyword_like\(keyword, Announcement\.title, Announcement\.doc_number\)/
    .test(annService), '后端按标题或文号任一段模糊匹配')
}

console.log('\n▶ 资料下载：管理员能调整分类之间的顺序')
{
  const admin = readFileSync(`${ROOT}/src/views/Admin.vue`, 'utf8')
  // 分组循环得带下标，按钮才知道自己在第几组
  check(/v-for="\(group, gi\) in resourceGroups"/.test(admin),
    '分类遍历带下标，整组才能上移/下移')
  check(admin.includes('@click="moveResourceCategory(gi, -1)"')
    && admin.includes('@click="moveResourceCategory(gi, 1)"'),
    '每个分类标题旁有上移、下移按钮')
  // 第一组不能再上移、最后一组不能再下移
  check(admin.includes(':disabled="gi === 0"')
    && admin.includes(':disabled="gi === resourceGroups.length - 1"'),
    '到头的按钮置灰，不会发出越界请求')
  const move = admin.slice(admin.indexOf('async function moveResourceCategory'))
  check(move.includes('reorderResourceCategories(order)'),
    '换完位置后把整串分类名按新顺序发给后端')
  check(move.indexOf('reorderResourceCategories(order)') < move.indexOf('fetchResources()'),
    '先保存成功再重新拉列表，保存失败就别刷新')

  const api = readFileSync(`${ROOT}/src/api/admin.js`, 'utf8')
  check(api.includes("url: '/admin/resources/categories/order'"),
    '前端走专门的分类排序接口')

  // 后端：接口存在，且真的落库；只动分类之间
  const py = readFileSync(`${ROOT}/../backend/app/api/admin.py`, 'utf8')
  check(py.includes('"/resources/categories/order"'), '后端有调整分类顺序的接口')
  const svc = readFileSync(`${ROOT}/../backend/app/services/resource_service.py`, 'utf8')
  check(/def reorder_categories\(db: Session, order: list\[str\]\)/.test(svc),
    '服务层按传入顺序写 sort_order')
  check(svc.includes('def _ordered_categories('),
    '前台与后台共用同一套排序口径')
}

console.log('\n▶ 签到：点名与签到合成一张列表')
{
  const { html } = await render('/src/views/Attendance.vue')
  const text = stripComments(html)
  check(text.includes('发布签到'), '考勤页有「发布签到」按钮')
  check(text.includes('搜索标题'), '搜索框覆盖两种记录')

  const pageSrc = readFileSync(`${ROOT}/src/views/Attendance.vue`, 'utf8')
  // 点名从学生信息页挪过来，点完的记录就落在本页列表里
  check(pageSrc.includes('@click="rollCallRef?.open()"')
    && pageSrc.includes('<RollCallDialog ref="rollCallRef"'),
    '点名入口和弹窗都在考勤页')
  check(pageSrc.includes('@saved="() => fetchList()"'),
    '点名上报成功后刷新列表，新记录当场可见')
  check(readFileSync(`${ROOT}/src/components/RollCallDialog.vue`, 'utf8')
    .includes("emit('saved')"),
    '点名弹窗上报成功后发出 saved 事件')

  // 范围：点名是班级口径，签到按应到人数算
  check(pageSrc.includes('label="范围"'), '列表有「范围」列')
  check(pageSrc.includes('row.scope_label') && pageSrc.includes('`${row.target_count}人`'),
    '范围用后端标准简语（全班/团员/班委/N人），旧数据退回人数')
  check(!pageSrc.includes('<el-tabs'), '去掉标签页，点名与签到同表')
  check(!pageSrc.includes('CheckinPanel'), '不再挂单独的签到面板')
  check(pageSrc.includes('type="selection"') && pageSrc.includes(':reserve-selection="true"'),
    '复选框跨页保留')
  check(pageSrc.includes(':row-key="rowKey"') && pageSrc.includes('`${row.type}-${row.id}`'),
    '两类记录的 row-key 不会撞车')
  check(pageSrc.includes('只导出选中的记录') && pageSrc.includes('导出当前筛选结果'),
    '导出时二选一：选中记录 / 当前筛选结果')
  check(pageSrc.includes('recordIds:') && pageSrc.includes('checkinIds:'),
    '勾选导出分别带点名和签到的 id')
  check(pageSrc.includes('${start || \'全部\'}_${end || \'全部\'}.xlsx')
    && pageSrc.includes('选中${selection.value.length}条.xlsx'),
    '两种导出的文件名分得清')
  check(pageSrc.includes('startAutoRefresh') && pageSrc.includes('30000'),
    '有进行中的签到时定时刷新实时人数')
  check(pageSrc.includes('批量删除') && pageSrc.includes('handleBatchDelete')
    && pageSrc.includes(':disabled="!selection.length"'),
    '勾选后才能批量删除')
  check(pageSrc.includes('batchDeleteAttendance') && pageSrc.includes('clearSelection'),
    '批量删除后清空勾选')
  // 操作列固定在右边：桌面端 300px 放得下所有按钮，窄屏收到 132px 只留
  // 「主操作 + 更多」下拉 —— 否则这块固定列的遮罩会盖住大半个表格
  check(pageSrc.includes('label="操作"') && pageSrc.includes('fixed="right"')
    && pageSrc.includes(':width="compactOps ? 132 : 300"'),
    '操作列固定右侧，手机与平板竖屏都收窄并收进「更多」下拉')
  check(pageSrc.includes('const compactOps = useIsMobile(1100)'),
    '操作列单独用 1100 这一档：iPad 竖屏（810/820/834）摆不下三个按钮')
  check(pageSrc.indexOf('label="类型"') < pageSrc.indexOf('label="标题"') &&
    pageSrc.indexOf('label="标题"') < pageSrc.indexOf('label="范围"'),
  '考勤列表标题列挪到类型列后面')
  check(/function restActions\(row\)[\s\S]{0,160}op\.label !== primary\.label/.test(pageSrc),
    '更多下拉不会再重复出现主操作（明细）')
  check(/@media \(max-width: 1100px\)[\s\S]{0,180}\.at-ops\s*\{[\s\S]*?display:\s*flex/.test(pageSrc),
    '操作按钮的居中样式与 compactOps 使用同一个 1100px 断点')
  // 明细弹窗里的「导出明细」：只导当前这一场，不是列表页那一批
  const checkinDialogSrc = readFileSync(
    `${ROOT}src/components/CheckinDetailDialog.vue`, 'utf8')
  check(pageSrc.includes('导出明细') && pageSrc.includes('attendanceDetailExportUrl'),
    '点名明细弹窗能单独导出这一场（带抬头摘要）')
  check(checkinDialogSrc.includes('导出明细') &&
    checkinDialogSrc.includes('checkinDetailExportUrl') &&
    checkinDialogSrc.includes('isZip') && checkinDialogSrc.includes('含照片'),
  '签到明细弹窗能单独导出，有照片时按 zip 下载并提前说明')
  check(!pageSrc.includes('handleCheckinRemark'),
    '签到的改备注挪进明细，列表上少一个按钮')

  // 管理权：只给管理员或本场发起者；催促 / 改标题仍然人人可点
  check(pageSrc.includes('function canManage(row)') &&
    pageSrc.includes('row.operator_no === userStore.info?.student_no'),
  '考勤页按「管理员或发起者」判断管理权')
  check(/const manage = canManage\(row\)/.test(pageSrc) &&
    /if \(manage\) ops\.push\(\{ label: '删除'/.test(pageSrc),
  '删除按钮只在有管理权时出现（明细 / 链接照旧）')
  check(pageSrc.includes(':disabled="detailSaving || !detailCanManage"'),
    '无管理权时明细里的状态是只读的')
  check(pageSrc.includes('const locked = selection.value.filter((row) => !canManage(row))'),
    '批量删除混入别人的记录时整批拒绝，不删一半')
  check(/function rowOps\(row\)[\s\S]{0,900}?label: '标题'/.test(pageSrc),
    '改标题不受管理权限制')
  check(checkinDialogSrc.includes('const canManage = computed') &&
    /v-if="canManage && detail\.can_extend"[\s\S]{0,120}?@click="extend"/.test(checkinDialogSrc),
  '签到明细里只有管理员/发起者在正常时段能延长')
  check(!/v-if="canManage"[\s\S]{0,120}?@click="remind"/.test(checkinDialogSrc),
    '提醒未签到不受管理权限制')
  check(checkinDialogSrc.includes(':disabled="savingStatus || !canManage"'),
    '无管理权时签到明细里也不能改出勤状态')

  const src = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const attendancePy = src('/../backend/app/api/attendance.py')
  const checkinsPy = src('/../backend/app/api/checkins.py')
  check(attendancePy.includes('ensure_manage_attendance') &&
    checkinsPy.includes('ensure_manage_checkin'),
  '后端对点名和签到的写操作都做了同一套权限校验')
  check(attendancePy.includes('"/overview"'), '后端提供合并列表接口')
  check(/def overview_attendance\(/.test(attendancePy)
    && attendancePy.includes('type="checkin"') && attendancePy.includes('type="attendance"'),
    '汇总接口同时返回点名和签到两类行')
  // 结算生成的考勤不再单独成行，签到那一行自己换成标准格式
  check(attendancePy.includes('AttendanceRecord.id.notin_(settled_ids)'),
    '签到结算生成的那条考勤不单独出现在列表里')
  check(pageSrc.includes("row.type === 'attendance' || row.type === 'import' || row.status === 'ended'")
    && pageSrc.includes('已签 {{ row.signed_count }} / {{ row.target_count }}'),
    '签到结算后本行显示应到/实到/迟到/请假/无应答，进行中才显示已签人数')
  check(/record_ids: list\[int\] = Query\(default=\[\]/.test(attendancePy)
    && /checkin_ids: list\[int\] = Query\(default=\[\]/.test(attendancePy),
    '导出接口接收勾选的记录 id')
  check(attendancePy.includes('"/batch-delete"') && /def batch_delete_attendance\(/.test(attendancePy),
    '后端提供批量删除接口')
  check(!attendancePy.includes('不能单独删除'),
    '签到生成的考勤不再被拒绝单独删除，而是连签到一起删')

  const attApi = src('/src/api/attendance.js')
  check(attApi.includes("url: '/attendance/batch-delete'")
    && attApi.includes('record_ids: recordIds') && attApi.includes('checkin_ids: checkinIds'),
    '批量删除把点名和签到的 id 分开传')

  // 签到被删后，公开链接不能只报「读取失败」，要明说链接已失效
  const checkinVue = src('/src/views/share/ShareCheckin.vue')
  const shareStateSrc = src('/src/components/share/ShareState.vue')
  check(shareStateSrc.includes("'链接已失效'") && checkinVue.includes('status === 404')
    && checkinVue.includes('已被删除'),
    '签到删除后打开链接显示「链接已失效」')
}

console.log('\n▶ 签到：公开链接页（不登录也能看，登录后才能签）')
{
  const base = {
    code: 'abc123',
    title: '周六晚点名',
    remark: '宿舍区集合',
    status: 'ongoing',
    created_by_name: '班长',
    created_at: '2026-10-18T19:00:00',
    end_at: '2026-10-18T19:30:00',
    require_photo: false,
    location: null,
    target_count: 5,
    link: 'https://example.com/#/checkin?code=abc123',
    is_login: false,
    is_target: false,
    can_sign: false,
    grace_until: null,
    signed_at: null,
    my_distance_m: null,
    on_leave: false
  }
  const inject = (extra) =>
    `loading.value = false\ninfo.value = ${JSON.stringify({ ...base, ...extra })}`

  // 未登录：只读信息 + 一个回跳登录的按钮
  const { html: guest } = await renderPatched('/src/views/share/ShareCheckin.vue', 'onMounted(load)', inject({}))
  const guestText = stripComments(guest)
  check(guestText.includes('周六晚点名') && guestText.includes('宿舍区集合'), '没登录也能看到标题和备注')
  check(guestText.includes('截止 2026-10-18 19:30'), '截止时间换了展示格式')
  check(guestText.includes('登录后签到'), '没登录时给的是「登录后签到」')
  check(guest.includes('class="ck-center"'), '「登录后签到」按钮居中（提示与按钮同一块）')
  check(guestText.includes('#/login?redirect='), '登录后会回到这个签到链接')

  // 有地点：只读显示地点名、半径和坐标（测试环境没有高德 Key，走降级那一路）
  const { html: located } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({ location: { lat: 39.9071, lng: 116.3972, radius_m: 100, name: '一公寓门口' } })
  )
  const locatedText = stripComments(located)
  check(locatedText.includes('在「一公寓门口」100 米范围内'), '公开页把签到地点与允许半径写进要求')
  check(/<ol class="ck-req"/.test(located) && /<li/.test(located),
    '签到要求按 1. 2. 编号列出')
  check(!locatedText.includes('签到地点：一公寓门口'), '地点只出现在要求里，不再重复一行标题')
  check(locatedText.includes('纬度 39.9071'), '没配地图时降级显示经纬度')

  // 能签时表单直接长在页面上（不再弹窗），并带上定位与照片入口
  const { html: form } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({
      is_login: true, is_target: true, can_sign: true, require_photo: true,
      location: { lat: 39.9071, lng: 116.3972, radius_m: 100, name: '一公寓门口' }
    })
  )
  const formText = stripComments(form)
  check(formText.includes('确认签到'), '签到表单位于页面内，不用再弹窗')
  check(form.includes('class="ck-center"'), '确认签到按钮居中')
  check(form.includes('class="ck-line"') && !form.includes('ck-block'),
    '定位与照片各占一行，不再套一层分块')
  // 文案不区分「现场拍」还是「选相册」：否则等于告诉学生怎么绕过拍摄要求
  check(formText.includes('请拍照上传一张照片'), '要求照片时页面内给出选择入口，不暴露照片来源')

  // 还没到开始时间：只说几时开始，不给签到按钮
  const { html: pending } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({
      status: 'pending', start_at: '2026-10-18T19:00:00',
      is_login: true, is_target: true
    })
  )
  const pendingText = stripComments(pending)
  check(pendingText.includes('未开始'), '没到开始时间时标「未开始」')
  check(pendingText.includes('将于 2026-10-18 19:00 开始，到时刷新本页即可'), '没到开始时写明几时开始')
  check(!pendingText.includes('确认签到'), '没到开始时不给签到按钮')

  // 已签到
  const { html: signed } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({ is_login: true, is_target: true, signed_at: '2026-10-18T19:05:00' })
  )
  check(stripComments(signed).includes('你已于 2026-10-18 19:05 签到'), '签过了就显示签到时间')
  const { html: endedSigned } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({ status: 'ended', is_login: true, is_target: true, signed_at: '2026-10-18T19:05:00', my_status: 'present' })
  )
  check(stripComments(endedSigned).includes('于 10-18 19:05 签到，记「到」'), '已结束时的签到时间不带年份')
  check(stripComments(signed).includes('查看考勤情况'), '签完后给一个去考勤情况的按钮')
  check(signed.includes('#/my-info?tab=attendance'), '「查看考勤情况」跳自己的考勤页')

  // 弱网兜底：可重试、照片凭证不怕刷新、重复签到的报错按成功收尾
  const checkinSrc = readFileSync(`${ROOT}/src/views/share/ShareCheckin.vue`, 'utf8')
  const shareStateSrc = readFileSync(`${ROOT}/src/components/share/ShareState.vue`, 'utf8')
  check(shareStateSrc.includes('重新加载') &&
    checkinSrc.includes('retry && (!status || status >= 500)'),
  '公开信息失败时给重新加载，并自动重试一次')
  check(checkinSrc.includes('sessionStorage.setItem(photoStorageKey') &&
    checkinSrc.includes('restorePhotoToken'), '照片凭证按签到 code 暂存，刷新后能恢复')
  check(checkinSrc.includes("detail.includes('已签到')") && checkinSrc.includes('await load()'),
    '「已签到」的 400 按成功处理并刷新状态')
  check(/class="ck-tip ck-center">这次签到已经结束/.test(checkinSrc),
    '已结束的提示语居中')
  const createCheckinSrc = readFileSync(`${ROOT}/src/components/CheckinCreateDialog.vue`, 'utf8')
  const checkinScreenSrc = readFileSync(`${ROOT}/src/views/CheckinScreen.vue`, 'utf8')
  check(!checkinSrc.includes('关闭新签到') && !createCheckinSrc.includes('关闭新签到') &&
    !createCheckinSrc.includes('迟到期 {{ created.late_minutes') &&
    !checkinScreenSrc.includes('关闭新签到') && !checkinScreenSrc.includes('screen-phases'),
  '签到分享、发布结果与投屏页不显示宽限/迟到期/关闭新签到说明')

  // 已结束 + 有有效请假 → 记为请假
  const { html: ended } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({ status: 'ended', is_login: true, is_target: true, on_leave: true })
  )
  check(stripComments(ended).includes('记为「请假」'), '结束了没签、有请假 → 记为请假')

  // 截止前打开过页面、登录花掉了一点时间：过了点仍给一段补签宽限
  const { html: graceGuest } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({ status: 'ended', grace_until: '2026-10-18T20:00:00' })
  )
  const graceGuestText = stripComments(graceGuest)
  check(!graceGuestText.includes('前补签'), '补签不再显示提示语')
  check(graceGuestText.includes('登录后签到'),
    '游客在宽限内仍然能走「登录后签到」，不会只剩一句已结束')

  const { html: graceForm } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({
      status: 'ended', is_login: true, is_target: true, can_sign: true,
      grace_until: '2026-10-18T20:00:00'
    })
  )
  const graceFormText = stripComments(graceForm)
  check(graceFormText.includes('确认签到'), '已结束但在宽限内，签到表单照样显示')
  check(!graceFormText.includes('前补签'), '补签表单上方也不再有提示语')

  // 截止之后链接仍能看：地点地图与要求对游客也公开
  const { html: endedInfo } = await renderPatched(
    '/src/views/share/ShareCheckin.vue',
    'onMounted(load)',
    inject({
      status: 'ended',
      require_photo: true,
      location: { lat: 39.9071, lng: 116.3972, radius_m: 100, name: '一公寓门口' }
    })
  )
  const endedInfoText = stripComments(endedInfo)
  check(endedInfoText.includes('这次签到已经结束'), '截止后仍能打开链接看信息')
  check(/<ol class="ck-req"/.test(endedInfo), '签到要求逐条编号，对所有人公开')
  check(endedInfoText.includes('一公寓门口') && endedInfoText.includes('100 米范围内'),
    '未登录、已结束时也写明地点与允许半径')
  check(endedInfoText.includes('上传一张照片'), '要求照片对所有人公开')
  check(endedInfo.includes('class="ck-location"'), '已结束时地图照常展示')
  check(endedInfoText.includes('纬度 39.9071'), '已结束时没配地图也能看到坐标')

  // 结算后可在签到详情里逐人改出勤状态（读写结算生成的考勤明细）
  const detailSrc = readFileSync(`${ROOT}/src/components/CheckinDetailDialog.vue`, 'utf8')
  check(detailSrc.includes('updateAttendanceItem('), '结算后可在签到详情里直接改出勤状态')
  check(detailSrc.includes('label="出勤状态"'), '签到详情把状态列成可改的下拉框')
  check(detailSrc.includes('FileViewer'), '签到照片复用证明材料那个预览框')
  check(!detailSrc.match(/function openPhoto\([^]*?window\.open/), '照片不再另开新窗口')
  check(detailSrc.includes('detail.attendance_record_id'), '改的是结算生成的那条考勤明细')
  check(detailSrc.includes('updateCheckinTitle(detail.value.id')
    && detailSrc.includes('>修改<'),
    '签到的标题在明细里改')
  // 修改按钮跟在弹窗标题行上，正文不再重复一行「标题 xxx」
  check(detailSrc.includes('<template #header>')
    && detailSrc.includes('cd-header-title')
    && /@click="editTitle">修改</.test(detailSrc),
    '「修改」按钮直接放在明细弹窗的标题行')
  check(!/class="cd-label">标题</.test(detailSrc), '正文里不再重复标题那一行')

  const createSrc = readFileSync(`${ROOT}/src/components/CheckinCreateDialog.vue`, 'utf8')
  check(createSrc.includes('label="说明"') && !createSrc.includes('label="备注"'),
    '发布签到表单里的补充文字叫「说明」，不再和标题混称备注')
  // 列表里结算后的签到行显示的就是这四个计数，改完标题或状态都要刷新列表
  check(detailSrc.match(/emit\('updated'\)/g)?.length >= 2,
    '改标题和改出勤状态之后都通知父组件刷新列表')

  // 公开页要暴露给没登录的人：路由必须是 public + bare
  const routerSrc = readFileSync(`${ROOT}/src/router/index.js`, 'utf8')
  check(/path: '\/checkin'[\s\S]{0,200}?meta: \{ title: '签到', public: true, bare: true \}/
    .test(routerSrc), '签到链接是公开页且不套侧边栏')

  // 后端只收公开 code，登录后由接口告诉前端能不能签
  const apiSrc = readFileSync(`${ROOT}/src/api/checkin.js`, 'utf8')
  check(apiSrc.includes("url: `/checkins/public/${code}/sign`"), '签到走公开 code + 登录态接口')
  check(apiSrc.includes("url: `/checkins/public/${code}/photo`"), '照片先单独上传，换到凭证再签到')
  check(/export function uploadCheckinPhoto\(code, photo, \{ onProgress \}/.test(apiSrc),
    '照片上传接口带进度回调')
  check(apiSrc.includes("form.append('photo_token', photoToken)"), '签到只回传照片凭证，不再带文件')
  check(apiSrc.includes('/checkins/${id}/photos/export'), '签到照片有整包下载地址')
  const checkinDialogSrc = readFileSync(`${ROOT}/src/components/CheckinDetailDialog.vue`, 'utf8')
  check(checkinDialogSrc.includes('downloadPhotos') &&
    checkinDialogSrc.includes('下载全部照片'),
  '签到详情能一次下载全部照片')

  // 选中就上传：大照片传得慢，等到点「签到」再传容易正好错过截止
  const checkinVueSrc = readFileSync(`${ROOT}/src/views/share/ShareCheckin.vue`, 'utf8')
  check(/photoFile\.value = await compressImage\(picked\)[\s\S]{0,300}await uploadPhoto\(\)/.test(checkinVueSrc),
    '照片压缩完立即上传，不等点签到')
  check(checkinVueSrc.includes(':indeterminate="uploadPercent === null"'),
    '拿不到总大小时进度条走不确定态，不是卡在 0%')
  check(checkinVueSrc.includes(':disabled="compressing || uploading"'),
    '照片还在压缩或上传时「确认签到」点不了')
  check(checkinVueSrc.includes('重试上传'), '上传失败保留照片，可以重试')
  check(/if \(info\.value\?\.require_photo && !photoToken\.value\)/.test(checkinVueSrc),
    '要求照片时以拿到凭证为准，不是选过文件就行')
  // 登录耗时不能把人挡在门外，但宽限由服务端给（grace_until），前端不自己算
  check(checkinVueSrc.includes("info.status === 'ongoing' || info.grace_until"),
    '已结束但服务端给了补签宽限时，表单照常显示')
  check(!checkinVueSrc.includes('前补签'), '补签不再显示提示语')
  check(!/OPEN_GRACE|30 \* 60|30分钟宽限/.test(checkinVueSrc),
    '宽限时长只在后端定义，前端不另写一份')

  // 进行中的签到，明细里可以延长截止时间、催还没签的人
  check(apiSrc.includes('url: `/checkins/${id}/extend`')
    && apiSrc.includes('url: `/checkins/${id}/remind`'),
    '延长截止时间与提醒未签到都有接口')
  check(detailSrc.includes('延长5分钟') && detailSrc.includes('提醒未签到')
    && /v-if="detail\.status === 'ongoing'"/.test(detailSrc)
    && detailSrc.includes('detail.can_extend'),
    '只有进行中且在正常时段才显示「延长5分钟」，提醒进行中即可')
  check(/@click="extend"/.test(detailSrc)
    && detailSrc.includes("emit('updated')")
    && detailSrc.includes('已延长5分钟'),
    '延长后列表里的截止时间跟着刷新')
}

console.log('\n▶ 签到：发布端默认用发布人定位，地图上画出允许范围')
{
  const picker = readFileSync(`${ROOT}/src/components/MapPicker.vue`, 'utf8')
  check(picker.includes('autoLocate()'), '打开地图就自动定位发布人（默认地点）')
  check(/if \(!props\.readonly && props\.autoLocate\) autoLocate\(\)/.test(picker),
    '只读地图、或显式关掉 autoLocate 时不自动定位（公开页 / 后台配置地点）')
  check(picker.includes('getCurrentLocation'), '默认位置来自浏览器定位')
  check(picker.includes('new AMapRef.Circle'), '地图上画出允许签到的范围圆')
  check(picker.includes('circle.setRadius(props.radius || 0)'), '半径改了圆跟着变')
  check(/map\.on\('click'/.test(picker), '可以在地图上点选改变地点')
  check(picker.includes("marker.on('dragend'"), '也可以拖动标记微调')
  check(picker.includes("'地图加载失败，可直接填写经纬度'"),
    '配了 Key 但地图加载失败时，提示与「未配置」区分开')

  // 发布端可以按名字搜地点（地图上点点找太费劲）；只读页不出现搜索
  check(picker.includes('new AMapRef.PlaceSearch'), '发布端用高德 PlaceSearch 搜地点')
  check(/placeSearch\.search\(text/.test(picker), '输入关键词真的去搜（Enter 与按钮都走它）')
  check(/v-if="!readonly && useMap"/.test(picker), '搜索框只在可编辑的地图上出现')
  check(picker.includes("emit('place', poi.name)"), '选中搜索结果后把地点名交给发布人')
  check(picker.includes('centerOn(poi)'), '选中后地图移到该地点')
  const amapSrc = readFileSync(`${ROOT}/src/utils/amap.js`, 'utf8')
  check(amapSrc.includes('plugin=AMap.Geocoder,AMap.PlaceSearch,AMap.Scale'),
    '搜地点与比例尺插件跟主脚本一起加载，不在点击时再等')
  check(picker.includes('zoomControl: true'), '缩放按钮在公开页也显示（只读也留着）')
  check(picker.includes('new AMapRef.Scale'), '比例尺一直显示，方便看半径圈多大')

  // CSP 不放行高德，地图脚本会被浏览器拦掉、静默降级成手填
  const cspFile = readFileSync(`${ROOT}/security-headers.conf`, 'utf8')
  // 只看真正下发的那一行，注释里的示例不算
  const csp = cspFile.match(/add_header Content-Security-Policy "([^"]+)"/)?.[1] || ''
  const directive = (name) => csp.match(new RegExp(`${name} ([^;]+);`))?.[1] || ''
  // 只放行 webapi 不够：高德 2.0 运行时还会从 jsapi-service.amap.com 拉
  // WebGLRender 插件，脚本被 CSP 拦掉时地图就是一片白网格（2026-10-18 线上踩过）
  check(directive('script-src').includes('https://*.amap.com'), 'CSP 允许加载高德地图脚本与运行时插件')
  check(directive('script-src').includes("'unsafe-eval'"),
    'CSP 允许高德装配 WebGLRender（它用 eval，不加地图只剩白网格）')
  check(directive('connect-src').includes('https://*.amap.com'),
    'CSP 允许高德的逆地理编码与底图数据请求')

  const create = readFileSync(`${ROOT}/src/components/CheckinCreateDialog.vue`, 'utf8')
  check(create.includes(':radius="form.radius_m"'), '发布弹窗把半径传给地图')
  check(create.includes('radius_m: 500'), '允许半径默认 500 米')
  check(create.includes(':min="100"') && create.includes(':max="10000"'),
    '半径允许范围是 100 米到 10 公里')
  check(create.includes('100 到 10000 米之间'), '前端先拦一次越界半径')
  check(/if \(!point\.value\) return '已打开「要求定位」，请先选择签到地点'/.test(create),
    '打开定位却没选点时不让发布')
  check(create.includes('function defaultEnd()')
    && /function defaultEnd\(\) \{\s*return formatPicker\(new Date\(Date.now\(\) \+ 30 \* 60 \* 1000\)\)/
      .test(create), '截止时间默认 30 分钟后')
  check(/function defaultStart\(\) \{\s*return formatPicker\(new Date\(\)\)/.test(create),
    '开始时间默认现在')
  check(create.includes('label="开始时间"') && create.includes('v-model="form.start_at"')
    && create.includes('start_at: form.start_at'), '发布弹窗可以指定开始时间并随表单提交')
  check(create.includes('开始时间必须早于截止时间'), '开始时间晚于截止时间时前端先拦一道')
  check(create.includes('label="开始提醒"') && create.includes('notify_on_start: true') &&
    create.includes('notify_on_start: form.notify_on_start'),
  '发布签到可以选开始提醒，默认开启并随表单提交')
  check(create.includes("created.notify_on_start ? '开始时会提醒范围内的同学。'"),
    '发布结果页说明开启后会在开始时刻提醒')

  check(create.includes('label="地点展示名"'), '地点名称那一项叫「地点展示名」')
}

console.log('\n▶ 签到暂停：暂停中到点照常结算')
{
  const api = readFileSync(`${ROOT}/src/api/checkin.js`, 'utf8')
  check(api.includes('/checkins/${id}/pause') && api.includes('/checkins/${id}/resume'),
    '前端有暂停 / 恢复接口')

  const att = readFileSync(`${ROOT}/src/views/Attendance.vue`, 'utf8')
  // 按钮改成数据驱动了：桌面端平铺、窄屏进下拉，都从 rowOps 这份列表里取
  check(att.includes('handleTogglePauseCheckin') &&
    att.includes("label: '暂停'") && att.includes("label: '恢复'"),
  '考勤列表提供暂停 / 恢复')
  check(att.includes("paused: '已暂停'") && att.includes("ended: '已结束'"),
    '列表状态能显示已暂停 / 已结束')

  const pub = readFileSync(`${ROOT}/src/views/share/ShareCheckin.vue`, 'utf8')
  check(pub.includes("info.status === 'paused'") &&
    pub.includes('签到已暂停，等发布人恢复后才能签到'),
  '签到页暂停时不给签到表单，只说明等恢复')

  const detail = readFileSync(`${ROOT}/src/components/CheckinDetailDialog.vue`, 'utf8')
  check(detail.includes("detail.status === 'paused' ? '已暂停'"),
    '明细弹窗也认得已暂停')
}

console.log('\n▶ 签到：发布结果页带大二维码，列表「链接」重新打开它')
{
  const createSrc = readFileSync(`${ROOT}/src/components/CheckinCreateDialog.vue`, 'utf8')
  check(createSrc.includes('>复制</el-button>'), '结果页的按钮叫「复制」')
  check(!createSrc.includes('>链接</el-button>'), '结果页不再把按钮叫「链接」')
  check(/class="cc-qr"/.test(createSrc) && /width:\s*340px/.test(createSrc),
    '结果页展示一个大号二维码，适合投屏')
  check(createSrc.includes('makeQrDataUrl') && createSrc.includes('SITE.logoUrl'),
    '结果页二维码复用公共工具，校徽地址走站点配置')
  const qrUtil = readFileSync(`${ROOT}/src/utils/qr.js`, 'utf8')
  check(/await import\('qrcode'\)/.test(qrUtil), '二维码按需加载 qrcode，不进首屏')
  check(qrUtil.includes("errorCorrectionLevel: 'H'") &&
    qrUtil.includes('drawImage(logo') && qrUtil.includes('roundedRect'),
  '二维码中间嵌校徽（高纠错 + 白色圆角底）')
  check(createSrc.includes('function openShare(row)') &&
    createSrc.includes('defineExpose({ open, openShare })'),
  '弹窗对外提供 openShare，用来重新打开已有签到的分享页')
  check(createSrc.includes('end_at: row.end_at || row.time'),
    '列表行的 time 映射成 end_at，重新打开时截止时间不会变横杠')
  check(createSrc.includes('makeQrDataUrl(link') &&
    createSrc.includes('makeQr(created.value.link)'),
  '发布成功和重新打开都会生成二维码')

  const attendanceSrc = readFileSync(`${ROOT}/src/views/Attendance.vue`, 'utf8')
  check(attendanceSrc.includes('createRef.value?.openShare(row)'),
    '考勤列表的「链接」按钮重新打开分享弹窗')
  check(!attendanceSrc.includes('copyText(row.link)'),
    '列表里不再一点就只复制链接')

  // 真渲染一次结果页：二维码和「复制」都在
  const { html } = await renderPatched(
    '/src/components/CheckinCreateDialog.vue',
    "const qrDataUrl = ref('')",
    `const qrDataUrl = ref('data:image/png;base64,AAAA')
  visible.value = true
  justCreated.value = true
  created.value = {
    title: '周六晚点名', remark: '宿舍区集合', require_photo: true,
    location: { lat: 39.9, lng: 116.4, radius_m: 500, name: '一公寓门口' },
    target_count: 5, link: 'https://example.com/share',
    start_at: null, end_at: '2026-10-19T19:30:00'
  }`,
    { ElDialog: ElDialogStub }
  )
  const text = stripComments(html)
  check(text.includes('签到：周六晚点名') && text.includes('复制'),
    '结果页第一行是「签到：标题」，旁边有复制')
  check(text.includes('宿舍区集合'), '有备注时显示在标题下面')
  check(text.includes('在「一公寓门口」500 米范围内') && text.includes('上传一张照片'),
    '备注下面列出签到要求')
  check(/class="cc-qr"/.test(html), '结果页真渲染出二维码')
  check(!text.includes('投屏后让同学用微信扫一扫') &&
    !text.includes('把下面的链接或二维码发到群里') &&
    !text.includes('结算后会生成一条普通考勤记录'),
  '不再显示扫码提示、转发说明与结算说明')
}

console.log('\n▶ 水印：成绩页、成绩弹窗、办件空间都盖上')
{
  const grade = readFileSync(`${ROOT}/src/views/Grade.vue`, 'utf8')
  check(/<div class="grade">[\s\S]{0,200}?<Watermark :text="watermarkText"/.test(grade),
    '成绩管理页整页盖水印')
  check(grade.includes('const watermarkText = useWatermark()'), '成绩管理页用共用的水印字样')
  check(/\.grade,\s*\n\.wm-host\s*\{\s*position:\s*relative/.test(grade),
    '成绩管理页有定位基准')
  check(/el-dialog[^>]*v-model="editVisible"[\s\S]{0,300}<Watermark/.test(grade),
    '「修改测试信息」弹窗也有水印')

  for (const file of ['GradeDetailDialog.vue', 'GradeStatsDialog.vue', 'GradeImportDialog.vue']) {
    const src = readFileSync(`${ROOT}/src/components/${file}`, 'utf8')
    check(src.includes('<Watermark :text="watermarkText"'), `${file} 盖了水印`)
    check(src.includes('const watermarkText = useWatermark()'), `${file} 用水印 composable`)
  }
  const detail = readFileSync(`${ROOT}/src/components/GradeDetailDialog.vue`, 'utf8')
  check(/settingVisible[\s\S]{0,400}<Watermark/.test(detail), '科目设置小弹窗也有水印')

  const my = readFileSync(`${ROOT}/src/views/MyInfo.vue`, 'utf8')
  check(/label="我的成绩"[\s\S]{0,400}<Watermark :text="watermarkText"/.test(my),
    '「我的成绩」页盖水印')
  check(/label="办件空间"[\s\S]{0,400}<Watermark :text="watermarkText"/.test(my),
    '「办件空间」页盖水印')
  check(/\.wm-host\s*\{\s*position:\s*relative/.test(my), '两处水印都有定位基准')

  // 深色下的反转必须认 html.dark（手动三档主题），不能只认系统偏好：
  // 在浅色系统里手动切深色时，媒体查询不生效，黑水印直接看不见
  const wm = readFileSync(`${ROOT}/src/components/Watermark.vue`, 'utf8')
  check(/:global\(html\.dark \.watermark:not\(\.keep-dark\)\)[\s\S]{0,80}filter:\s*invert\(1\)/.test(wm),
    '深色水印跟随页面的 .dark 类反转')
  check(!/@media\s*\(prefers-color-scheme/.test(wm), '不再用系统偏好判断水印深浅')
}

console.log('\n▶ 强制改密：签到深链也不能绕过，改完留在原页')
{
  const app = readFileSync(`${ROOT}/src/App.vue`, 'utf8')
  check(/<template v-else>[\s\S]*<ForcePasswordDialog \/>[\s\S]*<\/template>/.test(app),
    '强制改密浮层挂在布局外层，签到这种 bare 页也会弹')
  check(app.includes("if (!userStore.resolved && !['Login', 'HelpCenter'].includes(route.name)) userStore.fetchMe()"),
    '业务公开页恢复登录态；登录与独立帮助页不请求账号')

  const dlg = readFileSync(`${ROOT}/src/components/ForcePasswordDialog.vue`, 'utf8')
  check(dlg.includes(':show-close="false"') && dlg.includes(':close-on-click-modal="false"'),
    '改密弹窗不能关掉绕过')
  check(dlg.includes('setInitialPassword') && dlg.includes('markPasswordChanged'),
    '设置成功后清掉 must_change_password 标记')
  check(!dlg.includes('useRouter'), '改完不跳页 —— 从签到链接来的就留在签到页')
  const layout = readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8')
  check(!layout.includes('force-password') && !layout.includes('pwdVisible'),
    '布局里不再重复挂一份改密弹窗')
}

console.log('\n▶ 公开页缓存与分享卡片')
{
  const entry = readFileSync(`${ROOT}docker-entrypoint.sh`, 'utf8')
  check(entry.includes('logo-${LOGO_HASH}.png') && entry.includes('SITE_LOGO_URL'),
    '启动时按内容哈希生成校徽副本，供长期缓存')
  const tpl = readFileSync(`${ROOT}site-config.js.template`, 'utf8')
  check(tpl.includes("logoUrl: '${SITE_LOGO_URL}'"), 'site-config 里下发校徽缓存地址')
  const site = readFileSync(`${ROOT}src/utils/site.js`, 'utf8')
  check(site.includes('logoUrl: raw.logoUrl'), '前端从 SITE 读校徽地址')
  check(readFileSync(`${ROOT}src/views/Login.vue`, 'utf8').includes(':src="SITE.logoUrl"'),
    'Login.vue 的校徽走缓存地址')
  const shareLayoutSrc = readFileSync(`${ROOT}src/components/share/ShareLayout.vue`, 'utf8')
  check(shareLayoutSrc.includes(':src="SITE.logoUrl"'),
    '所有外链分享页的校徽走缓存地址')
  check(shareLayoutSrc.includes('class="app-emblem"'),
    '分享页底部也有和站内一致的校徽纹样')
  const robots = readFileSync(`${ROOT}public/robots.txt`, 'utf8')
  check(robots.includes('Allow: /share/') &&
    robots.includes('Allow: /api/checkins/share/') &&
    robots.includes('Allow: /api/polls/share/'),
  'robots 对外链分享页放开抓取（旧地址过渡期也保留）')

  const checkin = readFileSync(`${ROOT}src/views/share/ShareCheckin.vue`, 'utf8')
  const shareLayout = readFileSync(`${ROOT}src/components/share/ShareLayout.vue`, 'utf8')
  const shareMeta = readFileSync(`${ROOT}src/utils/share-meta.js`, 'utf8')
  check(checkin.includes('function cardOf') && checkin.includes("`签到：${title}`") &&
    checkin.includes('applyShareMeta'), '签到页把带「签到：」前缀的标题写进 meta')
  check(shareLayout.includes('{{ SITE.name }}｜{{ kindLabel }}') &&
    checkin.includes('kind-label="签到"'), '签到页顶部显示「站名｜签到」')
  check(shareLayout.includes('<SiteFooter'), '签到页复用全站底栏')
  const footer = readFileSync(`${ROOT}/src/components/SiteFooter.vue`, 'utf8')
  check(footer.includes('COPYRIGHT_HTML'), '底栏组件渲染版权信息')
  check(readFileSync(`${ROOT}/src/components/AppLayout.vue`, 'utf8').includes('<SiteFooter />'),
    '主布局也用同一个底栏组件')
  check(shareMeta.includes("index,follow"), '签到页把 robots 改成允许抓取')
  check(checkin.includes('attachSharePath') && checkin.includes("sharePath('checkin'"),
    '从旧入口进来时把地址补成真实分享路径，转发仍能被爬虫读到 meta')
  check(checkin.includes("detachSharePath('/share/checkin/')") &&
    checkin.includes('resetShareMeta'), '离开签到页时还原地址和 meta')
  check(shareMeta.includes('document.title = title') &&
    checkin.includes("`签到：${title}`"), '签到页标题带「签到：」前缀')
}

console.log('\n▶ 签到定位：高精度失败后自动降级，权限拒绝不降级')
{
  const geo = await server.ssrLoadModule('/src/utils/geolocation.js')
  const original = Object.getOwnPropertyDescriptor(globalThis, 'navigator')
  try {
    const calls = []
    let stage = null
    Object.defineProperty(globalThis, 'navigator', {
      configurable: true,
      value: {
        geolocation: {
          getCurrentPosition(ok, fail, options) {
            calls.push(options)
            if (calls.length === 1) fail({ code: 3 })
            else ok({ coords: { latitude: 39.9, longitude: 116.4, accuracy: 120 } })
          }
        }
      }
    })

    const pos = await geo.getCurrentLocationStaged((s) => { stage = s })
    check(calls.length === 2, '高精度超时后自动再试一次')
    check(calls[0].enableHighAccuracy === true && calls[0].timeout === 8000 &&
      calls[0].maximumAge === 30000, '第一步高精度 8 秒、可用 30 秒内的位置')
    check(calls[1].enableHighAccuracy === false && calls[1].timeout === 12000 &&
      calls[1].maximumAge === 120000, '第二步低精度 12 秒，可复用两分钟内的位置')
    check(stage === geo.GEO_STAGE_LOW, '低精度阶段会通知页面')
    check(pos.accuracy === 120 && typeof pos.lat === 'number' && typeof pos.lng === 'number',
      '返回坐标和精度')

    const denied = []
    Object.defineProperty(globalThis, 'navigator', {
      configurable: true,
      value: {
        geolocation: {
          getCurrentPosition(ok, fail, options) {
            denied.push(options)
            fail({ code: 1 })
          }
        }
      }
    })
    let err = null
    try {
      await geo.getCurrentLocationStaged(() => {})
    } catch (e) {
      err = e
    }
    check(denied.length === 1, '权限被拒不再试第二次')
    check(err?.code === 1 && /权限/.test(err.message), '权限原因会带出来')
  } finally {
    if (original) Object.defineProperty(globalThis, 'navigator', original)
    else delete globalThis.navigator
  }
}

console.log('\n▶ 手写签名：裁边只框住墨迹，空画布不产图')
{
  const { findInkBounds } = await server.ssrLoadModule('/src/utils/signatureImage.js')
  const width = 8
  const height = 5
  const blank = new Uint8ClampedArray(width * height * 4)
  check(findInkBounds(blank, width, height) === null, '全透明的画布判成「没签」')

  // 在 (2,1) 到 (4,3) 之间画一块不透明墨迹
  const rgba = new Uint8ClampedArray(blank)
  for (let y = 1; y <= 3; y += 1) {
    for (let x = 2; x <= 4; x += 1) rgba[(y * width + x) * 4 + 3] = 255
  }
  const bounds = findInkBounds(rgba, width, height)
  check(bounds?.x === 2 && bounds?.y === 1 && bounds?.width === 3 && bounds?.height === 3,
    '包围盒正好框住落笔区域')

  // alpha 极低的抗锯齿噪点不算落笔，否则裁出来会大一圈、白白多占体积
  const faint = new Uint8ClampedArray(blank)
  faint[(0 * width + 0) * 4 + 3] = 8
  check(findInkBounds(faint, width, height) === null, '阈值以下的透明噪点不算落笔')

  const pkg = JSON.parse(readFileSync(`${ROOT}/package.json`, 'utf8'))
  check(!!pkg.dependencies.signature_pad, 'signature_pad 写进了正式依赖')

  const pad = readFileSync(`${ROOT}/src/components/SignaturePad.vue`, 'utf8')
  check(/penColor: '#000'/.test(pad), '墨迹固定是黑色')
  check(pad.includes('exportSignaturePng(canvasRef.value)'), '预览 / 确认前先走裁边导出')
  check(pad.includes('defineExpose({ init, reset })'), '对批量弹窗暴露 init / reset')
  check(pad.includes('签名人') && pad.includes('{{ signerName'), '签名板上写着当前签名人')
  check(!pad.includes('backgroundColor'), '没设背景色 —— 默认透明，PDF 里不会出现白底')

  const batch = readFileSync(`${ROOT}/src/components/BatchSignDialog.vue`, 'utf8')
  check(batch.includes("mode.value = selectedIds.value.length ? 'selected' : 'missing'"),
    '勾了人默认走覆盖，没勾人默认补缺')
  check(batch.includes('roster.value.filter((s) => !s.has_sign_photo)'),
    '「补充缺失」按 has_sign_photo 筛人')
  check(batch.includes('uploadSignImage(item.id, new File([blob]'),
    '每位同学签完立刻上传，复用签字图接口')
  check(batch.includes('skipCurrent') && batch.includes('跳过此人'), '可以跳过当前这位')
  check(/item\.status = 'done'[\s\S]{0,200}advance\(\)/.test(batch),
    '上传成功才换下一位，失败留在原地可重试')
}

console.log('\n▶ 外链分享框架：统一状态、公告页、启动引导')
{
  // 统一状态组件：失效 / 无权限 / 网络错误用同一套文案
  for (const [type, expected] of [
    ['invalid', '链接已失效'],
    ['forbidden', '没有权限'],
    ['network', '打不开这个页面']
  ]) {
    const { html } = await render('/src/components/share/ShareState.vue', {}, { type })
    check(stripComments(html).includes(expected), `ShareState(${type}) 使用统一文案`)
  }

  // 未知 kind 走统一失效页，不会去加载任意组件
  const { html: unknown } = await render('/src/views/share/SharePage.vue')
  check(stripComments(unknown).includes('链接已失效'), '未知外链类型显示统一失效页')

  // 公告分享页：标题前缀 + 正文 + 「更多通知」
  const NOTICE = {
    id: 7, title: '国庆放假安排', publisher: '甲', publish_date: '2026-10-08',
    content: '## 放假安排\n\n10 月 1 日至 7 日放假。', attachments: [],
    updated_at: null
  }
  const { html: noticeHtml } = await renderPatchedMany('/src/views/share/ShareNotice.vue', [
    ['const loading = ref(true)', 'const loading = ref(false)'],
    ['const notice = ref(null)', `const notice = ref(${JSON.stringify(NOTICE)})`],
    // SSR 里 DOMPurify 没有 window；正文渲染不是这一条要验的，直接输出原文
    ['v-html="renderMarkdown(notice.content)"', 'v-html="notice.content"']
  ])
  const noticeText = stripComments(noticeHtml)
  check(noticeText.includes('公告：国庆放假安排'), '公告外链页标题是「公告：{标题}」')
  check(noticeText.includes('放假安排'), '公告正文渲染在页面上')
  check(noticeText.includes('更多通知'), '公告页底部有「更多通知」按钮')
  const noticeSrc = readFileSync(`${ROOT}src/views/share/ShareNotice.vue`, 'utf8')
  check(noticeSrc.includes('markNoticeRead') && noticeSrc.includes('userStore.isLogin'),
    '登录状态下打开公告外链会记已读')

  // 路由：通用 kind + 固定 hash base（不固定的话，从 /share/... 进入后
  // base 会变成该路径，后续导航都会被锁死并命中错误的 SSI meta）
  const routerSrc = readFileSync(`${ROOT}src/router/index.js`, 'utf8')
  check(routerSrc.includes("path: '/share/:kind/:token'") &&
    routerSrc.includes("createWebHashHistory('/')"),
  '分享路由是通用 kind；hash base 固定为 /')
  check(routerSrc.includes("import('@/views/share/ShareCheckin.vue')"),
    '站内签到入口也用同一张分享页，设计统一')

  // 启动引导：真实路径 → hash 路由，只改地址不产生第二次跳转
  const boot = readFileSync(`${ROOT}public/share-boot.js`, 'utf8')
  check(boot.includes('share\\/') && boot.includes('[a-zA-Z0-9_-]+') &&
    boot.includes('replaceState') && !boot.includes('location.reload'),
  'share-boot 匹配任意 kind，只用 replaceState 补 hash，不刷新、不二次跳转')

  // 公告列表每条都有分享入口
  const notices = readFileSync(`${ROOT}/src/views/Notices.vue`, 'utf8')
  check(notices.includes('openShare(item)') && notices.includes("shareUrl('notice', item.id)"),
    '每条公告都有「分享」按钮，链接是稳定的真实路径')
  check(notices.includes('<ShareLinkDialog') && notices.includes(':link="shareLink"'),
    '分享弹窗展示标题、可复制链接和二维码')
}

console.log('\n▶ 资料分享外链：任何人可下载，管理员可吊销')
{
  const INFO = {
    valid: true,
    reason: '',
    resource_name: '打印用-示例班名单',
    category: '班级名单',
    file_ext: '.pdf',
    size: 2048,
    download_name: '打印用-示例班名单.pdf',
    expires_at: '2026-11-03T12:00:00',
    created_at: '2026-10-27T12:00:00',
    download_url: '/api/resources/share/abc123/file'
  }

  const { html } = await renderPatchedMany('/src/views/share/ShareResource.vue', [
    ['const loading = ref(true)', 'const loading = ref(false)'],
    ['const info = ref(null)', `const info = ref(${JSON.stringify(INFO)})`]
  ])
  const text = stripComments(html)
  check(text.includes('打印用-示例班名单'), '资料外链页显示材料名')
  check(text.includes('班级名单') && text.includes('2.0 KB'), '显示分类和大小')
  check(text.includes('有效期至'), '显示这条链接的有效期')
  check(text.includes('无需登录'), '说明拿到链接就能下载，不用登录')

  // 过期 / 被吊销各说各的原因：游客看到「已过期」才知道该找谁再要一条
  for (const [reason, expected] of [
    ['expired', '链接已过期'],
    ['revoked', '链接已被收回']
  ]) {
    const { html: bad } = await renderPatchedMany('/src/views/share/ShareResource.vue', [
      ['const loading = ref(true)', 'const loading = ref(false)'],
      ['const info = ref(null)',
        `const info = ref(${JSON.stringify({ ...INFO, valid: false, reason })})`]
    ])
    check(stripComments(bad).includes(expected), `失效页说明了原因：${reason}`)
  }

  // 前后端两张注册表 + 路由，三处都得认识 resource，否则落地页是空白/失效
  const sharePageSrc = readFileSync(`${ROOT}src/views/share/SharePage.vue`, 'utf8')
  check(sharePageSrc.includes('resource: defineAsyncComponent'),
    'SharePage 认识 resource 这一种外链')
  const routerSrc = readFileSync(`${ROOT}src/router/index.js`, 'utf8')
  check(routerSrc.includes("path: '/share/:kind/:token'"),
    '沿用通用分享路由，不需要为资料再加一条')

  const metaPy = readFileSync(`${ROOT}../backend/app/api/share_meta.py`, 'utf8')
  check(metaPy.includes('def _resource_meta') && metaPy.includes('"resource": _resource_meta'),
    '后端 SSI 卡片注册了 resource（爬虫能读到标题和有效期）')
  check(metaPy.includes('SHARE_STATUS_VALID') && metaPy.includes('valid=False'),
    '过期/吊销的外链给失效卡片，不继续被收录')

  const resourcesPy = readFileSync(`${ROOT}../backend/app/api/resources.py`, 'utf8')
  check(resourcesPy.includes('"/share/{token}/info"') && resourcesPy.includes('"/share/{token}/file"'),
    '外链信息与下载接口都对游客开放')
  const shareApi = readFileSync(`${ROOT}../backend/app/api/resources.py`, 'utf8')
  const infoFn = shareApi.slice(shareApi.indexOf('def resource_share_info'))
  check(!infoFn.slice(0, 400).includes('get_current_user'),
    '外链信息接口不带登录依赖（进分享页不该被跳登录）')

  // 创建入口在资料卡片上，有效期四档由分享人选
  const downloadsSrc = readFileSync(`${ROOT}src/views/Downloads.vue`, 'utf8')
  check(downloadsSrc.includes('openShare(item)') && downloadsSrc.includes('<ResourceShareDialog'),
    '资料卡片有「分享」入口，弹窗按当前资料建外链')
  check(downloadsSrc.includes('我的分享') && downloadsSrc.includes('<MyResourceSharesDialog'),
    '资料下载页有「我的分享」入口')

  const dialogSrc = readFileSync(`${ROOT}src/components/ResourceShareDialog.vue`, 'utf8')
  for (const label of ['1 天', '7 天', '30 天', '永久']) {
    check(dialogSrc.includes(`label: '${label}'`), `有效期可选「${label}」`)
  }
  check(dialogSrc.includes('createResourceShare') && dialogSrc.includes('makeQrDataUrl'),
    '创建成功后给链接 + 二维码')
  check(dialogSrc.includes('expires_at'), '结果里写清到期时间')
  check(dialogSrc.includes('listMyResourceShares') && dialogSrc.includes('revokeMyResourceShare') &&
    dialogSrc.includes('已创建的外链') && dialogSrc.includes('新建一条链接'),
  '分享弹窗先展示已有外链，可复用、吊销，也可主动新建')

  const existingShare = {
    id: 11, resource_id: 7, resource_name: '分享用材料', token: 'abc123',
    path: '/share/resource/abc123', url: 'https://oa.example.com/share/resource/abc123',
    status: 'valid', status_label: '有效', expires_at: null, revoked_at: null,
    download_count: 3, last_download_at: null, created_at: '2026-10-27T12:00:00'
  }
  const dialogExisting = await renderPatchedMany('/src/components/ResourceShareDialog.vue', [
    ['const myShares = ref([])', `const myShares = ref([${JSON.stringify(existingShare)}])`],
    ['const qrLinkId = ref(null)', 'const qrLinkId = ref(11)'],
    ["const qrDataUrl = ref('')", "const qrDataUrl = ref('data:image/png;base64,QR')"]
  ], { ElDialog: ElDialogStub }, {
    modelValue: true, resource: { id: 7, name: '分享用材料' }
  })
  const existingText = stripComments(dialogExisting.html)
  check(existingText.includes('已创建的外链') && dialogSrc.includes(':model-value="link.url"') &&
    existingText.includes('永久有效') && existingText.includes('下载 3 次'),
  '打开分享弹窗就能看到并复用已有外链')
  check(existingText.includes('新建一条链接') && existingText.includes('吊销') &&
    existingText.includes('data:image/png;base64,QR'),
  '已有外链支持二维码/吊销，并保留主动新建入口')

  const mySharesSrc = readFileSync(`${ROOT}src/components/MyResourceSharesDialog.vue`, 'utf8')
  check(mySharesSrc.includes('listMyResourceShares') && mySharesSrc.includes('revokeMyResourceShare') &&
    mySharesSrc.includes('copyText(share.url)') && mySharesSrc.includes('openShareInNewTab'),
  '我的分享可集中查看、复制、打开和吊销')
  const expiredShare = {
    ...existingShare, id: 12, resource_name: '过期材料', token: 'old123',
    status: 'expired', status_label: '已过期', expires_at: '2000-01-01T00:00:00',
    created_at: '2025-01-01T00:00:00'
  }
  const mySharesRender = await renderPatchedMany('/src/components/MyResourceSharesDialog.vue', [
    ['const shares = ref([])', `const shares = ref([${JSON.stringify(expiredShare)}, ${JSON.stringify(existingShare)}])`]
  ], { ElDialog: ElDialogStub }, { modelValue: true })
  const myText = stripComments(mySharesRender.html)
  check(myText.includes('分享用材料') && myText.includes('过期材料') &&
    myText.includes('有效') && myText.includes('已过期'),
  '我的分享同时显示有效和已失效的历史外链')
  check(myText.indexOf('分享用材料') < myText.indexOf('过期材料'),
    '我的分享把有效外链排在过期记录前面')

  const resourcesApiSrc = readFileSync(`${ROOT}src/api/resources.js`, 'utf8')
  check(resourcesApiSrc.includes('/resources/shares/mine') &&
    resourcesApiSrc.includes('/resources/shares/${linkId}/revoke'),
  '前端接入我的外链列表和本人撤回接口')

  // 管理员那条线：看得到创建人/时间/有效期/次数/最近下载，能吊销
  const adminSrc = readFileSync(`${ROOT}src/views/Admin.vue`, 'utf8')
  check(adminSrc.includes('listResourceShares') && adminSrc.includes('handleRevokeResourceShare'),
    '管理员能看外链列表并吊销')
  check(adminSrc.includes('row.created_by_name') && adminSrc.includes('row.last_download_at') &&
    adminSrc.includes('prop="download_count"') && adminSrc.includes('row.expires_at'),
    '管理列表展示创建人、有效期、下载次数、最近下载时间')
  check(adminSrc.includes(":disabled=\"row.status !== 'valid'\""),
    '已失效的链接不再给吊销按钮')
}

console.log('\n▶ 个人空间下发：系统管理 tab、留样与通知配置')
{
  const adminSrc = readFileSync(`${ROOT}src/views/Admin.vue`, 'utf8')
  const pushAt = adminSrc.indexOf('个人空间下发')
  const pushBlock = pushAt >= 0 ? adminSrc.slice(pushAt - 120, adminSrc.indexOf('<!-- ============ 生日关怀'))
    : ''
  check(adminSrc.includes('v-if="archiveEnabled" label="个人空间下发" name="personalPush"') &&
    adminSrc.includes("const archiveEnabled = computed(() => userStore.info?.archive_enabled !== false)"),
  '系统管理新增个人空间下发 tab，且跟随云盘总开关显示/隐藏')
  check(pushBlock.includes('pushFileInputRef') && pushBlock.includes('type="file"') &&
    !/type="file"[^>]*\bmultiple\b/.test(pushBlock),
  '下发文件只允许选择单个文件')
  check(pushBlock.includes('pushTargets') && pushBlock.includes('multiple') &&
    pushBlock.includes('全选可用账号'),
  '可选择多个下发对象')
  check(pushBlock.includes("selectPushTargetsByFilter('committee')") &&
    pushBlock.includes("selectPushTargetsByFilter('league')") &&
    adminSrc.includes('u.is_league_member') &&
    adminSrc.includes('rankOf(u.role)') &&
    pushBlock.includes('班委') && pushBlock.includes('团员'),
  '下发对象支持按班委、团员筛选添加')
  check(!adminSrc.includes('勾选后给成功收到文件的账号发站内信') &&
    !adminSrc.includes('其他推送渠道'),
  '通知选项不再显示冗长的渠道说明文案')
  check(adminSrc.includes("const pushTargetDir = ref('下发文件')") &&
    pushBlock.includes('/个人空间/') && pushBlock.includes('A/B 多层目录'),
  '目标目录默认 /个人空间/下发文件，并说明支持多层目录')
  check(pushBlock.includes('pushNotify') && pushBlock.includes('下发后发送通知'),
  '通知是否发送允许管理员勾选')
  check(adminSrc.includes('50 * 1024 * 1024') && pushBlock.includes('50MB'),
  '前后端都按 50MB 附件上限校验')
  check(pushBlock.includes('pushResult.failure_count') &&
    pushBlock.includes('pushResult.results.filter((r) => !r.success)') &&
    pushBlock.includes('item.error'),
  '下发失败时逐个列出账号与原因')
  check(pushBlock.includes('下发留样') && pushBlock.includes('downloadPushSample') &&
    pushBlock.includes('下载留样') && adminSrc.includes('notified'),
  '下发记录提供留样列表与下载入口')
  const adminApiSrc = readFileSync(`${ROOT}src/api/admin.js`, 'utf8')
  check(adminApiSrc.includes("url: '/space/pushes'") && adminApiSrc.includes('pushPersonalFile') &&
    adminApiSrc.includes('listPersonalPushes'),
  '前端接入下发与留样接口')

  const USERSTORE = 'const userStore = useUserStore()'
  const visible = await renderPatched('/src/views/Admin.vue', USERSTORE,
    `${USERSTORE}\n  userStore.info = { role: 'admin', archive_enabled: true }`)
  check(stripComments(visible.html).includes('个人空间下发'),
    '云盘开启时管理员能看到个人空间下发 tab')
  const hidden = await renderPatched('/src/views/Admin.vue', USERSTORE,
    `${USERSTORE}\n  userStore.info = { role: 'admin', archive_enabled: false }`)
  check(!stripComments(hidden.html).includes('个人空间下发'),
    '云盘关闭时个人空间下发 tab 隐藏')

  const active = await renderPatchedMany('/src/views/Admin.vue', [
    [USERSTORE, `${USERSTORE}\n  userStore.info = { role: 'admin', archive_enabled: true }`],
    ["const activeTab = ref('users')", "const activeTab = ref('personalPush')"],
  ])
  const activeText = stripComments(active.html)
  check(activeText.includes('下发后发送通知') && activeText.includes('下发留样') &&
    activeText.includes('目标目录') && activeText.includes('全选可用账号'),
  '切到个人空间下发 tab 能看到完整表单与留样区')
}

console.log('\n▶ 人机验证：字符图 / 拼图 / Turnstile 三选一')
{
  // SSR 下 onMounted 不跑：拼图组件看到的是「还没拿到图」的占位
  const { html } = await render('/src/components/SliderCaptcha.vue')
  check(stripComments(html).includes('正在生成拼图'), '拼图组件未加载时显示占位，不闪空白')
  check(!stripComments(html).includes('算术'), '不再是算术题')

  const loginSrc = readFileSync(`${ROOT}src/views/Login.vue`, 'utf8')
  check(loginSrc.includes('captchaMode') && loginSrc.includes("ref('captcha')"),
    '默认字符图，具体用哪种由后端下发')
  check(loginSrc.includes('<SliderCaptcha') && loginSrc.includes('<TurnstileWidget'),
    '三种方式各有一个分支（字符图 / 拼图 / Turnstile）')
  check(loginSrc.includes('class="captcha-row"') && loginSrc.includes('class="captcha-right"'),
    '验证码图在左、输入框在右')
  check(loginSrc.includes('@click="audioMode ? playAudio() : refreshCaptcha()"') &&
    !loginSrc.includes('>换一张</el-button>') && !loginSrc.includes('看不清图片'),
  '点击图片换图，不再单独放「换一张」按钮和长说明')
  check(loginSrc.includes('先随便看看 →') && !loginSrc.includes('先随便看看首页'),
    '首页入口文案改成「先随便看看」')

  check(loginSrc.includes('听语音') && loginSrc.includes('改用图像'),
    '字符图分支提供语音（无障碍）')
  check(loginSrc.includes('@failed="onTurnstileFailed"') &&
    !loginSrc.includes('fallbackToMath'),
  'Turnstile 失败只提示重试，不切换到别的方式')
  check(loginSrc.includes('getCaptchaImage') && loginSrc.includes('getCaptchaAudio') &&
    loginSrc.includes("String(form.captcha ?? '')"),
  '三种答案走同一个字段，交给后端按模式校验')
  check(loginSrc.includes('人机验证配置不完整'), 'Turnstile Key 不齐时直接说明原因')

  const comp = readFileSync(`${ROOT}src/components/SliderCaptcha.vue`, 'utf8')
  check(comp.includes("emit('update:modelValue'") && comp.includes('scale.value'),
    '拼图把显示位移换算成原图坐标再上报')
  check(comp.includes('setPointerCapture'), '拖动时锁住指针，移出轨道也不断')

  const apiSrc = readFileSync(`${ROOT}src/api/auth.js`, 'utf8')
  check(apiSrc.includes('/auth/captcha/audio'), '语音接口独立（只有字符图有此能力）')
  check(apiSrc.includes('getCaptchaSlide') && apiSrc.includes('getCaptchaImage'),
    '字符图与拼图各自取图')

  const turnstileVue = readFileSync(`${ROOT}src/components/TurnstileWidget.vue`, 'utf8')
  check(!turnstileVue.includes('unavailable'), 'Turnstile 控件不再有「降级」事件')

  const capPy = readFileSync(`${ROOT}../backend/app/utils/captcha.py`, 'utf8')
  check(capPy.includes('from captcha.image import ImageCaptcha') &&
    capPy.includes('from captcha.audio import AudioCaptcha'),
  '字符图与语音用 captcha 库（成熟实现）')
  check(capPy.includes('def generate_slide') && capPy.includes('def verify_chars') &&
    capPy.includes('def verify_slide'),
  '字符图与拼图各走各的生成/校验')
  const payloadBlock = capPy.slice(
    capPy.indexOf('payload = {'), capPy.indexOf('return payload, x')
  )
  check(!payloadBlock.includes('"x"'), '拼图响应里不含答案坐标')

  const authPy = readFileSync(`${ROOT}../backend/app/api/auth.py`, 'utf8')
  check(authPy.includes('captcha_mode()') && authPy.includes('/captcha/audio'),
    '后端按当前模式出题，并提供语音接口')
  check(authPy.includes('turnstile_ready') && authPy.includes('配置不完整'),
    'Turnstile 模式 Key 不齐时拒绝登录，不回退')
  check(authPy.includes('verify_chars') && authPy.includes('verify_slide'),
    '登录时按模式分别校验')

  const runtimePy = readFileSync(`${ROOT}../backend/app/services/runtime_config.py`, 'utf8')
  check(runtimePy.includes('"captcha_mode"'), '运维页能选验证方式')
  check(runtimePy.includes('"email_open_auto_read"'),
    '邮件加载自动已读可在后台开关')
  check(runtimePy.includes('不会回退到字符图或拼图'),
    '保存时就拦住「选了 Turnstile 但 Key 不齐」')

  const reqs = readFileSync(`${ROOT}../backend/requirements.txt`, 'utf8')
  check(/captcha==/.test(reqs) && /Pillow==/.test(reqs),
    'captcha 与 Pillow 都写进依赖并锁定版本')
}

console.log('\n▶ 数据体检：签字图、文件丢失与孤儿文件清理')
{
  const adminSrc = readFileSync(`${ROOT}src/views/AdminOps.vue`, 'utf8')
  check(adminSrc.includes('cleanupOrphanFiles') && adminSrc.includes('一键清理'),
    '孤儿文件卡片有「一键清理」')
  check(adminSrc.includes('group.can_cleanup') && adminSrc.includes("row.student_no || '—'"),
    '只有可清理的卡片给按钮；文件类行没有学号也照常显示')
  check(adminSrc.includes('row.subject') && adminSrc.includes('row.id'),
    '文件类行显示对象说明，且不给「查看」入口（没有学生 ID）')
  check(adminSrc.includes('数据库里的记录不会被修改'),
    '清理前说清楚只删文件、不动数据库')

  const adminApi = readFileSync(`${ROOT}src/api/admin.js`, 'utf8')
  check(adminApi.includes("'/admin/data-health/orphans/cleanup'"),
    '清理接口路径与后端一致')

  const fileHealth = readFileSync(`${ROOT}../backend/app/services/file_health_service.py`, 'utf8')
  check(fileHealth.includes('def check_files') && fileHealth.includes('def cleanup_orphans'),
    '文件体检提供报告与清理两个入口')
  check(fileHealth.includes('ORPHAN_MIN_AGE_SECONDS'),
    '刚写盘的文件不算孤儿（避免删掉正在上传的文件）')
  check(fileHealth.includes('sign_photo') && fileHealth.includes('_SIGN_PHOTO'),
    '签字图单独成组')
  check(fileHealth.includes('refs[domain.key]'),
    '清理前按数据库重新算引用，不信任前端传来的列表')
  for (const domain of ['resources', 'announcements', 'leaves', 'ev_passes',
                        'cert_attachments', 'cert_results', 'checkins', 'notices',
                        'collection_files', 'feedbacks', 'remark_attachments', 'exports']) {
    check(fileHealth.includes(`Domain("${domain}"`), `扫描目录：${domain}`)
  }
  check(fileHealth.includes('recursive=True') &&
    fileHealth.includes('f"{collection_id}/{_base_name(name)}"') && fileHealth.includes('collection_id=collection_id'),
  '收集附件按收集 ID 分子目录，相对路径参与比对')
  check(fileHealth.includes('_prune_empty_dirs'),
    '清理收集附件后连带收掉空子目录')

  const dataHealth = readFileSync(`${ROOT}../backend/app/services/data_health_service.py`, 'utf8')
  check(dataHealth.includes('check_files(db)'), '文件检查并进同一份体检报告')

  const adminPy = readFileSync(`${ROOT}../backend/app/api/admin.py`, 'utf8')
  check(adminPy.includes('/data-health/orphans/cleanup') &&
    adminPy.includes('"清理孤儿文件"'), '清理动作记日志')
}

console.log('\n▶ 运维页：运行时配置与检查更新')
{
  const adminSrc = readFileSync(`${ROOT}src/views/AdminOps.vue`, 'utf8')
  check(adminSrc.includes('label="全局配置" name="ops"'), '运行维护页里有「全局配置」页签')
  // 改了没保存就换页要拦一道：tab 切走和路由跳走都得防（只防一边等于没防）
  check(adminSrc.includes(':before-leave="confirmLeaveOps"') &&
    adminSrc.includes('onBeforeRouteLeave(() => confirmLeaveOps())'),
  '全局配置有未保存改动时，切页签和离开页面都会先确认')
  check(adminSrc.includes('function collectOpsChanges()') &&
    adminSrc.includes('const opsDirty = computed(() => Object.keys(collectOpsChanges())'),
  '「有没有改动」与保存共用同一份判断，不各写一套')
  check(adminSrc.includes('getOpsConfig') && adminSrc.includes('saveOpsConfig'),
    '运维页能读写运行时配置')
  check(adminSrc.includes('checkUpdate') && adminSrc.includes('检查更新'),
    '有「检查更新」按钮')
  check(adminSrc.includes('docker compose pull && docker compose up -d'),
    '给出升级命令原文，可直接复制')
  check(adminSrc.includes('升级前先备份'), '提醒升级前先备份 data/')
  check(!adminSrc.includes('location.reload') && !/setInterval\([^)]*checkUpdate/.test(adminSrc),
    '不自动重启、不轮询检查更新')

  // 运维是这一页的默认页签，挂载时就得拉配置（切页签不会触发首次加载）；
  // 数据体检仍只在切到它时才查
  const mountedStart = adminSrc.indexOf('onMounted(() => {')
  const mountedBlock = adminSrc.slice(mountedStart, adminSrc.indexOf('})', mountedStart))
  check(mountedStart > 0 && mountedBlock.includes('fetchOpsConfig'),
    '默认页签是运维，挂载时加载一次配置')
  check(/if \(name === 'health'\) fetchHealth\(\)/.test(adminSrc),
    '数据体检切到才查')

  check(adminSrc.includes('env_only'), '仍由环境变量配置的项以只读清单展示')
  check(adminSrc.includes("field.kind === 'secret'") && adminSrc.includes('SECRET_MASK'),
    '密文项打码，留空表示不修改')
  check(adminSrc.includes("f.kind === 'bool'") && adminSrc.includes('<el-switch'),
    '布尔配置项用开关渲染（邮件加载自动已读）')
  check(adminSrc.includes(":label-width=\"isMobile ? 'auto' : '250px'\"") &&
    adminSrc.includes(":label-position=\"isMobile ? 'top' : 'left'\""),
  '运维表单的标签列够宽，窄屏自动改成上下排')
  check(/\.ops-label \{[^}]*white-space: nowrap/.test(adminSrc),
    '标签与「环境变量 / 后台」徽章不拆行')
  check(/\.ops-form :deep\(\.el-input-number \.el-input__inner\) \{[^}]*text-align: left/.test(adminSrc),
    '数字输入框和文本框一样左对齐')

  check(adminSrc.includes('current_parsed'), '开发版不参与新旧比较')

  const adminApi = readFileSync(`${ROOT}src/api/admin.js`, 'utf8')
  check(adminApi.includes("url: '/admin/ops/config'") && adminApi.includes("url: '/admin/update-check'"),
    '接口路径与后端一致')

  const runtimePy = readFileSync(`${ROOT}../backend/app/services/runtime_config.py`, 'utf8')
  for (const key of ['smtp_host', 'turnstile_secret_key', 'login_ban_threshold', 'ev_pass_grade']) {
    check(runtimePy.includes(`"${key}"`), `可以在线改：${key}`)
  }

  // 机密与安全边界项只能出现在「只读清单」里，不能变成可写字段
  const fieldsBlock = runtimePy.slice(
    runtimePy.indexOf('FIELDS: tuple'),
    runtimePy.indexOf('FIELD_BY_KEY')
  )
  check(!fieldsBlock.includes('"master_password"') && !fieldsBlock.includes('"trusted_proxies"') &&
    !fieldsBlock.includes('"session_secret_key"') && !fieldsBlock.includes('"database_url"'),
  '通开密码 / 会话密钥 / 可信代理 / 数据库地址都不是可写项')
  check(runtimePy.includes('MASTER_PASSWORD / TWO_FACTOR_MASTER_CODE / BOOTSTRAP_PASSWORD'),
    '应急口令在只读清单里写明为什么不能在线改')

  const updatePy = readFileSync(`${ROOT}../backend/app/services/update_service.py`, 'utf8')
  check(!updatePy.includes('SUCCESS_TTL') && updatePy.includes('matching-refs/tags') &&
    updatePy.includes('FAIL_TTL = 10 * 60'),
    '查 Git tag 而不是 Release；成功结果不缓存，失败缓存 10 分钟')
  check(updatePy.includes('parse_version') && updatePy.includes('USER_AGENT') === false &&
    updatePy.includes('User-Agent'), '按语义化版本比较，并带 GitHub 要求的 User-Agent')
}

console.log('\n▶ 首屏骨架、图表按需与资料卡栅格')
{
  const indexHtml = readFileSync(`${ROOT}index.html`, 'utf8')
  check(indexHtml.includes('boot-screen') && indexHtml.includes('${SITE_NAME}') &&
    indexHtml.includes('正在加载'),
  'Vue 挂载前先显示品牌骨架，弱网不白屏')
  check(!/id="app"><\/div>/.test(indexHtml), '骨架就在 #app 里，Vue 挂载时自然替换')

  const dashboard = readFileSync(`${ROOT}/src/views/Dashboard.vue`, 'utf8')
  check(!dashboard.includes('watchChart()') && !dashboard.includes("@/utils/chart"),
  '首页无需加载图表库')

  const downloads = readFileSync(`${ROOT}/src/views/Downloads.vue`, 'utf8')
  check(downloads.includes('class="resource-grid"') &&
    downloads.includes('repeat(auto-fill, minmax(min(100%, 300px), 1fr))') &&
    !downloads.includes('<el-col'),
  '资料卡按内容区宽度自动分列，iPad 竖屏不再硬塞三列')
  check(downloads.includes("mb.toFixed(1) + ' MB'") &&
    downloads.includes("(mb / 1024).toFixed(1) + ' GB'"),
  '文件大小会进位到 MB / GB，不把大文件写成一长串 KB')
  check(downloads.includes(':title="item.name"'),
    '卡片放不下时仍能悬停看完整文件名')
}


console.log('\n▶ 查询请求：较早的响应和离页后的响应失效')
{
  const { effectScope } = await import('vue')
  const { useLatestRequest } = await server.ssrLoadModule('/src/composables/useLatestRequest.js')
  const scope = effectScope()
  let request
  scope.run(() => { request = useLatestRequest() })
  const first = request.start()
  const second = request.start()
  check(!request.isCurrent(first) && request.isCurrent(second), '快速修改筛选后，只接受最后一次查询结果')
  scope.stop()
  check(!request.isCurrent(second), '离开页面后，未返回的请求不能再更新列表')
}

console.log('\n▶ 手机成绩页：主操作直接可见，次要操作收进更多')
{
  const original = window.matchMedia
  window.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} })
  try {
    const { html, warns } = await renderPatched('/src/views/Grade.vue', 'onMounted(fetchList)', `
      rows.value = [{ id: 1, name: '期中测试', tested_at: '2026-11-10', subject_count: 2, student_count: 28, remark: '手机记录卡' }]
      total.value = 1
    `)
    check(html.includes('期中测试') && html.includes('手机记录卡'), '手机卡片显示测试名称和备注')
    check(html.includes('查看明细') && html.includes('成绩统计') && html.includes('更多'), '明细和统计直接可用，编辑删除收进更多')
    check(html.includes('28 人已录入') && html.includes('2 科'), '科目数和录入人数完整显示')
    check(!warns.length, '手机卡片没有未解析的组件或指令')
  } finally {
    window.matchMedia = original
  }
}

console.log('\n▶ 加载失败时有重试入口，不能被当成空列表')
{
  const { html } = await renderPatched('/src/views/Grade.vue', 'onMounted(fetchList)', `
    loadError.value = '读取成绩列表失败'
    loading.value = false
  `)
  check(html.includes('读取成绩列表失败') && html.includes('重新加载'), '成绩列表失败后可原地重试')
  check(!html.includes('还没有成绩记录'), '失败时不展示无数据提示')

  const work = await renderPatched('/src/components/DashboardWork.vue', 'onMounted(load)', `
    loading.value = false
    tasksError.value = '近期事项暂时无法完整加载'
  `)
  check(work.html.includes('近期事项暂时无法完整加载') && work.html.includes('重新加载'), '首页部分请求失败时明确说明并提供重试')
  check(!work.html.includes('都完成啦，真棒！'), '汇总失败时不声称所有事项已处理')

  const workSrc = readFileSync(`${ROOT}src/components/DashboardWork.vue`, 'utf8')
  check(workSrc.includes('tasks.slice(0, 2)'),
    '近期事项只为两条仍激活的事项预留位置')
  check(!workSrc.includes('work-quote') && !workSrc.includes('getDailyQuote'),
    '一言不再占用近期事项左栏')

  const dashboardSrc = readFileSync(`${ROOT}src/views/Dashboard.vue`, 'utf8')
  check(dashboardSrc.includes('banner-quote') && dashboardSrc.includes('getDailyQuote'),
    '一言移到问候横幅里')
}

console.log('\n▶ 日程关联内容：编辑入口与空状态')
{
  const { html: empty } = await render('/src/components/ScheduleRelated.vue')
  check(!empty.includes('关联内容'), '无关联内容的普通日程隐藏关联区域')
  const { html: editor } = await render('/src/components/ScheduleRelated.vue', {}, {
    editable: true,
    modelValue: [{ kind: 'notice', id: 1 }, { kind: 'vote', id: 2 }]
  })
  check(editor.includes('关联内容（2）'), '编辑已有日程显示关联数量')
  check(editor.includes('关联类型') && editor.includes('按标题搜索'), '关联内容可以按类型和标题查找')
  check(editor.includes('上移') && editor.includes('下移') && editor.includes('移除'), '关联内容提供排序与移除操作')
  check(editor.includes('原参与范围和权限'), '关联编辑提示核对参与范围与权限')
}

console.log('\n▶ 纯文本预览：txt 原样显示，md 按 Markdown 渲染')
{
  const src = readFileSync(`${ROOT}/src/components/FileViewer.vue`, 'utf8')
  check(/\.\(txt\|md\|markdown\)\$/.test(src) && src.includes("return 'text'"), 'txt / md 走 text 分支')
  check(src.includes('decodeText'), '解码交给 utils/plainText')
  check(src.includes('renderMarkdown'), 'md 复用公用 Markdown 渲染器（内部过 DOMPurify）')

  const branch = src.slice(src.indexOf("fileType === 'text'"), src.indexOf('<!-- 不支持的类型 -->'))
  check(branch.includes('plain-text'), 'txt 用 <pre> 原样显示')
  check(branch.includes('v-html="markdownHtml"'), 'md 走 v-html，内容只从 computed 出来')
  check(src.includes('PLAIN_MAX_CHARS'), '长文本只留前一段并提示下载')

  const { decodeText } = await server.ssrLoadModule('/src/utils/plainText.js')
  check(decodeText(new TextEncoder().encode('第一次班会通知')) === '第一次班会通知', 'UTF-8 直接解')
  // GBK 的「中文」是 D6 D0 CE C4：UTF-8 严格解会失败，才走到 GBK 那一支
  check(decodeText(new Uint8Array([0xd6, 0xd0, 0xce, 0xc4])) === '中文', 'GBK 编码的文本能认出来')
  check(decodeText(new Uint8Array([0xef, 0xbb, 0xbf, 0x41])) === 'A', 'UTF-8 BOM 被剥掉')
  check(decodeText(new Uint8Array([0xff, 0xfe, 0x41, 0x00])) === 'A', 'UTF-16LE 带 BOM 能解')
  check(decodeText(new Uint8Array(0)) === '', '空文件不抛错')

  const binMsg = (() => {
    try {
      decodeText(new Uint8Array([1, 0, 2, 0, 3, 0, 4, 0, 5, 0]))
      return ''
    } catch (e) {
      return e.message
    }
  })()
  check(binMsg === '这不是文本文件，没法预览', '二进制文件给一句人话')
}

console.log('\n▶ 投票/收集：共同管理人、投满通知、结果发布')
{
  const voteSrc = readFileSync(`${ROOT}src/views/Vote.vue`, 'utf8')
  const collectSrc = readFileSync(`${ROOT}src/views/CollectPanel.vue`, 'utf8')
  const managerSrc = readFileSync(`${ROOT}src/components/ManagerGrantDialog.vue`, 'utf8')
  check(voteSrc.includes('ManagerGrantDialog') && collectSrc.includes('ManagerGrantDialog') &&
    managerSrc.includes('updatePollManagers') && managerSrc.includes('updateCollectionManagers'),
  '投票和收集都能指定/撤回共同管理人')
  check(voteSrc.includes("command=\"managers\"") && collectSrc.includes("command=\"managers\""),
    '管理授权入口在管理菜单里')
  check(/watch\(\(\) => props\.modelValue,[\s\S]{0,500}?\},\s*\{\s*immediate:\s*true\s*\}\)/.test(managerSrc),
    '共同管理弹窗首次打开就加载班委名单，不会先显示「没有其他班委」')
  check(voteSrc.includes('publishPollResults') && voteSrc.includes('results_pending') &&
    voteSrc.includes('发布结果'), '投票结果结束后待发布，可由管理者点击发布')
  const voteApiSrc = readFileSync(`${ROOT}src/api/vote.js`, 'utf8')
  const collectApiSrc = readFileSync(`${ROOT}src/api/collection.js`, 'utf8')
  check(voteApiSrc.includes("`/polls/${id}/managers`") &&
    voteApiSrc.includes("`/polls/${id}/publish-results`") &&
    collectApiSrc.includes("`/collections/${id}/managers`"),
  '共同管理与结果发布接口已接入')
}

console.log('\n▶ 投票结果待发布：分享页提示')
{
  const src = readFileSync(`${ROOT}src/views/share/ShareVote.vue`, 'utf8')
  check(src.includes('结果待发起人发布'), '参与者在结果发布前看到明确提示')
}

console.log('\n▶ 学生信息导出：管理员自动批准')
{
  const src = readFileSync(`${ROOT}src/views/StudentList.vue`, 'utf8')
  check(src.includes('管理员导出已自动批准并生成文件'),
    '管理员提交后提示已自动批准，而不是等待审核')
  check(src.includes("userStore.isAdmin ? '导出已生成' : '提交成功'"),
    '管理员和班委看到不同的提交结果')
  // 事由必填：提交前拦一道，表单上也标出来
  check(src.includes('请填写申请事由') && src.includes('label="事由" required'),
    '申请事由必填，前端提交前就拦住')
  // 签字图样是「勾了才警示」，且默认不勾 —— 默认带上等于悄悄导出全班签字
  check(src.includes('签字图样属于极敏感信息') &&
    src.includes("exportForm.photo_types.includes('sign_photo')"),
  '勾了签字图样才弹极敏感警告')
  check(/filter\(\(p\) => p\.prop !== 'sign_photo'\)/.test(src),
    '签字图样不在默认勾选项里')
  const reviewSrc = readFileSync(`${ROOT}src/views/Review.vue`, 'utf8')
  const exportApiSrc = readFileSync(`${ROOT}src/api/export.js`, 'utf8')
  check(reviewSrc.includes('openExportDetail(row)') &&
    reviewSrc.includes('exportDetail.students') &&
    reviewSrc.includes('exportDetail.field_summary') &&
    exportApiSrc.includes('/export-requests/${id}/detail'),
  '审批页有详情按钮，能查看被导出人名单和字段')
  // 判的是 notice 本身而不是字段清单：签字图样对管理员不算越权字段，
  // 但同样要提示，所以只要 notice 非空就该出现
  check(reviewSrc.includes('敏感提示') && reviewSrc.includes('exportDetail.sensitive_notice'),
    '详情会提示申请人通过导出获得的越权字段与极敏感内容')
  check(src.includes('row.is_expired') && src.includes('批准后 24 小时有效') &&
    reviewSrc.includes('row.is_expired') && reviewSrc.includes('已过期'),
  '导出批准 24 小时后列表显示已过期并隐藏下载')
  check(src.includes("value=\"photo_zip\"") && src.includes('photo_types') &&
    src.includes('学号_姓名_照片类型') && src.includes('PHOTO_TYPE_OPTIONS') &&
    reviewSrc.includes('photo_zip'),
  '导出支持照片 zip，可选多种照片并显示类型')
}

console.log('\n▶ 审核审批：各 tab 默认停在「全部」')
{
  const src = readFileSync(`${ROOT}src/views/Review.vue`, 'utf8')
  for (const name of ['changeStatus', 'leaveStatus', 'evPassStatus', 'certificateStatus',
    'signStatus', 'archiveStatus', 'exportStatus', 'feedbackStatus']) {
    check((name === 'certificateStatus' ? src.includes("const certificateStatus = documentField('status')") && src.includes("certificate: { status: '',") && src.includes("submission: { status: '',") : new RegExp(`const ${name} = ref\\(''\\)`).test(src)),
      `${name} 默认全部，而不是待审核/未读`)
  }
}

console.log('\n▶ 选举模式：创建、填写、统计与导出')
{
  const createSrc = readFileSync(`${ROOT}src/components/PollCreateDialog.vue`, 'utf8')
  const paperSrc = readFileSync(`${ROOT}src/components/BallotPaper.vue`, 'utf8')
  const shareSrc = readFileSync(`${ROOT}src/views/share/ShareVote.vue`, 'utf8')
  const voteSrc = readFileSync(`${ROOT}src/views/Vote.vue`, 'utf8')
  const apiSrc = readFileSync(`${ROOT}src/api/vote.js`, 'utf8')
  const ballotSrc = readFileSync(`${ROOT}/src/components/VoteBallot.vue`, 'utf8')
  check(createSrc.includes('value="ballot"') && createSrc.includes('form.ballot.candidates') &&
    createSrc.includes('buildBallot()') && createSrc.includes('ballotPreviewVisible') &&
    createSrc.includes('defaultBallotInstructions'),
  '创建投票可以在问卷和选举之间切换、编辑候选人并预览')
  check(readFileSync(`${ROOT}src/utils/poll.js`, 'utf8').includes('本选票应选') &&
    readFileSync(`${ROOT}src/utils/poll.js`, 'utf8').includes('无效票'),
  '选票表单预填默认填票说明')
  check(paperSrc.includes('name="max_winners"') === false &&
    paperSrc.includes('candidate_id: candidate.id') &&
    paperSrc.includes('endDateText'),
  '电子选票填写候选人符号、另选他人，日期显示截止日期')
  check(paperSrc.includes('props.submission?.student_name') &&
    paperSrc.includes('class="bp-voter">投票人姓名'),
  '记名选票印投票人姓名，姓名取自 submission，位置跟导出的 PDF 一致')
  check(!voteSrc.includes('voter-name'),
  '父组件不用手传姓名：分享页、管理页都从 submission 自己取')
  check(paperSrc.includes('writeinAllowed') && paperSrc.includes('effectiveWriteins') &&
    !paperSrc.includes('bp-writein-no') && !paperSrc.includes('slot.mark') &&
    paperSrc.includes("'须上方为×'"),
  '另选他人无序号无符号，且须上方为×才可填写')
  check(paperSrc.includes('MAX_COLUMNS_PER_BLOCK = 5') &&
    !paperSrc.includes('columns_per_row') && !createSrc.includes('每行候选人数'),
  '电子选票一行最多 5 名候选人，多了另起一张表，不再配置每行人数')
  check(/\.bp-table \{[\s\S]{0,80}?width: 100%/.test(paperSrc) &&
    paperSrc.includes('table-layout: fixed'),
  '不满 5 人的最后一行同样铺满并居中，不会挤在左边')
  check(/\.bp-scroll \{[\s\S]{0,300}?overflow: auto/.test(paperSrc) &&
    paperSrc.includes('max-width: 100%') &&
    /\.bp-table \{[\s\S]{0,400}?min-width: 570px/.test(paperSrc),
  '浏览器放大或窄窗口下选票表格横向滚动（兜底），默认宽度不滚也不裁掉后半张')
  check(!readFileSync(`${ROOT}src/utils/poll.js`, 'utf8').includes('钢笔') &&
    readFileSync(`${ROOT}src/utils/poll.js`, 'utf8').includes('表示赞成的人数（含另选他人）'),
  '默认说明不再要求笔种，有效性按表示赞成人数判定')
  check(shareSrc.includes('<BallotPaper') && shareSrc.includes('handleBallotSubmit') &&
    shareSrc.includes('ballotResult.candidates'),
  '分享页可选票填写并展示统计')
  check(shareSrc.includes('const ballotNotice = computed') &&
    shareSrc.includes('不记名选票提交后不再提供查看') &&
    shareSrc.includes('以下是你当时提交的选票') &&
    shareSrc.includes('你没有提交选票'),
  '分享页已结束走只读：不记名只留一句提示、记名回显本人选票、没投过说明没投')
  check(ballotSrc.includes('以下是你当时的选择') &&
    ballotSrc.includes('你没有参与本次投票') &&
    /const closed = computed/.test(ballotSrc),
  '问卷只读回显也说清是「你当时的选择」还是「你没参与」')
  check(!createSrc.includes('适合意见征集和表决') && !createSrc.includes('结论按票数产生'),
    '问卷/选举的选择不再配一段说明文字，选哪个自己看名字')
  check(!shareSrc.includes('投票已结束，') && !ballotSrc.includes('投票已结束，'),
  '状态横幅只说后半句，不再先报一遍「投票已结束」')
  check(voteSrc.includes('handleExportBallots') && voteSrc.includes('ballotViewer') &&
    voteSrc.includes('resultPoll.mode === \'ballot\''),
  '管理端可选票统计、查看单张选票和导出 PDF')
  check(voteSrc.includes('row.is_writein') && shareSrc.includes('row.is_writein') &&
    !voteSrc.includes('ballotResult.writeins') && !shareSrc.includes('ballotResult.writeins'),
  '另选他人并入结果表格并在名字后标注 [另选]')
  check(voteSrc.indexOf('当前收到选票') > 0 &&
    voteSrc.indexOf('当前收到选票') < voteSrc.indexOf('<el-tabs v-model="resultTab">'),
  '收到/有效/无效摘要放在实时预览顶部，不局限在票数标签页')
  check(!voteSrc.includes('人，当前收到选票') && !shareSrc.includes('人，当前收到选票'),
  '摘要行删掉「已投 x 人」半句，只留收到/有效/无效')
  check(readFileSync(`${ROOT}src/views/CollectPanel.vue`, 'utf8').includes('class="cp-time"') &&
    voteSrc.includes('class="vt-time"'),
  '两个列表的截止时间整串不折行（时间不再被拆成 11:2 / 6）')
  // 起止时间写成一段并省掉重复年份，否则整段被 flex 挤到第二行
  check(/function timeRange/.test(readFileSync(`${ROOT}src/views/share/ShareCollect.vue`, 'utf8')) &&
    readFileSync(`${ROOT}src/views/share/ShareCollect.vue`, 'utf8')
      .includes('timeRange(info.start_at, info.end_at)'),
  '收集页起止时间合成一段，同一行显示')
  check(shareSrc.includes("resultsOnPage && poll.mode === 'ballot' && ballotResult") &&
    shareSrc.includes('当前收到选票'),
  '学生分享页的选票摘要只在结果发布后出现')
  check(shareSrc.includes('resultsOnPage && poll.questions?.length') &&
    shareSrc.includes('const resultsOnPage = computed') &&
    shareSrc.includes('poll.value?.in_scope && poll.value?.results_published') &&
    !shareSrc.includes('!poll.value?.can_manage') &&
    !shareSrc.includes('投票管理」里查看'),
  '结果发布后分享页对所有人（含发起人/管理员）都摆统计，不额外挂指引')
  check(voteSrc.includes('同意率按有权表决人数') &&
    shareSrc.includes('同意率按有权表决人数') &&
    voteSrc.includes('ballotResult.target_count') &&
    shareSrc.includes('ballotResult.target_count'),
  '两端都写明同意率的分母是表决范围人数，不让人把它当成得票率')
  check(apiSrc.includes("`/polls/${id}/ballot`") &&
    apiSrc.includes("`/polls/${id}/ballot-result`") &&
    apiSrc.includes("`/polls/${id}/ballots/pdf`"),
  '选票提交、统计和 PDF 接口已接入')
  check(voteSrc.includes('ManagerGrantDialog') &&
    voteSrc.includes('can_edit_managers') &&
    !/v-if="row\.can_edit_managers && row\.mode/.test(voteSrc),
  '选票和问卷共用「管理授权」，不按模式区分')
  const checklistSrc = readFileSync(`${ROOT}src/views/Checklists.vue`, 'utf8')
  check(checklistSrc.includes("listState = ref('all')"),
    '电子名单菜单页筛选器默认显示全部名单')
  check(checklistSrc.includes('v-if="!sheet.archived"') && checklistSrc.includes('getChecklistStatus') &&
    checklistSrc.includes('checkReopened'),
  '已归档电子名单停止五秒刷新，但通过状态接口监听重新开放')
}

console.log('\n▶ 附件预览统一收进 FileViewer')
{
  const read = (p) => readFileSync(`${ROOT}${p}`, 'utf8')
  const notices = read('/src/views/Notices.vue')
  check(notices.includes('openAttachmentViewer(item.id, idx, att.name)') &&
    notices.includes('@click.stop="downloadAttachment(item.id, idx, att.name)"') &&
    notices.includes('<FileViewer') && notices.includes(':download-url="attachmentViewer.downloadUrl"'),
  '站内通知附件：点击行预览，右侧下载图标直接下载')
  const shareNotice = read('/src/views/share/ShareNotice.vue')
  check(shareNotice.includes('openAttachmentViewer(idx, att.name)') &&
    shareNotice.includes('@click.stop="downloadAttachment(idx, att.name)"') &&
    shareNotice.includes('<FileViewer') && shareNotice.includes(':download-url="attachmentViewer.downloadUrl"'),
  '分享通知附件：同上，所有附件类型都走 FileViewer')
  const feedback = read('/src/views/Feedback.vue')
  check(feedback.includes('openAttachment(item)') && feedback.includes('<FileViewer') &&
    !feedback.includes('downloadFeedbackAttachment') && !feedback.includes('useDownloadProgress'),
  '学生端反馈附件点击进 FileViewer 预览，不再直接拼 blob 下载')
  const review = read('/src/views/Review.vue')
  check(review.includes('openFeedbackAttachment(item)') &&
    review.includes(':file-url="feedbackViewer.url"') && !review.includes('downloadFeedbackAttachment'),
  '管理端反馈附件点击进 FileViewer 预览')
  const studentList = read('/src/views/StudentList.vue')
  check(studentList.includes('@click="openRemarkViewer(att, idx)"') &&
    studentList.includes('@click.stop="downloadRemarkAttachment(currentStudent.id, idx, att.name)"') &&
    studentList.includes('<FileViewer'),
  '学生备注附件：点击材料预览，点下载按钮直接下载')
}

console.log('\n▶ 消息通知：PushPlus / Server酱 / Webhook 请求头 / 管理员消息通知页签')
{
  const read = (p) => readFileSync(`${ROOT}${p}`, 'utf8')

  // 个人通知设置：新渠道接入与 Webhook 请求头
  const myInfo = read('/src/views/MyInfo.vue')
  const iHook = myInfo.indexOf('<WebhookSetting')
  const iPushplus = myInfo.indexOf('channel="pushplus"')
  const iServerchan = myInfo.indexOf('channel="serverchan"')
  check(iHook > 0 && iPushplus > iHook && iServerchan > iPushplus,
    '通知渠道顺序：Webhook → PushPlus → Server酱')
  check(myInfo.includes("import TokenNotifySetting from '@/components/TokenNotifySetting.vue'"),
    '个人通知页引入 PushPlus / Server酱 共用组件')

  const tokenSetting = read('/src/components/TokenNotifySetting.vue')
  check(/const active = ref\(\[\]\)/.test(tokenSetting),
    'PushPlus / Server酱 默认收起')
  check(tokenSetting.includes('getPushPlusSetting') && tokenSetting.includes('savePushPlusSetting') &&
    tokenSetting.includes('testPushPlus') && tokenSetting.includes('getServerChanSetting') &&
    tokenSetting.includes('saveServerChanSetting') && tokenSetting.includes('testServerChan'),
  '共用组件按渠道调用 PushPlus / Server酱 各自接口')
  check(tokenSetting.includes('解除绑定') && tokenSetting.includes('发送测试'),
    '可发送测试与解除绑定')
  check(tokenSetting.includes('v-model="form.auto_read"') &&
    tokenSetting.includes('推送成功即标记已读') &&
    tokenSetting.includes('autoRead'),
  'PushPlus / Server酱 绑定后可选择推送成功即标记已读')

  const webhookSetting = read('/src/components/WebhookSetting.vue')
  check(webhookSetting.includes('v-model="form.headers"') && webhookSetting.includes('请求头'),
    'Webhook 设置里可填写自定义请求头')
  check(webhookSetting.includes('Host、Content-Type 等系统请求头不可自定义'),
    '请求头输入框说明安全限制')
  check(webhookSetting.includes('v-model="form.auto_read"') &&
    webhookSetting.includes('推送成功即标记已读') &&
    webhookSetting.includes('HTTP 200'),
  'Webhook 可选择推送成功即标记已读，并写明以 HTTP 200 为成功判据')
  check(webhookSetting.includes('{{name}}') && webhookSetting.includes('{{student_no}}') &&
    webhookSetting.includes('{{phone}}') && webhookSetting.includes('{{email}}') &&
    webhookSetting.includes('{{qq}}'),
  'Webhook 模板说明包含收件人档案占位符')
  const notifyApi = read('/src/api/notifyChannels.js')
  check(/export function saveWebhookSetting\(url, template, enabled, headers = '', autoRead = false\)/.test(notifyApi) &&
    notifyApi.includes('data: { url, template, enabled, headers, auto_read: autoRead }'),
  '保存 Webhook 时一并提交 headers 与 auto_read')
  check(/export function savePushPlusSetting\(token, autoRead = false\)/.test(notifyApi) &&
    /export function saveServerChanSetting\(token, autoRead = false\)/.test(notifyApi) &&
    notifyApi.includes('data: { token, auto_read: autoRead }'),
  'PushPlus / Server酱 保存时提交 auto_read')
  check(notifyApi.includes("url: '/auth/pushplus'") && notifyApi.includes("url: '/auth/pushplus/test'") &&
    notifyApi.includes("url: '/auth/serverchan'") && notifyApi.includes("url: '/auth/serverchan/test'"),
  'PushPlus / Server酱 接口路径与后端一致')

  check(myInfo.includes('barkAvailable') && myInfo.includes('管理员已暂时关闭 Bark 推送功能'),
    'Bark 推送卡片遵循管理员全局开关')

  const emailSetting = read('/src/components/EmailNotifySetting.vue')
  check(emailSetting.includes('管理员已暂时关闭邮件通知功能') &&
    emailSetting.includes('notifyEnabled'),
  '邮件通知设置遵循管理员全局开关')

  // 运行维护 → 消息通知
  const adminOps = read('/src/views/AdminOps.vue')
  check(adminOps.includes('label="消息通知" name="notify"') &&
    adminOps.includes('<NotifySettingsPanel />'),
  '运行维护页新增「消息通知」页签')
  check(adminOps.includes("group !== '消息通知'") &&
    adminOps.includes("if (field.group === '消息通知') continue"),
  '消息通知组不在全局配置页重复渲染，也不参与全局配置脏检查')
  const adminApi = read('/src/api/admin.js')
  check(adminApi.includes("url: '/admin/notify-settings'") &&
    adminApi.includes("url: '/admin/notify-settings/email/force'") &&
    adminApi.includes("url: '/admin/notify-settings/webpush/revoke-all'") &&
    adminApi.includes("url: '/admin/notify-settings/weather/force'"),
  '消息通知管理接口路径与后端一致')

  const panel = read('/src/components/NotifySettingsPanel.vue')
  check(panel.includes('forceEmailNotify') && panel.includes('revokeAllWebPush'),
    '面板提供强制邮件开关和吊销全部浏览器订阅动作')
  check(panel.includes('ElMessageBox.confirm') &&
    panel.includes('强制开启所有人的邮件通知') &&
    panel.includes('强制关闭所有人的邮件通知') &&
    panel.includes('一键吊销全部浏览器通知订阅'),
  '危险批量动作都有二次确认')
  check(panel.includes('v-model="form.webhook_domains"') &&
    panel.includes('v-model="form.global_webhook_url"') &&
    panel.includes('v-model="form.global_webhook_template"') &&
    panel.includes('v-model="form.global_webhook_headers"'),
  'Webhook 卡片可配置域名白名单、全局 webhook 地址、模板与请求头')
  check(panel.includes('v-model="form.weather_enabled"') &&
    panel.includes('handleForceWeather') &&
    panel.includes('按以上配置强制开启所有人的提醒') &&
    panel.includes('强制关闭所有人的天气提醒') &&
    panel.includes('已经开启的账号会保留自己的配置'),
  '天气提醒卡片可切换全局开关并按指定配置强制开关')
  const personalWeather = read('/src/components/WeatherNotifySetting.vue')
  check(personalWeather.includes('管理员已暂时关闭天气提醒功能') &&
    personalWeather.includes('available'),
  '个人天气提醒设置遵循管理员全局开关')
  check(panel.includes('全局 Webhook 不受该开关和域名白名单限制') &&
    panel.includes('只作用于个人 Webhook 及其测试发送'),
  '页面说明全局 Webhook 不受开关与白名单限制')

  const sample = {
    email: { enabled: true, enabled_users: 3, total_users: 36, smtp_enabled: false },
    bark: { enabled: true, enabled_users: 2, total_users: 36 },
    webhook: {
      enabled: false, enabled_users: 1, total_users: 36,
      domains: 'example.com',
      global_url: 'https://1.1.1.1/hook',
      global_template: '{"name":"{{name}}","qq":"{{qq}}"}',
      global_headers: '{"Authorization": "Bearer global"}',
      default_global_template: '{"title":"{{title}}"}',
      placeholders: ['title', 'content', 'page', 'time', 'name', 'student_no', 'phone', 'email', 'qq']
    },
    pushplus: { enabled: true, enabled_users: 4, total_users: 36 },
    serverchan: { enabled: false, enabled_users: 1, total_users: 36 },
    weather: {
      enabled: true, enabled_users: 6, total_users: 36,
      defaults: {
        conditions: ['rain'], rain_threshold: 60, heat_threshold: 35,
        cold_threshold: 0, wind_threshold: 39, window: 'tomorrow',
        quiet_start: 22, quiet_end: 7
      },
      available_conditions: [
        { code: 'rain', label: '降雨' }, { code: 'snow', label: '降雪' }
      ],
      windows: [
        { code: 'today', label: '今天' }, { code: 'tomorrow', label: '明天' },
        { code: 'next24h', label: '未来 24 小时' }
      ]
    },
    browser: { enabled_users: 5, subscriptions: 8, total_users: 36 }
  }
  const { html: notifyHtml, warns: notifyWarns } = await renderPatched(
    '/src/components/NotifySettingsPanel.vue',
    'onMounted(() => fetchSettings())',
    `applyData(${JSON.stringify(sample)})`
  )
  for (const text of [
    '电子邮件', 'Webhook', 'Bark 推送', 'PushPlus 推送', 'Server酱（Turbo）',
    '浏览器通知（Web Push）', '强制开启所有人的邮件通知', '强制关闭所有人的邮件通知',
    '一键吊销全部浏览器通知订阅', '域名白名单', '全局 Webhook 地址', '全局 Webhook 模板',
    '全局 Webhook 请求头', '天气提醒', '按以上配置强制开启所有人的提醒',
    '强制关闭所有人的天气提醒', '关注天气', '降雨概率', '夜间免打扰',
    '保存设置', 'SMTP 尚未配置'
  ]) {
    check(notifyHtml.includes(text), `消息通知面板渲染：${text}`)
  }
  check(notifyHtml.includes('{{name}}') && notifyHtml.includes('{{qq}}'),
    '模板可用占位符展示在后端给出的说明里')
  check(notifyHtml.includes('已开启') && notifyHtml.includes('8') && notifyHtml.includes('36'),
    '各渠道开启人数与总数显示出来')
  check(!notifyWarns.some((w) => /Failed to resolve (component|directive)/.test(w)),
    '消息通知面板没有未解析的组件/指令')
}

console.log('\n▶ API 响应外层字段：对象合并、数组 data 解包')
{
  const { unwrapApiResponse } = await server.ssrLoadModule('/src/utils/request.js')
  const meta = {
    statusOK: true,
    httpCode: 200,
    serverInfo: { siteName: '统1办', serverVersion: '1.0.0', serverStatus: 'OK' },
    respondTimestamp: 1767350000
  }
  const wrappedArray = { ...meta, data: [1, 2, 3] }
  const arr = unwrapApiResponse(wrappedArray)
  check(Array.isArray(arr) && arr.length === 3, '数组响应的 data 会被还原成原数组')

  const merged = { ...meta, message: '已保存' }
  const obj = unwrapApiResponse(merged)
  check(obj.message === '已保存' && obj.statusOK === true, '对象响应保留业务字段与元数据')

  const normal = [1, 2]
  check(unwrapApiResponse(normal) === normal, '非包装数组原样返回')

  const tricky = { ...meta, data: [1], extra: true }
  check(unwrapApiResponse(tricky) === tricky, '带额外业务字段的对象不会被误当成数组包装')

  const requestSrc = readFileSync(`${ROOT}/src/utils/request.js`, 'utf8')
  check(requestSrc.includes('unwrapApiResponse(response.data)'),
    'axios 响应拦截器统一走解包函数')

  const middleware = readFileSync(`${ROOT}../backend/app/middleware.py`, 'utf8')
  const mainPy = readFileSync(`${ROOT}../backend/app/main.py`, 'utf8')
  check(middleware.includes('class ApiEnvelopeMiddleware') &&
    middleware.includes('statusOK') && middleware.includes('serverInfo') &&
    middleware.includes('serverVersion') && middleware.includes('serverStatus') &&
    middleware.includes('respondTimestamp'),
  '后端中间件给响应添加统一元数据与响应时间戳')
  check(middleware.includes('SERVER_STATUS_DEGRADED') &&
    middleware.includes('SERVER_STATUS_MAINTENANCE') &&
    middleware.includes('SERVER_STATUS_DOWN'),
  'serverStatus 预留降级 / 维护 / 停机扩展')
  check(mainPy.includes('ApiEnvelopeMiddleware'),
    '响应包装中间件已注册到应用')
}

await server.close()

console.log(`\n${'='.repeat(46)}`)
console.log(failed ? `失败 ${failed} 条` : '全部通过')
process.exit(failed ? 1 : 0)
