// 定向浏览器验证：构建产物运行真实模型；CDN 用同一份 npm 文件响应，避免依赖测试网络。
// npm run build && npm run test:scanner；PLAYWRIGHT_MODULE 可指定已有 Playwright 安装。
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { readFileSync, readdirSync, existsSync, mkdtempSync, rmSync } from 'node:fs'
import { createServer as httpServer } from 'node:http'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import os from 'node:os'
import { createServer } from 'vite'

const require = createRequire(import.meta.url)
const root = fileURLToPath(new URL('..', import.meta.url))
const cache = path.join(os.homedir(), '.npm/_npx')
const modulePath = process.env.PLAYWRIGHT_MODULE || (existsSync(cache) && readdirSync(cache)
  .map(id => path.join(cache, id, 'node_modules/playwright')).find(p => existsSync(path.join(p, 'package.json'))))
const { chromium } = require(modulePath || 'playwright')
const policy = readFileSync(path.join(root, 'security-headers.conf'), 'utf8').match(/add_header Content-Security-Policy "([^"]+)"/)[1]
const workerFile = readdirSync(path.join(root, 'dist/assets')).find(f => /^documentScan-.*\.js$/.test(f))
assert.ok(workerFile, '先运行 npm run build')
const server = httpServer((req, res) => {
  res.setHeader('Content-Security-Policy', policy)
  if (req.url === '/') { res.setHeader('Content-Type', 'text/html'); return res.end('<!doctype html><title>扫描验证</title>') }
  try {
    assert.match(req.url, /^\/assets\/[a-zA-Z0-9_.-]+$/)
    res.setHeader('Content-Type', req.url.endsWith('.js') ? 'application/javascript' : 'application/octet-stream')
    res.end(readFileSync(path.join(root, 'dist', req.url)))
  } catch { res.statusCode = 404; res.end() }
})
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
let browser, dev
const devCache = mkdtempSync(path.join(os.tmpdir(), 'class-oa-scan-test-'))
try {
  browser = await chromium.launch({ headless: true, ...(process.env.BROWSER_PATH ? { executablePath: process.env.BROWSER_PATH } : {}) })
  const page = await browser.newPage()
  const errors = [], downloads = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  await page.route('https://**/npm/**', async route => {
    const url = new URL(route.request().url())
    downloads.push(url.pathname)
    const relative = url.pathname.replace('/npm/@aiif/docscan@0.1.1/', '/node_modules/@aiif/docscan/')
      .replace('/npm/onnxruntime-web@1.31.1/', '/node_modules/onnxruntime-web/')
    assert.ok(relative.startsWith('/node_modules/'))
    await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, body: readFileSync(root + relative) })
  })
  await page.goto(`http://127.0.0.1:${server.address().port}`)
  const result = await page.evaluate(async workerFile => {
    const canvas = document.createElement('canvas'); canvas.width = 600; canvas.height = 800
    const ctx = canvas.getContext('2d'); ctx.fillStyle = '#456780'; ctx.fillRect(0, 0, 600, 800)
    ctx.fillStyle = '#fff'; ctx.fillRect(60, 80, 480, 640)
    ctx.fillStyle = '#222'; ctx.font = '24px sans-serif'
    for (let i = 0; i < 10; i++) ctx.fillText(`Document ${i}`, 100, 150 + i * 40)
    const file = new File([await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg'))], 'material.jpg', { type: 'image/jpeg' })
    const worker = new Worker('/assets/' + workerFile, { type: 'module' })
    const run = (options, action = 'scan', source = file) => new Promise((resolve, reject) => {
      const timeout = setTimeout(() => { worker.terminate(); reject(new Error('扫描超时')) }, 60000)
      worker.onerror = event => { clearTimeout(timeout); reject(new Error(event.message)) }
      worker.onmessage = async ({ data }) => {
        if (data.type === 'progress') return
        clearTimeout(timeout)
        if (data.type === 'error') return resolve({ error: data.message })
        const blob = data.blob || data.preview
        const bitmap = await createImageBitmap(blob)
        resolve({ size: blob.size, width: bitmap.width, height: bitmap.height, corners: data.corners })
        bitmap.close()
      }
      worker.postMessage({ action, file: source, options })
    })
    try {
      const corners = [{ x: .1, y: .1 }, { x: .9, y: .1 }, { x: .9, y: .9 }, { x: .1, y: .9 }]
      const manualFirst = await run({ mode: 'color', corners, trim: false })
      const prepared = await run({ crop: true, jobId: 99 }, 'prepare')
      const rotated = await run({ jobId: 99, clockwise: true, corners: prepared.corners }, 'rotate')
      const exported = await run({ jobId: 99 }, 'export')
      if(prepared.width!==600 || prepared.height!==800) throw Error('定位前不得裁切或增强原画面')
      if(rotated.width!==800 || rotated.height!==600 || exported.width!==800 || exported.height!==600) throw Error('旋转导出方向不正确')
      const auto = await run({ mode: 'color', trim: true })
      const gray = await run({ mode: 'gray', corners, trim: false })
      const bw = await run({ mode: 'bw', corners, trim: false })
      const rectify = await run({ mode: 'rectify', corners, trim: false })
      const fullColor = await run({ mode: 'color', corners, fullPage: true, trim: true })
      const fullRectify = await run({ mode: 'rectify', corners, fullPage: true, trim: true })
      const blank = document.createElement('canvas'); blank.width = 600; blank.height = 800
      const blankFile = new File([await new Promise(resolve => blank.toBlob(resolve, 'image/jpeg'))], 'blank.jpg', { type: 'image/jpeg' })
      // 保持同一个 Worker，验证无法定位的照片也能完成准备。
      const blankPrepared = await run({ crop: true, jobId: 100 }, 'prepare', blankFile)
      const bad = await run({ mode: 'color', corners: [corners[0], corners[2], corners[1], corners[3]] })
      return { manualFirst, auto, gray, bw, rectify, fullColor, fullRectify, blankPrepared, bad }
    } finally { worker.terminate() }
  }, workerFile)
  for (const item of [result.manualFirst, result.auto, result.gray, result.bw, result.rectify]) {
    assert.ok(item.size > 1000, JSON.stringify(item)); assert.ok(item.width > 100 && item.height > 100)
  }
  assert.ok(Math.abs(result.rectify.width - 480) < 5 && Math.abs(result.rectify.height - 640) < 5,
    '仅矫正只按四角裁边，尺寸应与手动坐标一致')
  assert.ok(Math.abs(result.gray.width - 480) < 5 && Math.abs(result.gray.height - 640) < 5, '手动坐标应保留选定区域')
  assert.match(result.bad.error, /四角/)
  assert.equal(result.blankPrepared.width, 600, '未定位到纸张仍应能打开完整照片供手动调整')
  for (const full of [result.fullColor, result.fullRectify]) {
    assert.equal(full.width, 600, '全页不按自动选区裁切')
    assert.equal(full.height, 800, '全页不透视矫正或自动裁边')
  }
  assert.equal(downloads.length, 3, '复用处理引擎，禁止隐式下载额外 CDN 模块')
  assert.deepEqual(errors, [], '实际处理不能依赖放宽 script-src')
  console.log('真实引擎通过：自动裁边、手动坐标、彩色/灰度/黑白/仅矫正、错误边角、复用与 CSP')
  await page.close()

  dev = await createServer({
    configFile: path.join(root, 'vite.config.js'), mode: 'test', root, logLevel: 'error', cacheDir: devCache,
    optimizeDeps: { include: ['vue', 'element-plus'] },
    resolve: { alias: { '@': path.join(root, 'src') } },
    server: { host: '127.0.0.1', port: 0 }
  })
  await dev.listen()
  const ui = await browser.newPage({ viewport: { width: 390, height: 844 } })
  ui.on('pageerror', error => { throw error })
  await ui.route('**/__avatar/**', route => ['/__avatar/photo', '/__avatar/qq-ok'].includes(new URL(route.request().url()).pathname)
    ? route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=', 'base64') })
    : route.abort())
  const fakeWorker = route => route.fulfill({
    contentType: 'application/javascript', body: `let held, lastFile;
      async function ready(data) {
        lastFile=data.file;
        const bitmap=await createImageBitmap(data.file);
        postMessage({type:'result',requestId:data.requestId,preview:data.file,width:bitmap.width,height:bitmap.height,
          corners:[{x:.1,y:.1},{x:.9,y:.1},{x:.9,y:.9},{x:.1,y:.9}]});
        bitmap.close();
      }
      self.onmessage=async({data})=>{
        if(data.action==='release')return ready(held);
        if(data.action==='rotate'){
          const image=await createImageBitmap(lastFile), canvas=new OffscreenCanvas(image.height,image.width), ctx=canvas.getContext('2d');
          ctx.translate(canvas.width/2,canvas.height/2);ctx.rotate(data.options.clockwise?Math.PI/2:-Math.PI/2);ctx.drawImage(image,-image.width/2,-image.height/2);
          lastFile=new File([await canvas.convertToBlob({type:'image/jpeg'})],lastFile.name,{type:'image/jpeg'});image.close();
          return ready({...data,file:lastFile});
        }
        if(data.action==='export')return postMessage({type:'result',requestId:data.requestId,blob:lastFile});
        postMessage({type:'progress',requestId:data.requestId,stage:data.action==='prepare'?'model':'processing',loaded:1,total:2});
        if(data.action==='prepare'){
          if(data.file.name.startsWith('unavailable-'))return postMessage({type:'error',requestId:data.requestId,code:'UNAVAILABLE',message:'扫描不可用'});
          if(data.file.name.startsWith('slow-prepare')){held=data;return}
          return ready(data);
        }
        if(data.file.name.startsWith('slow-material'))await new Promise(resolve=>setTimeout(resolve,10000));
        postMessage({type:'result',requestId:data.requestId,blob:data.file,corners:data.options.corners});
      }`
  })
  await ui.route('**/src/workers/documentScan.js*', fakeWorker)
  await ui.goto(`http://127.0.0.1:${dev.httpServer.address().port}/tests/fixtures/scanner.html`)
  await ui.waitForFunction(() => window.fixtureReady)
  await ui.waitForFunction(() => document.querySelector('.user-avatar img')?.getAttribute('src') === '/__avatar/photo')
  await ui.evaluate(() => { window.avatarInfo.student_no = 'second'; window.avatarInfo.qq_avatar = '/__avatar/qq-ok'; window.avatarInfo.avatar = '/__avatar/missing' })
  await ui.waitForFunction(() => document.querySelector('.user-avatar img')?.getAttribute('src') === '/__avatar/qq-ok')
  await ui.evaluate(() => { window.avatarInfo.qq_avatar = '/__avatar/missing' })
  await ui.waitForFunction(() => !document.querySelector('.user-avatar img'))
  assert.match(await ui.locator('.user-avatar').textContent(), /演/)
  await ui.evaluate(() => window.startScanTest())
  await ui.getByRole('button', { name: '使用原图', exact: true }).click()
  await ui.waitForFunction(() => window.scanTestResult === 'original')
  // 按叉关掉弹窗＝取消选图，不能当成「使用原图」把原图交回去
  await ui.evaluate(() => window.startScanTest())
  await ui.locator('.el-dialog__headerbtn').click()
  await ui.waitForFunction(() => window.scanTestResult === 'cancelled')
  await ui.evaluate(() => window.startScanTest())
  await ui.getByRole('button', { name: '调整左上角，可用方向键', exact: true }).press('ArrowRight')
  assert.equal(await ui.getByRole('button', { name: '调整左上角，可用方向键', exact: true }).evaluate(el => el.style.left), '11%')
  assert.ok(await ui.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '手机不应横向溢出')
  await ui.locator('.el-dialog').screenshot({ path: '/tmp/class-oa-scan-mobile.png' })
  await ui.setViewportSize({ width: 1280, height: 900 })
  await ui.evaluate(() => document.activeElement?.blur())
  await ui.locator('.el-dialog').screenshot({ path: '/tmp/class-oa-scan-editor.png' })
  await ui.setViewportSize({ width: 390, height: 844 })
  await ui.getByRole('button', { name: '右转90°', exact: true }).click()
  await ui.getByRole('button', { name: '使用旋转图', exact: true }).waitFor()
  await ui.getByRole('button', { name: '左转90°', exact: true }).click()
  await ui.getByRole('button', { name: '预览效果', exact: true }).click()
  await ui.getByRole('button', { name: '调整选区', exact: true }).waitFor()
  assert.equal(await ui.getByRole('button', { name: '全页', exact: true }).count(), 0, '预览效果页不再显示「全页」')
  assert.equal(await ui.getByText(/选择全页/).count(), 0, '预览效果页不再显示全页说明')
  await ui.getByRole('button', { name: '调整选区', exact: true }).click()
  await ui.getByRole('button', { name: '全页', exact: true }).click()
  assert.equal(await ui.getByRole('button', { name: '调整左上角，可用方向键', exact: true }).evaluate(el => el.style.left), '0%')
  assert.equal(await ui.getByRole('button', { name: '调整右下角，可用方向键', exact: true }).evaluate(el => el.style.top), '100%')
  await ui.getByRole('button', { name: '预览效果', exact: true }).click()
  await ui.getByRole('button', { name: '使用扫描件', exact: true }).click()
  await ui.waitForFunction(() => window.scanTestResult?.type === 'image/jpeg')
  await ui.evaluate(async () => { window.slowScan = true; await window.startScanTest() })
  await ui.getByRole('button', { name: '预览效果', exact: true }).click()
  await ui.getByText('正在处理图片', { exact: true }).waitFor()
  await ui.getByRole('button', { name: '使用原图', exact: true }).click()
  await ui.waitForFunction(() => window.scanTestResult === 'original')
  await ui.evaluate(() => { window.slowScan = false })
  await ui.emulateMedia({ colorScheme: 'dark' })
  await ui.evaluate(async () => { document.documentElement.classList.add('dark'); await window.startScanTest() })
  await ui.getByRole('button', { name: '使用原图', exact: true }).waitFor()
  await ui.locator('.el-dialog').screenshot({ path: '/tmp/class-oa-scan-dark.png' })
  await ui.getByRole('button', { name: '使用原图', exact: true }).click()
  await ui.evaluate(async () => {
    const Worker = window.Worker
    window.Worker = undefined
    try { await window.startScanTest() } finally { window.Worker = Worker }
  })
  await ui.waitForFunction(() => window.scanTestResult === 'original')
  console.log('弹窗通过：手机布局、深色、手动四角、使用扫描件、按叉取消和头像照片失败后的字首回退')
  // 用真实开发 Worker 再做一次首次加载，确保依赖预打包不会中途整页刷新。
  await ui.unroute('**/src/workers/documentScan.js*')
  await ui.route('https://**/npm/**', async route => {
    const relative = new URL(route.request().url()).pathname
      .replace('/npm/@aiif/docscan@0.1.1/', '/node_modules/@aiif/docscan/')
      .replace('/npm/onnxruntime-web@1.31.1/', '/node_modules/onnxruntime-web/')
    assert.ok(relative.startsWith('/node_modules/'))
    await route.fulfill({ headers: { 'access-control-allow-origin': '*' }, body: readFileSync(root + relative) })
  })
  let reloads = 0
  ui.on('framenavigated', frame => { if (frame === ui.mainFrame()) reloads++ })
  await ui.evaluate(() => window.startScanTest())
  await ui.getByRole('button', { name: '预览效果', exact: true }).waitFor({ timeout: 60000 })
  await ui.getByRole('button', { name: '预览效果', exact: true }).click()
  await ui.getByRole('button', { name: '使用扫描件', exact: true }).waitFor({ timeout: 60000 })
  assert.equal(reloads, 0, '第一次加载开发 Worker 时不能重新预打包导致整页刷新')
  await ui.getByRole('button', { name: '使用扫描件', exact: true }).click()
  console.log('开发模式通过：冷缓存首次扫描成功，未触发整页重载')

  await ui.evaluate(() => window.cancelScanTest())
  await ui.route('**/src/workers/documentScan.js*', fakeWorker)
  let uploads = 0
  await ui.route('**/api/**', route => {
    if(new URL(route.request().url()).pathname.endsWith('/files')) uploads++
    return route.fulfill({ json: { items: [], total: 0, token: 'test-only', name: 'material.jpg' } })
  })
  await ui.evaluate(() => window.showBallotTest())
  const questions = ui.locator('.cb-q')
  const select = async index => {
    const chooser = ui.waitForEvent('filechooser')
    await questions.nth(index).getByRole('button', { name: /^添加图片/ }).click()
    return chooser
  }
  const on = await select(0)
  assert.equal(on.isMultiple(), false, '开启扫描每次只能选择一张')
  const jpeg = await ui.evaluate(async () => {
    const canvas = document.createElement('canvas'); canvas.width = 40; canvas.height = 50
    return [...new Uint8Array(await (await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg'))).arrayBuffer())]
  })
  await on.setFiles({ name: 'material.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) })
  await ui.getByRole('button', { name: '使用原图', exact: true }).click()
  await questions.nth(0).getByText('已上传', { exact: true }).waitFor()
  // 按叉关掉弹窗＝取消这次选图：不该留下那一项，也不该上传原图
  const cancelled = await select(0)
  await cancelled.setFiles({ name: 'cancel.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) })
  await ui.getByRole('button', { name: '使用原图', exact: true }).waitFor()
  await ui.locator('.el-dialog__headerbtn').click()
  await ui.waitForFunction(() => !document.querySelector('.el-dialog'))
  assert.equal(await questions.nth(0).locator('.cb-image').count(), 1, '取消选图后不留下那一项')
  assert.equal(uploads, 1, '取消选图不上传原图')
  const off = await select(1)
  assert.equal(off.isMultiple(), true, '关闭扫描保持正常多选上传')
  await off.setFiles([
    { name: 'a.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) },
    { name: 'b.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) }
  ])
  await questions.nth(1).getByText('已上传', { exact: true }).first().waitFor()
  assert.equal(await ui.getByRole('button', { name: '使用原图', exact: true }).count(), 0)
  await ui.clock.install()
  await ui.evaluate(() => {
    window.cancelScanTest()
    window.originalWorkerTest = window.Worker
    window.Worker = class extends window.originalWorkerTest {
      constructor(...args) { super(...args); window.raceWorkerTest = this; this.terminate = () => {} }
    }
  })
  const delayed = await select(0)
  await delayed.setFiles({ name: 'slow-prepare.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) })
  await ui.getByRole('status', { name: '正在准备扫描', exact: true }).waitFor()
  assert.equal(await ui.locator('.scan-layout').count(), 0, '准备前不能显示选区编辑器')
  assert.equal(await ui.getByRole('button', { name: '直接上传原图', exact: true }).count(), 0)
  await ui.clock.fastForward(9900)
  assert.equal(await ui.getByRole('button', { name: '直接上传原图', exact: true }).count(), 0, '十秒内不提供跳过')
  await ui.clock.fastForward(200)
  await ui.evaluate(() => {
    document.addEventListener('pointerdown', () => {
      window.raceWorkerTest.addEventListener('message', event => { if(event.data.type==='result')window.raceReplyTest=true })
      window.raceWorkerTest.postMessage({action:'release'})
    }, {capture:true,once:true})
  })
  await ui.getByRole('button', { name: '直接上传原图', exact: true }).click()
  await ui.waitForFunction(() => window.raceReplyTest)
  await questions.nth(0).getByText('已上传', { exact: true }).last().waitFor()
  assert.equal(uploads, 4, '准备刚完成与选择原图同时发生时，只上传一次')
  assert.deepEqual(await ui.evaluate(() => window.scanStateTest()), {preparing:false,editing:false})
  await ui.evaluate(() => {
    window.originalWorkerTest.prototype.terminate.call(window.raceWorkerTest)
    window.Worker = window.originalWorkerTest
  })
  const failed = await select(0)
  await failed.setFiles({ name: 'unavailable-engine.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) })
  await questions.nth(0).getByText('已上传', { exact: true }).last().waitFor()
  await ui.waitForFunction(() => !window.scanStateTest().preparing)
  assert.equal(uploads, 5, '准备失败应直接走普通上传')
  assert.equal(await ui.locator('.scan-layout').count(), 0)
  assert.equal(await ui.locator('.el-message--error').count(), 0, '失败不额外打扰上传人')
  // 临时失败不能导致本页面以后永久跳过；普通填写和补录都逐张确认。
  for (const studentNo of ['', '20260001']) {
    await ui.evaluate(no => window.showBallotTest(no), studentNo)
    for (let i = 0; i < 2; i++) {
      const picker = await select(0)
      await picker.setFiles({ name: `retry-${studentNo}-${i}.jpg`, mimeType: 'image/jpeg', buffer: Buffer.from(jpeg) })
      await ui.locator('.scan-layout').waitFor()
      await ui.getByRole('button', { name: '使用原图', exact: true }).click()
      await ui.waitForFunction(count => document.querySelectorAll('.cb-q:first-child .cb-image').length === count, i + 1)
      await questions.nth(0).getByText('已上传', { exact: true }).nth(i).waitFor()
    }
  }
  assert.equal(uploads, 9, '临时失败后普通填写与补录的第二张也应进入扫描并正常上传')
  console.log('准备阶段通过：自动定位后再展示、十秒跳过门槛、完成与原图竞态幂等、失败无感直传')
  // 本机材料不经 /api/blob 代理，图片与文本直接复用 FileViewer。
  await ui.evaluate(bytes => window.previewFileTest('material.jpg', bytes, 'image/jpeg'), jpeg)
  await ui.locator('.file-dialog .preview-image').waitFor()
  await ui.waitForFunction(() => document.querySelector('.file-dialog .preview-image')?.naturalWidth > 0)
  await ui.locator('.file-dialog').getByRole('button', { name: '关闭', exact: true }).click()
  await ui.evaluate(() => window.previewFileTest('材料.txt', [...new TextEncoder().encode('本机材料预览验证')]))
  await ui.locator('.file-dialog').getByText('本机材料预览验证', { exact: true }).waitFor()
  await ui.locator('.file-dialog').getByRole('button', { name: '关闭', exact: true }).click()
  assert.equal(await ui.evaluate(() => window.previewFileTest('材料.zip', [1,2,3])), false)
  console.log('材料预览通过：FileViewer 首次挂载、blob 图片、文本与不支持格式的边界')
  await ui.evaluate(() => window.openCreatorTest())
  await ui.locator('.cc-q .el-select').click()
  await ui.getByRole('option', { name: '图片', exact: true }).click()
  assert.equal(await ui.locator('.cc-upload-settings').getByRole('switch').count(), 2)
  assert.equal(await ui.getByText('开启扫描处理', { exact: true }).count(), 0)
  await ui.evaluate(() => document.documentElement.classList.remove('dark'))
  await ui.setViewportSize({ width: 1280, height: 1000 })
  await ui.locator('.cc-q').screenshot({ path: '/tmp/class-oa-collection-image-settings.png' })
  await ui.setViewportSize({ width: 390, height: 844 })
  assert.ok(await ui.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  console.log('图片题通过：扫描单选与原图接受、关闭时多选直传、出卷二值开关与窄屏排版')
  await ui.close()
} finally {
  await browser?.close()
  await dev?.close()
  rmSync(devCache, { recursive: true, force: true })
  await new Promise(resolve => server.close(resolve))
}
