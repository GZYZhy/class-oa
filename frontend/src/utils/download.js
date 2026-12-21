import request, { progressHandler } from './request'

/**
 * 取回受保护的文件
 *
 * 为什么不直接挂 `<a href="/api/...">` 让浏览器下载：后端文件接口全都要登录
 * （resources / announcements 的 file 接口都是 Depends(get_current_user)），
 * 而浏览器自己发起的导航或下载**不经过 axios 拦截器**。会话一失效（过期、被冻结、
 * 被吊销），用户拿到的是一个 401 错误页，或者更糟 —— 一个内容是错误 JSON、
 * 大小只有几十字节的「文件」，看上去还以为是资料坏了。走 axios 才能被 401 拦截器
 * 接住，正常踢回登录页。
 *
 * 代价是文件名得靠 a[download] 自己指定，拿不到响应头里那个原始名（后端发的是
 * 百分号编码的，前端本来也不好直接取）。
 */

/** 后端下发的是完整路径（/api/resources/file/xxx），而 request 的 baseURL 已经是
 *  /api，直接丢给 axios 会拼成 /api/api/xxx，所以这里统一剥掉前缀 */
function toApiPath(url) {
  return url.startsWith('/api/') ? url.slice(4) : url
}

/**
 * 取回受保护文件的 blob（带登录态、会被 401 拦截器接住）
 *
 * 超时不用在这里指定：request.js 的拦截器看到 responseType 是 blob，
 * 会自动放宽到文件传输的那个时长（见那里的 FILE_TIMEOUT）。
 *
 * onProgress(loaded, total)：已下载字节数和总字节数（后端没给 Content-Length 时
 * total 为 0，调用方按「未知」处理就行）
 */
export function fetchBlob(url, onProgress, signal) {
  // 本机待上传文件由共享预览器创建 blob URL，不能交给带 /api baseURL 的 axios。
  if (url.startsWith('blob:')) {
    if (new URL(url).origin !== location.origin) return Promise.reject(new Error('文件预览来源无效'))
    return fetch(url, { signal }).then(async response => {
      if (!response.ok) throw new Error('文件预览已失效')
      const blob = await response.blob()
      onProgress?.(blob.size, blob.size)
      return blob
    })
  }
  return request({
    url: toApiPath(url),
    method: 'get',
    responseType: 'blob',
    // 关掉弹框/离开页面时把还在传的请求掐掉：大文件在慢网络下要传好几分钟，
    // 不掐的话它会一直占着带宽，用户重开一次就是两份在下
    signal,
    onDownloadProgress: progressHandler(onProgress),
  })
}

/** 文件名是不是 PDF（用于走浏览器原生下载，避开 Safari 把 blob 当预览打开） */
export function isPdfFile(name) {
  return /\.pdf$/i.test(String(name || '').trim())
}

/**
 * 交给浏览器原生下载一个同源地址
 *
 * PDF 等由后端带 Content-Disposition: attachment 下发的文件不要先 fetch 成 blob：
 * Safari（尤其 iOS）会把 blob URL 当普通导航打开预览，看起来像「下载不下来」。
 * 直接用服务端地址点击隐藏 a 标签，让浏览器自己处理附件。非同源 / blob: 返回 false，
 * 调用方回退到原来的 blob 下载路径。
 */
export function nativeDownload(url, filename) {
  if (typeof window === 'undefined' || typeof document === 'undefined') return false
  if (!url || /^(blob:|data:)/i.test(url)) return false
  let href
  try {
    const resolved = new URL(url, window.location.href)
    if (!/^https?:$/.test(resolved.protocol)) return false
    if (resolved.origin !== window.location.origin) return false
    href = resolved.href
  } catch {
    return false
  }
  const a = document.createElement('a')
  a.href = href
  if (filename) a.download = filename
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
  return true
}

/**
 * 从失败响应里取出后端给的 detail
 *
 * responseType 是 blob 时，后端返回的 JSON 也被包成了 Blob，直接读 .detail 恒为
 * undefined，错误提示就永远是兜底文案。这里把它读回来再解析。
 */
export async function blobErrorDetail(e, fallback = '下载失败') {
  const data = e?.response?.data
  if (data instanceof Blob) {
    try {
      return JSON.parse(await data.text()).detail || fallback
    } catch {
      return fallback
    }
  }
  return data?.detail || fallback
}

/** 把已经拿到的 blob 存成文件（下载和「自己决定扩展名」的场景共用） */
export function saveBlob(blob, filename) {
  const objectUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = objectUrl
  a.download = filename || ''
  // 节点要挂进文档里再点才生效（Firefox 尤其）
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  // 延后释放：刚点完就 revoke 有概率把还没读完的下载掐断
  setTimeout(() => URL.revokeObjectURL(objectUrl), 60000)
}

/** 下载：拉成 blob 再用隐藏 a 标签存盘，保留原文件名
 *
 * onProgress 透传给 fetchBlob，按钮上显示百分比用（大文件下得慢，得让人看见在动）
 */
export async function downloadFile(url, filename, onProgress) {
  // PDF 一律走服务端原生下载（所有调用点的 PDF 地址都带 download 参数或默认附件头）
  if (isPdfFile(filename) && nativeDownload(url, filename)) return
  saveBlob(await fetchBlob(url, onProgress), filename)
}

/** 预览：拉成 blob 后在新标签页打开（PDF、图片等） */
export async function previewFile(url) {
  const blob = await fetchBlob(url)
  // 这里不能 revoke：新标签页是异步去读这个地址的，当场释放只会得到一张空白页。
  // 一个 blob 引用留到刷新页面为止，代价很小，不值得为它引一套回收逻辑
  window.open(URL.createObjectURL(blob), '_blank')
}

/**
 * 这个文件名能不能在 FileViewer 里预览
 *
 * 判据与 FileViewer 的 fileType 保持一致：图片、PDF、Word、纯文本能看，
 * 其余（zip / rar / 7z / 未知）一律不能。不能预览的直接下载，别让人点开
 * 一个「不支持预览」的空壳子。
 */
export function canPreviewFile(name) {
  return /\.(png|jpe?g|gif|bmp|webp|heic|heif|pdf|docx?|txt|md|markdown)$/i
    .test(name || '')
}
