/** 仅加载清单中的固定版本资源；各镜像共用摘要，校验失败绝不降低要求。 */
export const CDN_HOSTS = Object.freeze([
  'cdn.jsdmirror.com',
  'cdn.jsdmirror.cn',
  'cdn.bring.cool',
  'jsd.onmicrosoft.cn',
  'cdn.jsdelivr.net'
])
const CACHE = 'class-oa-verified-cdn-v1'

export async function verifyAsset(data, asset) {
  if (data.byteLength !== asset.bytes) throw new Error('资源大小校验失败')
  const digest = await crypto.subtle.digest('SHA-384', data)
  const hash = btoa(String.fromCharCode(...new Uint8Array(digest)))
  if (`sha384-${hash}` !== asset.integrity) throw new Error('资源完整性校验失败')
  return data
}

export async function fetchCdnAsset(asset, { signal, onProgress, idleTimeout = 12000 } = {}) {
  if (!asset.path.startsWith('/npm/') || !asset.integrity.startsWith('sha384-')) {
    throw new Error('无效的资源清单')
  }
  const key = `https://${CDN_HOSTS[0]}${asset.path}`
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
    try {
      const response = await fetch(`https://${host}${asset.path}`, {
        signal: controller.signal, credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error'
      })
      if (!response.ok) throw new Error(`资源下载失败：${response.status}`)
      const reader = response.body.getReader()
      const chunks = []
      let loaded = 0
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        keepAlive()
        loaded += value.length
        if (loaded > asset.bytes) { await reader.cancel(); throw new Error('资源大小超出清单') }
        chunks.push(value)
        onProgress?.(loaded, asset.bytes)
      }
      const data = new Uint8Array(loaded)
      let offset = 0
      for (const chunk of chunks) { data.set(chunk, offset); offset += chunk.length }
      const verified = await verifyAsset(data.buffer, asset)
      signal?.throwIfAborted()
      try { await cache?.put(key, new Response(verified)) } catch { /* 缓存只是优化 */ }
      return verified
    } catch (e) {
      if (signal?.aborted) throw e
    } finally {
      clearTimeout(timer)
      signal?.removeEventListener('abort', abort)
    }
  }
  throw new Error('扫描资源暂时无法加载，请使用原图或稍后重试')
}
