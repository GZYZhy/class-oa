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
  page.on('pageerror', error => { errors.push(error.message); console.error(error.message) })
  page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
  let row
  await page.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    requests.push(`${method} ${url.pathname}`)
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
    if (url.pathname === '/api/certificates' || url.pathname === '/api/certificates/my') return route.fulfill({ json: [] })
    if (url.pathname.endsWith('/accept')) { row.status = 'accepted'; return data() }
    if (url.pathname.endsWith('/approve')) { row.status = 'approved'; return data() }
    if (url.pathname.endsWith('/results') && method === 'POST') { row.results = [{ index: 0, name: '盖章材料.pdf', size: 100 }]; return data() }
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
  await upload.locator('input[type=file]').setInputFiles({ name: '盖章材料.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') })
  await upload.getByRole('button', { name: '上传', exact: true }).click()
  await upload.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: '查看成品', exact: true }).waitFor()
  await page.screenshot({ path: '/tmp/class-oa-submission-review-mobile.png', fullPage: true })
  await page.evaluate(() => window.documentNavigateTest('/certificate', 'student'))
  await page.getByPlaceholder('如：在读证明 / 实习介绍信').waitFor()
  assert.equal(await page.getByPlaceholder('如：xx学院学生工作部').count(), 0)
  assert.ok(requests.includes('POST /api/submissions/2/results'))
  assert.ok(!requests.some(item => /^POST \/api\/certificates/.test(item)))
  assert.deepEqual(errors, [])
  console.log('文书浏览器验证通过：报送表单、独立接口、审核详情、受理审批、成品上传、返回证明表单')
} finally { await browser?.close(); await server.close() }
