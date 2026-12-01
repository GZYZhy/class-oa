import { ref } from 'vue'
import { enhanceFile, shouldWhitenPhoto } from '@/utils/imageWhiten'

/**
 * 「默认裁边 + 提亮，但留一个切回原图的口子」
 *
 * 请假证明、行驶证、证明依据都是这个模式：选完图先自动跑一遍处理，同时把原图
 * 留着；用户看着缩略图觉得不对（纸边没找对、裁掉了内容），随时能切回去。切回去
 * 用的是**没处理也没压缩**的那一份，不是处理过的残次品。
 *
 * 走的是带裁边的 /scan/enhance：办件材料交上去要像扫描件，桌面背景和倾斜角度
 * 一并处理掉，只压背景不够。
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

  function reset() {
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
   * @returns {Promise<File>} 当下该用哪一份（提亮成功就是提亮版，否则原图）
   */
  async function accept(file, strength = 'normal', onProgress) {
    reset()
    origin.value = file
    // PNG/WebP/GIF 可能是透明底电子签名，送进服务端会变成黑底，这里直接放过。
    // 注意判断的是**原始文件**的类型：enhanceFile 内部会先压成 JPEG，压过之后
    // 就分不出是不是透明底了
    if (!shouldWhitenPhoto(file)) return file
    whitening.value = true
    try {
      const result = await enhanceFile(file, strength, onProgress)
      if (result) {
        whitened.value = result
        useWhiten.value = true
        return result
      }
      return file
    } finally {
      whitening.value = false
    }
  }

  /** 按当前开关状态取源文件；origin 丢了就退回传进来的兜底 */
  function source(fallback = null) {
    if (useWhiten.value && whitened.value) return whitened.value
    return origin.value || fallback
  }

  return { origin, whitened, useWhiten, whitening, accept, source, reset }
}
