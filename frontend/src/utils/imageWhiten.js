import { enhanceImage, whitenImage } from '@/api/scan'
import { compressImage } from './imageCompress'

/**
 * 上传前的图片提亮
 *
 * 白化是「锦上添花」，所以这里的约定是：**失败就返回 null，绝不抛**。
 * 服务端解不开这张图（HEIC 之类）、网络抖一下、接口超时 —— 调用方拿 null
 * 继续用原图上传即可。不能因为美化失败让用户交不了作业。
 */

/** 白化后的文件名：统一 .jpg，因为服务端出的是 JPEG */
function jpegName(file) {
  const base = (file.name || 'photo').replace(/\.[^./\\]+$/, '')
  return `${base || 'photo'}.jpg`
}

/**
 * 送去服务端之前先在本机压到长边 2000
 *
 * 手机原图 5~8MB，整张往返一趟要十几秒；服务端解码和算法也按像素数走，4000px
 * 的原图算完再被压回 2000px，等于白算一遍。压过之后最终库存的尺寸不变，看着
 * 也不会更糊。
 *
 * 已经压过的（compressImage 打的 __compressed 标记）原样返回，不重复解码。
 */
async function shrink(file) {
  if (!file || !(file.type || '').startsWith('image/')) return file
  return compressImage(file)
}

/**
 * 把一张图送去白化
 *
 * @param {File|Blob} file 原始图片
 * @param {string} strength light / normal / strong / preserve
 * @param {Function} [onProgress] 送图进度 (loaded, total)
 * @returns {Promise<File|null>} 白化后的 JPEG 文件；失败返回 null
 */
export async function whitenFile(file, strength = 'normal', onProgress) {
  try {
    const blob = await whitenImage(await shrink(file), strength, onProgress)
    if (!blob || !blob.size) return null
    return new File([blob], jpegName(file), { type: 'image/jpeg' })
  } catch (error) {
    console.warn('扫描件处理失败，改用原图：', error)
    return null
  }
}

/**
 * 把一张图送去「裁边 + 白化」（办件材料用）
 *
 * 和 whitenFile 只是走的接口不同：那个只压背景不动几何，这个会先找纸边、做透视
 * 矫正再切掉外面的桌面。失败同样返回 null，让调用方退回原图。
 *
 * @param {File|Blob} file 原始图片
 * @param {string} strength light / normal / strong / preserve
 * @param {Function} [onProgress] 送图进度 (loaded, total)
 * @returns {Promise<File|null>} 处理后的 JPEG 文件；失败返回 null
 */
export async function enhanceFile(file, strength = 'normal', onProgress) {
  try {
    const blob = await enhanceImage(await shrink(file), strength, true, onProgress)
    if (!blob || !blob.size) return null
    return new File([blob], jpegName(file), { type: 'image/jpeg' })
  } catch (error) {
    console.warn('扫描件裁边处理失败，改用原图：', error)
    return null
  }
}

/**
 * 白化结果转成可预览的 blob URL
 *
 * 调用方负责在组件卸载/重新选择时 revoke，否则一个页面选十张图就漏十个 URL。
 */
export function previewUrl(file) {
  return file ? URL.createObjectURL(file) : ''
}

/** 确实会改动像素吗？PNG/WebP 也走同一条路，所以直接看是不是图片 */
export function isImageFile(file) {
  return !!file && (file.type || '').startsWith('image/')
}

/**
 * 这张图该不该送去提亮
 *
 * 只放行实拍常见的不透明格式。PNG / WebP / GIF 可能是**透明底的电子签名**，
 * 而服务端 `_decode` 里那句 `convert("RGB")` 会把透明像素填成黑 —— 送进去
 * 等于把一张好图变成一张黑底废图。这类直接放过，原样上传也是对的。
 *
 * 用在「不给用户选择、直接接入」的地方（签字图）；有开关的场景不需要这么保守，
 * 用户自己会看着缩略图决定。
 */
export function shouldWhitenPhoto(file) {
  return ['image/jpeg', 'image/jpg', 'image/pjpeg', 'image/bmp'].includes(file?.type || '')
}

/**
 * 只需要图片提亮的场景（签字图这类「直接接入、不给选择」的地方）用这个
 *
 * 与 whitenFile 的唯一区别：它保证**一定**返回一个 File，失败时就是原文件本身。
 * 这样调用点不用写 `whitened || file`，少一处忘记兜底的机会。
 */
export async function whitenOrOriginal(file, strength = 'normal', onProgress) {
  if (!isImageFile(file)) return file
  return (await whitenFile(file, strength, onProgress)) || file
}
