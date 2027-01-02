/**
 * 班级云盘目录深链：OA 路由 `/#/space?path=...` 与 iframe 内 Quantum `/space/files/...` 互转。
 *
 * 链接只负责跳到目录，不携带权限；接收者仍需登录 OA 并且本身有该目录的访问权限。
 */
const FILES_PREFIX = '/space/files/'

/** 校验并整理成「公共空间/公告」这样的原始路径；非法或空路径返回空串 */
export function normalizeSpacePath(rawPath) {
  if (typeof rawPath !== 'string') return ''
  const parts = rawPath.split('/').filter(Boolean)
  if (!parts.length || parts.some((part) => part === '.' || part === '..')) return ''
  return parts.join('/')
}

/** 把原始路径转成 iframe 里的 Quantum 目录地址；非法路径回到云盘根目录 */
export function spaceFilesUrl(rawPath) {
  const path = normalizeSpacePath(rawPath)
  if (!path) return '/space/'
  return FILES_PREFIX + path.split('/').map(encodeURIComponent).join('/')
}

/** 从 iframe 当前 pathname（如 /space/files/%E5%85%AC.../公告）还原原始路径 */
export function pathnameToSpacePath(pathname) {
  if (typeof pathname !== 'string' || !pathname.startsWith(FILES_PREFIX)) return ''
  const rest = pathname.slice(FILES_PREFIX.length).replace(/\/+$/, '')
  if (!rest) return ''
  try {
    const parts = rest.split('/').filter(Boolean).map((part) => decodeURIComponent(part))
    if (parts.some((part) => part === '.' || part === '..')) return ''
    return parts.join('/')
  } catch {
    return ''
  }
}

/** 生成发给同学的 OA 目录深链（保留站点 origin 和 pathname，只改 hash 路由） */
export function buildSpaceDeepLink(rawPath, locationLike) {
  const path = normalizeSpacePath(rawPath)
  const hash = path ? `#/space?path=${encodeURIComponent(path)}` : '#/space'
  return `${locationLike.origin}${locationLike.pathname}${hash}`
}
