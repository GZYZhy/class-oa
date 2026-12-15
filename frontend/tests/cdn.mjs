import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { CDN_HOSTS, fetchCdnAsset } from '../src/utils/cdn.js'

const originalFetch = globalThis.fetch
const payload = new TextEncoder().encode('锁定版本资源')
const asset = {
  path: '/npm/example@1.0.0/file.bin', bytes: payload.length,
  integrity: 'sha384-' + createHash('sha384').update(payload).digest('base64')
}
let calls = []
try {
  globalThis.fetch = async (url) => {
    calls.push(new URL(url).hostname)
    return new Response(calls.length === 1 ? new Uint8Array(payload.length) : payload)
  }
  assert.deepEqual(new Uint8Array(await fetchCdnAsset(asset)), payload)
  assert.deepEqual(calls, CDN_HOSTS.slice(0, 2), '完整性不符必须切换镜像，不能执行坏内容')

  calls = []
  globalThis.fetch = async (url) => { calls.push(new URL(url).hostname); return new Response('', { status: 503 }) }
  await assert.rejects(fetchCdnAsset(asset), /无法加载/)
  assert.deepEqual(calls, [...CDN_HOSTS], '最后一个源必须是 jsDelivr')

  calls = []
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(fetchCdnAsset(asset, { signal: controller.signal }))
  assert.equal(calls.length, 0, '取消后不能继续请求镜像')

  globalThis.fetch = async (url, { signal }) => {
    calls.push(new URL(url).hostname)
    if (calls.length > 1) return new Response(payload)
    return new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('超时'))))
  }
  assert.deepEqual(new Uint8Array(await fetchCdnAsset(asset, { idleTimeout: 10 })), payload)
  assert.equal(calls.length, 2, '无响应的源应超时切换')
  console.log('CDN 检查通过：五源顺序、内容篡改、全部失败、超时与取消')
} finally { globalThis.fetch = originalFetch }
