// 隔离浏览器验证：真实 Vue 表单与审核页，接口仅使用虚构数据。
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { existsSync, readdirSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
const root = fileURLToPath(new URL('..', import.meta.url))
const cache = path.join(os.homedir(), '.npm/_npx')
const modulePath = process.env.PLAYWRIGHT_MODULE || (existsSync(cache) && readdirSync(cache)
  .map(id => path.join(cache, id, 'node_modules/playwright')).find(p => existsSync(path.join(p, 'package.json'))))
const { chromium } = createRequire(import.meta.url)(modulePath || 'playwright')
const server = await createServer({ root, mode: 'test', logLevel: 'error', server: { host: '127.0.0.1', port: 0 } })
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  const errors = [], requests = []
  const pixel = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=', 'base64')
  const leaveCommon = { status: 'pending', leave_type: '事假', reason: '竞赛参赛', start_at: '2026-12-18 08:00:00', end_at: '2026-12-19 08:00:00', created_at: '2026-12-17 12:00:00', has_proof: true, proof_original_name: '参赛通知.png' }
  const leaves = [
    { ...leaveCommon, batch_no: '', count: 1, ids: [11], members: [{ id: 11, student_name: '甲同学', student_no: '20260001' }] },
    { ...leaveCommon, batch_no: 'batch-test', proxy_by_name: '班委', count: 2, ids: [21, 22], members: [{ id: 21, student_name: '乙同学', student_no: '20260002' }, { id: 22, student_name: '丙同学', student_no: '20260003' }] }
  ]
  const vehicle = { id: 31, student_name: '甲同学', student_no: '20260001', brand: '演示车辆', plate_number: '京A12345', status: 'pending', license_original_name: '行驶证.png', license_raw_name: '行驶证原图.png', created_at: '2026-12-17 12:00:00' }
  page.on('pageerror', error => { errors.push(error.message); console.error(error.message) })
  page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
  let row
  const certificate = { id: 3, kind: 'certificate', student_name: '演示同学', student_no: '20260001', title: '在校证明', recipient: '示例单位', attachments: [], results: [], status: 'approved', created_at: '2026-12-17 12:00:00' }
  await page.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    requests.push(`${method} ${url.pathname}`)
    if (url.pathname === '/api/leaves/batches') return route.fulfill({ json: { items: leaves } })
    if (url.pathname === '/api/ev-passes') return route.fulfill({ json: [vehicle] })
    if (/\/proof\/admin$|\/license\/admin$/.test(url.pathname)) return route.fulfill({ contentType: 'image/png', body: pixel })
    if (url.pathname === '/api/leaves/11/accept') return route.fulfill({ json: {} })
    const data = () => route.fulfill({ json: row })
    if (url.pathname === '/api/badges') return route.fulfill({ json: { review_tabs: { submission: row?.status === 'pending' ? 1 : 0 } } })
    if (url.pathname === '/api/submissions' && method === 'POST') {
      const body = request.postData()
      assert.match(body, /竞赛报名材料报送与盖章/)
      assert.match(body, /xx学院学生工作部/)
      row = { id: 2, kind: 'submission', student_name: '演示同学', student_no: '20260001', title: '竞赛报名材料报送与盖章', recipient: 'xx学院学生工作部', content: '报名表需加盖学院公章，一式两份', extra_request: '月底前办好', attachments: [], results: [], status: 'pending', created_at: '2026-12-18 12:00:00' }
      return data()
    }
    if (url.pathname === '/api/submissions' || url.pathname === '/api/submissions/my') return route.fulfill({ json: row ? [row] : [] })
    if (url.pathname === '/api/certificates' || url.pathname === '/api/certificates/my') return route.fulfill({ json: [certificate] })
    if (url.pathname.endsWith('/accept')) { row.status = 'accepted'; return data() }
    if (url.pathname.endsWith('/approve')) { row.status = 'approved'; return data() }
    if (url.pathname.endsWith('/results') && method === 'POST') {
      const target = url.pathname.startsWith('/api/certificates/') ? certificate : row
      target.results.push({ index: target.results.length, name: '盖章材料.pdf', size: 100 })
      return route.fulfill({ json: target })
    }
    return route.fulfill({ json: [] })
  })
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/tests/fixtures/documents.html`)
  await page.waitForFunction(() => window.fixtureReady)
  await page.evaluate(() => window.documentNavigateTest('/submission'))
  for (const name of ['报送事项', '报送单位', '描述与要求', '备注']) await page.locator('.el-form-item__label', { hasText: name }).waitFor()
  await page.getByPlaceholder('如：大学生数学建模竞赛报名材料报送与盖章').fill('竞赛报名材料报送与盖章')
  await page.getByPlaceholder('如：xx学院学生工作部').fill('xx学院学生工作部')
  await page.getByPlaceholder(/^请说明报送材料/).fill('报名表需加盖学院公章，一式两份')
  await page.getByPlaceholder(/^如：需盖章两份/).fill('月底前办好')
  await page.getByText('我确认信息真实有效，提交前已与班委联系', { exact: true }).click()
  assert.equal(await page.getByRole('checkbox').isChecked(), true)
  await page.getByRole('button', { name: '提交申请', exact: true }).click()
  await page.getByRole('cell', { name: '竞赛报名材料报送与盖章', exact: true }).waitFor()
  await page.evaluate(() => window.documentNavigateTest('/review?tab=submission', 'admin'))
  await page.getByRole('button', { name: '上传范本', exact: true }).waitFor()
  assert.equal(await page.getByRole('button', { name: '上传依据', exact: true }).count(), 0)
  await page.getByRole('button', { name: '详情', exact: true }).click()
  const detail = page.getByRole('dialog', { name: '报送盖章申请详情' })
  await detail.waitFor()
  for (const label of ['报送事项', '报送单位', '描述与要求', '备注']) assert.ok((await detail.textContent()).includes(label))
  await detail.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('button', { name: '受理', exact: true }).click()
  await page.getByRole('button', { name: '撤回受理', exact: true }).waitFor()
  await page.getByRole('button', { name: '通过', exact: true }).click()
  const confirm = page.getByRole('dialog', { name: '审批确认' })
  assert.match(await confirm.textContent(), /报送盖章/)
  await confirm.getByRole('button', { name: '通过', exact: true }).click()
  const upload = page.getByRole('dialog', { name: '上传报送材料成品' })
  await upload.waitFor()
  await upload.getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: '上传成品', exact: true }).click()
  await upload.waitFor()
  // 选择后取消，再次打开必须清除上一轮待上传文件。
  await upload.locator('input[type=file]').setInputFiles({ name: '撤回.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') })
  await upload.getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: '上传成品', exact: true }).click()
  assert.equal(await upload.locator('.el-upload-list__item').count(), 0)
  await upload.locator('input[type=file]').setInputFiles({ name: '盖章材料.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') })
  await upload.getByRole('button', { name: '上传', exact: true }).click()
  await upload.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: '查看成品', exact: true }).waitFor()
  await page.getByRole('button', { name: '管理成品', exact: true }).click()
  await upload.getByRole('button', { name: '删除', exact: true }).waitFor()
  await upload.getByRole('button', { name: '取消', exact: true }).click()
  await page.screenshot({ path: '/tmp/class-oa-submission-review-mobile.png', fullPage: true })
  await page.evaluate(() => window.documentNavigateTest('/certificate', 'student'))
  await page.getByPlaceholder('如：在读证明 / 实习介绍信').waitFor()
  assert.equal(await page.getByPlaceholder('如：xx学院学生工作部').count(), 0)
  // 证明开具的既有已通过记录，也能从列表重新进入上传与管理。
  await page.evaluate(() => window.documentNavigateTest('/review?tab=certificate', 'admin'))
  await page.getByRole('button', { name: '上传成品', exact: true }).click()
  const certificateUpload = page.getByRole('dialog', { name: '上传成品证明' })
  await certificateUpload.locator('input[type=file]').setInputFiles({ name: '证明.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') })
  await certificateUpload.getByRole('button', { name: '上传', exact: true }).click()
  await certificateUpload.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: '管理成品', exact: true }).click()
  await certificateUpload.getByRole('button', { name: '删除', exact: true }).waitFor()
  await certificateUpload.getByRole('button', { name: '取消', exact: true }).click()
  await page.evaluate(() => window.documentNavigateTest('/certificate', 'student'))
  await page.evaluate(() => window.documentNavigateTest('/review?tab=leave', 'admin'))
  const leaveRows = page.locator('.el-tab-pane:visible .el-table__body .el-table__row')
  await leaveRows.nth(1).waitFor()
  assert.equal(await page.getByRole('button', { name: '证明材料', exact: true }).count(), 0)
  await leaveRows.nth(0).getByRole('button', { name: '详情', exact: true }).click()
  const leaveDetail = page.getByRole('dialog', { name: '请假申请详情' })
  await leaveDetail.waitFor()
  assert.ok(!(await leaveDetail.textContent()).includes('成员详情'))
  await leaveDetail.getByRole('button', { name: '参赛通知.png', exact: true }).click()
  const proof = page.getByRole('dialog', { name: '请假证明材料' })
  await proof.locator('img').waitFor()
  await proof.locator('.el-dialog__headerbtn').click()
  await leaveDetail.getByRole('button', { name: '关闭', exact: true }).click()
  await leaveRows.nth(1).getByRole('button', { name: '详情', exact: true }).click()
  await leaveDetail.getByText('成员详情（2 人）', { exact: true }).waitFor()
  assert.match(await leaveDetail.textContent(), /乙同学.*20260002.*丙同学.*20260003/s)
  await leaveDetail.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('tab', { name: '电动车通行证', exact: true }).click()
  await page.getByRole('button', { name: '详情', exact: true }).click()
  const evDetail = page.getByRole('dialog', { name: '电动车通行证申请详情' })
  await evDetail.waitFor()
  assert.match(await evDetail.textContent(), /演示车辆.*京A12345/s)
  await evDetail.getByRole('button', { name: '复印件', exact: true }).click()
  await page.getByRole('menuitem', { name: '扫描处理图', exact: true }).waitFor()
  await page.getByRole('menuitem', { name: '原图', exact: true }).waitFor()
  await evDetail.locator('.detail-header').click()
  await evDetail.getByRole('button', { name: '行驶证', exact: true }).click()
  const license = page.getByRole('dialog', { name: '电动车行驶证', exact: true })
  await license.locator('img').waitFor()
  await license.locator('.el-dialog__headerbtn').click()
  await evDetail.getByRole('button', { name: '关闭', exact: true }).click()
  await page.evaluate(() => window.documentNavigateTest('/review?tab=evpass', 'committee'))
  await page.getByRole('button', { name: '详情', exact: true }).click()
  await evDetail.waitFor()
  assert.equal(await evDetail.getByRole('button', { name: '复印件', exact: true }).count(), 0)
  assert.ok(requests.includes('POST /api/submissions/2/results'))
  assert.ok(requests.includes('POST /api/certificates/3/results'))
  assert.ok(!requests.includes('POST /api/certificates/2/results'))
  assert.deepEqual(errors, [])
  console.log('办件浏览器验证通过：两类成品上传与重新打开管理、取消后清空选图、详情预览和班委权限')
} finally { await browser?.close(); await server.close() }
