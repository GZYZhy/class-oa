import request, { progressHandler } from '@/utils/request'

/** 班级云盘开关与空间限额（仅管理员） */
export function getSpaceLimits() {
  return request({ url: '/space/limits', method: 'get' })
}

export function saveSpaceLimits(data) {
  return request({ url: '/space/limits', method: 'put', data })
}

/** 账号列表（学号 / 姓名 / 角色 / 是否待改密） */
export function getUsers() {
  return request({
    url: '/admin/users',
    method: 'get'
  })
}

/** 设置某个账号的角色：student | committee | admin */
export function setUserRole(studentNo, role) {
  return request({
    url: `/admin/users/${studentNo}/role`,
    method: 'put',
    data: { role }
  })
}

/**
 * 重置密码
 *
 * 学生账号：不用传 newPassword，重置为身份证号后 6 位，首次登录仍需改密。
 * 域外账号：必须传 newPassword（管理员直接指定），设完即可用。
 */
export function resetUserPassword(studentNo, newPassword) {
  return request({
    url: `/admin/users/${studentNo}/reset-password`,
    method: 'post',
    data: newPassword ? { password: newPassword } : {}
  })
}

/** 冻结账号：禁止登录，已登录的会话下一个请求就 401 */
export function freezeUser(studentNo) {
  return request({
    url: `/admin/users/${studentNo}/freeze`,
    method: 'post'
  })
}

/** 解冻账号 */
export function unfreezeUser(studentNo) {
  return request({
    url: `/admin/users/${studentNo}/unfreeze`,
    method: 'post'
  })
}

/** 清除该账号的全部通行密钥（换手机、钥匙丢了、怀疑被冒用时用） */
export function clearUserPasskeys(studentNo) {
  return request({
    url: `/admin/users/${studentNo}/passkeys`,
    method: 'delete'
  })
}

/** 清除该账号的二次验证（手机丢了、验证器没备份时的退路） */
export function clearUserTwoFactor(studentNo) {
  return request({
    url: `/admin/users/${studentNo}/2fa`,
    method: 'delete'
  })
}

/** 吊销该账号的所有会话：把所有设备踢下线，但账号仍可正常登录 */
export function revokeUserSessions(studentNo) {
  return request({
    url: `/admin/users/${studentNo}/revoke-sessions`,
    method: 'post'
  })
}

/**
 * 某个账号的日志
 *
 * 返回 { student_no, name, operations: {total, items}, events, events_total, events_since }
 * operations 是它作为操作人的全部操作日志（分页）；
 * events 是最近 7 天的登录 / 自行改密，不分页，超过 200 条时看 events_total。
 */
export function getUserLogs(studentNo, params) {
  return request({
    url: `/admin/users/${studentNo}/logs`,
    method: 'get',
    params
  })
}

/** 新建域外账号（不与学生关联的账号：老师、协助人员等）
 *
 * 这里不报上传进度：带的那张头像后端卡在 2MB，一瞬间就传完了
 * （超时仍由拦截器按 FormData 放宽）
 */
