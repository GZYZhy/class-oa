import { ref } from 'vue'
import { enhanceFile, canScanPhoto } from '@/utils/imageWhiten'

/**
 * 上传材料的本机扫描确认与原图回退。
 *
 * 请假证明、行驶证、证明依据选择图片后进入扫描弹窗，确认处理或直接使用原图。
 * 原图始终保留；用户看着缩略图觉得不对时仍能切回去。切回去
 * 用的是**没处理也没压缩**的那一份，不是处理过的残次品。
 *
 * 后端扫描 API 只作兼容保留，页面不自动调用后端兜底。
 *
 * 一个实例管一个文件。多文件的页面（证明依据最多 5 个）就一个文件一个实例，
 * 别想着用一个实例管一堆 —— 那样就没法逐张切了。
 */
export function useWhitenFile() {
  /** 原始文件，压缩之前的那份 */
  const origin = ref(null)
  /** 提亮结果；null 表示没提亮（不是图片、格式保守跳过、或者服务端处理失败） */
  const whitened = ref(null)
  /** 用户当前选的是不是提亮版 */
  const useWhiten = ref(false)
  /** 正在跑提亮 */
  const whitening = ref(false)
  let generation = 0

  function reset() {
    generation++
    whitening.value = false
    origin.value = null
    whitened.value = null
    useWhiten.value = false
  }

  /**
   * 收下一个文件并尝试提亮
   *
   * @param {File} file 原始文件
   * @param {string} strength 档位：黑白单据用 normal，彩色证件（行驶证、带红章的
   *   证明材料）必须用 preserve，否则底色和印章会被当阴影一起压白
   * @param {Function} [onProgress] 送图进度 (loaded, total)，给页面上那行「正在处理」用
   * @returns {Promise<File|null>} 当下该用哪一份（提亮成功就是提亮版，否则原图）；
   *   用户按叉 / Esc 取消选图时返回 null，调用方要把这份文件从列表里撤掉
   */
  async function accept(file, strength = 'normal', onProgress) {
    reset()
    const current = generation
    origin.value = file
    if (!canScanPhoto(file)) return file
    whitening.value = true
    try {
      const result = await enhanceFile(file, strength, onProgress)
      if (current !== generation) return file
      if (!result) {
        // 取消选图：不留这次的选择，也不退回原图
        reset()
        return null
      }
      if (result !== file) {
        whitened.value = result
        useWhiten.value = true
        return result
      }
      return file
    } finally {
      if (current === generation) whitening.value = false
    }
  }

  /** 按当前开关状态取源文件；origin 丢了就退回传进来的兜底 */
  function source(fallback = null) {
    if (useWhiten.value && whitened.value) return whitened.value
    return origin.value || fallback
  }

  return { origin, whitened, useWhiten, whitening, accept, source, reset }
}
