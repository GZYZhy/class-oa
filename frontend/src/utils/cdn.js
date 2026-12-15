/** 仅加载清单中的固定版本资源；各镜像共用摘要，校验失败绝不降低要求。 */
export const CDN_HOSTS = Object.freeze([
  'cdn.jsdmirror.com',
  'cdn.jsdmirror.cn',
  'cdn.bring.cool',
  'jsd.onmicrosoft.cn',
  'cdn.jsdelivr.net'
])
export const CACHE = 'class-oa-verified-cdn-v1'

/** 缓存 key 统一取首个镜像的地址：以后镜像顺序换了，旧缓存仍能命中 */
export function assetCacheKey(asset) {
  return `https://${CDN_HOSTS[0]}${asset.path}`
}

// ---------- 跨 Worker 协调：同一资源只下载一次，等待方共享进度 ----------
//
// 预加载 Worker 和扫描 Worker 是两个独立的运行环境，各自一份模块实例，
// Cache API 只有「下载并校验完成」后才写进去。没有协调的话：
//   · 预加载下到一半、用户开始传图 → 扫描 Worker 查缓存没命中，又会从头下一个；
//   · 两边同时预载同一文件 → 两份流量。
// 这里用 Web Locks 按资源路径互斥「查缓存→下载→校验→写缓存」的全过程，
// 用 BroadcastChannel 把正在下载的进度发给等待方；显式下载（用户真的在传图）
// 另外持一把共享锁，「后台预加载」每下一个文件前要等这把锁空闲（显式下载优先）。
const LOCK_PREFIX = 'class-oa-scan-asset:'
const EXPLICIT_LOCK = 'class-oa-scan-explicit'
const CHANNEL_NAME = 'class-oa-scan-assets'

let channel // undefined = 还没探测；null = 不可用
const activeDownloads = new Map() // path -> { loaded, total }，只有下载方写入
const progressListeners = new Map() // path -> Set<fn>，只有等待方写入

function getChannel() {
  if (channel !== undefined) return channel
  channel = null
  // 没有 Web Locks 时（例如 Node 测试环境）不需要协调，也就不开频道，
  // 免得 BroadcastChannel 句柄把进程挂住不退出
  if (!globalThis.navigator?.locks?.request) return null
  try {
    if (typeof BroadcastChannel === 'function') {
      const ch = new BroadcastChannel(CHANNEL_NAME)
      ch.addEventListener('message', ({ data }) => {
        if (!data || typeof data.path !== 'string') return
        if (data.type === 'snapshot-request') {
          const current = activeDownloads.get(data.path)
          if (current) ch.postMessage({ type: 'snapshot', path: data.path, ...current })
        } else if (data.type === 'progress' || data.type === 'snapshot') {
          const set = progressListeners.get(data.path)
          if (set) for (const fn of set) fn(data.loaded, data.total)
        }
      })
      ch.unref?.()
      channel = ch
    }
  } catch {
    channel = null
  }
  return channel
}

function publishProgress(path, loaded, total) {
  activeDownloads.set(path, { loaded, total })
  try {
    getChannel()?.postMessage({ type: 'progress', path, loaded, total })
  } catch {
    /* 广播失败不影响下载 */
  }
}

function watchProgress(path, onProgress) {
  if (typeof onProgress !== 'function') return () => {}
  const ch = getChannel()
  if (!ch) return () => {}
  let set = progressListeners.get(path)
  if (!set) progressListeners.set(path, (set = new Set()))
  set.add(onProgress)
  try {
    ch.postMessage({ type: 'snapshot-request', path })
  } catch {
    /* 忽略 */
  }
  return () => {
    set.delete(onProgress)
    if (!set.size) progressListeners.delete(path)
  }
}

/**
 * 后台预加载在每个文件开始前调用：等所有显式下载（用户真的在传图）结束。
 * 显式下载自己持有共享锁，不会被这里打断。
 */
export async function waitForExplicitDownloads() {
  const locks = globalThis.navigator?.locks
  if (!locks?.request) return
  try {
    await locks.request(EXPLICIT_LOCK, { mode: 'exclusive' }, () => {})
  } catch {
    /* 拿不到锁就按没有显式下载处理，不拖住预加载 */
  }
}

