import { requestDocumentScan } from './documentScan'

/** 后端扫描接口继续保留；页面扫描只在浏览器处理，失败或取消返回 null。 */
export function whitenFile(file, strength = 'normal', onProgress) {
  return requestDocumentScan(file, { crop: false, strength, onProgress })
}

export function enhanceFile(file, strength = 'normal', onProgress) {
  return requestDocumentScan(file, { crop: true, strength, onProgress })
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

/** 材料支持静态图片；GIF 不截成单帧。签字图另用保守的 shouldWhitenPhoto。 */
export function canScanPhoto(file) {
  return ['image/jpeg', 'image/jpg', 'image/pjpeg', 'image/png', 'image/webp', 'image/bmp'].includes(file?.type || '')
}

/**
 * 这张图是否自动进入扫描确认
 *
 * 只放行实拍常见的不透明格式。PNG / WebP / GIF 可能是**透明底的电子签名**，
 * 此类文件保留透明通道或动画，比转换成扫描件更合适，因此直接放过。
 *
 * 用在签字图等选图后自动进入的地方；有开关的场景不需要这么保守，
 * 用户自己会看着缩略图决定。
 */
export function shouldWhitenPhoto(file) {
  return ['image/jpeg', 'image/jpg', 'image/pjpeg', 'image/bmp'].includes(file?.type || '')
}

/**
 * 签字图等不裁边的场景：进入扫描确认，取消或失败保证返回原文件。
 *
 * 与 whitenFile 的唯一区别：它保证**一定**返回一个 File，失败时就是原文件本身。
 * 这样调用点不用写 `whitened || file`，少一处忘记兜底的机会。
 */
export async function whitenOrOriginal(file, strength = 'normal', onProgress) {
  if (!isImageFile(file)) return file
  return (await whitenFile(file, strength, onProgress)) || file
}