export function createExternalUser(formData) {
  return request({
    url: '/admin/external-users',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

/** 修改域外账号的展示名 / 角色 / 头像 */
export function updateExternalUser(loginName, formData) {
  return request({
    url: `/admin/external-users/${loginName}`,
    method: 'put',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

/** 删除域外账号（连同它的头像文件和推送订阅） */
export function deleteExternalUser(loginName) {
  return request({
    url: `/admin/external-users/${loginName}`,
    method: 'delete'
  })
}

/** 操作日志，分页 + 按操作人/动作筛选 */
export function getLogs(params) {
  return request({
    url: '/admin/logs',
    method: 'get',
    params
  })
}

/** 清空全部操作日志（不可恢复；清空本身会留一条「清空了日志」） */
export function clearLogs() {
  return request({
    url: '/admin/logs',
    method: 'delete'
  })
}

// ==================== IP 封禁 ====================

/** 封禁中的 IP 列表（分页 + 按 IP/网段模糊搜索），附带 self_ip 供提示「不能封自己」 */
export function getIpBans(params) {
  return request({
    url: '/admin/ip-bans',
    method: 'get',
    params
  })
}

/** 手动封禁。target 是单个 IP 或 CIDR 网段，minutes 为 null 表示永久 */
export function createIpBan({ target, minutes, reason }) {
  return request({
    url: '/admin/ip-bans',
    method: 'post',
    data: { target, minutes, reason }
  })
}

/** 解封（按记录 id，不用 target —— 网段和 IPv6 在 URL 路径里要转义） */
export function deleteIpBan(id) {
  return request({
    url: `/admin/ip-bans/${id}`,
    method: 'delete'
  })
}

// ==================== 资料下载管理 ====================

/** 资料列表（管理员用，不分组，按分类+排序） */
export function listResources() {
  return request({
    url: '/admin/resources',
    method: 'get'
  })
}

/** 上传新资料
 *  formData: { name, category, file }
 */
export function uploadResource(formData, onProgress) {
  return request({
    url: '/admin/resources',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 修改资料名称 / 分类
 *
 * 不带文件，所以没有进度可报（超时仍由拦截器按 FormData 放宽）
 */
export function updateResource(id, formData) {
  return request({
    url: `/admin/resources/${id}`,
    method: 'put',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

/** 调整资料分类的展示顺序（数组顺序即页面顺序） */
export function reorderResourceCategories(order) {
  return request({
    url: '/admin/resources/categories/order',
    method: 'put',
    data: order
  })
}

/** 重排某个分类下的资料顺序 */
export function reorderResources(category, order) {
  return request({
    url: `/admin/resources/reorder/${encodeURIComponent(category)}`,
    method: 'put',
    data: order
  })
}

/** 删除资料（同时删文件） */
export function deleteResource(id) {
  return request({
    url: `/admin/resources/${id}`,
    method: 'delete'
  })
}

// ==================== 资料分享外链 ====================

/** 全部资料外链：创建人、创建时间、有效期、下载次数、最近下载时间、状态 */
export function listResourceShares() {
  return request({
    url: '/admin/resource-shares',
    method: 'get'
  })
}

/** 吊销一条外链（立刻失效，已下载的文件收不回来） */
export function revokeResourceShare(id) {
  return request({
    url: `/admin/resource-shares/${id}/revoke`,
    method: 'post'
  })
}

// ==================== 文件访问日志 ====================

/** 文件访问日志列表（查看/下载），分页 + 筛选 */
export function getFileAccessLogs(params) {
  return request({
    url: '/admin/file-access-logs',
    method: 'get',
    params
  })
}

/** 一键清理孤儿文件（磁盘上有、数据库没记录指向的文件；不动数据库） */
export function cleanupOrphanFiles(domains) {
  return request({
    url: '/admin/data-health/orphans/cleanup',
    method: 'post',
    data: domains ? { domains } : {}
  })
}

/** 从上传的 PDF 中提取不可见水印，返回下载人/时间/文件信息
 *
 * onProgress：(loaded, total) => void。要溯源的 PDF 可能很大（公告上限 50MB），
 * 慢网络下传好几分钟，得让管理员看见进度
 */
export function extractWatermark(file, onProgress) {
  const formData = new FormData()
  formData.append('file', file)
  return request({
    url: '/admin/file-access-logs/extract',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/**
 * 按校验码查记录（仅管理员）
 *
 * 纸质件没有 PDF 原件可重算摘要，只能反过来查库：码指向哪场选举的哪张票，
 * 就把那条记录应有的内容调出来，让管理员拿手里的纸逐项对。
 */
export function getCodeLookup(code) {
  return request({ url: '/admin/code-lookup', method: 'get', params: { code } })
}

// ==================== 数据体检 ====================

/**
 * 学生数据体检（仅管理员）
 *
 * 一次返回全部分组的体检结果：身份证、联系方式、必填字段、照片。
 * 只报告不改数据 —— 「身份证推出来的生日和库里的对不上」这种事，
 * 错的是哪一边只有人知道。
 */
export function getDataHealth() {
  return request({
    url: '/admin/data-health',
    method: 'get'
  })
}

// ==================== 关于班级 ====================

/**
 * 「关于班级」页的可配置内容（仅管理员）
 *
 * 返回班级简介的开关与正文、任职表开关，以及**已按保存顺序排好**的成员列表。
 * 排序键是学号：学生删了重建还是同一个学号，用主键反而会失效。
 */
export function getAboutConfig() {
  return request({
    url: '/admin/about',
    method: 'get'
  })
}

/** 保存上面这一整套（整体覆盖）。order 是学号数组，只决定展示顺序 */
export function saveAboutConfig(data) {
  return request({
    url: '/admin/about',
    method: 'put',
    data
  })
}

// ==================== 首页天气横幅 ====================

/**
 * 广播横幅（仅管理员）
 *
 * 和「个人天气提醒」共用同一套判断，只是受众是所有人、显示在首页。
 * 响应里的 preview_active / preview_lines 是按**当前**预报算的，
 * 保存完就能知道今天到底会不会冒出来。
 */
export function getWeatherBanner() {
  return request({ url: '/admin/weather-banner', method: 'get' })
}

export function saveWeatherBanner(data) {
  return request({ url: '/admin/weather-banner', method: 'put', data })
}

// ==================== 运维 ====================

/**
 * 运行时配置：字段元数据 + 当前生效值 + 值是从哪来的
 *
 * 字段清单由后端给（services/runtime_config.FIELDS），前端只按 group 渲染，
 * 加一项配置不用改前端。
 */
export function getOpsConfig() {
  return request({ url: '/admin/ops/config', method: 'get' })
}

/** 保存运行时配置。空串 = 清除覆盖、回落到环境变量；密文项传 ******** 表示不改 */
export function saveOpsConfig(values) {
  return request({ url: '/admin/ops/config', method: 'put', data: { values } })
}

/** 消息通知全局设置与各渠道开启人数统计（仅管理员） */
export function getNotifySettings() {
  return request({ url: '/admin/notify-settings', method: 'get' })
}

/** 保存消息通知全局设置（开关、域名白名单、全局 webhook） */
export function saveNotifySettings(data) {
  return request({ url: '/admin/notify-settings', method: 'put', data })
}

/** 强制开启或关闭所有人的邮件通知，data = { enabled } */
export function forceEmailNotify(enabled) {
  return request({ url: '/admin/notify-settings/email/force', method: 'post', data: { enabled } })
}

/** 一键吊销全部浏览器通知订阅 */
export function revokeAllWebPush() {
  return request({ url: '/admin/notify-settings/webpush/revoke-all', method: 'post' })
}

/** 强制开启（按指定配置，不覆盖已开启账号）或关闭所有人的天气提醒 */
export function forceWeatherNotify(data) {
  return request({ url: '/admin/notify-settings/weather/force', method: 'post', data })
}

/**
 * 检查有没有新版本
 *
 * 只有点按钮才调；后端缓存 6 小时，连不上发布页时也返回 200（error 字段说明原因）。
 */
export function checkUpdate() {
  return request({ url: '/admin/update-check', method: 'get' })
}

/** 令牌限流的实时占用（只读；不是封禁，60 秒窗口过窗自动恢复） */
export function getRateLimits(config = {}) {
  return request({ url: '/admin/rate-limits', method: 'get', ...config })
}

/** 清零限流计数（改了上限想立刻生效时用） */
export function resetRateLimits() {
  return request({ url: '/admin/rate-limits/reset', method: 'post' })
}

/** 某个学生的访问令牌清单（仅管理员；只给元信息，不含明文与 hash） */
export function getUserTokens(studentNo) {
  return request({ url: `/admin/users/${studentNo}/tokens`, method: 'get' })
}

/** 吊销某个学生的一把令牌（仅管理员）：不用把人家所有脚本一起打死 */
export function revokeUserToken(studentNo, tokenId) {
  return request({ url: `/admin/users/${studentNo}/tokens/${tokenId}`, method: 'delete' })
}

/** 向个人空间下发单个文件（管理员）：FormData 含 file / targets / target_dir / notify */
export function pushPersonalFile(formData, onProgress) {
  return request({
    url: '/space/pushes',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 个人空间下发留样列表（管理员） */
export function listPersonalPushes() {
  return request({ url: '/space/pushes', method: 'get' })
}

