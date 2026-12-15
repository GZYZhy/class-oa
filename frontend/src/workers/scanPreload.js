// 后台静默预下载扫描资源：只为把校验通过的字节放进 Cache API，之后真正扫描时直接命中。
// 放在独立 Worker 里跑：大文件拼接与校验不在主线程干，页面任何交互都不受影响。
// 任何一个资源失败都静默跳过，绝不影响业务操作。
// 每下一个文件前等显式下载（用户真的在传图）结束，不抢它的带宽。
// 这个 Worker 与路由无关：换页不会停，只有关闭页面才会随页面一起结束。
import { fetchCdnAsset, waitForExplicitDownloads } from '../utils/cdn'
import { SCAN_ASSETS } from '../generated/scanAssets'

self.onmessage = async () => {
  for (const asset of Object.values(SCAN_ASSETS)) {
    try {
      await waitForExplicitDownloads()
    } catch {
      /* 拿不到锁就按没有显式下载处理 */
    }
    try {
      await fetchCdnAsset(asset)
    } catch {
      // 预热失败不提示、不重试：用户真正要用时仍会按原有流程下载并校验
    }
  }
  self.postMessage({ type: 'done' })
}
