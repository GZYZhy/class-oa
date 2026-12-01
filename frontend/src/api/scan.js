import request, { progressHandler } from '@/utils/request'

/**
 * 扫描件处理接口（后端 api/scan.py）
 *
 * 两个接口返回的都是 image/jpeg 二进制，不是 JSON，所以这里必须声明
 * `responseType: 'blob'`；否则 axios 会把 JPEG 字节当文本解，拿到一串乱码。
 * 请求拦截器认 blob 会顺手把超时放宽到 5 分钟（见 utils/request.js）。
 */

/**
 * 只白化不裁边：把光照不匀的纸面压平，不动几何
 *
 * @param {File|Blob} file 原始照片
 * @param {string} strength light / normal / strong / preserve
 * @param {Function} [onProgress] 送图进度 (loaded, total)——服务端算的时候没有进度，
 *   这一段只反映「这张图传上去没有」，但足够让用户知道没卡死
 * @returns {Promise<Blob>} JPEG
 */
export function whitenImage(file, strength = 'normal', onProgress) {
  const form = new FormData()
  form.append('file', file)
  return request({
    url: '/scan/whiten',
    method: 'post',
    params: { strength },
    data: form,
    headers: { 'Content-Type': 'multipart/form-data' },
    responseType: 'blob',
    onUploadProgress: progressHandler(onProgress)
  })
}

/**
 * 裁边 + 白化：先从背景里找出纸面并做透视矫正，再压平光照
 *
 * 办件材料（请假证明、行驶证、证明依据）用这个：桌面背景、倾斜角度都会一并处理，
 * 交上去的材料看着像扫描件。裁错了还有「切回原图」的口子，不影响提交。
 *
 * @param {File|Blob} file 原始照片
 * @param {string} strength light / normal / strong / preserve
 * @param {boolean} crop 传 false 就和 whitenImage 一样只提亮
 * @returns {Promise<Blob>} JPEG
 */
export function enhanceImage(file, strength = 'normal', crop = true, onProgress) {
  const form = new FormData()
  form.append('file', file)
  return request({
    url: '/scan/enhance',
    method: 'post',
    params: { strength, crop },
    data: form,
    headers: { 'Content-Type': 'multipart/form-data' },
    responseType: 'blob',
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 可用的白化档位，前端下拉用（结果会缓存，不必每页都问一次） */
export function fetchStrengths() {
  return request({ url: '/scan/strengths', method: 'get' })
}
