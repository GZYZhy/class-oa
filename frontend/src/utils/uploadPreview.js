import { shallowRef } from 'vue'
import { canPreviewFile } from './download'

export const uploadPreview = shallowRef(null)

export function closeUploadPreview() {
  if (uploadPreview.value) URL.revokeObjectURL(uploadPreview.value.url)
  uploadPreview.value = null
}

/** 预览当前选用的本机文件，不发起上传，也不借用旧的原图对比弹窗。 */
export function previewUploadFile(upload, name) {
  const file = upload instanceof Blob ? upload : upload?.raw
  const filename = name || file?.name || upload?.name || ''
  if (!file || !canPreviewFile(filename)) return false
  closeUploadPreview()
  uploadPreview.value = { url: URL.createObjectURL(file), name: filename }
  return true
}