export async function verifyAsset(data, asset) {
  if (data.byteLength !== asset.bytes) throw new Error('资源大小校验失败')
  const digest = await crypto.subtle.digest('SHA-384', data)
  const hash = btoa(String.fromCharCode(...new Uint8Array(digest)))
  if (`sha384-${hash}` !== asset.integrity) throw new Error('资源完整性校验失败')
  return data
}

export async function fetchCdnAsset(asset, { signal, onProgress, idleTimeout = 12000, explicit = false } = {}) {
  if (!asset.path.startsWith('/npm/') || !asset.integrity.startsWith('sha384-')) {
    throw new Error('无效的资源清单')
  }
  const key = assetCacheKey(asset)
  const download = () => downloadAsset(asset, key, { signal, onProgress, idleTimeout })
  const locks = globalThis.navigator?.locks
  if (!locks?.request) return download()

  // 等锁期间（别的 Worker 正在下同一个资源）把对方广播的进度转给自己的 onProgress，
  // 进度条不会从 0 重新开始。
  let stopWatch = watchProgress(asset.path, onProgress)
  const finish = () => {
    stopWatch()
    stopWatch = () => {}
  }
  try {
    return await locks.request(LOCK_PREFIX + asset.path, { mode: 'exclusive' }, async () => {
      finish()
      const run = () => download()
      // 显式下载期间持有共享锁：后台预加载会等它结束再继续下一个文件
      if (explicit) return locks.request(EXPLICIT_LOCK, { mode: 'shared' }, run)
      return run()
    })
  } finally {
    finish()
  }
}

async function downloadAsset(asset, key, { signal, onProgress, idleTimeout }) {
  let cache
  try {
    cache = await globalThis.caches?.open(CACHE)
    const saved = await cache?.match(key)
    if (saved) {
      try {
        const data = await verifyAsset(await saved.arrayBuffer(), asset)
        signal?.throwIfAborted()
        onProgress?.(asset.bytes, asset.bytes)
        return data
      } catch (e) {
        if (signal?.aborted) throw e
        await cache.delete(key)
      }
    }
  } catch (e) {
    if (signal?.aborted) throw e
    // 隐私浏览、缓存额度不足均不妨碍正常下载。
  }
  for (const host of CDN_HOSTS) {
    signal?.throwIfAborted()
    const controller = new AbortController()
    const abort = () => controller.abort()
    signal?.addEventListener('abort', abort, { once: true })
    let timer
    const keepAlive = () => {
      clearTimeout(timer)
      timer = setTimeout(abort, idleTimeout)
    }
    keepAlive()
    let broadcasting = false
    try {
      const response = await fetch(`https://${host}${asset.path}`, {
        signal: controller.signal, credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error'
      })
      if (!response.ok) throw new Error(`资源下载失败：${response.status}`)
      const reader = response.body.getReader()
      const chunks = []
      let loaded = 0
      broadcasting = true
      publishProgress(asset.path, 0, asset.bytes)
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        keepAlive()
        loaded += value.length
        if (loaded > asset.bytes) { await reader.cancel(); throw new Error('资源大小超出清单') }
        chunks.push(value)
        publishProgress(asset.path, loaded, asset.bytes)
        onProgress?.(loaded, asset.bytes)
      }
      const data = new Uint8Array(loaded)
      let offset = 0
      for (const chunk of chunks) { data.set(chunk, offset); offset += chunk.length }
      const verified = await verifyAsset(data.buffer, asset)
      signal?.throwIfAborted()
      try { await cache?.put(key, new Response(verified)) } catch { /* 缓存只是优化 */ }
      onProgress?.(asset.bytes, asset.bytes)
      return verified
    } catch (e) {
      if (signal?.aborted) throw e
    } finally {
      clearTimeout(timer)
      signal?.removeEventListener('abort', abort)
      if (broadcasting) activeDownloads.delete(asset.path)
    }
  }
  throw new Error('扫描资源暂时无法加载，请使用原图或稍后重试')
}
