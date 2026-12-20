// 管理员签到记录：真实明细窗和 FileViewer，虚构接口与版式样本。
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
const root = fileURLToPath(new URL('..', import.meta.url))
const cache = path.join(os.homedir(), '.npm/_npx')
const modulePath = process.env.PLAYWRIGHT_MODULE || (existsSync(cache) && readdirSync(cache)
  .map(id => path.join(cache, id, 'node_modules/playwright')).find(p => existsSync(path.join(p, 'package.json'))))
const { chromium } = createRequire(import.meta.url)(modulePath || 'playwright')
const pdfPath = process.env.ATTENDANCE_PDF_SAMPLE
// 默认用后端真实渲染器生成虚构样本；也可指定现有样本，便于单独检查前端。
const pdf = pdfPath ? readFileSync(pdfPath) : execFileSync(process.env.PYTHON || 'python3', ['-c', `
import sys
from app.services.attendance_pdf_service import render_sheet
snapshot = {'title':'测试活动','activity_date':'2026-12-20','export_date':'2026-12-20','items':[{'student_no':'20260001','student_name':'演示同学','mark':'-'}]}
sys.stdout.buffer.write(render_sheet(snapshot, {}, 'R000-1234-5678'))
`], { env: { ...process.env, PYTHONPATH: path.resolve(root, '../backend'), PYTHONWARNINGS: 'ignore' } })
const server = await createServer({ root, mode: 'test', logLevel: 'error', server: { host: '127.0.0.1', port: 0 } })
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const errors = [], pdfRequests = []
  page.on('pageerror', e => errors.push(e.message))
  const rows = ['attendance', 'checkin'].map((type, index) => ({ id: index + 1, type, title: type === 'attendance' ? '志愿服务活动' : '晚自习', date: '2026-12-20', time: '2026-12-20 12:00:00', status: 'ended', total: 1, present: 1, late: 0, leave: 0, absent: 0, target_count: 1, signed_count: 1 }))
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname.endsWith('/pdf')) {
      pdfRequests.push(url.pathname + url.search)
      return route.fulfill({ contentType: 'application/pdf', body: pdf })
    }
    if (url.pathname === '/api/attendance/overview') return route.fulfill({ json: { items: rows, total: 2 } })
    if (url.pathname === '/api/attendance/1') return route.fulfill({ json: { id: 1, remark: '志愿服务活动', scope: '全班', call_date: '2026-12-20', items: [{ student_no: '20260001', student_name: '演示同学', status: 'present' }] } })
    if (url.pathname === '/api/checkins/2') return route.fulfill({ json: { id: 2, title: '晚自习', status: 'ended', finalized_at: '2026-12-20 12:00:00', attendance_record_id: 3, targets: [{ student_no: '20260001', student_name: '演示同学', status: 'present' }] } })
    return route.fulfill({ json: [] })
  })
  const base = `http://127.0.0.1:${server.httpServer.address().port}`
  // 每个角色重新挂载页面，避免旧弹窗状态影响可见性。
  for (const role of ['admin', 'committee']) {
    await page.goto(base + '/tests/fixtures/documents.html')
    await page.waitForFunction(() => window.fixtureReady)
    await page.evaluate(role => window.documentNavigateTest('/attendance', role), role)
    await page.getByRole('button', { name: '明细', exact: true }).first().waitFor()
    for (const [index, endpoint] of ['/api/attendance/1/pdf', '/api/checkins/2/pdf'].entries()) {
      await page.getByRole('button', { name: '明细', exact: true }).nth(index).click()
      const detail = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: '导出明细', exact: true }) })
      await detail.waitFor()
      const button = detail.getByRole('button', { name: '导出签到表', exact: true })
      if (role === 'admin') {
        await button.click()
        await page.waitForFunction(() => document.querySelector('.pdf-canvas')?.width > 0)
        assert.ok(pdfRequests.includes(endpoint))
        assert.ok(!pdfRequests.includes(endpoint + '?download=1'))
        const viewer = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: '下载', exact: true }) })
        await Promise.all([
          page.waitForResponse(r => r.url().endsWith(endpoint + '?download=1')),
          viewer.getByRole('button', { name: '下载', exact: true }).click()
        ])
        await viewer.getByRole('button', { name: 'Close this dialog' }).click()
      } else {
        assert.equal(await button.count(), 0)
      }
      await detail.getByRole('button', { name: '关闭', exact: true }).click()
    }
  }
  assert.deepEqual(errors, [])
  console.log('考勤 PDF 浏览器检查通过：管理员入口、班委隐藏、先预览后下载（点名与签到）')
} finally {
  await browser?.close()
  await server.close()
}
