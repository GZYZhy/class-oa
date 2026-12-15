// 扫描资源的后台静默预加载。
//
// 只做一件事：用户打开首页 / 办件页 / 收集页 / 收集分享页时，如果这套固定版本的
// 扫描资源还完全没进过浏览器缓存，就在页面加载完成并空闲下来之后，用独立 Worker
// 慢慢把三个文件下载并校验缓存。之后真正进入扫描弹窗时直接命中缓存，不用再等十几 MB。
//
// 刻意守住的几条边界：
// - 不在启动时立刻跑：等 load 完成、再等浏览器空闲、再延迟一会儿，不和首屏抢带宽/CPU；
// - 已缓存过就什么都不做（连 Worker 都不起），不重复下载；
// - 进行中再次调用不会另起一份，也不会打断正在跑的那个；
// - 换页不停：Worker 与路由无关，只有关闭页面才会随页面一起结束；
// - 浏览器不支持、开了省流量模式、缓存不可用时直接跳过；
// - 失败 / 超时都静默忽略，不影响任何业务操作，也不会弹任何提示。
import { SCAN_ASSETS } from '@/generated/scanAssets'
import { CACHE, assetCacheKey } from './cdn'

const PRELOAD_DELAY = 2000
const RETRY_COOLDOWN = 60000

let inFlight = false
let pending = false
let allDone = false
let lastFailure = 0

function supported() {
  return Boolean(
    globalThis.Worker &&
      globalThis.WebAssembly &&
      globalThis.crypto?.subtle &&
      globalThis.OffscreenCanvas &&
      globalThis.caches
  )
}

async function allCached() {
  try {
    const cache = await globalThis.caches.open(CACHE)
    for (const asset of Object.values(SCAN_ASSETS)) {
      if (!(await cache.match(assetCacheKey(asset)))) return false
    }
    return true
  } catch {
    return false
  }
}

function schedule(run) {
  const afterLoad = () => {
    const idle = (fn) =>
      typeof globalThis.requestIdleCallback === 'function'
        ? globalThis.requestIdleCallback(fn, { timeout: 5000 })
        : setTimeout(fn, 1500)
    idle(() => setTimeout(run, PRELOAD_DELAY))
  }
  if (document.readyState === 'complete') afterLoad()
  else globalThis.addEventListener('load', afterLoad, { once: true })
}

function runPreload() {
  return new Promise((resolve) => {
    let worker
    try {
      worker = new Worker(new URL('../workers/scanPreload.js', import.meta.url), {
        type: 'module'
      })
    } catch {
      resolve(false)
      return
    }
    // 不设硬超时：弱网下 26MB 可能下很久，中途掐掉等于白下；
    // 单个镜像 12 秒无响应会由 fetchCdnAsset 自己切下一个源。
    const close = (ok) => {
      worker?.terminate()
      worker = null
      resolve(ok)
    }
    worker.onmessage = () => close(true)
    worker.onerror = () => close(false)
    try {
      worker.postMessage({ type: 'preload' })
    } catch {
      close(false)
    }
  })
}

async function maybeRun() {
  if (inFlight || allDone) return
  if (lastFailure && Date.now() - lastFailure < RETRY_COOLDOWN) return
  inFlight = true
  try {
    if (await allCached()) {
      allDone = true
      return
    }
    const ok = await runPreload()
    // 跑完再确认一次：只有三个都进了缓存才算完成，否则下次进目标页再重试
    allDone = await allCached()
    lastFailure = allDone ? 0 : Date.now()
    if (!ok) lastFailure = Date.now()
  } catch {
    lastFailure = Date.now()
  } finally {
    inFlight = false
  }
}

/** 进入目标页时调用；幂等，重复调用不会重复下载。 */
export function preloadScanAssets() {
  try {
    if (inFlight || pending || allDone) return
    if (!supported()) {
      allDone = true
      return
    }
    if (navigator.connection?.saveData) return
    pending = true
    schedule(() => {
      pending = false
      maybeRun().catch(() => {})
    })
  } catch {
    // 预加载永远不能影响页面
  }
}
